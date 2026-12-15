from __future__ import annotations

import base64
import json
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

from PySide6.QtCore import QSettings, QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtGui import QIcon
from PySide6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineScript,
    QWebEngineSettings,
    QWebEngineUrlRequestInterceptor,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressDialog,
    QSpinBox,
    QVBoxLayout,
)

from app.boxes import Box, load_boxes
from app.library import LibraryStore, Song
from app.ui_mainwindow import Ui_MainWindow

PROJECT_ROOT = Path(__file__).resolve().parents[1]
HOME_PAGE = PROJECT_ROOT / "web" / "home.html"
EXPORT_AUDIO_JS = PROJECT_ROOT / "app" / "export_audio.js"
LAME_JS = PROJECT_ROOT / "vendor" / "_shared" / "lame.min.js"  # MP3 encoder, fetched by setup
EXPORT_CHUNK_BYTES = 384 * 1024


class NewSongDialog(QDialog):
    """Pick a name and which box (BeepBox, JummBox, ...) the new song is made in."""

    def __init__(self, parent, boxes: list[Box], preselect: str | None) -> None:
        super().__init__(parent)
        self.setWindowTitle("New song")
        self.setMinimumWidth(380)
        layout = QVBoxLayout(self)
        self.title = QLineEdit("Untitled Song")
        self.title.selectAll()
        layout.addWidget(QLabel("Song name:"))
        layout.addWidget(self.title)
        layout.addWidget(QLabel("Make it in:"))
        self.list = QListWidget()
        for box in boxes:
            item = QListWidgetItem(f"{box.name}\n{box.description}" if box.description else box.name)
            item.setData(Qt.ItemDataRole.UserRole, box.id)
            self.list.addItem(item)
            if box.id == preselect:
                self.list.setCurrentItem(item)
        if self.list.currentItem() is None:
            self.list.setCurrentRow(0)
        self.list.itemDoubleClicked.connect(lambda _item: self.accept())
        layout.addWidget(self.list)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def result_values(self) -> tuple[str, str]:
        return self.title.text().strip() or "Untitled Song", self.list.currentItem().data(Qt.ItemDataRole.UserRole)


class ExportAudioDialog(QDialog):
    """Format and render options for exporting a song as audio."""

    def __init__(self, parent, mp3_available: bool) -> None:
        super().__init__(parent)
        self.setWindowTitle("Export audio")
        form = QFormLayout(self)
        self.format = QComboBox()
        self.format.addItem("WAV  (lossless, 48 kHz)", "wav")
        self.format.addItem("MP3  (192 kbps, 44.1 kHz)", "mp3")
        if not mp3_available:
            self.format.setItemText(1, "MP3  (unavailable: run ./setup.sh)")
            self.format.model().item(1).setEnabled(False)
        last = QSettings().value("export/format", "wav")
        index = self.format.findData(last)
        if index >= 0 and self.format.model().item(index).isEnabled():
            self.format.setCurrentIndex(index)
        self.loops = QSpinBox()
        self.loops.setRange(1, 10)
        self.loops.setValue(1)
        self.intro = QCheckBox("Include intro (bars before the loop)")
        self.intro.setChecked(True)
        self.outro = QCheckBox("Include outro (bars after the loop)")
        self.outro.setChecked(True)
        form.addRow("Format:", self.format)
        form.addRow("Loop repeats:", self.loops)
        form.addRow(self.intro)
        form.addRow(self.outro)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def options(self) -> dict:
        fmt = self.format.currentData()
        QSettings().setValue("export/format", fmt)
        return {"format": fmt, "loops": self.loops.value(), "intro": self.intro.isChecked(),
                "outro": self.outro.isChecked(), "kbps": 192}


class OfflineOnlyInterceptor(QWebEngineUrlRequestInterceptor):
    """Allow local editor assets while blocking external network requests."""

    ALLOWED_SCHEMES = {"file", "qrc", "data", "blob", "about", "studio"}

    def interceptRequest(self, info) -> None:  # noqa: N802 - Qt override name
        if info.requestUrl().scheme().lower() not in self.ALLOWED_SCHEMES:
            info.block(True)


class StudioWebPage(QWebEnginePage):
    """Route studio:// actions from the editable home page into Python."""

    def __init__(self, profile, parent, route_callback) -> None:
        super().__init__(profile, parent)
        self._route_callback = route_callback

    def acceptNavigationRequest(self, url, navigation_type, is_main_frame):  # noqa: N802
        if url.scheme().lower() == "studio":
            if is_main_frame:
                self._route_callback(url)
            return False
        return super().acceptNavigationRequest(url, navigation_type, is_main_frame)


class BeepBoxStudio(QMainWindow):
    """Qt shell and local SQLite library for the embedded BeepBox editor."""

    HASH_SCRIPT = """(() => {
        const value = String(window.location.hash || "");
        return value.startsWith("#") ? value.slice(1) : value;
    })()"""

    # BeepBox loads its compiled editor script asynchronously after the HTML
    # document's load event. The real editor root is appended by SongEditor only
    # after its constructor has finished, so loadFinished alone is not enough.
    EDITOR_READY_SCRIPT = """(() => {
        try {
            const expectedPath = __EXPECTED_PATH__;
            if (decodeURIComponent(window.location.pathname) !== expectedPath) return false;
            if (document.readyState !== "complete") return false;
            const root = document.getElementById("beepboxEditorContainer");
            return !!(root && root.querySelector(".beepboxEditor"));
        } catch (_) {
            return false;
        }
    })()"""

    def __init__(self, store: LibraryStore) -> None:
        super().__init__()
        self.ui = Ui_MainWindow()
        self.ui.setupUi(self)
        self.store = store

        self.current_song_id: int | None = None
        self.page_ready = False
        self._page_mode = "home"
        self._page_generation = 0
        self._transition_busy = False
        self._transition_serial = 0
        self._autosave_in_flight: tuple[int, int] | None = None
        self._ready_poll_generation: int | None = None
        self._ready_poll_attempts = 0
        self._ready_poll_active = False
        self._ready_callbacks: list[tuple[int, object]] = []
        self._allow_close = False
        self._close_started = False
        self.boxes: list[Box] = load_boxes(PROJECT_ROOT)
        self._box_map: dict[str, Box] = {box.id: box for box in self.boxes}
        self.current_page: Path | None = None
        self._export_busy = False
        self._export_job: SimpleNamespace | None = None

        self._interceptor = OfflineOnlyInterceptor(self)
        profile = QWebEngineProfile.defaultProfile()
        profile.setUrlRequestInterceptor(self._interceptor)
        # BeepBox's own Export menu (WAV, MIDI, JSON...) saves through a browser download.
        profile.downloadRequested.connect(self._download_requested)

        self.editor = QWebEngineView(self.ui.editorFrame)
        self.editor.setObjectName("beepBoxEditor")
        self.web_page = StudioWebPage(profile, self.editor, self._handle_home_navigation)
        self.editor.setPage(self.web_page)
        self.editor.settings().setAttribute(
            QWebEngineSettings.WebAttribute.JavascriptEnabled, True
        )
        self.editor.settings().setAttribute(
            QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True
        )
        self.editor.settings().setAttribute(
            QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False
        )
        self.editor.settings().setAttribute(
            QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False
        )
        self.ui.editorLayout.addWidget(self.editor)
        self._install_fullwidth_layout()
        self.ui.editorLoadingLabel.hide()

        self._connect_ui()

        self._autosave_timer = QTimer(self)
        self._autosave_timer.setInterval(900)
        self._autosave_timer.timeout.connect(self._autosave_tick)
        self._autosave_timer.start()

        self.editor.loadFinished.connect(self._editor_loaded)

        missing = []
        if not self.boxes:
            missing.append("No editors found. Expected built boxes under vendor/ (see boxes.json)")
        if not HOME_PAGE.is_file():
            missing.append(f"Studio home page: {HOME_PAGE}")
        if missing:
            QMessageBox.critical(
                self,
                "BeepBox Studio files missing",
                "The following required local files were not found:\n\n"
                + "\n".join(missing)
                + "\n\nRestore the files and run ./setup.sh to build the editors.",
            )
            QTimer.singleShot(0, self.close)
            return

        self._refresh_library()
        self._load_home_page()

    def _install_fullwidth_layout(self) -> None:
        """Default every box to BeepBox's full-window "long" layout.

        BeepBox caps its page at 710px unless the "layout" preference is "long".
        Seed that preference before the editor starts (only when unset, so the
        user's choice under Preferences > Choose Layout still wins).
        """
        script = QWebEngineScript()
        script.setName("studio-fullwidth-layout")
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        script.setRunsOnSubFrames(False)
        script.setSourceCode("""(() => {
            try {
                if (/\\/web\\/home\\.html$/.test(location.pathname)) return;
                if (window.localStorage.getItem("layout") === null)
                    window.localStorage.setItem("layout", "long");
            } catch (_) {}
        })();""")
        self.editor.page().scripts().insert(script)

    # ------------------------------------------------------------------ UI setup
    def _connect_ui(self) -> None:
        self.ui.btnNew.clicked.connect(self.new_song)
        self.ui.btnSave.clicked.connect(self.save_current)
        self.ui.btnSaveAs.clicked.connect(self.save_as)
        self.ui.btnImport.clicked.connect(self.import_from_url)
        self.ui.btnImportFile.clicked.connect(self.import_file)
        self.ui.btnExport.clicked.connect(self.export_current)
        # btnExportAudio / actionExportAudio: render the open song to .wav or .mp3.
        if hasattr(self.ui, "btnExportAudio"):
            self.ui.btnExportAudio.clicked.connect(self.export_audio)
        # btnHome is a real widget in ui/mainwindow.ui, so it is visible and
        # editable in Qt Designer instead of being injected at runtime.
        if hasattr(self.ui, "btnHome"):
            self.ui.btnHome.clicked.connect(self.show_home)
        self.ui.btnRename.clicked.connect(self.rename_selected)
        self.ui.btnDuplicate.clicked.connect(self.duplicate_selected)
        self.ui.btnDelete.clicked.connect(self.delete_selected)
        self.ui.searchSongs.textChanged.connect(self._refresh_library)
        self.ui.songList.currentItemChanged.connect(self._library_selection_changed)

        self.ui.actionNew.triggered.connect(self.new_song)
        self.ui.actionSave.triggered.connect(self.save_current)
        self.ui.actionSaveAs.triggered.connect(self.save_as)
        self.ui.actionImport.triggered.connect(self.import_from_url)
        self.ui.actionImportFile.triggered.connect(self.import_file)
        self.ui.actionExport.triggered.connect(self.export_current)
        if hasattr(self.ui, "actionExportAudio"):
            self.ui.actionExportAudio.triggered.connect(self.export_audio)
        self.ui.actionQuit.triggered.connect(self.close)

    # -------------------------------------------------------------- page routing
    def _load_home_page(self) -> None:
        self._page_mode = "home"
        self.page_ready = False
        self._page_generation += 1
        self.editor.setUrl(QUrl.fromLocalFile(str(HOME_PAGE.resolve())))
        self.ui.currentSongLabel.setText("Home")
        self.ui.statusbar.showMessage("Welcome to BeepBox Studio")

    def show_home(self) -> None:
        if self._page_mode == "home":
            self._populate_home()
            return
        self._run_after_current_saved(self._load_home_page)

    def _handle_home_navigation(self, url: QUrl) -> None:
        action = url.host().lower()
        if action == "new":
            self.new_song(url.path().strip("/") or None)
        elif action == "import-url":
            self.import_from_url()
        elif action == "import-file":
            self.import_file()
        elif action == "song":
            try:
                song_id = int(url.path().strip("/"))
                song = self.store.get_song(song_id)
            except (ValueError, KeyError, sqlite3.Error):
                self.ui.statusbar.showMessage("That song is no longer in your library", 4000)
                self._populate_home()
                return
            self._run_after_current_saved(lambda: self._load_song(song))

    def _load_song(self, song: Song) -> None:
        """Open a library song and wait for its box's asynchronous editor boot."""
        box = self._box_map.get(song.box)
        if box is None:
            QMessageBox.warning(
                self,
                "Box not installed",
                f"“{song.title}” was made in “{song.box}”, which isn't installed.\n\n"
                "Run ./setup.sh to install it (it must be listed in boxes.json).",
            )
            self._refresh_library()
            return
        self.current_page = box.page
        self._page_mode = "editor"
        self.current_song_id = song.id
        self.page_ready = False
        self._page_generation += 1
        generation = self._page_generation
        self._autosave_in_flight = None
        self._ready_poll_generation = None
        self._ready_poll_attempts = 0
        self._ready_poll_active = False
        self.ui.currentSongLabel.setText(song.title)
        self._refresh_library()

        url = QUrl.fromLocalFile(str(box.page))
        if song.song_hash:
            url.setFragment(song.song_hash)
        self.editor.setUrl(url)
        self.ui.statusbar.showMessage(f"Opening {song.title}…")
        # Start probing immediately. The first probes may still see the old
        # document; the script also checks the expected local file path.
        QTimer.singleShot(100, lambda: self._ensure_editor_ready(
            lambda ready: self._editor_ready_result(generation, ready)
        ))

    def _editor_loaded(self, ok: bool) -> None:
        if self._page_mode == "home":
            self.page_ready = bool(ok)
            if ok:
                self.ui.statusbar.showMessage("Welcome · your songs stay on this device", 5000)
                self._populate_home()
            else:
                self.ui.statusbar.showMessage("The BeepBox Studio home page could not be loaded", 10000)
            return

        if self._page_mode != "editor" or self.page_ready:
            return

        # Qt's loadFinished signal fires for index.html before BeepBox's own
        # asynchronously-loaded beepbox_editor.min.js has created the editor.
        # Probe for the actual .beepboxEditor root instead of treating this
        # signal as proof that the application is ready.
        self.page_ready = False
        if not ok:
            self.ui.statusbar.showMessage(
                "Page loaded with a warning; checking BeepBox startup…", 5000
            )
        self._ensure_editor_ready()

    def _editor_ready_script(self) -> str:
        expected_path = json.dumps(str(self.current_page))
        return self.EDITOR_READY_SCRIPT.replace("__EXPECTED_PATH__", expected_path)

    def _ensure_editor_ready(self, callback=None) -> None:
        """Wait until BeepBox has actually built its editor DOM."""
        generation = self._page_generation
        if self._page_mode != "editor" or self.current_song_id is None:
            if callback:
                callback(False)
            return
        if self.page_ready:
            if callback:
                callback(True)
            return
        if callback:
            self._ready_callbacks.append((generation, callback))
        if self._ready_poll_active and self._ready_poll_generation == generation:
            return

        # Resolve any stale callbacks rather than leaving an operation locked.
        stale, current = [], []
        for callback_generation, queued in self._ready_callbacks:
            (current if callback_generation == generation else stale).append(
                (callback_generation, queued)
            )
        self._ready_callbacks = current
        for _old_generation, queued in stale:
            queued(False)

        self._ready_poll_generation = generation
        self._ready_poll_attempts = 0
        self._ready_poll_active = True
        self._poll_editor_ready(generation)

    def _poll_editor_ready(self, generation: int) -> None:
        if generation != self._page_generation or self._page_mode != "editor":
            self._finish_editor_ready_wait(generation, False)
            return

        def checked(value) -> None:
            if generation != self._page_generation or self._page_mode != "editor":
                self._finish_editor_ready_wait(generation, False)
                return
            if value is True:
                self.page_ready = True
                self._ensure_lame_loaded()
                self._finish_editor_ready_wait(generation, True)
                return

            self._ready_poll_attempts += 1
            if self._ready_poll_attempts >= 120:
                self.page_ready = False
                self._finish_editor_ready_wait(generation, False)
                self.ui.statusbar.showMessage(
                    "The editor did not finish starting. Check that this box was built (run ./setup.sh) and its beepbox_editor.min.js loads.",
                    10000,
                )
                return
            QTimer.singleShot(200, lambda: self._poll_editor_ready(generation))

        self.editor.page().runJavaScript(self._editor_ready_script(), checked)

    def _finish_editor_ready_wait(self, generation: int, ready: bool) -> None:
        if self._ready_poll_generation == generation:
            self._ready_poll_active = False
            self._ready_poll_generation = None
        callbacks = []
        remaining = []
        for callback_generation, callback in self._ready_callbacks:
            if callback_generation == generation:
                callbacks.append(callback)
            else:
                remaining.append((callback_generation, callback))
        self._ready_callbacks = remaining
        for callback in callbacks:
            callback(ready)

    def _editor_ready_result(self, generation: int, ready: bool) -> None:
        if generation != self._page_generation or self._page_mode != "editor":
            return
        if ready:
            self.ui.statusbar.showMessage("Ready · changes are saved locally", 4000)
            self._capture_loaded_song(generation)

    def _capture_loaded_song(self, generation: int) -> None:
        if generation != self._page_generation or self._page_mode != "editor":
            return
        if self.page_ready:
            self._capture_hash(show_status=False)

    def _populate_home(self) -> None:
        if self._page_mode != "home" or not self.page_ready:
            return
        songs = self.store.list_songs()[:12]
        payload = [
            {"id": song.id, "title": song.title, "updated": song.updated_at,
             "box": self._box_name(song.box), "boxId": song.box}
            for song in songs
        ]
        encoded = json.dumps(payload, ensure_ascii=False)
        self.editor.page().runJavaScript(f"window.renderRecentSongs({encoded});")

    # ---------------------------------------------------------- reliable saving
    @staticmethod
    def _normalize_hash(value) -> str | None:
        if not isinstance(value, str):
            return None
        return value[1:] if value.startswith("#") else value

    def _persist_hash(self, song_id: int, generation: int, value) -> bool:
        """Persist a hash only if the callback still belongs to the active song.

        Empty reads are intentionally ignored. A transient empty read during a
        page transition must never erase a previously saved composition.
        """
        if generation != self._page_generation or song_id != self.current_song_id:
            return False
        if self._page_mode != "editor":
            return False
        song_hash = self._normalize_hash(value)
        if song_hash is None:
            return False
        if song_hash == "":
            # A genuinely new/blank song may have no fragment yet. But never
            # replace a known-good saved composition with a transient empty read.
            try:
                return self.store.get_song(song_id).song_hash == ""
            except (KeyError, sqlite3.Error):
                return False
        try:
            changed = self.store.update_song_hash(song_id, song_hash)
        except (KeyError, sqlite3.Error):
            return False
        if changed:
            self._refresh_library()
        return True

    def _capture_hash(self, callback=None, *, show_status: bool = False) -> None:
        """Read the current BeepBox URL hash and save it to the active DB row."""
        song_id = self.current_song_id
        generation = self._page_generation
        if (
            self._page_mode != "editor"
            or song_id is None
            or not self.page_ready
        ):
            if callback:
                callback(False)
            return

        def received(value) -> None:
            saved = self._persist_hash(song_id, generation, value)
            if show_status:
                if saved:
                    self.ui.statusbar.showMessage("Saved to your local song library", 3500)
                else:
                    self.ui.statusbar.showMessage(
                        "No new song data was returned; the previous saved version was kept.",
                        5000,
                    )
            if callback:
                callback(saved)

        self.editor.page().runJavaScript(self.HASH_SCRIPT, received)

    def _run_after_current_saved(self, action) -> None:
        """Wait for the real BeepBox editor, then save before page transitions."""
        if self._export_busy:
            self.ui.statusbar.showMessage("An audio export is running. Wait for it to finish or cancel it.", 3500)
            return
        if self._transition_busy:
            self.ui.statusbar.showMessage("A song operation is already in progress…", 2500)
            return

        self._transition_busy = True
        self._transition_serial += 1
        serial = self._transition_serial
        self.ui.songList.setEnabled(False)
        # Library actions must not race a pending save/page transition.
        for widget_name in ("btnRename", "btnDuplicate", "btnDelete"):
            widget = getattr(self.ui, widget_name, None)
            if widget is not None:
                widget.setEnabled(False)
        finished = False

        def finish(run_action: bool = True) -> None:
            nonlocal finished
            if finished:
                return
            finished = True
            if serial == self._transition_serial:
                self._transition_busy = False
                self.ui.songList.setEnabled(True)
                for widget_name in ("btnRename", "btnDuplicate", "btnDelete"):
                    widget = getattr(self.ui, widget_name, None)
                    if widget is not None:
                        widget.setEnabled(True)
            if run_action:
                action()
            else:
                self.ui.statusbar.showMessage(
                    "Could not read the current song from BeepBox. The operation was cancelled so the song is not lost.",
                    7000,
                )

        if self._page_mode != "editor" or self.current_song_id is None:
            finish()
            return

        song_id = self.current_song_id
        generation = self._page_generation

        def capture_when_ready(ready: bool) -> None:
            if not ready:
                finish(run_action=False)
                return

            def received(value) -> None:
                saved = self._persist_hash(song_id, generation, value)
                finish(run_action=saved)

            self.editor.page().runJavaScript(self.HASH_SCRIPT, received)

        self._ensure_editor_ready(capture_when_ready)

    def _autosave_tick(self) -> None:
        if (
            self._transition_busy
            or self._page_mode != "editor"
            or self.current_song_id is None
            or not self.page_ready
        ):
            return
        request = (self.current_song_id, self._page_generation)
        if self._autosave_in_flight is not None:
            return
        self._autosave_in_flight = request

        def received(value) -> None:
            if self._autosave_in_flight == request:
                self._autosave_in_flight = None
            if request != (self.current_song_id, self._page_generation):
                return
            # Empty fragments are only valid for a brand-new untouched song;
            # there is no autosave work to report until BeepBox has encoded it.
            normalized = self._normalize_hash(value)
            if normalized and self._persist_hash(request[0], request[1], normalized):
                self.ui.statusbar.showMessage("Autosaved locally", 1800)

        self.editor.page().runJavaScript(self.HASH_SCRIPT, received)

    def save_current(self) -> None:
        if self.current_song_id is None or self._page_mode != "editor":
            self.ui.statusbar.showMessage("Open a song before saving", 3000)
            return
        if self.page_ready:
            self._capture_hash(show_status=True)
            return

        self.ui.statusbar.showMessage("Waiting for BeepBox to finish starting…", 4000)
        def save_when_ready(ready: bool) -> None:
            if ready:
                self._capture_hash(show_status=True)
            else:
                self.ui.statusbar.showMessage(
                    "BeepBox did not finish loading, so nothing was saved.", 6000
                )
        self._ensure_editor_ready(save_when_ready)

    # ------------------------------------------------------------ song actions
    def _box_name(self, box_id: str) -> str:
        box = self._box_map.get(box_id)
        return box.name if box else f"{box_id} (not installed)"

    def new_song(self, box_id: str | None = None) -> None:
        """Ask which box to make the song in, then create it."""
        if not self.boxes:
            return
        settings = QSettings()
        if box_id in self._box_map:
            title, chosen = "Untitled Song", box_id
        elif len(self.boxes) == 1:
            title, chosen = "Untitled Song", self.boxes[0].id
        else:
            dialog = NewSongDialog(self, self.boxes, settings.value("new_song/box"))
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            title, chosen = dialog.result_values()
        settings.setValue("new_song/box", chosen)

        def create() -> None:
            song = self.store.create_song(title, box=chosen)
            self._load_song(song)
            self.ui.statusbar.showMessage(f"Created a new {self._box_name(chosen)} song", 3000)

        self._run_after_current_saved(create)

    def save_as(self) -> None:
        if self.current_song_id is None:
            self.ui.statusbar.showMessage("Open a song before using Save As", 3000)
            return
        current_id = self.current_song_id
        current = self.store.get_song(current_id)
        title, accepted = QInputDialog.getText(
            self, "Save a copy", "New song name:", text=f"{current.title} (copy)"
        )
        if not accepted or not title.strip():
            return

        def duplicate() -> None:
            try:
                song = self.store.duplicate_song(current_id, title.strip())
            except (KeyError, sqlite3.Error) as exc:
                QMessageBox.critical(self, "Save As failed", str(exc))
                return
            self._load_song(song)
            self.ui.statusbar.showMessage(f"Created {song.title}", 3500)

        self._run_after_current_saved(duplicate)

    def _selected_song_id(self) -> int | None:
        item = self.ui.songList.currentItem()
        if item is None:
            return None
        try:
            return int(item.data(Qt.ItemDataRole.UserRole))
        except (TypeError, ValueError):
            return None

    def rename_selected(self) -> None:
        song_id = self._selected_song_id()
        if song_id is None:
            self.ui.statusbar.showMessage("Select a song to rename", 2500)
            return
        try:
            song = self.store.get_song(song_id)
        except (KeyError, sqlite3.Error):
            self._refresh_library()
            return
        title, accepted = QInputDialog.getText(
            self, "Rename song", "Song name:", text=song.title
        )
        if not accepted or not title.strip():
            return
        try:
            self.store.rename_song(song_id, title.strip())
        except (ValueError, KeyError, sqlite3.Error) as exc:
            QMessageBox.warning(self, "Rename failed", str(exc))
            return
        if song_id == self.current_song_id:
            self.ui.currentSongLabel.setText(title.strip())
        self._refresh_library()
        self.ui.statusbar.showMessage(f"Renamed song to {title.strip()}", 2500)

    def duplicate_selected(self) -> None:
        song_id = self._selected_song_id()
        if song_id is None:
            self.ui.statusbar.showMessage("Select a song to duplicate", 2500)
            return
        try:
            selected_song = self.store.get_song(song_id)
        except (KeyError, sqlite3.Error):
            self._refresh_library()
            return

        if song_id == self.current_song_id:
            self.save_as()
            return

        def duplicate() -> None:
            try:
                duplicate_song = self.store.duplicate_song(selected_song.id)
            except (KeyError, sqlite3.Error) as exc:
                QMessageBox.critical(self, "Duplicate failed", str(exc))
                return
            self._load_song(duplicate_song)

        self._run_after_current_saved(duplicate)

    def delete_selected(self) -> None:
        if self._export_busy:
            self.ui.statusbar.showMessage("Wait for the audio export to finish before deleting.", 3500)
            return
        # A selection can initiate an asynchronous save-and-switch. Deleting
        # during that transition would race the pending JavaScript callback.
        if self._transition_busy:
            self.ui.statusbar.showMessage(
                "Please wait for the current song operation to finish before deleting.",
                3500,
            )
            return

        song_id = self._selected_song_id()
        if song_id is None:
            self.ui.statusbar.showMessage("Select a song to delete", 2500)
            return
        try:
            song = self.store.get_song(song_id)
        except (KeyError, sqlite3.Error) as exc:
            self.ui.statusbar.showMessage(f"Could not find that song: {exc}", 4000)
            self._refresh_library()
            return

        # QMessageBox.StandardButton has no Delete member in Qt. Use the
        # standard Yes/Cancel pair; the prompt itself makes the destructive
        # action explicit. The old QMessageBox.StandardButton.Delete access
        # raised AttributeError before a confirmation dialog could appear.
        answer = QMessageBox.question(
            self,
            "Delete song",
            f"Permanently delete “{song.title}” from your local library?\n\nThis cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        was_current = song_id == self.current_song_id
        was_editing = self._page_mode == "editor"
        try:
            self.store.delete_song(song_id)
        except (KeyError, sqlite3.Error) as exc:
            QMessageBox.critical(self, "Delete failed", str(exc))
            return

        if was_current:
            # Invalidate all callbacks from the deleted editor before any
            # queued autosave/read callback can write its data back.
            self._page_generation += 1
            self._autosave_in_flight = None
            self._ready_poll_generation = None
            self._ready_poll_active = False
            self._ready_poll_attempts = 0
            self._ready_callbacks.clear()
            self.current_song_id = None
            self.page_ready = False
            self._page_mode = "home"

        self._refresh_library()

        if was_current and was_editing:
            remaining = self.store.list_songs()
            if remaining:
                self._load_song(remaining[0])
            else:
                replacement = self.store.create_song("Untitled Song")
                self._load_song(replacement)
        elif was_current:
            # If the deleted song was the last editor selection while Home
            # was already visible, reload Home so its ready callback repaints
            # the recent-song tiles with the updated library contents.
            self._load_home_page()

        self.ui.statusbar.showMessage(f"Deleted {song.title}", 3000)

    def import_from_url(self) -> None:
        value, accepted = QInputDialog.getText(
            self,
            "Import BeepBox song",
            "Paste a BeepBox share URL or just its song hash:",
        )
        if not accepted or not value.strip():
            return
        song_hash = self._extract_song_hash(value.strip())
        if not song_hash:
            QMessageBox.warning(self, "Import song", "No BeepBox song data was found in that value.")
            return
        title, title_ok = QInputDialog.getText(
            self, "Name imported song", "Song name:", text="Imported Song"
        )
        if not title_ok or not title.strip():
            return
        guess = self._guess_box_from_url(value.strip())
        if len(self.boxes) == 1:
            box_id = self.boxes[0].id
        else:
            names = [box.name for box in self.boxes]
            default = next((i for i, box in enumerate(self.boxes) if box.id == guess), 0)
            picked, picked_ok = QInputDialog.getItem(
                self, "Which box?", "Open this song in:", names, default, False
            )
            if not picked_ok:
                return
            box_id = self.boxes[names.index(picked)].id

        def create() -> None:
            song = self.store.create_song(title.strip(), song_hash, box_id)
            self._load_song(song)

        self._run_after_current_saved(create)

    @staticmethod
    def _guess_box_from_url(value: str) -> str | None:
        host = (urlsplit(value).hostname or "").lower()
        for fragment, box_id in (
            ("beepbox.co", "beepbox"),
            ("jummb.us", "jummbox"),
            ("ultraabox", "ultrabox"),
            ("slarmoo", "slarmoosbox"),
        ):
            if fragment in host:
                return box_id
        return None

    @staticmethod
    def _extract_song_hash(value: str) -> str:
        value = value.strip()
        if "#" in value:
            fragment = urlsplit(value).fragment
            return fragment.strip().lstrip("#")
        return value.lstrip("#")

    def import_file(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Import BeepBox Studio song",
            str(Path.home()),
            "BeepBox Studio songs (*.bbsong)",
        )
        if not filename:
            return
        try:
            imported = self.store.import_song(Path(filename))
        except (ValueError, sqlite3.Error) as exc:
            QMessageBox.warning(self, "Import failed", str(exc))
            return

        self._run_after_current_saved(lambda: self._load_song(imported))

    def export_current(self) -> None:
        if self.current_song_id is None:
            self.ui.statusbar.showMessage("Open a song before exporting", 3000)
            return
        try:
            song = self.store.get_song(self.current_song_id)
        except (KeyError, sqlite3.Error) as exc:
            QMessageBox.warning(self, "Export failed", str(exc))
            return
        safe_name = "".join(c for c in song.title if c.isalnum() or c in " -_").strip()
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Export song file",
            str(Path.home() / f"{safe_name or 'song'}.bbsong"),
            "BeepBox Studio song (*.bbsong)",
        )
        if not filename:
            return
        path = Path(filename)
        if path.suffix.lower() != ".bbsong":
            path = path.with_suffix(".bbsong")

        def export_after_save() -> None:
            try:
                self.store.export_song(song.id, path)
            except (OSError, KeyError, sqlite3.Error) as exc:
                QMessageBox.critical(self, "Export failed", str(exc))
                return
            self.ui.statusbar.showMessage(f"Exported {path.name}", 4000)

        self._run_after_current_saved(export_after_save)

    # ------------------------------------------------------------- audio export
    def _ensure_lame_loaded(self, callback=None) -> None:
        """Make the bundled MP3 encoder (lamejs) available to the page, without the network."""
        def done(ok: bool) -> None:
            if callback:
                callback(ok)

        if not LAME_JS.is_file():
            done(False)
            return

        def checked(present) -> None:
            if present is True:
                done(True)
                return
            try:
                source = LAME_JS.read_text(encoding="utf-8")
            except OSError:
                done(False)
                return
            self.editor.page().runJavaScript(source, lambda _result: done(True))

        self.editor.page().runJavaScript("typeof window.lamejs !== 'undefined'", checked)

    def _download_requested(self, download) -> None:
        """Handle downloads started by the editor's own Export menu (WAV, MIDI, JSON...)."""
        suggested = download.downloadFileName() or "download"
        filename, _ = QFileDialog.getSaveFileName(self, "Save file", str(Path.home() / suggested))
        if not filename:
            download.cancel()
            return
        target = Path(filename)
        download.setDownloadDirectory(str(target.parent))
        download.setDownloadFileName(target.name)
        download.accept()
        self.ui.statusbar.showMessage(f"Saving {target.name}…", 4000)

    def export_audio(self) -> None:
        """Render the open song to a .wav or .mp3 file using its box's own synth."""
        if self._export_busy:
            return
        if self._page_mode != "editor" or self.current_song_id is None:
            self.ui.statusbar.showMessage("Open a song before exporting audio", 3500)
            return
        try:
            song = self.store.get_song(self.current_song_id)
        except (KeyError, sqlite3.Error) as exc:
            QMessageBox.warning(self, "Export failed", str(exc))
            return
        dialog = ExportAudioDialog(self, mp3_available=LAME_JS.is_file())
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        options = dialog.options()
        extension = options["format"]
        safe_name = "".join(c for c in song.title if c.isalnum() or c in " -_").strip() or "song"
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Export audio",
            str(Path.home() / f"{safe_name}.{extension}"),
            "WAV audio (*.wav)" if extension == "wav" else "MP3 audio (*.mp3)",
        )
        if not filename:
            return
        path = Path(filename)
        if path.suffix.lower() != f".{extension}":
            path = path.with_name(path.name + f".{extension}")
        self._run_after_current_saved(lambda: self._begin_audio_export(path, options))

    def _begin_audio_export(self, path: Path, options: dict) -> None:
        if self._page_mode != "editor" or not self.page_ready:
            self.ui.statusbar.showMessage("The editor isn't ready, so nothing was exported.", 5000)
            return
        progress = QProgressDialog("Preparing…", "Cancel", 0, 1000, self)
        progress.setWindowTitle("Exporting audio")
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        progress.setValue(0)

        job = SimpleNamespace(
            path=path, part=path.with_name(path.name + ".part"), options=options, dialog=progress,
            generation=self._page_generation, canceled=False, file=None, timer=QTimer(self),
        )
        self._export_job = job
        self._export_busy = True
        progress.canceled.connect(self._cancel_audio_export)
        job.timer.setInterval(200)
        job.timer.timeout.connect(self._poll_audio_export)

        def start(mp3_ok: bool = True) -> None:
            if options["format"] == "mp3" and not mp3_ok:
                self._finish_audio_export(error="The MP3 encoder is missing. Run ./setup.sh to fetch it.")
                return
            try:
                script = EXPORT_AUDIO_JS.read_text(encoding="utf-8").replace(
                    "__PARAMS__", json.dumps(options)
                )
            except OSError as exc:
                self._finish_audio_export(error=f"Could not read the exporter script: {exc}")
                return
            self.editor.page().runJavaScript(script, lambda _result: job.timer.start())

        if options["format"] == "mp3":
            self._ensure_lame_loaded(start)
        else:
            start()

    def _cancel_audio_export(self) -> None:
        job = self._export_job
        if job is None or job.canceled:
            return
        job.canceled = True
        self.editor.page().runJavaScript(
            "if (window.__studioExport) window.__studioExport.cancel = true;"
        )

    def _poll_audio_export(self) -> None:
        job = self._export_job
        if job is None:
            return

        def received(raw) -> None:
            if self._export_job is not job or job.file is not None:
                return
            try:
                status = json.loads(raw)
            except (TypeError, ValueError):
                job.timer.stop()
                self._finish_audio_export(error="The editor page stopped responding during export.")
                return
            state = status.get("state")
            if state == "running":
                job.dialog.setLabelText(status.get("message", "Rendering…"))
                job.dialog.setValue(int(status.get("progress", 0) * 900))
            elif state == "done":
                job.timer.stop()
                self._pull_audio_export(job, int(status.get("size", 0)))
            elif state == "canceled" or job.canceled:
                job.timer.stop()
                self._finish_audio_export(canceled=True)
            elif state == "error":
                job.timer.stop()
                self._finish_audio_export(error=status.get("error") or "Unknown error")

        self.editor.page().runJavaScript(
            "window.__studioExport ? window.__studioExport.status() : ''", received
        )

    def _pull_audio_export(self, job, size: int) -> None:
        """Copy the finished file out of the page in base64 chunks, then rename into place."""
        if size <= 0:
            self._finish_audio_export(error="The exporter produced an empty file.")
            return
        try:
            job.path.parent.mkdir(parents=True, exist_ok=True)
            job.file = open(job.part, "wb")
        except OSError as exc:
            self._finish_audio_export(error=f"Could not write {job.path}: {exc}")
            return
        total_chunks = -(-size // EXPORT_CHUNK_BYTES)
        job.dialog.setLabelText("Saving…")
        index = 0

        def request_next() -> None:
            if job.canceled:
                self._finish_audio_export(canceled=True)
                return
            if index >= total_chunks:
                self._finish_audio_export(size=size)
                return
            self.editor.page().runJavaScript(
                f"window.__studioExport.chunk({index}, {EXPORT_CHUNK_BYTES})", received
            )

        def received(chunk) -> None:
            nonlocal index
            if not isinstance(chunk, str):
                self._finish_audio_export(error="Could not read the rendered audio back from the editor.")
                return
            try:
                job.file.write(base64.b64decode(chunk))
            except (OSError, ValueError) as exc:
                self._finish_audio_export(error=f"Writing the file failed: {exc}")
                return
            index += 1
            job.dialog.setValue(900 + int(100 * index / total_chunks))
            request_next()

        request_next()

    def _finish_audio_export(self, *, size: int = 0, error: str | None = None, canceled: bool = False) -> None:
        job = self._export_job
        if job is None:
            return
        self._export_job = None
        job.timer.stop()
        if job.file is not None:
            try:
                job.file.close()
            except OSError:
                pass
        success = False
        if not error and not canceled:
            try:
                if job.part.stat().st_size != size:
                    error = "The saved file is the wrong size, so it was discarded."
                else:
                    job.part.replace(job.path)
                    success = True
            except OSError as exc:
                error = f"Could not finish writing {job.path.name}: {exc}"
        if not success:
            try:
                job.part.unlink(missing_ok=True)
            except OSError:
                pass
        self.editor.page().runJavaScript(
            "if (window.__studioExport) { window.__studioExport.release(); }"
        )
        job.dialog.close()
        job.dialog.deleteLater()
        self._export_busy = False
        if success:
            self.ui.statusbar.showMessage(f"Exported {job.path.name} ({size / 1_000_000:.1f} MB)", 8000)
        elif canceled:
            self.ui.statusbar.showMessage("Audio export canceled", 4000)
        else:
            QMessageBox.warning(self, "Audio export failed", error or "Unknown error")
            self.ui.statusbar.showMessage("Audio export failed", 5000)

    # ------------------------------------------------------------ library views
    def _refresh_library(self, *_args) -> None:
        selected_id = self.current_song_id
        search = self.ui.searchSongs.text()
        self.ui.songList.blockSignals(True)
        try:
            self.ui.songList.clear()
            selected_item = None
            for song in self.store.list_songs(search):
                box_name = self._box_name(song.box)
                item = QListWidgetItem(f"{song.title}  [{box_name}]")
                item.setData(Qt.ItemDataRole.UserRole, song.id)
                item.setToolTip(f"Made in {box_name}\nLast saved: {song.updated_at}")
                self.ui.songList.addItem(item)
                if song.id == selected_id:
                    selected_item = item
            if selected_item is not None:
                self.ui.songList.setCurrentItem(selected_item)
        finally:
            self.ui.songList.blockSignals(False)
        self._populate_home()

    def _library_selection_changed(self, current, _previous) -> None:
        if current is None or self._transition_busy:
            return
        try:
            target_id = int(current.data(Qt.ItemDataRole.UserRole))
        except (TypeError, ValueError):
            return
        if target_id == self.current_song_id and self._page_mode == "editor":
            return
        try:
            target_song = self.store.get_song(target_id)
        except (KeyError, sqlite3.Error):
            self._refresh_library()
            return
        self._run_after_current_saved(lambda: self._load_song(target_song))

    # --------------------------------------------------------------- shutdown
    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override name
        if self._allow_close:
            event.accept()
            return
        event.ignore()
        if self._close_started:
            return
        if self._export_busy:
            self.ui.statusbar.showMessage("An audio export is running. Cancel it or wait before closing.", 4000)
            return
        if self._transition_busy:
            self.ui.statusbar.showMessage(
                "A song operation is finishing. Close the window again in a moment.", 4000
            )
            return
        self._close_started = True

        def finish_close() -> None:
            self._allow_close = True
            self.close()

        self._run_after_current_saved(finish_close)


def main() -> int:
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv)
    app.setOrganizationName("AliceApps")
    app.setApplicationName("BeepBoxStudio")
    app.setApplicationDisplayName("BeepBox Studio")
    app.setDesktopFileName("beepbox-studio")  # matches the .desktop file / Wayland app_id
    app.setWindowIcon(QIcon(str(PROJECT_ROOT / "assets" / "icon.png")))

    data_dir = Path(
        QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.AppDataLocation
        )
    )
    store = LibraryStore(data_dir / "library.sqlite3")
    window = BeepBoxStudio(store)
    window.resize(1360, 850)
    window.show()
    exit_code = app.exec()
    store.close()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())

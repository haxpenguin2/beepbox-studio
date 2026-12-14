<h1 align="center">BeepBox Studio</h1>

<p align="center">
  <b>BeepBox for Linux</b>: an offline desktop shell around the BeepBox chiptune sequencer,<br>
  with a local song library, autosave, and WAV/MP3 export.
</p>

<p align="center">
  <a href="https://github.com/haxpenguin2/beepbox-studio/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/haxpenguin2/beepbox-studio/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://github.com/haxpenguin2/beepbox-studio/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/haxpenguin2/beepbox-studio"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-blue.svg"></a>
</p>

<p align="center"><img src="docs/shot-20261214-163333.png" alt="BeepBox Studio editing a song in the full-window layout" width="880"></p>

## Features

- **Fully offline.** The editors run from local files, and the embedded browser blocks every non-local request.
- **Song library.** SQLite-backed, with autosave, search, rename, duplicate, delete and Save As.
- **Several boxes.** BeepBox, JummBox and Slarmoo's Box (UltraBox from a source checkout). Pick one per song.
- **Audio export.** Render the open song to WAV (48 kHz) or MP3 (192 kbps) without leaving the app.
- **Import / export.** BeepBox share URLs and hashes, or portable `.bbsong` files for moving songs between installs.
- **Full-window editor.** Defaults to BeepBox's "long" layout so the piano roll uses the whole window.
- **Redesignable UI.** The window is a Qt Designer form (`ui/mainwindow.ui`), and the home page is plain HTML/CSS (`web/home.html`).

## Install

Grab the latest files from the [Releases page](https://github.com/haxpenguin2/beepbox-studio/releases/latest).

### Debian / Ubuntu (.deb)

```bash
sudo apt install ./beepbox-studio_<version>_all.deb
```

This pulls in the system PySide6 packages (`python3-pyside6.*`). It needs a release that packages PySide6, which means Debian 13 (trixie) or newer and Ubuntu 24.10 or newer. On older releases, use the `.tar.gz` / `.zip` install below. Start it from your app menu or with `beepbox-studio`.

### Any distro (.tar.gz or .zip)

```bash
tar xzf beepbox-studio-<version>.tar.gz     # or: unzip beepbox-studio-<version>.zip
cd beepbox-studio-<version>
./install.sh                                 # installs to ~/.local, no root needed
```

`install.sh` creates a private Python virtual environment and installs PySide6 into it, so it needs `python3` with `venv` and an internet connection once. Useful options:

| Option | Effect |
|---|---|
| `--prefix /usr/local` | Install system-wide (run with `sudo`) |
| `--system-python` | Use your system's PySide6 instead of creating a venv |

Remove it again with `./uninstall.sh`. Your songs are never touched.

Make sure `~/.local/bin` is on your `PATH`, or just launch it from the app menu.

### From source (Arch Linux and others)

```bash
sudo pacman -S --needed python git nodejs npm qt6-tools   # qt6-tools is only for Qt Designer

git clone https://github.com/haxpenguin2/beepbox-studio.git
cd beepbox-studio
./setup.sh      # creates .venv, installs PySide6, fetches and builds every box (a few minutes)
./run.sh
```

`setup.sh` needs internet once. Afterwards the app runs fully offline. Node and npm are only used while building the editors.

## Using it

- **Home** shows quick actions (new song, import a link, import a file) and your recent songs.
- **New song** asks for a name and which box to use. `studio://new/<boxid>` links in `web/home.html` create a song in a given box directly, for example `studio://new/jummbox`.
- Songs **autosave** to the library while you work. Use **Save As** for a named copy.
- **Export Audio** (Ctrl+E) renders to WAV or MP3 using the song's own box synth. The editor's own Export menu also works.
- A song whose box isn't installed stays in your library and tells you what's missing.

### Where your data lives

```text
~/.local/share/AliceApps/BeepBoxStudio/library.sqlite3
```

Back this file up to back up your songs.

## Customising the UI

Open the main window in Qt Designer:

```bash
./designer.sh
```

Edit `ui/mainwindow.ui`, save, and run `./run.sh`. The run script recompiles the form and resources each time.

Resources (images, button skins, the font) are listed in the `*.qrc` files at the repository root and compiled into `app/*_rc.py` by `./build_ui.sh`. The home page is plain HTML and CSS in `web/home.html`. Keep the `studio://` links so its tiles can call the app.

### Object names the backend relies on

You can restyle, move and resize these freely. Keep their `objectName` unchanged unless you also edit `app/main.py`.

| Object name | Purpose |
|---|---|
| `btnNew` | Create a song |
| `btnSave` | Save current state now |
| `btnSaveAs` | Make a named copy |
| `btnImport` | Import a BeepBox URL/hash |
| `btnImportFile` | Import a `.bbsong` file |
| `btnExport` | Export current song as `.bbsong` |
| `btnExportAudio` | Render the open song to `.wav` or `.mp3` |
| `btnHome` | Back to the home page |
| `searchSongs` | Filter library list |
| `songList` | Select a library song |
| `btnRename` | Rename selected song |
| `btnDuplicate` | Duplicate selected song |
| `btnDelete` | Delete selected song |
| `editorFrame` / `editorLayout` | Host where the local BeepBox view is inserted |
| `currentSongLabel` | Display current song title |
| `statusbar` | App status messages |

**Keep `editorFrame` and its `editorLayout`.** The BeepBox view is inserted into that layout at runtime.

To add a native Qt button, create it in Designer with a clear object name, then connect it in `BeepBoxStudio._connect_ui()` in `app/main.py`. Pure decoration needs no Python.

## Boxes

`boxes.json` lists the editors. Each entry gives a git repo, a ref, whether it needs an `npm` build, and where the built site ends up. To add a BeepBox mod, add an entry and run:

```bash
.venv/bin/python tools/build_boxes.py            # everything
.venv/bin/python tools/build_boxes.py jummbox    # one box
.venv/bin/python tools/build_boxes.py --rebuild  # force a rebuild
```

Boxes with `"bundle": false` are left out of the release packages. UltraBox is currently one of these because its repository has no license file. It still works from a source checkout.

## Project layout

```text
beepbox-studio/
├── app/                   Python application
│   ├── main.py            Qt window, local web editor, autosave, actions
│   ├── library.py         SQLite library and .bbsong import/export
│   ├── boxes.py           reads boxes.json
│   └── export_audio.js    offline WAV/MP3 renderer
├── ui/                    Qt Designer form and images
├── web/home.html          the home page (plain HTML/CSS)
├── assets/                button skins and the Pixelify Sans font
├── tools/build_boxes.py   fetch, build and localise the editors
├── packaging/             .deb / .tar.gz / .zip build and install scripts
├── docs/                  screenshots
├── boxes.json             list of editors
├── *.qrc                  Qt resource files
├── setup.sh run.sh build_ui.sh designer.sh
└── .github/               CI and release workflows
```

`vendor/` (the built editors), `.venv/` and the generated `app/*_rc.py` and `app/ui_mainwindow.py` are created locally and not committed.

## Building the release packages

```bash
sudo apt install dpkg zip        # dpkg-deb and zip; on Arch: sudo pacman -S dpkg zip
./packaging/build-release.sh
```

Artifacts appear in `dist/`: the `.deb`, `.tar.gz`, `.zip` and a `SHA256SUMS` file. Pushing a tag like `v0.2.0` makes GitHub Actions build and publish them as a release. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Troubleshooting

- **`Failed to create Vulkan instance` on start.** This is a harmless Chromium GPU message. To silence it, run with `QTWEBENGINE_CHROMIUM_FLAGS="--disable-vulkan"`.
- **A box is missing from the New song list.** It isn't built. Run `.venv/bin/python tools/build_boxes.py <id>`.
- **JummBox fails to build** with a `mappings.wasm` error. The build script retries automatically with `fetch` hidden, so re-run `tools/build_boxes.py jummbox --rebuild`.

## Credits and licenses

BeepBox Studio is MIT-licensed, see [LICENSE](LICENSE). The editors it embeds are by John Nesky (BeepBox) and the authors of JummBox, UltraBox and Slarmoo's Box, each under its own license. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). The UI font is Pixelify Sans (SIL Open Font License 1.1).

BeepBox Studio is an unofficial project and is not affiliated with BeepBox or its authors.

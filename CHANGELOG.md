# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.2.0] - 2026-12-14

### Added
- Audio export to WAV and MP3 (`btnExportAudio`, Ctrl+E), rendered offline with each box's own synth.
- Multiple boxes per song: BeepBox, JummBox, UltraBox and Slarmoo's Box, listed in `boxes.json`.
- `tools/build_boxes.py` to fetch, build and localise the editors.
- Full-window "long" editor layout by default.
- Release packaging: `.deb`, `.tar.gz` and `.zip`, with install and uninstall scripts.
- GitHub Actions for CI and tagged releases.
- Desktop entry and icon; Wayland `app_id` set to `beepbox-studio`.

### Changed
- Home page shows which box each recent song uses.
- Qt resources are compiled by `build_ui.sh` into `app/*_rc.py` instead of being committed.

### Fixed
- JummBox builds on current Node versions (the `mappings.wasm` terser error).

## [0.1.0]

- Initial release: Qt Designer shell, local SQLite song library, autosave, `.bbsong` import/export, offline BeepBox editor.

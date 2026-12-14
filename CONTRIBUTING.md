# Contributing

Thanks for helping out. Bug reports, ideas and pull requests are all welcome.

## Getting set up

```bash
git clone https://github.com/haxpenguin2/beepbox-studio.git
cd beepbox-studio
./setup.sh        # venv, PySide6, and the editors (needs git, npm, internet)
./run.sh
```

## Where things are

- Python app: `app/`. Window logic is in `app/main.py`, the library in `app/library.py`.
- Window layout: `ui/mainwindow.ui` (open with `./designer.sh`). The generated `app/ui_mainwindow.py` and `app/*_rc.py` are not committed. `./build_ui.sh` makes them.
- Home page: `web/home.html`.
- Editors: listed in `boxes.json`, built into `vendor/` by `tools/build_boxes.py`.

## Before opening a pull request

```bash
pip install ruff
ruff check .
python -m compileall -q app tools
shellcheck *.sh packaging/*.sh        # if you have shellcheck
```

CI runs the same checks. Keep changes focused, and mention in the PR what you tested (and on which distro). Screenshots help for UI changes.

## Adding a box (BeepBox mod)

1. Add an entry to `boxes.json`. Set `"bundle": true` only if the upstream project has a license that allows redistribution, and add it to `THIRD_PARTY_NOTICES.md`.
2. Run `.venv/bin/python tools/build_boxes.py <id>`.
3. Open the app and create a song in the new box.

## Cutting a release

1. Update `VERSION`, move the `Unreleased` notes into a dated section in `CHANGELOG.md`, and update the version label in `ui/mainwindow.ui` if you show one.
2. Commit, then tag and push:

   ```bash
   git tag v0.2.0
   git push origin main v0.2.0
   ```

3. The **Release** workflow builds the `.deb`, `.tar.gz`, `.zip` and `SHA256SUMS` and attaches them to a GitHub release. The tag must match `VERSION`, or the workflow fails.

To build the packages locally: `./packaging/build-release.sh` (outputs to `dist/`).

## Licensing

By contributing you agree that your contribution is licensed under the MIT license of this project.

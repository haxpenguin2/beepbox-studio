# Third-party notices

BeepBox Studio itself is MIT-licensed (see `LICENSE`). It builds on, and in the release
packages redistributes, the following third-party work.

## BeepBox and its mods

BeepBox was created by John Nesky (shaktool) and is released under the MIT license.
The release packages include the built editors of the boxes below, each with its
upstream `LICENSE` file in `vendor/<box>/`.

| Box | Upstream | License | In release packages |
|---|---|---|---|
| BeepBox | https://github.com/johnnesky/beepbox | MIT | yes |
| JummBox | https://github.com/jummbus/jummbox | MIT | yes |
| Slarmoo's Box | https://github.com/slarmoo/slarmoosbox | MIT | yes |
| UltraBox | https://github.com/ultraabox/ultrabox | no license file found | no (`"bundle": false`) |

UltraBox is built from its repository by `setup.sh` for local use only. It is not
redistributed in the release packages until its authors state a license. All mods are
modifications of BeepBox.

## PySide6 / Qt

The application uses PySide6, the official Qt for Python bindings, which is available
under LGPLv3 / GPLv3 or a commercial Qt license. PySide6 is installed from PyPI or from
your distribution, not bundled in the packages.
https://doc.qt.io/qtforpython-6/

## Pixelify Sans

The UI font, `assets/fonts/PixelifySans.ttf`, is copyright 2021 The Pixelify Sans Project
Authors and licensed under the SIL Open Font License 1.1. See `assets/fonts/OFL.txt`.
https://github.com/eifetx/Pixelify-Sans

## Libraries fetched by `tools/build_boxes.py`

These are copied next to each box's page so it loads offline instead of using a CDN.

- jQuery 3.4.1 (MIT) and select2 4.0.7 (MIT): used by the mods' pages.
- lamejs 1.2.0 (LGPL-3.0): MP3 encoder used for audio export. https://github.com/zhuker/lamejs

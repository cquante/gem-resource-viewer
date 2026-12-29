# GEM RSC Viewer

**English** · [Deutsch](README.de.md)

[![Tests](https://github.com/cquante/gem-resource-viewer/actions/workflows/tests.yml/badge.svg)](https://github.com/cquante/gem-resource-viewer/actions/workflows/tests.yml)

A viewer for GEM resource files (`*.RSC`) of the Atari ST/TT/Falcon and PC GEM.
It shows what the file contains and draws dialogs, menus, alerts, icons and mouse
cursors exactly the way the AES of EmuTOS puts them on the screen.

![Menus of EmuTOS' desktop.rsc, spread out side by side](docs/menus-en.png)

![Color icons with 1, 4 and 8 planes on the desktop pattern](docs/icons-en.png)

## Tabs

| Tab | Contents |
|---|---|
| **File** | header fields with their meaning, the extension table, and a map of every byte: structures, strings, image data, color icons, padding and unused areas |
| **Trees** | all object trees as an outline with type, contents, position, size, flags, state and `ob_spec` |
| **Menus** | menu bars with all their menu boxes side by side; the desk menu optionally the way `menu_bar()` sets it up without accessories |
| **Dialogs** | all other trees, drawn as by `objc_draw()`; clicking an object shows it in the outline |
| **Alerts** | free strings with the structure of an alert, drawn as an alert box as by `form_alert()` |
| **Strings** | all other free strings |
| **Images** | icons, color icons and bitmaps grouped by tree, side by side by number of planes; optionally selected, with drive letters and with the individual bit planes |
| **Mouse cursors** | cursor files such as `EMUCURS.RSC`, drawn as by the VDI, with hotspot and the loading checks of EmuTOS |

Display options: screen mode (ST high, medium, low, VGA with 16 or 256 colors), 3D
objects as in EmuTOS and TOS 4 or the classic look, color depth for menus,
dialogs and alerts, Falcon, TT and STE palettes, and backgrounds up to the desktop
pattern in all eight fill patterns.

Supported: the Atari format (big-endian), PC GEM (little-endian), the large format with
32-bit offsets (ORCS, ResourceMaster, Interface) and the color icon extension.

## Names

If a name file with the same name lies next to the RSC, the names of trees, objects,
strings and images appear everywhere. It is looked for in this order:

| Extension | Written by |
|---|---|
| `.HRD` | Interface, ResourceMaster and others; long names |
| `.DEF` | Atari RCS, ORCS and others |
| `.RSD` | same as DEF |
| `.DFN` | simplified DEF |
| `.RSO` | ORCS |
| `.RSM` | ResourceMaster (trees and objects) |

A particular name file can also be opened together with the RSC or dropped onto the
window.

## Export

Every image can be saved as PNG or copied via the right mouse button, either in its
original size (one pixel per screen pixel, transparent) or as displayed. “Export all…”
saves all images of the current tab at once, optionally into a new subfolder.

## Language

The user interface is available in English and German. It follows the system language;
`--lang en` or `--lang de` (or the environment variable `GEM_RSC_LANG`) selects one
explicitly.

## Requirements and start

Python 3.10 or newer (developed and tested with 3.14) and PyQt6, nothing else.

```
sudo apt install python3-pyqt6        # Debian, Ubuntu, Kubuntu
pip install -r requirements.txt       # or with pip
python3 src/viewer.py FILE.RSC
```

## Setting up on KDE and other desktops

```
./install.sh                 launcher, start menu entry (Development), double click on .rsc files
./install.sh --set-default   become the default for .rsc even if another program is registered
./install.sh --uninstall     remove everything again
```

The script needs no root rights and copies nothing; everything refers to this folder.

## Tests

```
python3 tests/run.py                          basic tests with generated RSC files (a few seconds)
python3 tests/run.py --corpus ~/Atari:~/src   also every real RSC file below these folders
python3 tests/run.py --corpus … --update-hashes
                                              record the drawing checksums again after an intended change
```

The basic tests create their own test files (`tests/rscbuild.py`) and check the parser,
name files, drawing, the file map, fuzzing, the translation and the user interface. Qt
runs without a window, and the viewer's settings are left untouched. GitHub runs the basic
tests on every push with Python 3.10 and 3.14.

## Layout

| File | Purpose |
|---|---|
| `src/viewer.py` | user interface |
| `src/rsc.py` | parser for RSC and name files |
| `src/objdraw.py` | drawing objects like the AES (`gemoblib.c`, `gemgraf.c`) |
| `src/dialogs.py` | dialogs and menus as images |
| `src/alerts.py` | alert boxes like `form_alert()` |
| `src/render.py` | icons, color icons and bitmaps |
| `src/mforms.py` | mouse cursors |
| `src/filemap.py` | header and file map |
| `src/objinfo.py` | descriptions of types, flags and states |
| `src/i18n.py`, `src/lang_en.py` | language selection and English texts |
| `src/fonts.py`, `src/palettes.py`, `src/alerticons.py` | system fonts, palettes and alert icons from EmuTOS |
| `src/gem-resource-viewer.svg` | program icon |

The source code, its comments and the German texts (which also serve as translation
keys) are written in German.

## Sources

- [EmuTOS](https://emutos.sourceforge.io/): its AES, VDI and `tools/erd.c` are the
  reference for the format and for every pixel drawn; the fonts, palettes and alert
  icons come from there.
- [rscview](https://github.com/th-otto/rscview) by Thorsten Otto: cross-check for the
  drawing and the source for the RSO format of ORCS.

## License

Copyright (C) 2026 Christian Quante

This program is free software; you can redistribute it and/or modify it under the terms
of the GNU General Public License as published by the Free Software Foundation; either
version 2 of the License, or (at your option) any later version. See [LICENSE](LICENSE).

The system fonts, palettes and alert icons in `src/fonts.py`, `src/palettes.py` and
`src/alerticons.py` are taken from EmuTOS, Copyright (C) 2001–2022 The EmuTOS
development team, which is distributed under the same license.

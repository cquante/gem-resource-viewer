# GEM-RSC-Anzeiger

[English](README.md) · **Deutsch**

[![Tests](https://github.com/cquante/gem-resource-viewer/actions/workflows/tests.yml/badge.svg)](https://github.com/cquante/gem-resource-viewer/actions/workflows/tests.yml)

Ein Anzeiger für GEM-Resource-Dateien (`*.RSC`) von Atari ST/TT/Falcon und PC-GEM.
Er zeigt, was in der Datei steht, und zeichnet Dialoge, Menüs, Alerts, Icons und
Mauszeiger so, wie das AES von EmuTOS sie auf den Bildschirm bringt.

![Menüs von EmuTOS' desktop.rsc, aufgefächert](docs/menus.png)

![Farb-Icons in 1, 4 und 8 Ebenen auf dem Desktop-Raster](docs/icons.png)

## Reiter

| Reiter | Inhalt |
|---|---|
| **Datei** | Kopffelder mit Bedeutung, Erweiterungstabelle und ein Belegungsplan aller Bytes: Strukturen, Strings, Bilddaten, Farb-Icons, Füllbytes und ungenutzte Bereiche |
| **Bäume** | alle Objektbäume als Gliederung mit Typ, Inhalt, Lage, Größe, Flags, Status und `ob_spec` |
| **Menüs** | Menüleisten mit allen Menükästen nebeneinander; das Desk-Menü wahlweise so, wie `menu_bar()` es ohne Accessories einrichtet |
| **Dialoge** | alle übrigen Bäume, gezeichnet wie von `objc_draw()`; Klick auf ein Objekt zeigt es in der Gliederung |
| **Alerts** | freie Strings im Aufbau eines Alerts, gezeichnet als Alertbox wie von `form_alert()` |
| **Strings** | alle übrigen freien Strings |
| **Bilder** | Icons, Farb-Icons und Bitmaps nach Bäumen gruppiert, waagerecht nach Ebenenzahl; auf Wunsch ausgewählt, mit Laufwerksbuchstaben und mit den einzelnen Bitebenen |
| **Mauszeiger** | Zeigerdateien wie `EMUCURS.RSC`, gezeichnet wie vom VDI, mit Hotspot und der Ladeprüfung von EmuTOS |

Darstellung: Bildschirmart (ST-Hoch, -Mittel, -Niedrig, VGA mit 16 oder 256 Farben),
3D-Objekte wie EmuTOS und TOS 4 oder klassisch, Farbtiefe für Menüs, Dialoge
und Alerts, Paletten von Falcon, TT und STE, Hintergrund bis hin zum Desktop-Raster in
allen acht Mustern.

Gelesen werden das Atari-Format (Big-Endian), PC-GEM (Little-Endian), das große Format
mit 32-Bit-Offsets (ORCS, ResourceMaster, Interface) und die Farb-Icon-Erweiterung.

## Namen

Liegt neben der RSC eine gleichnamige Namensdatei, erscheinen die Namen der Bäume,
Objekte, Strings und Bilder überall. Gesucht wird in dieser Reihenfolge:

| Endung | Herkunft |
|---|---|
| `.HRD` | Interface, ResourceMaster u. a.; lange Namen |
| `.DEF` | Atari-RCS, ORCS u. a. |
| `.RSD` | wie DEF |
| `.DFN` | vereinfachte DEF |
| `.RSO` | ORCS |
| `.RSM` | ResourceMaster (Bäume und Objekte) |

Eine bestimmte Namensdatei lässt sich auch zusammen mit der RSC öffnen oder ins Fenster
ziehen.

## Export

Jedes Bild lässt sich über die rechte Maustaste als PNG speichern oder kopieren, in
Originalgröße (ein Pixel je Bildschirmpixel, durchsichtig) oder so, wie es angezeigt
wird. „Alle exportieren…“ speichert alle Bilder des gewählten Reiters auf einmal,
auf Wunsch in ein neues Unterverzeichnis.

## Sprache

Die Oberfläche gibt es auf Deutsch und Englisch. Sie folgt der Systemsprache;
`--lang de` oder `--lang en` (oder die Umgebungsvariable `GEM_RSC_LANG`) legt sie fest.

## Voraussetzungen und Start

Python 3.10 oder neuer (entwickelt und getestet mit 3.14) und PyQt6, sonst nichts.

```
sudo apt install python3-pyqt6        # Debian, Ubuntu, Kubuntu
pip install -r requirements.txt       # oder mit pip
python3 src/viewer.py DATEI.RSC
```

## Einrichten unter KDE und anderen Desktops

```
./install.sh                 Startbefehl, Eintrag im Startmenü (Entwicklung), Doppelklick auf .rsc
./install.sh --set-default   auch dann Standardprogramm für .rsc, wenn schon ein anderes eingetragen ist
./install.sh --uninstall     alles wieder entfernen
```

Das Skript braucht keine Root-Rechte und kopiert nichts; alles verweist auf dieses
Verzeichnis.

## Tests

```
python3 tests/run.py                          Grundtests mit künstlichen RSC-Dateien (wenige Sekunden)
python3 tests/run.py --corpus ~/Atari:~/src   zusätzlich alle echten RSC-Dateien unter diesen Verzeichnissen
python3 tests/run.py --corpus … --update-hashes
                                              Prüfsummen der Zeichnungen nach einer gewollten Änderung neu festhalten
```

Die Grundtests erzeugen ihre Testdateien selbst (`tests/rscbuild.py`) und prüfen Parser,
Namensdateien, Zeichnen, Belegungsplan, Fuzzing, die Übersetzung und die Oberfläche. Qt läuft dabei ohne
Fenster, und die Einstellungen des Viewers bleiben unberührt. GitHub führt die Grundtests
bei jedem Push mit Python 3.10 und 3.14 aus.

## Aufbau

| Datei | Aufgabe |
|---|---|
| `src/viewer.py` | Oberfläche |
| `src/rsc.py` | Parser für RSC und Namensdateien |
| `src/objdraw.py` | Zeichnen von Objekten wie das AES (`gemoblib.c`, `gemgraf.c`) |
| `src/dialogs.py` | Dialoge und Menüs als Bild |
| `src/alerts.py` | Alertboxen wie `form_alert()` |
| `src/render.py` | Icons, Farb-Icons und Bitmaps |
| `src/mforms.py` | Mauszeiger |
| `src/filemap.py` | Kopf und Belegungsplan |
| `src/objinfo.py` | Klartexte zu Typen, Flags und Status |
| `src/i18n.py`, `src/lang_en.py` | Sprachwahl und englische Texte |
| `src/fonts.py`, `src/palettes.py`, `src/alerticons.py` | Systemschriften, Paletten und Alert-Symbole aus EmuTOS |
| `src/gem-resource-viewer.svg` | Programm-Icon |

## Quellen

- [EmuTOS](https://emutos.sourceforge.io/): AES, VDI und `tools/erd.c` sind die Referenz
  für das Format und für jedes gezeichnete Pixel; Schriften, Paletten und Alert-Symbole
  stammen von dort.
- [rscview](https://github.com/th-otto/rscview) von Thorsten Otto: Gegentest für die
  Darstellung und Quelle für das RSO-Format von ORCS.

## Lizenz

Copyright (C) 2026 Christian Quante

Dieses Programm ist freie Software. Es darf unter den Bedingungen der GNU General Public
License, wie von der Free Software Foundation veröffentlicht, weitergegeben und
verändert werden, entweder gemäß Version 2 der Lizenz oder (nach Wahl) jeder späteren
Version. Der Lizenztext steht in [LICENSE](LICENSE).

Die Systemschriften, Paletten und Alert-Symbole in `src/fonts.py`, `src/palettes.py` und
`src/alerticons.py` stammen aus EmuTOS, Copyright (C) 2001–2022 The EmuTOS development
team, das unter derselben Lizenz steht.

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Christian Quante
"""
GEM-RSC-Anzeiger

Zeigt den Inhalt einer GEM-Resource-Datei:
  - Datei:   Kopffelder mit Bedeutung und Belegungsplan aller Bytes
  - Bäume:   alle Objektbäume als Gliederung mit Typ, Inhalt, Lage, Flags, Status
  - Menüs:   die Menübäume als Leiste mit den Menükästen nebeneinander, wie vom AES;
             das Desk-Menü wahlweise wie nach menu_bar() ohne Accessories
  - Dialoge: alle übrigen Objektbäume gezeichnet wie vom AES, Farbtiefe wählbar
  - Alerts:  die freien Strings im Aufbau eines Alerts, gezeichnet als Alertbox wie von form_alert(),
             Farbtiefe wählbar
  - Strings: alle übrigen freien Strings
  - Bilder:  senkrecht nach Bäumen gruppiert in Objektreihenfolge,
             waagerecht nach Anzahl der Bitebenen
  - Mauszeiger: Zeigerdateien wie EMUCURS.RSC, gezeichnet wie vom VDI, mit Hotspot

Aufruf:  python3 src/viewer.py [--lang de|en] [DATEI.RSC] [NAMENSDATEI]
Einrichten im Startmenü mit .rsc-Zuordnung (KDE u. a.):  ./install.sh   (--uninstall entfernt es)

Jedes Bild lässt sich über die rechte Maustaste als PNG speichern oder kopieren;
„Alle exportieren…“ speichert alle Bilder des gewählten Reiters auf einmal.

Eine gleichnamige Namensdatei neben der RSC wird automatisch mitgeladen, gesucht
wie von EmuTOS' erd in der Reihenfolge HRD, DEF, RSD, DFN, danach RSO (ORCS) und RSM (ResourceMaster).
Der zuletzt gewählte Reiter und alle Einstellungen bleiben über den Neustart erhalten.
Dateien lassen sich auch per Drag & Drop ins Fenster ziehen.
"""

from __future__ import annotations

import re
import sys
from array import array
from dataclasses import replace
from pathlib import Path

from PyQt6.QtCore import QLibraryInfo, QRectF, QSettings, Qt, QTranslator
from PyQt6.QtGui import (QAction, QColor, QFont, QFontDatabase, QIcon, QImage, QKeySequence, QPainter,
                         QPalette, QPen, QPixmap)
from PyQt6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QFileDialog, QGridLayout, QLabel,
    QHBoxLayout, QMainWindow, QMenu, QMessageBox, QProgressDialog, QPushButton, QSpinBox, QSplitter,
    QStackedWidget, QStyle,
    QTableWidget, QTableWidgetItem, QTabWidget, QToolBar, QToolTip, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget,
)

import alerts
import dialogs
import filemap
import mforms
import i18n
from i18n import N_, num, plural, quote, tr
import objdraw
import objinfo
import render
import rsc
from palettes import PALETTES

APP_NAME = N_('GEM-RSC-Anzeiger')

BACKGROUNDS = {
    'checker': N_('Schachbrett'),
    'white': N_('Weiß'),
    'gray': N_('Grau'),
    'black': N_('Schwarz'),
    'desktop': N_('Desktop-Raster'),
}

TABS = ('file', 'trees', 'menus', 'dialogs', 'alerts', 'strings', 'images', 'cursors')    # Reihenfolge der Reiter
TAB_TITLES = {'trees': N_('Bäume|Reiter'), 'menus': N_('Menüs|Reiter'), 'dialogs': N_('Dialoge|Reiter'),
              'alerts': N_('Alerts|Reiter'), 'strings': N_('Strings|Reiter'), 'images': N_('Bilder|Reiter'),
              'cursors': N_('Mauszeiger|Reiter'), 'file': N_('Datei|Reiter')}
DEFAULT_ZOOM = {'menus': 1, 'dialogs': 1, 'alerts': 1, 'images': 3, 'cursors': 8}   # Reiter mit Grafik
HOTSPOT_COLOR = QColor('#e00000')
EXPORT_TABS = ('menus', 'dialogs', 'alerts', 'images', 'cursors')     # Reiter mit Bildern
DIALOG_PLANES = (1, 2, 4, 8)          # wählbare Farbtiefen für Menüs, Dialoge und Alerts (2 bis 256 Farben)
TREE_KINDS = {0: N_('unbekannt'), 1: N_('Panel'), 2: N_('Menü'), 3: N_('Dialog'), 5: N_('freier Baum')}
TREE_COLUMNS = [N_('Objekt|Spalte'), N_('Typ'), N_('Inhalt'), N_('Position'), N_('Größe'), N_('Flags'), N_('Status'), 'ob_spec']
SPLIT_PER_ROW = 5          # Teilbilder pro Zeile in der zerlegten Ansicht
TOP_LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop


def plane_label(p: int) -> str:
    if p == 1:
        return tr('1 Ebene\n2 Farben')
    return tr('{p} Ebenen\n{n} Farben', p=p, n=1 << p) if p <= 8 else tr('{p} Ebenen', p=p)


def cursor_pen(pen: int) -> str:
    """VDI-Farbe eines Mauszeigers; dort sind auch Farben ab 16 möglich."""
    return render.pen_name(pen) if 0 <= pen < 16 else f'VDI {pen}'


def visible_text(raw: bytes) -> str:
    """String zum Anzeigen: Steuerzeichen als ·, sonst Atari-Zeichensatz."""
    return ''.join('·' if c < 0x20 else rsc.atari_chr(c) for c in raw)


def to_qimage(r: render.Rendered) -> QImage:
    if r.indexed is not None:
        # Registerwerte als indiziertes Bild, Deckung als Alphakanal – beides rechnet Qt
        px, cov, pal = r.indexed
        img = QImage(px, r.w, r.h, r.w, QImage.Format.Format_Indexed8)
        img.setColorTable([0xFF000000 | c for c in pal] + [0xFF000000] * (256 - len(pal)))
        img = img.convertToFormat(QImage.Format.Format_ARGB32)
        img.setAlphaChannel(QImage(cov, r.w, r.h, r.w, QImage.Format.Format_Grayscale8))
        return img
    # Format_ARGB32 = 32-Bit-Werte 0xAARRGGBB in Maschinen-Bytereihenfolge, wie array('I')
    buf = array('I', (0 if c is None else 0xFF000000 | c for c in r.colors))
    return QImage(buf.tobytes(), r.w, r.h, r.w * 4, QImage.Format.Format_ARGB32).copy()


class FitTable(QTableWidget):
    """
    Tabelle, deren letzte Spalte nie schmaler als ihr Inhalt wird (dann erscheint der
    waagerechte Schiebebalken) und bei Platz trotzdem bis zum Rand reicht – auch wenn
    sich die Fenstergröße ändert. (stretchLastSection staucht sie auf die Fensterbreite.)
    """

    last_content = 0                  # Breite, die der Inhalt der letzten Spalte braucht

    def fit_columns(self):
        """Nach dem Füllen und Ausmessen der übrigen Spalten aufrufen."""
        last = self.columnCount() - 1
        if last < 0:
            return
        self.resizeColumnToContents(last)
        self.last_content = self.columnWidth(last)
        self.fit_last()

    def fit_last(self):
        last = self.columnCount() - 1
        if last < 0:
            return
        room = self.viewport().width() - sum(self.columnWidth(c) for c in range(last))
        self.setColumnWidth(last, max(self.last_content, room))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_last()


def make_table(headers: list[str]) -> FitTable:
    t = FitTable()
    t.verticalHeader().setVisible(False)
    t.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    t.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    t.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    t.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    t.horizontalHeader().setStretchLastSection(False)
    t.setColumnCount(len(headers))
    t.setHorizontalHeaderLabels(headers)
    return t


class BitmapView(QWidget):
    """Ein Bild in Pixelgröße × Zoom; zeigt beim Überfahren den Pixelwert in der Statuszeile."""

    def __init__(self, rendered: render.Rendered | None, zoom: int, viewer: Viewer, context: str,
                 with_background: bool = True, zoom_y: int | None = None,
                 size: tuple[int, int] | None = None, factory=None, on_click=None,
                 bg_planes: int | None = None, overlay=None):
        """
        Entweder `rendered` oder `size` + `factory` (zeichnet erst beim ersten Anzeigen).
        bg_planes: Ebenenzahl für das Desktop-Raster (ohne Angabe: gewählte Bildschirmart).
        overlay: overlay(painter, view) zeichnet nach dem Bild noch etwas darüber.
        """
        super().__init__()
        self.r = rendered
        self.factory = factory
        self.on_click = on_click
        self.zoom = zoom
        self.zoom_y = zoom_y or zoom
        self.viewer = viewer
        self.context = context
        self.with_background = with_background
        self.bg_planes = bg_planes
        self.overlay = overlay
        self.image = to_qimage(rendered) if rendered is not None else None
        w, h = (rendered.w, rendered.h) if rendered is not None else size
        self.setFixedSize(w * self.zoom, h * self.zoom_y)
        self.setMouseTracking(True)
        if on_click is not None:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def ensure(self) -> bool:
        if self.r is None and self.factory is not None:
            self.r = self.factory()
            self.image = to_qimage(self.r)
        return self.r is not None

    def paintEvent(self, event):
        p = QPainter(self)
        if self.with_background:
            self.viewer.paint_background(p, self.rect(), self)
        if self.ensure():
            p.drawImage(self.rect(), self.image)  # ohne Glättung: harte Pixelkanten
        if self.overlay is not None:
            self.overlay(p, self)

    def _pixel(self, event) -> tuple[int, int] | None:
        if self.r is None:
            return None
        x = int(event.position().x()) // self.zoom
        y = int(event.position().y()) // self.zoom_y
        return (x, y) if 0 <= x < self.r.w and 0 <= y < self.r.h else None

    def mouseMoveEvent(self, event):
        pos = self._pixel(event)
        if pos is not None:
            self.viewer.show_status(f'{self.context} · x {pos[0]}, y {pos[1]} · {self.r.describe(*pos)}')

    def mousePressEvent(self, event):
        pos = self._pixel(event)
        if pos is not None and self.on_click is not None and self.r.hit is not None:
            key = self.r.hit(*pos)
            if key is not None:
                self.on_click(key)

    def leaveEvent(self, event):
        self.viewer.show_status('')

    def contextMenuEvent(self, event):
        self.viewer.export_menu(self).exec(event.globalPos())


class OutlineView(QTreeWidget):
    """
    Gliederung, deren letzte Spalte nie schmaler als ihr Inhalt wird (dann erscheint
    der waagerechte Schiebebalken) und bei Platz trotzdem bis zum Rand reicht.
    """

    last_content = 0                  # Breite, die der Inhalt der letzten Spalte braucht

    def fit_last(self):
        last = self.columnCount() - 1
        room = self.viewport().width() - sum(self.columnWidth(c) for c in range(last))
        self.setColumnWidth(last, max(self.last_content, room))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_last()


class FileBar(QWidget):
    """Belegung der Datei als waagerechter Balken; Bereiche in den Farben ihrer Kategorie."""

    def __init__(self, on_click=None):
        super().__init__()
        self.map: filemap.FileMap | None = None
        self.on_click = on_click
        self.setFixedHeight(26)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_map(self, fm: filemap.FileMap | None):
        self.map = fm
        self.update()

    def _x(self, offset: int) -> float:
        return offset * (self.width() - 1) / max(1, self.map.size)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor('#ffffff'))
        if self.map is None:
            return
        h = self.height()
        for reg in self.map.regions:
            x0, x1 = self._x(reg.start), self._x(reg.end)
            if reg.cat in ('unused', 'pad'):
                x1 = max(x1, x0 + 1)          # kleine Lücken trotzdem sichtbar
            p.fillRect(QRectF(x0, 0, x1 - x0, h), QColor(f'#{filemap.CATEGORIES[reg.cat][1]:06X}'))
        p.setPen(QColor('#808080'))
        p.drawRect(0, 0, self.width() - 1, h - 1)

    def region_at(self, x: float) -> filemap.Region | None:
        if self.map is None:
            return None
        offset = x / max(1, self.width() - 1) * self.map.size
        return next((r for r in self.map.regions if r.start <= offset < r.end), None)

    def mouseMoveEvent(self, event):
        reg = self.region_at(event.position().x())
        if reg is not None:
            QToolTip.showText(event.globalPosition().toPoint(),
                              f'0x{reg.start:04X}–0x{reg.end - 1:04X} · ' + tr('{n} Byte', n=num(reg.size)) + f' · {reg.name}', self)

    def mousePressEvent(self, event):
        reg = self.region_at(event.position().x())
        if reg is not None and self.on_click is not None:
            self.on_click(reg)


class Cell(QWidget):
    """Tabellenzelle: ein Bild in einer Ebenenzahl, optional mit seinen Einzelebenen."""

    def __init__(self, viewer: Viewer, item: rsc.Item, planes: int, context: str):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(4)
        zoom = viewer.zooms['images']

        r = render.render(item, planes, viewer.pal, viewer.selected, viewer.draw_char)
        if r is None:
            lay.addWidget(QLabel(tr('{p} Ebenen:\nnicht darstellbar', p=planes)))
        else:
            lay.addWidget(BitmapView(r, zoom, viewer, context, bg_planes=planes),
                          alignment=Qt.AlignmentFlag.AlignLeft)

        if viewer.split:
            grid = QGridLayout()
            grid.setSpacing(6)
            small = QFont(self.font())
            small.setPointSizeF(small.pointSizeF() * 0.85)
            for i, (label, bm) in enumerate(render.planes_of(item, planes, viewer.selected)):
                tile = QWidget()
                tl = QVBoxLayout(tile)
                tl.setContentsMargins(0, 0, 0, 0)
                tl.setSpacing(1)
                tl.addWidget(BitmapView(render.render_bits(bm, label), max(1, zoom // 2), viewer,
                                        f'{context} · {label}', with_background=False))
                text = QLabel(label)
                text.setFont(small)
                tl.addWidget(text, alignment=Qt.AlignmentFlag.AlignHCenter)
                row, col = divmod(i, SPLIT_PER_ROW)
                grid.addWidget(tile, row, col, alignment=TOP_LEFT)
            grid.setColumnStretch(SPLIT_PER_ROW, 1)   # Restbreite rechts sammeln
            lay.addLayout(grid)
        lay.addStretch(1)                      # Inhalt oben halten, wenn die Zeile höher ist


class Viewer(QMainWindow):

    def __init__(self):
        super().__init__()
        self.settings = QSettings('gem-resource-viewer', 'viewer')
        s = self.settings
        # Einstellungen älterer Fassungen: ein Zoom für alle Bilder, Alerts im Reiter „Strings“
        old_zoom = {'images': s.value('zoom'), 'alerts': s.value('zoom/strings')}
        self.zooms = {k: max(1, min(12, int(s.value(f'zoom/{k}', old_zoom.get(k) or DEFAULT_ZOOM[k]))))
                      for k in DEFAULT_ZOOM}
        self.palette_key = s.value('palette', 'falcon')
        if self.palette_key not in PALETTES:
            self.palette_key = 'falcon'
        self.background = s.value('background', 'checker')
        if self.background not in BACKGROUNDS:
            self.background = 'checker'
        self.raster_pattern = max(0, min(7, int(s.value('rasterPattern', 4))))   # IP_4PATT
        self.raster_color = max(-1, min(15, int(s.value('rasterColor', -1))))   # -1 = automatisch
        self.screen_key = s.value('screen', 'vga16')
        if self.screen_key not in objdraw.SCREEN_MODES:
            self.screen_key = 'vga16'
        self.threed = s.value('threed', True, type=bool)
        self.selected = False
        self.split = s.value('split', False, type=bool)
        self.draw_char = s.value('drawChar', True, type=bool)
        self.desk_fixup = s.value('deskFixup', True, type=bool)
        self.show_hotspot = s.value('showHotspot', True, type=bool)
        self.dialog_planes = int(s.value('dialogPlanes', 4))
        if self.dialog_planes not in DIALOG_PLANES:
            self.dialog_planes = 4

        self.resource: rsc.Resource | None = None
        self.cursors: mforms.CursorSet | None = None
        self.file_map: filemap.FileMap | None = None
        self._dialog_cache: dict[tuple, objdraw.Screen] = {}
        self.rsc_path: Path | None = None
        self.def_path: Path | None = None
        self.names: rsc.DefNames | None = None
        self.def_warning: str | None = None

        self._checker = self._make_checker()
        self._raster_cache: dict[tuple, QPixmap] = {}
        self.setWindowTitle(tr(APP_NAME))
        self.setAcceptDrops(True)
        self._build_ui()
        geometry = s.value('geometry')
        if geometry is not None:
            self.restoreGeometry(geometry)
        else:
            self.resize(1100, 800)

    # ------------------------------------------------------------------ Aufbau

    @property
    def pal(self) -> tuple[int, ...]:
        return PALETTES[self.palette_key][1]

    @property
    def screen_mode(self) -> objdraw.ScreenMode:
        return objdraw.SCREEN_MODES[self.screen_key]

    @property
    def drawing_mode(self) -> objdraw.ScreenMode:
        """Für Menüs, Dialoge und Alerts: Schrift und Pixelform aus „Bildschirm“, Ebenen aus „Farbtiefe“."""
        mode, planes = self.screen_mode, self.dialog_planes
        return replace(mode, key=f'{mode.key}/{planes}', planes=planes)

    @property
    def current_tab(self) -> str:
        return TABS[self.tabs.currentIndex()]

    def _build_ui(self):
        style = self.style()

        # Werkzeugleiste 1: Datei, Zoom, Palette
        tb = QToolBar(tr('Werkzeuge'))
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.addToolBar(tb)

        act_open = QAction(style.standardIcon(QStyle.StandardPixmap.SP_DialogOpenButton), tr('Öffnen…'), self)
        act_open.setShortcut(QKeySequence.StandardKey.Open)
        act_open.triggered.connect(self.open_dialog)
        self.act_reload = QAction(style.standardIcon(QStyle.StandardPixmap.SP_BrowserReload), tr('Neu laden'), self)
        self.act_reload.setShortcut(QKeySequence.StandardKey.Refresh)
        self.act_reload.triggered.connect(self.reload)
        self.act_reload.setEnabled(False)
        tb.addAction(act_open)
        tb.addAction(self.act_reload)
        tb.addSeparator()

        tb.addWidget(QLabel(' ' + tr('Zoom') + ' '))
        self.zoom_box = QSpinBox()
        self.zoom_box.setRange(1, 12)
        self.zoom_box.setSuffix('×')
        self.zoom_box.setToolTip(tr('Vergrößerung; jeder Reiter merkt sich seine eigene'))
        self.zoom_box.valueChanged.connect(self.set_zoom)
        tb.addWidget(self.zoom_box)
        for key, delta in ((QKeySequence.StandardKey.ZoomIn, 1), (QKeySequence.StandardKey.ZoomOut, -1)):
            act = QAction(self)
            act.setShortcut(key)
            act.triggered.connect(lambda _=False, d=delta: self.zoom_box.setValue(self.zoom_box.value() + d))
            self.addAction(act)

        tb.addWidget(QLabel('  ' + tr('Palette') + ' '))
        self.palette_box = QComboBox()
        for key, (name, _) in PALETTES.items():
            self.palette_box.addItem(name, key)
        self.palette_box.setCurrentIndex(list(PALETTES).index(self.palette_key))
        self.palette_box.currentIndexChanged.connect(self.set_palette)
        tb.addWidget(self.palette_box)
        tb.addSeparator()
        self.act_export_all = QAction(style.standardIcon(QStyle.StandardPixmap.SP_DialogSaveButton),
                                      tr('Alle exportieren…'), self)
        self.act_export_all.setToolTip(tr('Alle Bilder des gewählten Reiters als PNG in ein Verzeichnis speichern'))
        self.act_export_all.triggered.connect(self.export_all)
        self.act_export_all.setEnabled(False)
        tb.addAction(self.act_export_all)

        # Werkzeugleiste 2: Darstellung von Menüs, Dialogen und Alerts
        self.addToolBarBreak()
        tb2 = QToolBar(tr('Darstellung'))
        tb2.setMovable(False)
        self.addToolBar(tb2)
        tb2.addWidget(QLabel(' ' + tr('Bildschirm') + ' '))
        self.screen_box = QComboBox()
        for key, mode in objdraw.SCREEN_MODES.items():
            self.screen_box.addItem(tr(mode.name), key)
        self.screen_box.setCurrentIndex(list(objdraw.SCREEN_MODES).index(self.screen_key))
        self.screen_box.setToolTip(tr('Auflösung für Mauszeiger: Farbanzahl und Pixelform.\n'
                                      'Für Menüs, Dialoge und Alerts zählen von hier Systemschrift, Bildschirmbreite\n'
                                      'und Pixelform; ihre Farbtiefe wählt man in den Reitern „Menüs“, „Dialoge“\n'
                                      'und „Alerts“.'))
        self.screen_box.currentIndexChanged.connect(self.set_screen)
        tb2.addWidget(self.screen_box)
        tb2.addSeparator()
        self.threed_box = QCheckBox(tr('3D-Objekte'))
        self.threed_box.setToolTip(tr('3D-Darstellung wie EmuTOS und TOS 4; aus = klassischer Stil von TOS 1 und 2'))
        self.threed_box.setChecked(self.threed)
        self.threed_box.toggled.connect(self.set_threed)
        tb2.addWidget(self.threed_box)
        tb2.addSeparator()

        tb2.addWidget(QLabel(' ' + tr('Hintergrund') + ' '))
        self.bg_box = QComboBox()
        for key, name in BACKGROUNDS.items():
            self.bg_box.addItem(tr(name), key)
        self.bg_box.setCurrentIndex(list(BACKGROUNDS).index(self.background))
        self.bg_box.currentIndexChanged.connect(self.set_background)
        tb2.addWidget(self.bg_box)
        self.pattern_box = QComboBox()
        self.pattern_box.setToolTip(tr('Füllmuster des Desktops wie im EmuTOS-Dialog „Set background“ (0 = hohl, 7 = voll)'))
        for n in range(8):
            self.pattern_box.addItem(self._pattern_icon(n), tr('Muster {n}', n=n), n)
        self.pattern_box.setCurrentIndex(self.raster_pattern)
        self.pattern_box.currentIndexChanged.connect(self.set_raster_pattern)
        self.color_box = QComboBox()
        self.color_box.setToolTip(tr('Farbe des Desktop-Rasters; automatisch = wie EmuTOS (1 Ebene schwarz, sonst grün).\n'
                                     'Farben, die die Auflösung nicht hat, werden wie im AES zu Schwarz.'))
        self._fill_color_box()
        self.color_box.currentIndexChanged.connect(self.set_raster_color)
        self.raster_actions = [tb2.addWidget(self.pattern_box), tb2.addWidget(self.color_box)]
        for act in self.raster_actions:
            act.setVisible(self.background == 'desktop')

        # Inhalt
        self.info = QLabel()
        self.info.setTextFormat(Qt.TextFormat.RichText)
        self.info.setWordWrap(True)
        self.info.setContentsMargins(8, 6, 8, 6)
        self.info.linkActivated.connect(self.show_warnings)

        self.table = make_table([tr('Objekt|Spalte')])
        self.menus_table = make_table([tr('Baum|Spalte'), tr('Darstellung')])
        self.dialogs_table = make_table([tr('Baum|Spalte'), tr('Darstellung')])
        self.alerts_table = make_table([tr('Nr.'), tr('Inhalt'), tr('Alertbox')])
        self.strings_table = make_table([tr('Nr.'), tr('Inhalt')])
        self.cursors_table = make_table([tr('Zeiger'), tr('Darstellung'), tr('Maske'), tr('Daten')])
        self.header_table = make_table([tr('Feld'), tr('Offset'), tr('Wert'), tr('Bedeutung')])
        self.map_table = make_table([tr('Von'), tr('Bis'), tr('Länge'), tr('Inhalt'), tr('Einzelheiten')])
        for t in (self.header_table, self.map_table):              # kompakte Zeilen
            t.verticalHeader().setDefaultSectionSize(t.fontMetrics().height() + 8)
        self.map_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.map_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.file_bar = FileBar(on_click=self._show_region)
        self.file_legend = QLabel()
        self.file_legend.setTextFormat(Qt.TextFormat.RichText)
        self.file_legend.setWordWrap(True)
        file_page = QSplitter(Qt.Orientation.Vertical)
        top = QWidget()
        tl = QVBoxLayout(top)
        tl.setContentsMargins(6, 4, 6, 0)
        tl.addWidget(QLabel(f'<b>{tr("Kopf")}</b>'))
        tl.addWidget(self.header_table, 1)
        bottom = QWidget()
        bl = QVBoxLayout(bottom)
        bl.setContentsMargins(6, 4, 6, 0)
        bl.addWidget(QLabel(f'<b>{tr("Belegung")}</b>'))
        bl.addWidget(self.file_legend)
        bl.addWidget(self.file_bar)
        bl.addWidget(self.map_table, 1)
        file_page.addWidget(top)
        file_page.addWidget(bottom)
        file_page.setStretchFactor(0, 2)
        file_page.setStretchFactor(1, 3)
        self.alerts_table.setWordWrap(True)

        self.tree_view = OutlineView()
        self.tree_view.setColumnCount(len(TREE_COLUMNS))
        self.tree_view.setHeaderLabels([tr(c) for c in TREE_COLUMNS])
        self.tree_view.setAlternatingRowColors(True)
        self.tree_view.setUniformRowHeights(True)
        # letzte Spalte nicht auf die Fensterbreite stauchen, sonst fehlt der waagerechte Schiebebalken
        self.tree_view.header().setStretchLastSection(False)
        self.tree_view.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        tree_buttons = []
        for text, slot in ((tr('Alle aufklappen'), self.tree_view.expandAll),
                           (tr('Nur Bäume'), lambda: self.tree_view.expandToDepth(0)),
                           (tr('Alle zuklappen'), self.tree_view.collapseAll)):
            button = QPushButton(text)
            button.clicked.connect(slot)
            tree_buttons.append(button)

        # Menüs, Dialoge und Alerts teilen sich die Farbtiefe: drei Auswahlfelder, ein Wert
        self.depth_boxes = []
        for _ in range(3):
            box = QComboBox()
            box.setToolTip(tr('Farbtiefe, in der Menüs, Dialoge und Alerts gezeichnet werden. Schrift,\n'
                              'Bildschirmbreite und Pixelform kommen aus „Bildschirm“.'))
            for planes in DIALOG_PLANES:
                box.addItem(plane_label(planes).replace('\n', ' · '), planes)
            box.setCurrentIndex(DIALOG_PLANES.index(self.dialog_planes))
            box.currentIndexChanged.connect(self.set_dialog_planes)
            self.depth_boxes.append(box)

        self.desk_box = QCheckBox(tr('Desk-Menü ohne Accessories'))
        self.desk_box.setToolTip(tr('Das Desk-Menü (erster Menükasten) so zeigen, wie menu_bar() es einrichtet,\n'
                                    'wenn keine Accessories geladen sind (menu_fixup): Nur der erste Eintrag\n'
                                    '(„Über …“) bleibt, der Kasten wird eine Zeile hoch.\n'
                                    'Aus = alle Einträge so, wie sie in der Datei stehen.'))
        self.desk_box.setChecked(self.desk_fixup)
        self.desk_box.toggled.connect(self.set_desk_fixup)

        self.hotspot_box = QCheckBox(tr('Hotspot zeigen'))
        self.hotspot_box.setToolTip(tr('Den Hotspot (mf_xhot, mf_yhot) rot umrahmen: der Punkt, auf den der Zeiger zeigt'))
        self.hotspot_box.setChecked(self.show_hotspot)
        self.hotspot_box.toggled.connect(self.set_show_hotspot)
        self.load_label = QLabel()
        self.load_label.setTextFormat(Qt.TextFormat.PlainText)

        self.sel_box = QCheckBox(tr('Ausgewählt'))
        self.sel_box.setToolTip(tr('Bilder im Zustand SELECTED zeigen, wie das AES sie zeichnet'))
        self.sel_box.toggled.connect(self.set_selected)
        self.char_box = QCheckBox(tr('Laufwerksbuchstaben'))
        self.char_box.setToolTip(tr('Das Icon-Zeichen (ib_char) wie der Desktop mit der 6×6-Systemschrift einzeichnen'))
        self.char_box.setChecked(self.draw_char)
        self.char_box.toggled.connect(self.set_draw_char)
        self.split_box = QCheckBox(tr('Bitebenen einzeln'))
        self.split_box.setToolTip(tr('Unter jedem Bild seine einzelnen Bitebenen und die Maske zeigen'))
        self.split_box.setChecked(self.split)
        self.split_box.toggled.connect(self.set_split)

        pages = {
            'trees': (tree_buttons, self.tree_view),
            'menus': ([QLabel(tr('Farbtiefe') + ' '), self.depth_boxes[0], QLabel('   '), self.desk_box], self.menus_table),
            'dialogs': ([QLabel(tr('Farbtiefe') + ' '), self.depth_boxes[1]], self.dialogs_table),
            'alerts': ([QLabel(tr('Farbtiefe') + ' '), self.depth_boxes[2]], self.alerts_table),
            'strings': ([], self.strings_table),
            'images': ([self.sel_box, self.char_box, self.split_box], self.table),
            'cursors': ([self.hotspot_box, QLabel('   '), self.load_label], self.cursors_table),
            'file': ([], file_page),
        }
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        for key in TABS:
            self.tabs.addTab(self._page(*pages[key]), tr(TAB_TITLES[key]))
        self.tabs.currentChanged.connect(self.tab_changed)
        last = self.settings.value('tab', TABS[0])              # zuletzt gewählter Reiter
        self.tabs.setCurrentIndex(TABS.index(last) if last in TABS else 0)
        self.tab_changed(self.tabs.currentIndex())

        empty = QLabel(tr('RSC-Datei hierher ziehen oder mit Strg+O öffnen\n\n'
                          'Eine gleichnamige Namensdatei (HRD, DEF, RSD, DFN, RSO oder RSM) wird mitgeladen;\n'
                          'dann erscheinen die Namen.'))
        empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty.setEnabled(False)

        self.stack = QStackedWidget()
        self.stack.addWidget(empty)
        self.stack.addWidget(self.tabs)

        central = QWidget()
        lay = QVBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.info)
        lay.addWidget(self.stack, 1)
        self.setCentralWidget(central)
        self.info.hide()
        self.statusBar()

    @staticmethod
    def _page(bar_widgets: list[QWidget], content: QWidget) -> QWidget:
        """Reiterseite: oben eine Leiste mit den Bedienelementen des Reiters, darunter der Inhalt."""
        if not bar_widgets:
            return content
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(4)
        bar = QHBoxLayout()
        bar.setContentsMargins(6, 0, 6, 0)
        for w in bar_widgets:
            bar.addWidget(w)
        bar.addStretch(1)
        lay.addLayout(bar)
        lay.addWidget(content, 1)
        return page

    @staticmethod
    def _make_checker() -> QPixmap:
        tile = QPixmap(16, 16)
        tile.fill(QColor('#ffffff'))
        p = QPainter(tile)
        p.fillRect(0, 0, 8, 8, QColor('#cccccc'))
        p.fillRect(8, 8, 8, 8, QColor('#cccccc'))
        p.end()
        return tile

    def paint_background(self, p: QPainter, rect, view: BitmapView):
        bg = self.background
        if bg == 'checker':
            p.drawTiledPixmap(rect, self._checker)
        elif bg == 'desktop':
            p.drawTiledPixmap(rect, self._desktop_raster(view))
        else:
            p.fillRect(rect, QColor({'white': '#ffffff', 'gray': '#808080', 'black': '#000000'}[bg]))

    @staticmethod
    def _pattern_rows(pattern: int) -> tuple[int, int, int, int]:
        """Musterwörter wie gr_rect: 0 hohl, 1..6 VDI-Füllmuster (DITHER), 7 voll."""
        if pattern == objdraw.IP_HOLLOW:
            return (0, 0, 0, 0)
        if pattern == objdraw.IP_SOLID:
            return (0xFFFF,) * 4
        return objdraw.DITHER[pattern - 1]

    def _pattern_icon(self, pattern: int) -> QIcon:
        img = QImage(16, 16, QImage.Format.Format_RGB32)
        rows = self._pattern_rows(pattern)
        for y in range(16):
            for x in range(16):
                img.setPixel(x, y, 0xFF000000 if (rows[y & 3] >> (15 - x)) & 1 else 0xFFFFFFFF)
        return QIcon(QPixmap.fromImage(img))

    def _fill_color_box(self):
        box = self.color_box
        box.blockSignals(True)
        box.clear()
        box.addItem(tr('Farbe automatisch'), -1)
        for pen in range(16):
            swatch = QPixmap(14, 14)
            swatch.fill(QColor(render.pen_rgb(self.pal, pen)))
            box.addItem(QIcon(swatch), tr('Farbe {pen}', pen=render.pen_name(pen)), pen)
        box.setCurrentIndex(self.raster_color + 1)
        box.blockSignals(False)

    def _desktop_raster(self, view: BitmapView) -> QPixmap:
        """
        Desktop-Hintergrund von EmuTOS, eingestellt wie im Dialog „Set background“: Füllmuster
        0–7 und VDI-Farbe 0–15, gezeichnet mit gr_rect im Modus REPLACE (gesetzte Musterbits in
        der Farbe, die übrigen weiß). Voreinstellung wie desk/deskapp.c (INF_Q1/Q3/Q5_DEFAULT):
        Muster 4 in Schwarz bei 1 Ebene, sonst in Grün. Ein Rasterpunkt je Bildpixel, damit man
        sieht, wie das Raster mit den Maskenrändern der Icons zusammenwirkt.
        """
        planes = view.bg_planes or self.screen_mode.planes
        hp = render.hw_palette(self.pal, planes)
        pen = self.raster_color
        if pen < 0:
            pen = objdraw.BLACK if planes == 1 else objdraw.GREEN
        if pen >= 1 << planes:
            pen = objdraw.BLACK                # validate_color_index
        fg = hp[render.vdi_to_hw(pen, planes)]
        white = hp[0]
        key = (view.zoom, view.zoom_y, fg, white, self.raster_pattern)
        tile = self._raster_cache.get(key)
        if tile is None:
            rows = self._pattern_rows(self.raster_pattern)
            img = QImage(16, 4, QImage.Format.Format_RGB32)
            for y in range(4):
                for x in range(16):
                    img.setPixel(x, y, 0xFF000000 | (fg if (rows[y] >> (15 - x)) & 1 else white))
            img = img.scaled(16 * view.zoom, 4 * view.zoom_y)   # ohne Glättung
            tile = self._raster_cache[key] = QPixmap.fromImage(img)
        return tile

    def show_status(self, text: str):
        self.statusBar().showMessage(text)

    # ------------------------------------------------------------------ Laden

    def open_dialog(self):
        start = self.settings.value('lastDir', str(Path.home()))
        paths, _ = QFileDialog.getOpenFileNames(
            self, tr('Resource-Datei öffnen'), start,
            tr('GEM-Resource') + ' (*.rsc *.RSC *.hrd *.HRD *.def *.DEF *.rsd *.RSD *.dfn *.DFN *.rso *.RSO *.rsm *.RSM);;'
            + tr('Alle Dateien') + ' (*)')
        if paths:
            self.load(paths)

    def reload(self):
        if self.rsc_path:
            self.load([str(self.rsc_path)] + ([str(self.def_path)] if self.def_path else []),
                      keep_position=True)

    def load(self, paths: list[str], keep_position: bool = False):
        paths = [str(p) for p in paths]
        suffix = lambda p: Path(p).suffix.lower()
        rsc_path = next((p for p in paths if suffix(p) == '.rsc'), None) \
            or next((p for p in paths if suffix(p) not in rsc.NAME_SUFFIXES), None)
        def_path = next((p for p in paths if suffix(p) in rsc.NAME_SUFFIXES), None)

        if rsc_path:
            try:
                res = rsc.parse_file(rsc_path)
            except (rsc.RscError, OSError) as e:
                QMessageBox.warning(self, tr('Datei kann nicht gelesen werden'), f'{rsc_path}\n\n{e}')
                return
            self.resource, self.rsc_path = res, Path(rsc_path)
            self.cursors = mforms.find(res)
            self.file_map = None                         # wird beim ersten Anzeigen berechnet
            self.names = self.def_path = self.def_warning = None
            self._dialog_cache.clear()
            if def_path is None:
                def_path = rsc.find_names(rsc_path)
            self.settings.setValue('lastDir', str(Path(rsc_path).parent))

        if def_path and self.resource:
            try:
                self.names = rsc.parse_names(def_path)
                self.def_path, self.def_warning = Path(def_path), None
            except (rsc.RscError, OSError) as e:
                self.names, self.def_warning = None, f'{Path(def_path).name}: {e}'

        self.rebuild(keep_position=keep_position)

    # ------------------------------------------------------------------ Darstellung

    def rebuild(self, *tabs: str, keep_position: bool = True):
        """Reiter neu aufbauen (ohne Angabe: alle) und die Zusammenfassung erneuern."""
        res = self.resource
        self.act_reload.setEnabled(res is not None)
        self.act_export_all.setEnabled(res is not None and self.current_tab in EXPORT_TABS)
        if res is None:
            self.stack.setCurrentIndex(0)
            self.info.hide()
            return

        menus = [t for t in res.trees if self._is_menu(t)]
        others = [t for t in res.trees if not self._is_menu(t)]
        if not res.trees:
            no_dialogs = tr('Die Datei enthält keine Objektbäume.')
        else:
            no_dialogs = tr('Alle Bäume der Datei sind Menüs; sie stehen im Reiter „Menüs“.')
        alert_strings = [s for s in res.strings if alerts.is_alert(s.raw)]
        plain_strings = [s for s in res.strings if not alerts.is_alert(s.raw)]
        fill = {'images': (self.table, self._fill_images), 'trees': (self.tree_view, self._fill_trees),
                'menus': (self.menus_table, lambda r: self._fill_drawings(
                    self.menus_table, menus, 'menus', tr('Die Datei enthält kein Menü: Kein Baum hat den Aufbau '
                                                         'einer Menüleiste, und die Namensdatei nennt keinen als Menü.'))),
                'dialogs': (self.dialogs_table, lambda r: self._fill_drawings(
                    self.dialogs_table, others, 'dialogs', no_dialogs)),
                'alerts': (self.alerts_table, lambda r: self._fill_alerts(alert_strings)),
                'strings': (self.strings_table, lambda r: self._fill_strings(plain_strings)),
                'cursors': (self.cursors_table, self._fill_cursors),
                'file': (self.map_table, self._fill_file)}
        self.setUpdatesEnabled(False)
        try:
            for key in tabs or TABS:
                table, fn = fill[key]
                scroll = table.verticalScrollBar().value() if keep_position else 0
                fn(res)
                table.verticalScrollBar().setValue(scroll)
        finally:
            self.setUpdatesEnabled(True)

        counts = {'trees': len(res.trees), 'menus': len(menus), 'dialogs': len(others),
                  'alerts': len(alert_strings), 'strings': len(plain_strings),
                  'images': sum(len(g.items) for g in res.groups),
                  'cursors': len(self.cursors.valid) if self.cursors else 0}
        for key, n in counts.items():
            self.tabs.setTabText(TABS.index(key), f'{tr(TAB_TITLES[key])} ({n})')
        self.setWindowTitle(f'{self.rsc_path.name} – {tr(APP_NAME)}')
        self.info.setText(self._summary(res))
        self.info.show()
        self.stack.setCurrentIndex(1)

    def _fill_images(self, res: rsc.Resource):
        t = self.table
        t.clearSpans()
        t.clear()
        t.setRowCount(0)
        cols = res.planes
        ncols = 1 + len(cols)
        t.setColumnCount(ncols)
        t.setHorizontalHeaderLabels([tr('Objekt|Spalte')] + [plane_label(p) for p in cols])

        rows: list[tuple] = []
        for g in res.groups:
            rows.append(('group', g))
            if g.error:
                rows.append(('note', tr('Fehler: {text}', text=g.error)))
            elif not g.items:
                rows.append(('note', tr('keine Bilder')))
            rows.extend(('item', g, it) for it in g.items)
        t.setRowCount(len(rows))

        pal = self.palette()
        group_bg = pal.color(QPalette.ColorRole.Button)
        muted = pal.color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text)
        bold = QFont(t.font())
        bold.setBold(True)
        italic = QFont(t.font())
        italic.setItalic(True)

        for row, entry in enumerate(rows):
            if entry[0] == 'group':
                cell = QTableWidgetItem(self._group_title(entry[1]))
                cell.setFont(bold)
                cell.setBackground(group_bg)
                t.setSpan(row, 0, 1, ncols)
                t.setItem(row, 0, cell)
                continue
            if entry[0] == 'note':
                cell = QTableWidgetItem('    ' + entry[1])
                cell.setFont(italic)
                cell.setForeground(muted)
                t.setSpan(row, 0, 1, ncols)
                t.setItem(row, 0, cell)
                continue

            _, g, it = entry
            info = QTableWidgetItem(self._item_info(it))
            info.setTextAlignment(TOP_LEFT)
            t.setItem(row, 0, info)
            context = g.title
            if g.kind == 'tree' and self.names and g.index in self.names.trees:
                context += f' · {self.names.trees[g.index]}'
            context += f' · {it.label}'
            obj_name = self.names.objects.get((it.tree, it.obj)) if self.names and it.tree is not None else None
            if obj_name:
                context += f' · {obj_name}'
            for c, planes in enumerate(cols, 1):
                if planes in it.variants:
                    t.setCellWidget(row, c, Cell(self, it, planes, f'{context} · {plural(planes, "Ebene", "Ebenen")}'))
                else:
                    dash = QTableWidgetItem('—')
                    dash.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    dash.setToolTip(tr('keine Variante mit {what}', what=plural(planes, 'Ebene', 'Ebenen')))
                    t.setItem(row, c, dash)

        t.resizeColumnsToContents()
        t.resizeRowsToContents()
        t.fit_columns()

    def _string_title(self, s: rsc.FreeString) -> str:
        """Nummer in der Tabelle der freien Strings, dazu der Name aus der Namensdatei."""
        name = self.names.strings.get(s.index) if self.names else None
        return f'{s.index}' + (f' · {name}' if name else '')

    @staticmethod
    def _set_string_cells(t: FitTable, row: int, s: rsc.FreeString, lines: list[str]):
        """Spalten „Nr.“ und „Inhalt“ in den Reitern „Alerts“ und „Strings“."""
        info = QTableWidgetItem('\n'.join(lines))
        info.setTextAlignment(TOP_LEFT)
        t.setItem(row, 0, info)
        text = QTableWidgetItem(visible_text(s.raw))
        text.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        text.setTextAlignment(TOP_LEFT)
        text.setToolTip(tr('Offset {o}, {n} Byte', o=f'0x{s.offset:04X}', n=len(s.raw)))
        t.setItem(row, 1, text)

    def _fill_alerts(self, strings: list[rsc.FreeString]):
        """Reiter „Alerts“: Alert-Strings und daneben die Alertbox, gezeichnet wie von form_alert()."""
        t = self.alerts_table
        t.clearSpans()
        t.setRowCount(0)                       # entfernt auch alte Zellen-Widgets
        mode = self.drawing_mode
        t.setHorizontalHeaderLabels([tr('Nr.'), tr('Inhalt'),
                                     tr('Alertbox') + ' · ' + plane_label(mode.planes).replace('\n', ' · ')])
        if not strings:
            self._note_row(t, tr('Die Datei enthält keine Alerts: Kein freier String hat den Aufbau '
                                 '[Symbol][Zeilen][Knöpfe].'))
            return
        t.setRowCount(len(strings))
        zoom = self.zooms['alerts']
        for row, s in enumerate(strings):
            title = self._string_title(s)
            alert, img = alerts.render(s.raw, mode, self.pal, self.threed)
            self._set_string_cells(t, row, s, [
                title, f'Alert · {alert.icon_name}',
                f"{plural(len(alert.lines), 'Zeile', 'Zeilen')}, {plural(len(alert.buttons), 'Knopf', 'Knöpfe')}",
                *(f'⚠ {w}' for w in alert.warnings)])
            t.setCellWidget(row, 2, self._cell(BitmapView(img, zoom, self, f'String {title}',
                                                          zoom_y=zoom * mode.aspect, bg_planes=mode.planes)))

        t.resizeColumnToContents(0)
        t.setColumnWidth(1, 30 * t.fontMetrics().horizontalAdvance('M'))
        t.resizeColumnToContents(2)
        t.resizeRowsToContents()
        t.fit_columns()

    def _fill_strings(self, strings: list[rsc.FreeString]):
        """Reiter „Strings“: die freien Strings, die keine Alerts sind."""
        t = self.strings_table
        t.clearSpans()
        t.setRowCount(0)
        if not strings:
            self._note_row(t, tr('Alle freien Strings der Datei sind Alerts; sie stehen im Reiter „Alerts“.')
                           if self.resource.strings else tr('Die Datei enthält keine freien Strings.'))
            return
        t.setRowCount(len(strings))
        for row, s in enumerate(strings):
            self._set_string_cells(t, row, s, [
                self._string_title(s),
                tr('Fehler: {text}', text=s.error) if s.error
                else f"String · {plural(len(s.raw), 'Zeichen|1', 'Zeichen|n')}"])
        t.resizeColumnToContents(0)
        t.fit_columns()
        t.resizeRowsToContents()

    def _fill_trees(self, res: rsc.Resource):
        tv = self.tree_view
        collapsed = set()                      # Auf-/Zuklappzustand über den Neuaufbau retten
        stack = [tv.topLevelItem(i) for i in range(tv.topLevelItemCount())]
        while stack:
            it = stack.pop()
            if it.childCount() and not it.isExpanded():
                collapsed.add(it.data(0, Qt.ItemDataRole.UserRole))
            stack.extend(it.child(i) for i in range(it.childCount()))
        had_items = tv.topLevelItemCount() > 0
        tv.clear()

        mode = self.screen_mode
        wchar, hchar = mode.font.width, mode.font.height
        bold = QFont(tv.font())
        bold.setBold(True)
        mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        muted = self.palette().color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text)
        bad = QColor('#c00000')

        def add_objects(parent: QTreeWidgetItem, root: rsc.Object, tree: int | None):
            todo = [(parent, root)]
            while todo:
                par, obj = todo.pop(0)
                label = str(obj.obj if obj.obj is not None else obj.index)
                name = self.names.objects.get((tree, obj.obj)) if self.names and tree is not None else None
                if name:
                    label += f' · {name}'
                typ = objinfo.type_name(obj) + (f' ({obj.ext_type})' if obj.ext_type else '')
                item = QTreeWidgetItem([label, typ, objinfo.content(obj), objinfo.position(obj),
                                        objinfo.size(obj), objinfo.flag_names(obj.flags),
                                        objinfo.state_names(obj.state), objinfo.details(obj)])
                item.setData(0, Qt.ItemDataRole.UserRole, ('obj', obj.index))
                item.setFont(2, mono)                          # RSC-Texte sind für Festbreite gesetzt
                tip = objinfo.tooltip(obj, wchar, hchar, tr(mode.name))
                for c in range(len(TREE_COLUMNS)):
                    item.setToolTip(c, tip)
                if obj.flags & 0x0080:                         # HIDETREE
                    for c in range(len(TREE_COLUMNS)):
                        item.setForeground(c, muted)
                if obj.error or (obj.item is not None and obj.item.kind == 'error'):
                    item.setForeground(2, bad)
                par.addChild(item)
                todo.extend((item, child) for child in obj.children)

        def add_top(title: str, key) -> QTreeWidgetItem:
            top = QTreeWidgetItem([title])
            top.setData(0, Qt.ItemDataRole.UserRole, key)
            top.setFont(0, bold)
            tv.addTopLevelItem(top)
            top.setFirstColumnSpanned(True)
            return top

        for tree in res.trees:
            title = tr('Baum {n}', n=tree.index)
            name = self.names.trees.get(tree.index) if self.names else None
            if name:
                title += f' · {name}'
            kind = self._tree_kind(tree)
            if kind:
                title += f' · {tr(kind)}'
            top = add_top(f"{title}  —  {plural(len(tree.objects), 'Objekt', 'Objekte')}", ('tree', tree.index))
            if tree.error:
                note = QTreeWidgetItem([tr('Fehler: {text}', text=tree.error)])
                note.setForeground(0, bad)
                top.addChild(note)
            elif tree.root is not None:
                add_objects(top, tree.root, tree.index)
        if res.orphans:
            top = add_top(f"{tr('Objekte außerhalb aller Bäume')}  —  {plural(len(res.orphans), 'Objekt', 'Objekte')}",
                          ('orphans', 0))
            for obj in res.orphans:
                add_objects(top, obj, None)

        tv.expandAll()
        for c in range(len(TREE_COLUMNS)):           # messen, solange alles sichtbar ist
            tv.resizeColumnToContents(c)
        cap = 60 * tv.fontMetrics().horizontalAdvance('n')
        if tv.columnWidth(2) > cap:
            tv.setColumnWidth(2, cap)
        tv.last_content = tv.columnWidth(len(TREE_COLUMNS) - 1)
        tv.fit_last()                                  # bei Platz trotzdem bis zum Rand
        if had_items and collapsed:
            stack = [tv.topLevelItem(i) for i in range(tv.topLevelItemCount())]
            while stack:
                it = stack.pop()
                if it.data(0, Qt.ItemDataRole.UserRole) in collapsed:
                    it.setExpanded(False)
                stack.extend(it.child(i) for i in range(it.childCount()))

    def _fill_drawings(self, t: FitTable, trees: list[rsc.Tree], tab: str, empty: str):
        """Reiter „Menüs“ oder „Dialoge“: die Bäume gezeichnet wie vom AES."""
        t.clearSpans()
        t.setRowCount(0)                       # entfernt auch alte Zellen-Widgets
        planes = self.dialog_planes
        t.setColumnCount(2)
        t.setHorizontalHeaderLabels([tr('Baum|Spalte'), tr('Darstellung') + ' · ' + plane_label(planes).replace('\n', ' · ')])
        if not trees:
            self._note_row(t, empty)
            return
        t.setRowCount(len(trees))
        mode, dmode = self.screen_mode, self.drawing_mode
        zoom = self.zooms[tab]
        for row, tree in enumerate(trees):
            lines = [tr('Baum {n}', n=tree.index)]
            name = self.names.trees.get(tree.index) if self.names else None
            if name:
                lines[0] += f' · {name}'
            kind = self._tree_kind(tree)
            if kind and tab != 'menus':
                lines.append(tr(kind))
            lines.append(plural(len(tree.objects), 'Objekt', 'Objekte'))
            fixup = self.desk_fixup and tab == 'menus'
            lay = dialogs.layout(tree, mode, self.names, desk_fixup=fixup) if tree.error is None else None
            if lay is None:
                lines.append(tr('Fehler: {text}', text=tree.error) if tree.error else tr('leer'))
            else:
                if lay.menu:
                    lines.append(tr('Leiste und {what}', what=plural(lay.menu, 'Menükasten', 'Menükästen')))
                    if lay.desk_fixup:
                        lines.append(tr('Desk-Menü ohne Accessories'))
                elif tab == 'menus':
                    lines.append(tr('ohne Aufbau einer Menüleiste,\ngezeichnet ab der Wurzel'))
                lines.append(tr('{w}×{h} Pixel', w=lay.w, h=lay.h))
                key = (tree.index, self.screen_key, self.threed, planes, lay.desk_fixup)
                view = BitmapView(None, zoom, self, lines[0], zoom_y=zoom * mode.aspect,
                                  size=(lay.w, lay.h),
                                  factory=lambda lay=lay, key=key: self._draw_tree(lay, key, dmode),
                                  on_click=self.locate_object, bg_planes=planes)
                box = QWidget()
                lay_w = QVBoxLayout(box)
                lay_w.setContentsMargins(8, 6, 8, 6)
                lay_w.addWidget(view, alignment=TOP_LEFT)
                lay_w.addStretch(1)
                t.setCellWidget(row, 1, box)
            info = QTableWidgetItem('\n'.join(lines))
            info.setTextAlignment(TOP_LEFT)
            t.setItem(row, 0, info)
        t.resizeColumnsToContents()
        t.resizeRowsToContents()
        t.fit_columns()

    @staticmethod
    def _cell(view: QWidget) -> QWidget:
        """Bild oben links in einer Tabellenzelle."""
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.addWidget(view, alignment=TOP_LEFT)
        lay.addStretch(1)
        return box

    def _note_row(self, t: FitTable, text: str):
        """Tabelle mit nur einer grauen Hinweiszeile über alle Spalten."""
        t.setRowCount(1)
        note = QTableWidgetItem(text)
        note.setForeground(self.palette().color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text))
        t.setSpan(0, 0, 1, t.columnCount())
        t.setItem(0, 0, note)
        t.setColumnWidth(0, t.horizontalHeader().sectionSizeHint(0))
        t.fit_columns()

    def _fill_cursors(self, res: rsc.Resource):
        """Reiter „Mauszeiger“: Zeiger wie vom VDI gezeichnet, dazu Maske und Daten einzeln."""
        t = self.cursors_table
        t.clearSpans()
        t.setRowCount(0)
        mode = self.screen_mode
        t.setHorizontalHeaderLabels([tr('Zeiger'), f'{tr("Darstellung")} · {tr(mode.name)}', tr('Maske'), tr('Daten')])
        cs = self.cursors
        if cs is None:
            self.load_label.setText('')
            self._note_row(t, tr('Die Datei enthält keine Mauszeiger. EmuTOS erwartet sie als Bildblöcke mit '
                                 '2 Byte × 37 Zeilen (MFORM), wie in EMUCURS.RSC.'))
            return
        if cs.problems:
            self.load_label.setText('✗ ' + tr('EmuTOS würde diese Datei nicht als EMUCURS.RSC laden: {why}', why='; '.join(cs.problems)))
        else:
            self.load_label.setText('✓ ' + tr('EmuTOS würde diese Datei als EMUCURS.RSC laden'))

        t.setRowCount(len(cs.forms))
        zoom, small = self.zooms['cursors'], max(1, self.zooms['cursors'] // 2)
        for row, f in enumerate(cs.forms):
            title = f'BITBLK {f.index}' + (f' · {f.name}' if f.name else '')
            lines = [title]
            if f.free_index is not None:
                name = self.names.images.get(f.free_index) if self.names else None
                lines.append(tr('freies Bild {n}', n=f.free_index) + (f' · {name}' if name else ''))
            if f.error:
                lines.append(f.error)
            else:
                lines.append(tr('Hotspot {x}, {y}', x=f.hot[0], y=f.hot[1]))
                lines.append(tr('Maske {pen}', pen=cursor_pen(f.mask_color)))
                lines.append(tr('Daten {pen}', pen=cursor_pen(f.data_color)))
                lines.extend(f'⚠ {n}' for n in f.notes())
                overlay = self._hotspot_overlay(f.hot)
                view = BitmapView(mforms.render_form(f, mode.planes, self.pal), zoom, self, title,
                                  zoom_y=zoom * mode.aspect, bg_planes=mode.planes, overlay=overlay)
                t.setCellWidget(row, 1, self._cell(view))
                for col, label, words in ((2, tr('Maske'), f.mask), (3, tr('Daten'), f.data)):
                    bits = BitmapView(render.render_bits(mforms.bits(words), label), small, self,
                                      f'{title} · {label}', with_background=False,
                                      zoom_y=small * mode.aspect, overlay=overlay)
                    t.setCellWidget(row, col, self._cell(bits))
            info = QTableWidgetItem('\n'.join(lines))
            info.setTextAlignment(TOP_LEFT)
            t.setItem(row, 0, info)
        t.resizeColumnsToContents()
        t.resizeRowsToContents()
        t.fit_columns()

    def _fill_file(self, res: rsc.Resource):
        """Reiter „Datei“: Kopffelder und Belegungsplan."""
        if self.file_map is None:
            try:
                self.file_map = filemap.build(res, self.rsc_path.read_bytes())
            except OSError as e:
                self.file_legend.setText(tr('Datei nicht lesbar: {e}', e=e))
                return
        fm = self.file_map
        mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)

        def cell(text: str, fixed: bool = False, right: bool = False, tip: str = '') -> QTableWidgetItem:
            it = QTableWidgetItem(text)
            if fixed:
                it.setFont(mono)
            if right:
                it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if tip:
                it.setToolTip(tip)
            return it

        # Kopf, dazu das Langwort-Feld der Erweiterung
        ht = self.header_table
        rows = fm.header + fm.extension
        ht.setRowCount(len(rows))
        for row, f in enumerate(rows):
            counts = f.name.startswith('rsh_n')
            if f.name == 'rsh_vrsn':
                value = f'0x{f.value:04X}'
            elif counts or f.name == 'rsh_rssize':
                value = num(f.value)
            else:
                value = f'0x{f.value:04X} = {num(f.value)}' if f.value else '0'
            for c, it in enumerate((cell(f.name), cell(f'0x{f.offset:04X}', True), cell(value, True),
                                    cell(f.meaning))):
                ht.setItem(row, c, it)
        ht.resizeColumnsToContents()
        ht.fit_columns()

        # Legende mit Summen
        parts = []
        for cat, (name, color) in filemap.CATEGORIES.items():
            total = fm.total(cat)
            if total:
                parts.append(f'<span style="color:#{color:06X}">■</span> {tr(name)} {num(total)}')
        self.file_legend.setText(tr('{n} Byte:', n=num(fm.size)) + ' ' + ' · '.join(parts))
        self.file_bar.set_map(fm)

        # Bereiche
        t = self.map_table
        t.setRowCount(len(fm.regions))
        for row, reg in enumerate(fm.regions):
            if len(reg.labels) <= 4:
                detail = ', '.join(reg.labels)
            else:
                detail = tr('{n} Einträge: {first} … {last}', n=num(len(reg.labels)), first=reg.labels[0], last=reg.labels[-1])
            if reg.note:
                detail = f'{detail} · {reg.note}' if detail else reg.note
            tip = '\n'.join(reg.labels[:40]) + ('\n' + tr('… und {n} weitere', n=len(reg.labels) - 40) if len(reg.labels) > 40 else '')
            swatch = QPixmap(12, 12)
            swatch.fill(QColor(f'#{filemap.CATEGORIES[reg.cat][1]:06X}'))
            kind = cell(reg.name)
            kind.setIcon(QIcon(swatch))
            if reg.cat == 'unused':
                kind.setForeground(QColor('#c00000'))
            for c, it in enumerate((cell(f'0x{reg.start:04X}', True), cell(f'0x{reg.end - 1:04X}', True),
                                    cell(num(reg.size), right=True), kind, cell(detail, tip=tip))):
                t.setItem(row, c, it)
        t.resizeColumnsToContents()
        t.fit_columns()

    def _show_region(self, reg: filemap.Region):
        """Klick in den Balken: Bereich in der Tabelle zeigen."""
        if self.file_map is None:
            return
        row = self.file_map.regions.index(reg)
        self.map_table.selectRow(row)
        self.map_table.scrollToItem(self.map_table.item(row, 0), QAbstractItemView.ScrollHint.PositionAtCenter)

    def _hotspot_overlay(self, hot: tuple[int, int]):
        """Rahmen innen um das Hotspot-Pixel, solange „Hotspot zeigen“ an ist."""
        def paint(p: QPainter, view: BitmapView):
            if not self.show_hotspot:
                return
            z, zy = view.zoom, view.zoom_y
            width = 2 if min(z, zy) >= 6 else 1
            pen = QPen(HOTSPOT_COLOR)
            pen.setWidth(width)
            pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            half = width / 2
            p.drawRect(QRectF(hot[0] * z + half, hot[1] * zy + half, max(0, z - width), max(0, zy - width)))
        return paint

    def _draw_tree(self, lay: dialogs.Layout, key: tuple, mode: objdraw.ScreenMode) -> render.Rendered:
        scr = self._dialog_cache.get(key)
        if scr is None:
            scr = self._dialog_cache[key] = dialogs.draw(lay, mode, self.threed)
        return scr.rendered(self.pal)

    def locate_object(self, index: int):
        """Objekt in der Gliederung (Reiter „Bäume“) zeigen."""
        tv = self.tree_view
        stack = [tv.topLevelItem(i) for i in range(tv.topLevelItemCount())]
        while stack:
            it = stack.pop()
            if it.data(0, Qt.ItemDataRole.UserRole) == ('obj', index):
                parent = it.parent()
                while parent is not None:
                    parent.setExpanded(True)
                    parent = parent.parent()
                self.tabs.setCurrentIndex(TABS.index('trees'))
                tv.setCurrentItem(it)
                tv.scrollToItem(it, QAbstractItemView.ScrollHint.PositionAtCenter)
                return
            stack.extend(it.child(i) for i in range(it.childCount()))

    def _is_menu(self, tree: rsc.Tree) -> bool:
        """Gehört in den Reiter „Menüs“: in der Namensdatei als Menü eingetragen, sonst Aufbau einer Menüleiste."""
        return self._tree_kind(tree) == TREE_KINDS[rsc.DEF_MENU]

    def _tree_kind(self, tree: rsc.Tree) -> str:
        if self.names and tree.index in self.names.tree_types:
            return TREE_KINDS.get(self.names.tree_types[tree.index], '')
        if dialogs.menu_parts(tree) is not None:              # Aufbau einer Menüleiste
            return TREE_KINDS[rsc.DEF_MENU]
        return ''

    def _group_title(self, g: rsc.Group) -> str:
        title = g.title
        if g.kind == 'tree' and self.names and g.index in self.names.trees:
            title += f' · {self.names.trees[g.index]}'
        count = plural(len(g.items), 'Bild', 'Bilder')
        if g.kind == 'tree' and not g.error:
            return f"{title}  —  {count}, {plural(g.object_count, 'Objekt', 'Objekte')}"
        return f'{title}  —  {count}'

    def _item_info(self, it: rsc.Item) -> str:
        lines = [f'{it.label} · {it.obj_type}']
        if self.names and it.tree is not None:
            name = self.names.objects.get((it.tree, it.obj))
            if name:
                lines.append(name)
        if it.kind == 'error':
            lines.append(tr('Fehler: {text}', text=it.error))
            return '\n'.join(lines)
        if it.text:
            lines.append(quote(it.text))
        size = f'{it.w}×{it.h}'
        if it.kind == 'image':
            size += ' · ' + tr('Farbe {pen}', pen=render.pen_name(it.color))
        if it.char:
            size += ' · ' + tr('Zeichen „{c}“ ({x}, {y})', c=rsc.atari_chr(it.char), x=it.xchar, y=it.ychar)
        lines.append(size)
        if it.kind != 'image' and (it.fg, it.bg) != (1, 0):
            lines.append(tr('Vordergrund {fg}, Hintergrund {bg}', fg=it.fg, bg=it.bg))
        if any(v.sel_data is not None for v in it.variants.values()):
            lines.append(tr('mit eigener Ausgewählt-Darstellung'))
        if it.kind == 'image' and self.cursors:
            f = next((f for f in self.cursors.valid if f.item.offset == it.offset), None)
            if f is not None:
                lines.append(tr('Mauszeiger {name}, siehe Reiter „Mauszeiger“', name=f.name or f.index))
        return '\n'.join(lines)

    def _summary(self, res: rsc.Resource) -> str:
        items = [it for g in res.groups for it in g.items]
        kinds = {k: sum(1 for it in items if it.kind == k) for k in ('cicon', 'icon', 'image')}
        detail = ', '.join(plural(n, one, many) for n, one, many in (
            (kinds['cicon'], N_('Farb-Icon'), N_('Farb-Icons')), (kinds['icon'], N_('Icon'), N_('Icons')),
            (kinds['image'], N_('Bitmap'), N_('Bitmaps'))) if n)
        n_alerts = sum(1 for s in res.strings if alerts.is_alert(s.raw))
        parts = [
            f'<b>{self.rsc_path.name}</b>',
            tr('{n} Byte', n=num(res.file_size)),
            res.endian,
            (tr('großes Format (32 Bit)') if res.large else tr('Standardformat'))
            + (tr(' mit Farb-Icons') if res.extended else ''),
            plural(res.header['ntree'], 'Baum', 'Bäume'),
            plural(res.object_count, 'Objekt', 'Objekte'),
            plural(len(items), 'Bild', 'Bilder') + (f' ({detail})' if detail else ''),
            plural(len(res.strings), 'freier String', 'freie Strings')
            + (f" ({plural(n_alerts, 'Alert', 'Alerts')})" if n_alerts else ''),
            tr('Ebenen: {list}', list=', '.join(map(str, res.planes))),
        ]
        if self.cursors and self.cursors.valid:
            parts.insert(-1, plural(len(self.cursors.valid), 'Mauszeiger|1', 'Mauszeiger|n'))
        if self.def_path and self.names:
            parts.append(tr('Namen aus {name}', name=self.def_path.name))
        warnings = self._warnings()
        if warnings:
            parts.append(f"<a href=\"warnings\">⚠ {plural(len(warnings), 'Warnung', 'Warnungen')}</a>")
        return ' · '.join(parts)

    def _warnings(self) -> list[str]:
        w = list(self.resource.warnings) if self.resource else []
        if self.def_warning:
            w.append(self.def_warning)
        if self.names:
            w.extend(self.names.warnings)
        return w

    def show_warnings(self, _link: str = ''):
        QMessageBox.information(self, tr('Warnungen|Titel'), '\n'.join(self._warnings()))

    # ------------------------------------------------------------------ Export

    def export_menu(self, view: BitmapView) -> QMenu:
        """Kontextmenü eines Bildes: als PNG speichern oder kopieren, in Originalgröße oder wie angezeigt."""
        menu = QMenu(self)
        for text, slot in (
                (tr('Als PNG speichern – Originalgröße…'), lambda: self.save_png(view, False)),
                (tr('Als PNG speichern – wie angezeigt…'), lambda: self.save_png(view, True)),
                (None, None),
                (tr('Kopieren – Originalgröße'), lambda: self.copy_image(view, False)),
                (tr('Kopieren – wie angezeigt'), lambda: self.copy_image(view, True))):
            if text is None:
                menu.addSeparator()
            else:
                menu.addAction(text).triggered.connect(slot)
        return menu

    @staticmethod
    def export_image(view: BitmapView, as_shown: bool) -> QImage | None:
        """
        Originalgröße: ein Pixel je Bildschirmpixel, durchsichtig, wo nichts gezeichnet ist.
        Wie angezeigt: mit Zoom, Pixelform, Hintergrund und Überlagerung (Hotspot).
        """
        if not view.ensure():
            return None
        if as_shown:
            return view.grab().toImage()
        return view.image.convertToFormat(QImage.Format.Format_ARGB32)

    def export_name(self, view: BitmapView, as_shown: bool) -> str:
        """Dateiname aus RSC-Name und Bildkontext, z. B. desktop_Baum-1_ADFFINFO.png."""
        stem = self.rsc_path.stem if self.rsc_path else 'rsc'
        ctx = re.sub(r'\s*·\s*', '_', view.context.strip())
        ctx = re.sub(r'[^\w.-]', '', re.sub(r'\s+', '-', ctx))
        zoom = f'_{view.zoom}x' if as_shown else ''
        return f'{stem}_{ctx}{zoom}.png'

    def save_png(self, view: BitmapView, as_shown: bool):
        img = self.export_image(view, as_shown)
        if img is None:
            return
        start = self.settings.value('exportDir') or (str(self.rsc_path.parent) if self.rsc_path else str(Path.home()))
        path, _ = QFileDialog.getSaveFileName(self, tr('Als PNG speichern'), str(Path(start) / self.export_name(view, as_shown)),
                                              tr('PNG-Bild') + ' (*.png)')
        if path:
            self.write_png(img, path)

    def write_png(self, img: QImage, path: str) -> bool:
        if not path.lower().endswith('.png'):
            path += '.png'
        if img.save(path, 'PNG'):
            self.settings.setValue('exportDir', str(Path(path).parent))
            self.statusBar().showMessage(tr('Gespeichert: {path} ({w}×{h} Pixel)', path=path, w=img.width(), h=img.height()), 6000)
            return True
        QMessageBox.warning(self, tr('Speichern fehlgeschlagen'), f'{path}\n\n' + tr('Die Datei ließ sich nicht schreiben.'))
        return False

    def tab_views(self, tab: str) -> list[BitmapView]:
        """Alle Bilder eines Reiters in Tabellenreihenfolge (Zeile für Zeile, Spalte für Spalte)."""
        table = {'menus': self.menus_table, 'dialogs': self.dialogs_table, 'alerts': self.alerts_table,
                 'images': self.table, 'cursors': self.cursors_table}.get(tab)
        views: list[BitmapView] = []
        if table is None:
            return views
        for row in range(table.rowCount()):
            for col in range(table.columnCount()):
                cell = table.cellWidget(row, col)
                if cell is not None:
                    views.extend(cell.findChildren(BitmapView))
        return views

    def export_all(self):
        """Alle Bilder des gewählten Reiters als PNG in ein Verzeichnis speichern."""
        tab = self.current_tab
        views = self.tab_views(tab)
        title = tr(TAB_TITLES[tab])
        if not views:
            QMessageBox.information(self, tr('Alle exportieren'), tr('Der Reiter „{title}“ enthält keine Bilder.', title=title))
            return
        box = QMessageBox(self)
        box.setWindowTitle(tr('Alle exportieren'))
        box.setText(tr('{what} aus dem Reiter „{title}“ als PNG speichern.', what=plural(len(views), 'Bild', 'Bilder'), title=title))
        box.setInformativeText(tr('Originalgröße: ein Pixel je Bildschirmpixel, durchsichtig, wo nichts gezeichnet ist.\n'
                                  'Wie angezeigt: mit Zoom, Pixelform, Hintergrund und Hotspot.'))
        subdir = f'{self.rsc_path.stem}_{title}'
        new_dir = QCheckBox(tr('In neues Unterverzeichnis „{name}“ speichern', name=subdir))
        new_dir.setToolTip(tr('Im gewählten Verzeichnis einen neuen Ordner anlegen; gibt es den Namen\n'
                              'schon, wird der nächste freie genommen (…_2, …_3).'))
        new_dir.setChecked(self.settings.value('exportNewDir', True, type=bool))
        box.setCheckBox(new_dir)
        original = box.addButton(tr('Originalgröße'), QMessageBox.ButtonRole.AcceptRole)
        shown = box.addButton(tr('Wie angezeigt'), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        if box.clickedButton() not in (original, shown):
            return
        as_shown = box.clickedButton() is shown
        self.settings.setValue('exportNewDir', new_dir.isChecked())
        start = self.settings.value('exportDir') or str(self.rsc_path.parent)
        caption = (tr('Verzeichnis, in dem „{name}“ angelegt wird', name=subdir) if new_dir.isChecked()
                   else tr('Verzeichnis für die PNG-Dateien'))
        folder = QFileDialog.getExistingDirectory(self, caption, start)
        if not folder:
            return
        target = Path(folder)
        if new_dir.isChecked():
            target = self.free_dir(target, subdir)
            try:
                target.mkdir()
            except OSError as e:
                QMessageBox.warning(self, tr('Alle exportieren'), f'{target}\n\n' + tr('Verzeichnis ließ sich nicht anlegen: {e}', e=e))
                return
        self.export_views(views, target, as_shown, ask=True)
        self.settings.setValue('exportDir', folder)       # Elternverzeichnis vorschlagen, nicht den neuen Ordner

    @staticmethod
    def free_dir(parent: Path, name: str) -> Path:
        """Erster freier Name: name, name_2, name_3 …"""
        name = re.sub(r'[^\w.-]', '', re.sub(r'\s+', '-', name)) or 'export'
        candidate, n = parent / name, 1
        while candidate.exists():
            n += 1
            candidate = parent / f'{name}_{n}'
        return candidate

    def export_views(self, views: list[BitmapView], folder: Path, as_shown: bool, ask: bool = False) -> int:
        """Bilder als PNG nach `folder` schreiben; liefert die Anzahl geschriebener Dateien."""
        names: list[str] = []
        used: dict[str, int] = {}
        for v in views:                                   # gleiche Namen durchnummerieren
            name = self.export_name(v, as_shown)
            n = used.get(name, 0) + 1
            used[name] = n
            names.append(name if n == 1 else name.replace('.png', f'_{n}.png'))
        existing = [n for n in names if (folder / n).exists()]
        if ask and existing:
            answer = QMessageBox.question(
                self, tr('Dateien überschreiben?'),
                tr('{what} gibt es in {folder} schon, z. B. {example}.\n\nÜberschreiben?',
                   what=plural(len(existing), 'Datei|1', 'Dateien'), folder=folder, example=existing[0]))
            if answer != QMessageBox.StandardButton.Yes:
                return 0
        progress = QProgressDialog(tr('PNG-Dateien werden gespeichert …'), tr('Abbrechen'), 0, len(views), self)
        progress.setWindowTitle(tr('Alle exportieren'))
        progress.setMinimumDuration(500)
        written = 0
        failed: list[str] = []
        for i, (view, name) in enumerate(zip(views, names)):
            progress.setValue(i)
            if progress.wasCanceled():
                break
            img = self.export_image(view, as_shown)
            if img is None or not img.save(str(folder / name), 'PNG'):
                failed.append(name)
            else:
                written += 1
        progress.setValue(len(views))
        self.settings.setValue('exportDir', str(folder))
        message = tr('{what} gespeichert in {folder}', what=plural(written, 'PNG-Datei', 'PNG-Dateien'), folder=folder)
        self.statusBar().showMessage(message, 8000)          # Erfolg nur in der Statuszeile
        if ask and failed:
            QMessageBox.warning(self, tr('Alle exportieren'), f'{message}.\n\n'
                                + tr('Nicht geschrieben: {files}', files=', '.join(failed[:10])) + (' …' if len(failed) > 10 else ''))
        return written

    def copy_image(self, view: BitmapView, as_shown: bool):
        img = self.export_image(view, as_shown)
        if img is not None:
            QApplication.clipboard().setImage(img)
            self.statusBar().showMessage(tr('In die Zwischenablage kopiert ({w}×{h} Pixel)', w=img.width(), h=img.height()), 4000)

    # ------------------------------------------------------------------ Einstellungen

    def tab_changed(self, _index: int):
        tab = self.current_tab
        self.settings.setValue('tab', tab)
        self.act_export_all.setEnabled(self.resource is not None and tab in EXPORT_TABS)
        self.zoom_box.setEnabled(tab in self.zooms)
        if tab in self.zooms:
            self.zoom_box.blockSignals(True)
            self.zoom_box.setValue(self.zooms[tab])
            self.zoom_box.blockSignals(False)

    def set_zoom(self, value: int):
        tab = self.current_tab
        if tab not in self.zooms:
            return
        self.zooms[tab] = value
        self.settings.setValue(f'zoom/{tab}', value)
        self.rebuild(tab)

    def set_palette(self, index: int):
        self.palette_key = self.palette_box.itemData(index)
        self.settings.setValue('palette', self.palette_key)
        self._fill_color_box()                 # Farbmuster in der neuen Palette
        self.rebuild()

    def set_background(self, index: int):
        self.background = self.bg_box.itemData(index)
        self.settings.setValue('background', self.background)
        for act in self.raster_actions:
            act.setVisible(self.background == 'desktop')
        self._repaint_views()

    def set_raster_pattern(self, index: int):
        self.raster_pattern = self.pattern_box.itemData(index)
        self.settings.setValue('rasterPattern', self.raster_pattern)
        self._repaint_views()

    def set_raster_color(self, index: int):
        self.raster_color = self.color_box.itemData(index)
        self.settings.setValue('rasterColor', self.raster_color)
        self._repaint_views()

    def _repaint_views(self):
        for t in (self.table, self.menus_table, self.dialogs_table, self.alerts_table, self.cursors_table):
            t.viewport().update()

    def set_screen(self, index: int):
        self.screen_key = self.screen_box.itemData(index)
        self.settings.setValue('screen', self.screen_key)
        self.rebuild('alerts', 'trees', 'menus', 'dialogs', 'cursors')

    def set_dialog_planes(self, index: int):
        self.dialog_planes = DIALOG_PLANES[index]
        self.settings.setValue('dialogPlanes', self.dialog_planes)
        for box in self.depth_boxes:           # alle Auswahlfelder gleich halten
            box.blockSignals(True)
            box.setCurrentIndex(index)
            box.blockSignals(False)
        self.rebuild('menus', 'dialogs', 'alerts')

    def set_show_hotspot(self, on: bool):
        self.show_hotspot = on
        self.settings.setValue('showHotspot', on)
        self._repaint_views()

    def set_desk_fixup(self, on: bool):
        self.desk_fixup = on
        self.settings.setValue('deskFixup', on)
        self.rebuild('menus')

    def set_threed(self, on: bool):
        self.threed = on
        self.settings.setValue('threed', on)
        self.rebuild('alerts', 'menus', 'dialogs')

    def set_selected(self, on: bool):
        self.selected = on
        self.rebuild('images')

    def set_draw_char(self, on: bool):
        self.draw_char = on
        self.settings.setValue('drawChar', on)
        self.rebuild('images')

    def set_split(self, on: bool):
        self.split = on
        self.settings.setValue('split', on)
        self.rebuild('images')

    # ------------------------------------------------------------------ Ereignisse

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.load(paths)

    def closeEvent(self, event):
        self.settings.setValue('geometry', self.saveGeometry())
        super().closeEvent(event)


def take_language(argv: list[str]) -> list[str]:
    """--lang de|en bzw. --lang=de|en aus der Befehlszeile nehmen und einstellen."""
    out, i = [argv[0]], 1
    while i < len(argv):
        a = argv[i]
        if a == '--lang' and i + 1 < len(argv):
            i18n.set_language(argv[i + 1])
            i += 2
            continue
        if a.startswith('--lang='):
            i18n.set_language(a.split('=', 1)[1])
        else:
            out.append(a)
        i += 1
    return out


def main() -> int:
    argv = take_language(sys.argv)
    app = QApplication(argv)
    app.setApplicationName(tr(APP_NAME))
    # Qts eigene Texte (Standardknöpfe, Dateidialog) in der gewählten Sprache
    qt_translator = QTranslator(app)
    if qt_translator.load(f'qtbase_{i18n.LANG}', QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(qt_translator)
    # Ohne Desktop-Dateinamen kann KDE die Dateioperationen des Dateidialogs nicht bei seiner
    # Fortschrittsanzeige anmelden und meldet das auf der Konsole (kf.jobwidgets).
    app.setDesktopFileName('gem-resource-viewer')
    app.setWindowIcon(QIcon(str(Path(__file__).with_name('gem-resource-viewer.svg'))))
    viewer = Viewer()
    viewer.show()
    args = argv[1:]
    if args:
        viewer.load(args)
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())

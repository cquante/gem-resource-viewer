#!/usr/bin/env python3
"""
GEM-RSC-Anzeiger

Zeigt alle Bilder einer GEM-Resource-Datei: senkrecht nach Bäumen gruppiert
in Objektreihenfolge, waagerecht nach Anzahl der Bitebenen.

Aufruf:  python3 viewer.py [DATEI.RSC] [DATEI.DEF]

Eine gleichnamige DEF-Datei neben der RSC wird automatisch mitgeladen.
Dateien lassen sich auch per Drag & Drop ins Fenster ziehen.
"""

from __future__ import annotations

import sys
from array import array
from pathlib import Path

from PyQt6.QtCore import QSettings, Qt
from PyQt6.QtGui import QAction, QColor, QFont, QImage, QKeySequence, QPainter, QPalette, QPixmap
from PyQt6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QFileDialog, QGridLayout, QLabel,
    QMainWindow, QMessageBox, QSpinBox, QStackedWidget, QStyle, QTableWidget, QTableWidgetItem,
    QToolBar, QVBoxLayout, QWidget,
)

import render
import rsc
from palettes import PALETTES

APP_NAME = 'GEM-RSC-Anzeiger'

BACKGROUNDS = {
    'checker': 'Schachbrett',
    'white': 'Weiß',
    'gray': 'Grau',
    'black': 'Schwarz',
    'desktop': 'Desktop (Grün)',
}

SPLIT_PER_ROW = 5          # Teilbilder pro Zeile in der zerlegten Ansicht


def plane_label(p: int) -> str:
    if p == 1:
        return '1 Ebene\n2 Farben'
    return f'{p} Ebenen\n{1 << p} Farben' if p <= 8 else f'{p} Ebenen'


def num(n: int) -> str:
    return f'{n:,}'.replace(',', '.')


def plural(n: int, one: str, many: str) -> str:
    return f'{n} {one if n == 1 else many}'


def to_qimage(r: render.Rendered) -> QImage:
    # Format_ARGB32 = 32-Bit-Werte 0xAARRGGBB in Maschinen-Bytereihenfolge, wie array('I')
    buf = array('I', (0 if c is None else 0xFF000000 | c for c in r.colors))
    return QImage(buf.tobytes(), r.w, r.h, r.w * 4, QImage.Format.Format_ARGB32).copy()


class BitmapView(QWidget):
    """Ein Bild in Pixelgröße × Zoom; zeigt beim Überfahren den Pixelwert in der Statuszeile."""

    def __init__(self, rendered: render.Rendered, zoom: int, viewer: Viewer, context: str,
                 with_background: bool = True):
        super().__init__()
        self.r = rendered
        self.zoom = zoom
        self.viewer = viewer
        self.context = context
        self.with_background = with_background
        self.image = to_qimage(rendered)
        self.setFixedSize(rendered.w * zoom, rendered.h * zoom)
        self.setMouseTracking(True)

    def paintEvent(self, event):
        p = QPainter(self)
        if self.with_background:
            self.viewer.paint_background(p, self.rect())
        p.drawImage(self.rect(), self.image)      # ohne Glättung: harte Pixelkanten

    def mouseMoveEvent(self, event):
        x = int(event.position().x()) // self.zoom
        y = int(event.position().y()) // self.zoom
        if 0 <= x < self.r.w and 0 <= y < self.r.h:
            self.viewer.show_status(f'{self.context} · x {x}, y {y} · {self.r.describe(x, y)}')

    def leaveEvent(self, event):
        self.viewer.show_status('')


class Cell(QWidget):
    """Tabellenzelle: ein Bild in einer Ebenenzahl, optional mit seinen Einzelebenen."""

    def __init__(self, viewer: Viewer, item: rsc.Item, planes: int, context: str):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(4)

        r = render.render(item, planes, viewer.pal, viewer.selected, viewer.draw_char)
        if r is None:
            lay.addWidget(QLabel(f'{planes} Ebenen:\nnicht darstellbar'))
        else:
            lay.addWidget(BitmapView(r, viewer.zoom, viewer, context),
                          alignment=Qt.AlignmentFlag.AlignLeft)

        if viewer.split:
            grid = QGridLayout()
            grid.setSpacing(6)
            zoom = max(1, viewer.zoom // 2)
            small = QFont(self.font())
            small.setPointSizeF(small.pointSizeF() * 0.85)
            for i, (label, bm) in enumerate(render.planes_of(item, planes, viewer.selected)):
                tile = QWidget()
                tl = QVBoxLayout(tile)
                tl.setContentsMargins(0, 0, 0, 0)
                tl.setSpacing(1)
                tl.addWidget(BitmapView(render.render_bits(bm, label), zoom, viewer,
                                        context, with_background=False))
                text = QLabel(label)
                text.setFont(small)
                tl.addWidget(text, alignment=Qt.AlignmentFlag.AlignHCenter)
                row, col = divmod(i, SPLIT_PER_ROW)
                grid.addWidget(tile, row, col, alignment=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
            grid.setColumnStretch(SPLIT_PER_ROW, 1)   # Restbreite rechts sammeln
            lay.addLayout(grid)
        lay.addStretch(1)                      # Inhalt oben halten, wenn die Zeile höher ist


class Viewer(QMainWindow):

    def __init__(self):
        super().__init__()
        self.settings = QSettings('gem-resource-viewer', 'viewer')
        s = self.settings
        self.zoom = max(1, min(12, int(s.value('zoom', 3))))
        self.palette_key = s.value('palette', 'falcon')
        if self.palette_key not in PALETTES:
            self.palette_key = 'falcon'
        self.background = s.value('background', 'checker')
        if self.background not in BACKGROUNDS:
            self.background = 'checker'
        self.selected = False
        self.split = s.value('split', False, type=bool)
        self.draw_char = s.value('drawChar', True, type=bool)

        self.resource: rsc.Resource | None = None
        self.rsc_path: Path | None = None
        self.def_path: Path | None = None
        self.names: rsc.DefNames | None = None
        self.def_warning: str | None = None

        self._checker = self._make_checker()
        self.setWindowTitle(APP_NAME)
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

    def _build_ui(self):
        tb = QToolBar('Werkzeuge')
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.addToolBar(tb)

        style = self.style()
        act_open = QAction(style.standardIcon(QStyle.StandardPixmap.SP_DialogOpenButton), 'Öffnen…', self)
        act_open.setShortcut(QKeySequence.StandardKey.Open)
        act_open.triggered.connect(self.open_dialog)
        self.act_reload = QAction(style.standardIcon(QStyle.StandardPixmap.SP_BrowserReload), 'Neu laden', self)
        self.act_reload.setShortcut(QKeySequence.StandardKey.Refresh)
        self.act_reload.triggered.connect(self.reload)
        self.act_reload.setEnabled(False)
        tb.addAction(act_open)
        tb.addAction(self.act_reload)
        tb.addSeparator()

        tb.addWidget(QLabel(' Zoom '))
        self.zoom_box = QSpinBox()
        self.zoom_box.setRange(1, 12)
        self.zoom_box.setSuffix('×')
        self.zoom_box.setValue(self.zoom)
        self.zoom_box.valueChanged.connect(self.set_zoom)
        tb.addWidget(self.zoom_box)
        for key, delta in ((QKeySequence.StandardKey.ZoomIn, 1), (QKeySequence.StandardKey.ZoomOut, -1)):
            act = QAction(self)
            act.setShortcut(key)
            act.triggered.connect(lambda _=False, d=delta: self.zoom_box.setValue(self.zoom + d))
            self.addAction(act)

        tb.addWidget(QLabel('  Palette '))
        self.palette_box = QComboBox()
        for key, (name, _) in PALETTES.items():
            self.palette_box.addItem(name, key)
        self.palette_box.setCurrentIndex(list(PALETTES).index(self.palette_key))
        self.palette_box.currentIndexChanged.connect(self.set_palette)
        tb.addWidget(self.palette_box)

        tb.addWidget(QLabel('  Hintergrund '))
        self.bg_box = QComboBox()
        for key, name in BACKGROUNDS.items():
            self.bg_box.addItem(name, key)
        self.bg_box.setCurrentIndex(list(BACKGROUNDS).index(self.background))
        self.bg_box.currentIndexChanged.connect(self.set_background)
        tb.addWidget(self.bg_box)
        tb.addSeparator()

        self.sel_box = QCheckBox('Ausgewählt')
        self.sel_box.setToolTip('Bilder im Zustand SELECTED zeigen, wie das AES sie zeichnet')
        self.sel_box.toggled.connect(self.set_selected)
        tb.addWidget(self.sel_box)
        self.char_box = QCheckBox('Laufwerksbuchstaben')
        self.char_box.setToolTip('Das Icon-Zeichen (ib_char) wie der Desktop mit der 6×6-Systemschrift einzeichnen')
        self.char_box.setChecked(self.draw_char)
        self.char_box.toggled.connect(self.set_draw_char)
        tb.addWidget(self.char_box)
        self.split_box = QCheckBox('Bitebenen einzeln')
        self.split_box.setToolTip('Unter jedem Bild seine einzelnen Bitebenen und die Maske zeigen')
        self.split_box.setChecked(self.split)
        self.split_box.toggled.connect(self.set_split)
        tb.addWidget(self.split_box)

        self.info = QLabel()
        self.info.setTextFormat(Qt.TextFormat.RichText)
        self.info.setWordWrap(True)
        self.info.setContentsMargins(8, 6, 8, 6)
        self.info.linkActivated.connect(self.show_warnings)

        t = self.table = QTableWidget()
        t.verticalHeader().setVisible(False)
        t.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        t.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        t.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        t.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        t.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        t.horizontalHeader().setStretchLastSection(True)

        empty = QLabel('RSC-Datei hierher ziehen oder mit Strg+O öffnen\n\n'
                       'Eine gleichnamige DEF-Datei wird mitgeladen; dann erscheinen die Namen.')
        empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty.setEnabled(False)

        self.stack = QStackedWidget()
        self.stack.addWidget(empty)
        self.stack.addWidget(t)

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
    def _make_checker() -> QPixmap:
        tile = QPixmap(16, 16)
        tile.fill(QColor('#ffffff'))
        p = QPainter(tile)
        p.fillRect(0, 0, 8, 8, QColor('#cccccc'))
        p.fillRect(8, 8, 8, 8, QColor('#cccccc'))
        p.end()
        return tile

    def paint_background(self, p: QPainter, rect):
        bg = self.background
        if bg == 'checker':
            p.drawTiledPixmap(rect, self._checker)
        elif bg == 'desktop':
            p.fillRect(rect, QColor(render.pen_rgb(self.pal, 3)))    # VDI GREEN
        else:
            p.fillRect(rect, QColor({'white': '#ffffff', 'gray': '#808080', 'black': '#000000'}[bg]))

    def show_status(self, text: str):
        self.statusBar().showMessage(text)

    # ------------------------------------------------------------------ Laden

    def open_dialog(self):
        start = self.settings.value('lastDir', str(Path.home()))
        paths, _ = QFileDialog.getOpenFileNames(
            self, 'Resource-Datei öffnen', start,
            'GEM-Resource (*.rsc *.RSC *.def *.DEF);;Alle Dateien (*)')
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
            or next((p for p in paths if suffix(p) != '.def'), None)
        def_path = next((p for p in paths if suffix(p) == '.def'), None)

        if rsc_path:
            try:
                res = rsc.parse_file(rsc_path)
            except (rsc.RscError, OSError) as e:
                QMessageBox.warning(self, 'Datei kann nicht gelesen werden', f'{rsc_path}\n\n{e}')
                return
            self.resource, self.rsc_path = res, Path(rsc_path)
            self.names = self.def_path = self.def_warning = None
            if def_path is None:
                def_path = rsc.find_def(rsc_path)
            self.settings.setValue('lastDir', str(Path(rsc_path).parent))

        if def_path and self.resource:
            try:
                self.names = rsc.parse_def(Path(def_path).read_bytes())
                self.def_path, self.def_warning = Path(def_path), None
            except (rsc.RscError, OSError) as e:
                self.names, self.def_warning = None, f'{Path(def_path).name}: {e}'

        self.rebuild(keep_position)

    # ------------------------------------------------------------------ Darstellung

    def rebuild(self, keep_position: bool = True):
        t = self.table
        res = self.resource
        self.act_reload.setEnabled(res is not None)
        if res is None:
            self.stack.setCurrentIndex(0)
            self.info.hide()
            return

        scroll = t.verticalScrollBar().value() if keep_position else 0
        self.setUpdatesEnabled(False)
        try:
            self._fill_table(res)
        finally:
            self.setUpdatesEnabled(True)
        t.verticalScrollBar().setValue(scroll)

        self.setWindowTitle(f'{self.rsc_path.name} – {APP_NAME}')
        self.info.setText(self._summary(res))
        self.info.show()
        self.stack.setCurrentIndex(1)

    def _fill_table(self, res: rsc.Resource):
        t = self.table
        t.clearSpans()
        t.clear()
        t.setRowCount(0)
        cols = res.planes
        ncols = 1 + len(cols)
        t.setColumnCount(ncols)
        t.setHorizontalHeaderLabels(['Objekt'] + [plane_label(p) for p in cols])

        rows: list[tuple] = []
        for g in res.groups:
            rows.append(('group', g))
            if g.error:
                rows.append(('note', f'Fehler: {g.error}'))
            elif not g.items:
                rows.append(('note', 'keine Bilder'))
            rows.extend(('item', g, it) for it in g.items)
        t.setRowCount(len(rows))

        pal = self.palette()
        group_bg = pal.color(QPalette.ColorRole.Button)
        muted = pal.color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text)
        bold = QFont(t.font())
        bold.setBold(True)
        italic = QFont(t.font())
        italic.setItalic(True)
        top_left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop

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
            info.setTextAlignment(top_left)
            t.setItem(row, 0, info)
            context = f'{g.title} · {it.label}'
            for c, planes in enumerate(cols, 1):
                if planes in it.variants:
                    t.setCellWidget(row, c, Cell(self, it, planes, f'{context} · {plural(planes, "Ebene", "Ebenen")}'))
                else:
                    dash = QTableWidgetItem('—')
                    dash.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    dash.setToolTip(f'keine Variante mit {plural(planes, "Ebene", "Ebenen")}')
                    t.setItem(row, c, dash)

        t.resizeColumnsToContents()
        t.resizeRowsToContents()
        header = t.horizontalHeader()           # letzte Spalte wieder bis zum Rand ziehen
        header.setStretchLastSection(False)
        header.setStretchLastSection(True)

    def _group_title(self, g: rsc.Group) -> str:
        title = g.title
        if g.kind == 'tree' and self.names and g.index in self.names.trees:
            title += f' · {self.names.trees[g.index]}'
        count = plural(len(g.items), 'Bild', 'Bilder')
        if g.kind == 'tree' and not g.error:
            return f'{title}  —  {count}, {plural(g.object_count, "Objekt", "Objekte")}'
        return f'{title}  —  {count}'

    def _item_info(self, it: rsc.Item) -> str:
        lines = [f'{it.label} · {it.obj_type}']
        if self.names and it.tree is not None:
            name = self.names.objects.get((it.tree, it.obj))
            if name:
                lines.append(name)
        if it.kind == 'error':
            lines.append(f'Fehler: {it.error}')
            return '\n'.join(lines)
        if it.text:
            lines.append(f'„{it.text}“')
        size = f'{it.w}×{it.h}'
        if it.kind == 'image':
            size += f' · Farbe {render.pen_name(it.color)}'
        if it.char:
            size += f' · Zeichen „{rsc.atari_chr(it.char)}“ ({it.xchar}, {it.ychar})'
        lines.append(size)
        if it.kind != 'image' and (it.fg, it.bg) != (1, 0):
            lines.append(f'Vordergrund {it.fg}, Hintergrund {it.bg}')
        if any(v.sel_data is not None for v in it.variants.values()):
            lines.append('mit eigener Ausgewählt-Darstellung')
        return '\n'.join(lines)

    def _summary(self, res: rsc.Resource) -> str:
        items = [it for g in res.groups for it in g.items]
        kinds = {k: sum(1 for it in items if it.kind == k) for k in ('cicon', 'icon', 'image')}
        detail = ', '.join(plural(n, one, many) for n, one, many in (
            (kinds['cicon'], 'Farb-Icon', 'Farb-Icons'), (kinds['icon'], 'Icon', 'Icons'),
            (kinds['image'], 'Bitmap', 'Bitmaps')) if n)
        parts = [
            f'<b>{self.rsc_path.name}</b>',
            f'{num(res.file_size)} Byte',
            res.endian,
            'erweitertes Format (Farb-Icons)' if res.extended else 'Standardformat',
            plural(res.header['ntree'], 'Baum', 'Bäume'),
            plural(res.object_count, 'Objekt', 'Objekte'),
            plural(len(items), 'Bild', 'Bilder') + (f' ({detail})' if detail else ''),
            'Ebenen: ' + ', '.join(map(str, res.planes)),
        ]
        if self.def_path and self.names:
            parts.append(f'Namen aus {self.def_path.name}')
        warnings = self._warnings()
        if warnings:
            parts.append(f'<a href="warnings">⚠ {plural(len(warnings), "Warnung", "Warnungen")}</a>')
        return ' · '.join(parts)

    def _warnings(self) -> list[str]:
        w = list(self.resource.warnings) if self.resource else []
        if self.def_warning:
            w.append(self.def_warning)
        return w

    def show_warnings(self, _link: str = ''):
        QMessageBox.information(self, 'Warnungen', '\n'.join(self._warnings()))

    # ------------------------------------------------------------------ Einstellungen

    def set_zoom(self, value: int):
        self.zoom = value
        self.settings.setValue('zoom', value)
        self.rebuild()

    def set_palette(self, index: int):
        self.palette_key = self.palette_box.itemData(index)
        self.settings.setValue('palette', self.palette_key)
        self.rebuild()

    def set_background(self, index: int):
        self.background = self.bg_box.itemData(index)
        self.settings.setValue('background', self.background)
        self.table.viewport().update()

    def set_selected(self, on: bool):
        self.selected = on
        self.rebuild()

    def set_draw_char(self, on: bool):
        self.draw_char = on
        self.settings.setValue('drawChar', on)
        self.rebuild()

    def set_split(self, on: bool):
        self.split = on
        self.settings.setValue('split', on)
        self.rebuild()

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


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    viewer = Viewer()
    viewer.show()
    args = app.arguments()[1:]
    if args:
        viewer.load(args)
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())

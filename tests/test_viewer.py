# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Christian Quante
"""Oberfläche (viewer.py) im Offscreen-Modus: Laden, Reiter, Namen, Export, Einstellungen."""

import os
import tempfile
import unittest
from pathlib import Path

import common
import rscbuild
import test_names

try:
    from PyQt6.QtGui import QImage
    from PyQt6.QtWidgets import QApplication
    import viewer
except ImportError:                       # ohne PyQt6 nur die übrigen Tests
    viewer = None

APP = None


def app():
    global APP
    if APP is None:
        APP = QApplication.instance() or QApplication(['test'])
    return APP


@unittest.skipIf(viewer is None, 'PyQt6 fehlt')
class ViewerTest(unittest.TestCase):
    def setUp(self):
        app()
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.rsc = self.dir / 'TEST.RSC'
        self.rsc.write_bytes(common.sample_bytes())
        (self.dir / 'test.def').write_bytes(test_names.def_bytes())
        self.w = viewer.Viewer()
        self.w.resize(1100, 800)
        self.w.show()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()
        app().processEvents()
        self.tmp.cleanup()

    def tab(self, key: str):
        self.w.tabs.setCurrentIndex(viewer.TABS.index(key))
        app().processEvents()

    def test_einstellungen_nicht_im_echten_profil(self):
        self.assertTrue(self.w.settings.fileName().startswith(common.SETTINGS_DIR))

    def test_laden_reiter_und_namen(self):
        self.w.load([str(self.rsc)])
        self.assertEqual(viewer.TABS[0], 'file')
        texts = [self.w.tabs.tabText(i) for i in range(self.w.tabs.count())]
        self.assertEqual(texts, ['Datei', 'Bäume (2)', 'Menüs (1)', 'Dialoge (1)', 'Alerts (1)',
                                 'Strings (1)', 'Bilder (4)', 'Mauszeiger (0)'])
        self.assertIn('Namen aus test.def', self.w.info.text())
        self.assertIn('DIALOG', self.w.dialogs_table.item(0, 0).text())
        self.assertIn('MENU', self.w.menus_table.item(0, 0).text())
        for key in viewer.TABS:
            self.tab(key)

    def test_reiter_datei(self):
        self.w.load([str(self.rsc)])
        self.tab('file')
        fm = self.w.file_map
        self.assertEqual(self.w.map_table.rowCount(), len(fm.regions))
        self.assertEqual(self.w.header_table.rowCount(), len(fm.header) + len(fm.extension))

    def test_alerts_getrennt_von_strings(self):
        self.w.load([str(self.rsc)])
        a, s = self.w.alerts_table, self.w.strings_table
        self.assertEqual((a.rowCount(), s.rowCount()), (1, 1))
        self.assertTrue(a.item(0, 1).text().startswith('[1][Achtung:'))
        self.assertEqual(s.item(0, 1).text(), 'freier String')
        self.assertTrue(s.item(0, 0).text().startswith('1'))        # Nummer aus der Datei, nicht die Zeile
        self.assertEqual(len(self.w.tab_views('alerts')), 1)
        self.assertEqual(self.w.tab_views('strings'), [])

    def test_farbtiefe_der_alerts(self):
        self.w.load([str(self.rsc)])
        alert = self.w.depth_boxes[2]
        before = self.w.dialog_planes
        try:
            seen = {}
            for i, planes in enumerate(viewer.DIALOG_PLANES):
                alert.setCurrentIndex(i)
                self.assertEqual([b.currentIndex() for b in self.w.depth_boxes], [i] * 3)
                view = self.w.tab_views('alerts')[0]
                self.assertEqual(view.bg_planes, planes)
                self.assertIn(viewer.plane_label(planes).split('\n')[1],
                              self.w.alerts_table.horizontalHeaderItem(2).text())
                seen[planes] = bytes(view.r.indexed[0]), tuple(view.r.indexed[2])
                colors = {view.r.indexed[2][i] for i in view.r.indexed[0]}
                self.assertEqual(len(colors) > 2, planes >= 4)      # grau (LWHITE) erst ab 16 Farben
            self.w.depth_boxes[0].setCurrentIndex(0)                # Wahl im Reiter „Menüs“ gilt auch hier
            self.assertEqual(alert.currentIndex(), 0)
            view = self.w.tab_views('alerts')[0]
            self.assertEqual((bytes(view.r.indexed[0]), tuple(view.r.indexed[2])), seen[1])
        finally:
            alert.setCurrentIndex(viewer.DIALOG_PLANES.index(before))

    def test_alerts_oder_strings_fehlen(self):
        for frstr, alert_note, string_note in (
                ([], 'keine Alerts', 'keine freien Strings'),
                ([b'nur Text'], 'keine Alerts', None),
                ([b'[1][x][OK]'], None, 'Reiter „Alerts“')):
            b = rscbuild.sample()
            b.frstr = frstr
            f = self.dir / 'LEER.RSC'
            f.write_bytes(b.build())
            self.w.load([str(f)])
            for table, note in ((self.w.alerts_table, alert_note), (self.w.strings_table, string_note)):
                self.assertEqual(table.rowCount(), 1)
                if note:
                    self.assertIn(note, table.item(0, 0).text())

    def test_zoom_der_alerts_aus_alter_einstellung(self):
        self.w.settings.setValue('zoom/strings', 3)
        try:
            w = viewer.Viewer()
            self.assertEqual(w.zooms['alerts'], 3)
            w.deleteLater()
        finally:
            self.w.settings.remove('zoom/strings')

    def test_desk_menue_schalter(self):
        self.w.load([str(self.rsc)])
        self.w.desk_box.setChecked(True)
        self.assertIn('Desk-Menü ohne Accessories', self.w.menus_table.item(0, 0).text())
        self.w.desk_box.setChecked(False)
        self.assertNotIn('Desk-Menü ohne Accessories', self.w.menus_table.item(0, 0).text())

    def test_alle_bilder_exportieren(self):
        self.w.load([str(self.rsc)])
        for key in viewer.EXPORT_TABS:
            self.tab(key)
            views = self.w.tab_views(key)
            for as_shown in (False, True):
                out = self.dir / f'{key}-{as_shown}'
                out.mkdir()
                self.assertEqual(self.w.export_views(views, out, as_shown), len(views), key)
                files = list(out.glob('*.png'))
                self.assertEqual(len(files), len(views))
                for f in files:
                    self.assertFalse(QImage(str(f)).isNull(), f)

    def test_export_originalgroesse_pixelgenau(self):
        self.w.load([str(self.rsc)])
        self.tab('images')
        v = self.w.tab_views('images')[0]
        img = self.w.export_image(v, False)
        self.assertEqual((img.width(), img.height()), (v.r.w, v.r.h))

    def test_neues_unterverzeichnis(self):
        self.assertEqual(self.w.free_dir(self.dir, 'x y').name, 'x-y')
        (self.dir / 'x-y').mkdir()
        self.assertEqual(self.w.free_dir(self.dir, 'x y').name, 'x-y_2')

    def test_mauszeiger(self):
        cur = self.dir / 'EMUCURS.RSC'
        cur.write_bytes(rscbuild.cursors().build())
        self.w.load([str(cur)])
        self.assertEqual(self.w.tabs.tabText(viewer.TABS.index('cursors')), 'Mauszeiger (8)')
        self.assertTrue(self.w.load_label.text().startswith('✓'))
        self.tab('cursors')
        self.assertEqual(len(self.w.tab_views('cursors')), 24)       # je Zeiger: Bild, Maske, Daten


if __name__ == '__main__':
    unittest.main()

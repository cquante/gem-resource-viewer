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
        self.assertEqual(texts, ['Datei', 'Bäume (2)', 'Menüs (1)', 'Dialoge (1)', 'Strings (2)',
                                 'Bilder (4)', 'Mauszeiger (0)'])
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

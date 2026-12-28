# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Christian Quante
"""Übersetzung: jeder Text im Quelltext hat eine englische Fassung mit denselben Platzhaltern."""

import ast
import string
import unittest

import common
import i18n
import rscbuild
from lang_en import EN


def source_keys() -> dict[str, str]:
    """Texte aus tr('…'), N_('…') und plural(n, '…', '…') in src/, mit Fundstelle."""
    out = {}
    for f in sorted((common.ROOT / 'src').glob('*.py')):
        for node in ast.walk(ast.parse(f.read_text())):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
                continue
            if node.func.id in ('tr', 'N_') and node.args:
                args = node.args[:1]
            elif node.func.id == 'plural' and len(node.args) >= 3:
                args = node.args[1:3]
            else:
                continue
            for a in args:
                if isinstance(a, ast.Constant) and isinstance(a.value, str):
                    out.setdefault(a.value, f'{f.name}:{node.lineno}')
    return out


def fields(s: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(s) if name}


class CatalogTest(unittest.TestCase):
    def test_alle_texte_uebersetzt(self):
        missing = [f'{k!r} ({where})' for k, where in source_keys().items() if k not in EN]
        self.assertEqual(missing, [], 'ohne englische Fassung')

    def test_platzhalter_gleich(self):
        wrong = [k for k, v in EN.items() if fields(k) != fields(v)]
        self.assertEqual(wrong, [])
        self.assertFalse([v for v in EN.values() if '|' in v])

    def test_umschalten(self):
        try:
            i18n.set_language('en')
            self.assertEqual(i18n.tr('Bilder|Reiter'), 'Images')
            self.assertEqual(i18n.plural(3, 'Bild', 'Bilder'), '3 images')
            self.assertEqual(i18n.plural(1, 'Zeichen|1', 'Zeichen|n'), '1 character')
            self.assertEqual(i18n.num(17902), '17,902')
            self.assertEqual(i18n.tr('Baum {n}', n=4), 'Tree 4')
            i18n.set_language('de')
            self.assertEqual(i18n.tr('Bilder|Reiter'), 'Bilder')
            self.assertEqual(i18n.plural(1, 'Zeichen|1', 'Zeichen|n'), '1 Zeichen')
            self.assertEqual(i18n.num(17902), '17.902')
        finally:
            i18n.set_language('de')


class EnglishViewerTest(unittest.TestCase):
    def test_oberflaeche_englisch(self):
        try:
            import test_viewer
            import viewer
        except ImportError:
            self.skipTest('PyQt6 fehlt')
        i18n.set_language('en')
        try:
            test_viewer.app()
            import tempfile
            from pathlib import Path
            with tempfile.TemporaryDirectory() as d:
                f = Path(d) / 'TEST.RSC'
                f.write_bytes(common.sample_bytes())
                w = viewer.Viewer()
                w.load([str(f)])
                texts = [w.tabs.tabText(i) for i in range(w.tabs.count())]
                self.assertEqual(texts, ['File', 'Trees (2)', 'Menus (1)', 'Dialogs (1)', 'Alerts (1)',
                                         'Strings (1)', 'Images (4)', 'Mouse cursors (0)'])
                self.assertIn('2 trees', w.info.text())
                self.assertIn('Tree 0', w.dialogs_table.item(0, 0).text())
                cur = Path(d) / 'EMUCURS.RSC'
                cur.write_bytes(rscbuild.cursors().build())
                w.load([str(cur)])
                self.assertTrue(w.load_label.text().startswith('✓ EmuTOS would load'))
                w.close()
        finally:
            i18n.set_language('de')


if __name__ == '__main__':
    unittest.main()

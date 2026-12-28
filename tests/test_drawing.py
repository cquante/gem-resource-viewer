# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Christian Quante
"""
Zeichnen: Dialoge, Menüs, Alerts, Icons und Mauszeiger der Beispiel-Resource.

Die Prüfsummen halten fest, was die Zeichenroutinen heute liefern; sie waren beim
Festhalten mit EmuTOS-Quelltext und rscview abgeglichen. Ändert sich das Zeichnen
gewollt, die neuen Werte mit  python3 tests/test_drawing.py --print  ausgeben und
in GOLDEN übernehmen.
"""

import hashlib
import sys
import unittest

import common
import alerts
import dialogs
import mforms
import objdraw
import render
import rsc
import rscbuild
from palettes import PALETTES

PAL = PALETTES['falcon'][1]
MODES = ('vga16', 'st-high', 'st-low')


def compute() -> dict[str, str]:
    r = rsc.parse(common.sample_bytes())
    out = {}
    for mk in MODES:
        mode = objdraw.SCREEN_MODES[mk]
        for threed in (True, False):
            style = '3d' if threed else 'flach'
            for t in r.trees:
                for fix in ((False, True) if t.index == 1 else (False,)):
                    lay = dialogs.layout(t, mode, None, desk_fixup=fix)
                    key = f'baum{t.index}/{mk}/{style}' + ('/desk' if fix else '')
                    out[key] = common.screen_hash(dialogs.draw(lay, mode, threed))
            _, ren = alerts.render(r.strings[0].raw, mode, PAL, threed)
            out[f'alert/{mk}/{style}'] = hashlib.md5(bytes(ren.indexed[0]) + bytes(ren.indexed[1])).hexdigest()
    items = {it.label: it for g in r.groups for it in g.items}
    for label in ('Obj 5', 'Obj 6'):
        for planes in sorted(items[label].variants):
            for sel in (False, True):
                ren = render.render(items[label], planes, PAL, sel, True)
                key = f'icon/{label}/{planes}/{"sel" if sel else "normal"}'
                out[key] = hashlib.md5(repr(ren.colors).encode()).hexdigest()
    return out


GOLDEN = {
    'baum0/vga16/3d': 'a24b8f77cfbbc0b10ff31ff326352830',
    'baum1/vga16/3d': '1540fb79a3a5da7e8f6f51da2be40082',
    'baum1/vga16/3d/desk': 'c73135df219adb0103458d62c89783df',
    'alert/vga16/3d': '9b2fd1ff266b926c545045dc51ef0fec',
    'baum0/vga16/flach': 'a24b8f77cfbbc0b10ff31ff326352830',
    'baum1/vga16/flach': 'be4ae7cb7c4450cc489acd5964564dd2',
    'baum1/vga16/flach/desk': 'c73135df219adb0103458d62c89783df',
    'alert/vga16/flach': 'd2e9c0eddfbf587661daee57fbe1e597',
    'baum0/st-high/3d': '3021140ca44e1ed3602858716219a7b1',
    'baum1/st-high/3d': '0b3a05934beea841b0a36d87ee075501',
    'baum1/st-high/3d/desk': 'fd13a8e9cb5c2e64fed26abcffa535dd',
    'alert/st-high/3d': '1c4be6384cc4c116b2534280f759a3cc',
    'baum0/st-high/flach': '3021140ca44e1ed3602858716219a7b1',
    'baum1/st-high/flach': '9fbe537e8aa1dd3da9a11891f5cdcff1',
    'baum1/st-high/flach/desk': 'fd13a8e9cb5c2e64fed26abcffa535dd',
    'alert/st-high/flach': 'e6c9ec12050b90d5e8768800c3126cfe',
    'baum0/st-low/3d': 'c0d739d640c32de984bf2e1ce6f548aa',
    'baum1/st-low/3d': '92dd20cad0c1329cd2200bbe4bbbd097',
    'baum1/st-low/3d/desk': 'bdbcf415af6dda132ceeec79f50cd9fe',
    'alert/st-low/3d': 'ca64a72dcf6f72e00aa86c0175b62057',
    'baum0/st-low/flach': 'c0d739d640c32de984bf2e1ce6f548aa',
    'baum1/st-low/flach': 'ea9534f317b8903c0010343fe6de15bd',
    'baum1/st-low/flach/desk': 'bdbcf415af6dda132ceeec79f50cd9fe',
    'alert/st-low/flach': '56aa78424bd937aa425f81470f9bf071',
    'icon/Obj 5/1/normal': 'd012a767c8463cfdaefd9af7414bcfe0',
    'icon/Obj 5/1/sel': '931c9383991f0017b9edff8c3f7a3a9a',
    'icon/Obj 6/1/normal': '146e7e3c97dd8a0f70b1b5dac586c971',
    'icon/Obj 6/1/sel': 'bb528d3ba3d937e3ffdc032cc82f0fb8',
    'icon/Obj 6/4/normal': '49cb517c7fc42befd81f2fd1b809bf8a',
    'icon/Obj 6/4/sel': 'f8c77369b7577a5faebb64fba050c3cd',
}


class GoldenTest(unittest.TestCase):
    def test_pruefsummen(self):
        now = compute()
        self.assertEqual(sorted(now), sorted(GOLDEN), 'andere Testfälle als festgehalten')
        changed = [k for k in GOLDEN if now[k] != GOLDEN[k]]
        self.assertEqual(changed, [], f'Zeichnung geändert: {changed}')


class MenuTest(unittest.TestCase):
    def setUp(self):
        self.r = rsc.parse(common.sample_bytes())
        self.mode = objdraw.SCREEN_MODES['vga16']

    def test_menue_erkannt_und_aufgefaechert(self):
        menu = self.r.trees[1]
        self.assertIsNotNone(dialogs.menu_parts(menu))
        self.assertIsNone(dialogs.menu_parts(self.r.trees[0]))
        lay = dialogs.layout(menu, self.mode)
        self.assertEqual(lay.menu, 2)
        # Leiste, dann je Menü Titel und Kasten; die Kästen überlappen sich nicht
        boxes = [(x, x + ob.w) for ob, x, y in lay.parts if ob.type == rscbuild.G_BOX][1:]
        self.assertEqual(len(boxes), 2)
        self.assertLessEqual(boxes[0][1], boxes[1][0])

    def test_desk_menue_ohne_accessories(self):
        lay = dialogs.layout(self.r.trees[1], self.mode, desk_fixup=True)
        self.assertTrue(lay.desk_fixup)
        desk = [ob for ob, x, y in lay.parts if ob.type == rscbuild.G_BOX][1]
        self.assertEqual(len(desk.children), 1)                 # nur „Info…“ (dabox+1)
        self.assertEqual(desk.h, self.mode.font.height)         # eine Zeile hoch

    def test_def_art_hat_vorrang(self):
        names = rsc.DefNames({}, {}, tree_types={1: rsc.DEF_DIALOG})
        self.assertFalse(dialogs.is_menu(self.r.trees[1], names))
        self.assertEqual(dialogs.layout(self.r.trees[1], self.mode, names).menu, 0)


class AlertTest(unittest.TestCase):
    def test_alert_zerlegen(self):
        a = alerts.parse(b'[3][Zeile 1|Zeile 2][Ja|Nein|Vielleicht]')
        self.assertEqual(a.icon, 3)
        self.assertEqual(a.lines, [b'Zeile 1', b'Zeile 2'])
        self.assertEqual(a.buttons, [b'Ja', b'Nein', b'Vielleicht'])
        self.assertTrue(alerts.is_alert(b'[1][x][OK]'))
        self.assertFalse(alerts.is_alert(b'kein Alert'))


class CursorTest(unittest.TestCase):
    def test_erkannt_und_ladbar(self):
        cs = mforms.find(rsc.parse(rscbuild.cursors().build()))
        self.assertEqual(len(cs.valid), 8)
        self.assertEqual(cs.problems, [])
        self.assertEqual([f.name for f in cs.forms][:2], ['ARROW', 'TEXT_CRSR'])
        self.assertIsNone(mforms.find(rsc.parse(common.sample_bytes())))

    def test_ladepruefung_wie_emutos(self):
        cs = mforms.find(rsc.parse(rscbuild.cursors(7).build()))
        self.assertTrue(any('Wrong number' in p for p in cs.problems))
        cs = mforms.find(rsc.parse(rscbuild.cursors().build(little=True)))
        self.assertTrue(any('Little-Endian' in p for p in cs.problems))
        self.assertEqual(cs.forms[3].hot, (3, 3))                # LE wird trotzdem richtig gelesen

    def test_zeichnen_wie_vdi(self):
        f = mforms.find(rsc.parse(rscbuild.cursors().build())).forms[0]
        ren = mforms.render_form(f, 4, PAL)
        white, black = render.hw_palette(PAL, 4)[0], render.hw_palette(PAL, 4)[15]
        for y in range(16):
            for x in range(16):
                bit = 0x8000 >> x
                want = black if rscbuild.ARROW_DATA[y] & bit else white if rscbuild.ARROW_MASK[y] & bit else None
                self.assertEqual(ren.colors[y * 16 + x], want, (x, y))

    def test_farben_und_hotspot_wie_set_mouse_form(self):
        self.assertEqual(mforms.register(20, 4), mforms.register(1, 4))   # ungültig → Schwarz
        self.assertEqual(mforms.register(20, 8), 20)
        self.assertEqual(mforms.register(-1, 8), 255)
        data = rscbuild.RscBuilder()
        data.frimg.append(data.bitblk(rscbuild.Bitblk(rscbuild.mform(17, 3), 2, 37))[1])
        f = mforms.find(rsc.parse(data.build())).forms[0]
        self.assertEqual(f.hot, (1, 3))
        self.assertTrue(f.notes())


if __name__ == '__main__':
    if '--print' in sys.argv:
        for k, v in compute().items():
            print(f"    '{k}': '{v}',")
    else:
        unittest.main()

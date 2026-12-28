# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Christian Quante
"""Parser (rsc.py): Kopf, Bäume, Objekte, Strings, Bilder, Formate."""

import unittest

import common
import rsc
import rscbuild


def summary(r: rsc.Resource):
    """Vergleichbarer Inhalt einer Resource, unabhängig von Format und Offsets."""
    trees = [[(o.obj, o.type, o.flags, o.state, o.x, o.y, o.w, o.h, o.text,
               o.ted.text if o.ted else None, [c.obj for c in o.children]) for o in t.objects]
             for t in r.trees]
    images = [(it.label, it.kind, it.w, it.h, it.text,
               {p: (v.data.bits, v.mask.bits if v.mask else None) for p, v in it.variants.items()})
              for g in r.groups for it in g.items]
    return trees, images, [s.raw for s in r.strings]


class FormatTest(unittest.TestCase):
    def test_big_little_large_gleich(self):
        be = rsc.parse(common.sample_bytes())
        le = rsc.parse(common.sample_bytes(little=True))
        large = rsc.parse(common.sample_bytes(large=True))
        self.assertEqual(be.endian, 'Big-Endian (Atari)')
        self.assertEqual(le.endian, 'Little-Endian (PC-GEM)')
        self.assertTrue(large.large)
        self.assertFalse(be.large)
        self.assertEqual(summary(be), summary(le))
        self.assertEqual(summary(be), summary(large))
        for r in (be, le, large):
            self.assertEqual(r.warnings, [])
            self.assertTrue(r.extended)

    def test_kopf(self):
        r = rsc.parse(common.sample_bytes())
        h = r.header
        self.assertEqual((h['ntree'], h['nobs'], h['nted'], h['nib'], h['nbb'], h['nstring'], h['nimages']),
                         (2, 22, 2, 1, 2, 2, 1))
        self.assertEqual(r.object_count, 22)
        self.assertEqual(r.cicon_count, 1)

    def test_zu_kurz_und_unsinn(self):
        for data in (b'', b'\0' * 10, bytes(range(256)) * 2):
            with self.assertRaises(rsc.RscError):
                rsc.parse(data)


class TreeTest(unittest.TestCase):
    def setUp(self):
        self.r = rsc.parse(common.sample_bytes())

    def test_baumstruktur(self):
        dialog, menu = self.r.trees
        self.assertEqual(len(dialog.objects), 9)
        self.assertEqual(len(menu.objects), 13)
        self.assertEqual([c.obj for c in dialog.root.children], list(range(1, 9)))
        self.assertEqual([c.obj for c in menu.root.children], [1, 5])     # 2–4: THEACTIVE und Titel
        self.assertTrue(dialog.objects[-1].flags & rscbuild.LASTOB)
        self.assertEqual(self.r.orphans, [])

    def test_texte_und_tedinfo(self):
        objs = self.r.trees[0].objects
        self.assertEqual(objs[1].text, b'Hallo Welt')
        ted = objs[2].ted
        self.assertEqual((ted.text, ted.template, ted.valid), (b'abc', b'Name: ________', b'XXXXXXXX'))
        self.assertEqual((ted.txtlen, ted.tmplen), (9, 15))
        self.assertEqual(objs[8].text, b'OK')

    def test_bilder(self):
        items = {it.label: it for g in self.r.groups for it in g.items}
        self.assertEqual(items['Obj 4'].kind, 'image')
        self.assertEqual((items['Obj 4'].w, items['Obj 4'].h), (16, 16))
        self.assertEqual(items['Obj 4'].variants[1].data.bits, rscbuild.pattern(32, 2))
        icon = items['Obj 5']
        self.assertEqual((icon.kind, icon.text, icon.char), ('icon', 'ICON', ord('A')))
        cicon = items['Obj 6']
        self.assertEqual(cicon.kind, 'cicon')
        self.assertEqual(sorted(cicon.variants), [1, 4])
        self.assertEqual(cicon.variants[4].data.bits, rscbuild.pattern(512, 4))
        self.assertTrue(cicon.end and cicon.end > cicon.offset)
        self.assertEqual(items['Bild 0'].variants[1].data.bits, rscbuild.pattern(64, 5))

    def test_freie_strings_und_bitblks(self):
        self.assertEqual([s.text for s in self.r.strings],
                         ['[1][Achtung:|Das ist ein Test.][OK|Abbruch]', 'freier String'])
        self.assertEqual([b.label for b in self.r.bitblks], ['BITBLK 0', 'BITBLK 1'])

    def test_atari_zeichensatz(self):
        self.assertEqual(rsc.atari_decode(b'\x81\x84\x94\x9e'), 'üäöß')


if __name__ == '__main__':
    unittest.main()

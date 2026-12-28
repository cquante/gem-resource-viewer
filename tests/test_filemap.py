# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Christian Quante
"""Belegungsplan (filemap.py): lückenlos, Kategorien, ungenutzte Bytes, Erweiterungsdaten."""

import struct
import unittest

import common
import filemap
import rsc
import rscbuild


def build(data: bytes) -> filemap.FileMap:
    return filemap.build(rsc.parse(data), data)


class FileMapTest(unittest.TestCase):
    def assert_contiguous(self, fm: filemap.FileMap):
        pos = 0
        for reg in fm.regions:
            self.assertEqual(reg.start, pos)
            self.assertGreater(reg.end, reg.start)
            pos = reg.end
        self.assertEqual(pos, fm.size)

    def test_beispiel_lueckenlos_ohne_ungenutzte_bytes(self):
        for kw in ({}, {'little': True}, {'large': True}):
            data = common.sample_bytes(**kw)
            fm = build(data)
            self.assert_contiguous(fm)
            self.assertEqual(fm.total('unused'), 0, kw)
            self.assertEqual(fm.total('header'), 72 if kw.get('large') else 36)
            for cat in ('struct', 'index', 'string', 'image', 'cicon', 'ext'):
                self.assertGreater(fm.total(cat), 0, cat)

    def test_kopf_und_erweiterung(self):
        data = common.sample_bytes(large=True)
        fm = build(data)
        names = [f.name for f in fm.header]
        self.assertEqual(names[:3], ['rsh_vrsn', 'rsh_extvrsn', 'rsh_object'])
        self.assertIn('„OR“', fm.header[1].meaning)
        self.assertIn('stimmt', fm.extension[0].meaning)

    def test_eingabepuffer_zaehlen_mit(self):
        fm = build(common.sample_bytes())
        strings = [r for r in fm.regions if r.cat == 'string']
        self.assertEqual(len(strings), 1)              # Text "abc" mit Puffer 9: keine Lücke

    def test_anhang_ist_ungenutzt(self):
        data = common.sample_bytes() + b'Rest!!'
        fm = build(data)
        last = fm.regions[-1]
        self.assertEqual((last.cat, last.size), ('unused', 6))
        self.assertIn('Rest!!', last.note)

    def test_palette_in_der_erweiterung(self):
        palette = b''.join(struct.pack('>4h', 1000 - i, i, 500, i) for i in range(256))
        fm = build(rscbuild.sample().build(extra=palette))
        self.assert_contiguous(fm)
        self.assertIn('Farbpalette', fm.regions[-1].labels[-1])
        fm = build(rscbuild.sample().build(extra=b'\x30\x18' * 1024))
        self.assertIn('Inhalt unbekannt', fm.regions[-1].labels[-1])

    def test_fuellbyte_und_rmxh(self):
        data = b'\0' * 36 + b'RMXH' + b'\0' * 12 + b'ab\0' + b'\0' + b'XY'
        claims = [filemap.Claim(0, 36, 'header', 'Kopf'), filemap.Claim(52, 55, 'string', 's'),
                  filemap.Claim(56, 58, 'image', 'b')]
        regions = filemap._regions(claims, data)
        self.assertEqual([r.cat for r in regions], ['header', 'unused', 'string', 'pad', 'image'])
        self.assertIn('RMXH', regions[1].note)


if __name__ == '__main__':
    unittest.main()

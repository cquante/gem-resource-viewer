# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Christian Quante
"""Namensdateien: DEF, RSD, DFN, HRD, RSO, RSM und die Suchreihenfolge."""

import struct
import tempfile
import unittest
from pathlib import Path

import common  # noqa: F401  (Suchpfad)
import rsc

# Namen der Beispiel-Resource: (Art, Index, Objekt, Name); Art wie DEF: 2 Menü, 3 Dialog,
# 4 Alert, 5 String, 6 Bild, 7 Mauszeiger, 'o' Objekt
ENTRIES = [(3, 0, None, 'DIALOG'), ('o', 0, 1, 'HALLO'), ('o', 0, 8, 'OK'),
           (2, 1, None, 'MENU'), ('o', 1, 3, 'DESK'), (4, 0, None, 'ALERT'),
           (5, 1, None, 'TEXT'), (6, 0, None, 'BILD')]


def expected(entries=ENTRIES) -> tuple:
    trees, objects, strings, images, types = {}, {}, {}, {}, {}
    for kind, index, obj, name in entries:
        if kind == 'o':
            objects[(index, obj)] = name
        elif kind in (4, 5):
            strings[index] = name
        elif kind in (6, 7):
            images[index] = name
        else:
            trees[index] = name
            types[index] = kind
    return trees, objects, strings, images, types


def got(n: rsc.DefNames) -> tuple:
    return n.trees, n.objects, n.strings, n.images, n.tree_types


def def_bytes(entries=ENTRIES) -> bytes:
    """DEF wie erd sie liest: 16-Byte-Einträge ab Offset 0, die Anzahl in den ersten 2 Byte."""
    out = bytearray()
    for i, (kind, index, obj, name) in enumerate(entries):
        idx = index << 8 | obj if kind == 'o' else index
        art, typ = (1, 0) if kind == 'o' else (0, kind)
        out += (struct.pack('>H', len(entries)) if i == 0 else b'\0\0') + b'\0\0'
        out += struct.pack('>HBB', idx, art, typ) + name.encode().ljust(8, b'\0')
    return bytes(out)


def dfn_bytes(entries=ENTRIES) -> bytes:
    out = bytearray()
    dfn_type = {'o': 0, 5: 1, 4: 4, 3: 3, 2: 2, 6: 2}
    for i, (kind, index, obj, name) in enumerate(entries):
        idx = index << 8 | obj if kind == 'o' else index
        out += (struct.pack('<H', len(entries)) if i == 0 else b'\0\0')
        out += struct.pack('<HBB', idx, dfn_type[kind], 1 if kind == 6 else 0) + name.encode().ljust(8, b'\0')
    return bytes(out)


def hrd_bytes(entries=ENTRIES) -> bytes:
    out = bytearray(b'\0\x01' + bytes(6))
    hrd_type = {3: 0, 2: 1, 4: 2, 5: 3, 6: 4, 'o': 5}
    for kind, index, obj, name in entries:
        out += bytes([hrd_type[kind], 0]) + struct.pack('>HH', index, obj or 0) + name.encode() + b'\0'
    return bytes(out + bytes([6, 0, 0, 0, 0, 0]))


def rso_bytes(entries=ENTRIES) -> bytes:
    """RSO Version 10 mit leerem Kopfinhalt; Kommentar an Datei und Objekt zum Überspringen."""
    hsize = 330
    head = bytearray(hsize)
    struct.pack_into('>IIH', head, 0, 0x52534F48, hsize, 10)
    body = bytearray(b'\x05Datei\x00')                      # Dateikommentar
    for kind, index, obj, name in entries:
        if kind == 'o':
            continue
        body += struct.pack('>HH', index, kind) + bytes([len(name)]) + name.encode() + b'\x00'
        if kind <= 3:
            for k, i, o, n in entries:
                if k == 'o' and i == index:
                    body += struct.pack('>H', o) + bytes([len(n)]) + n.encode() + b'\x03Kom\x00'
            body += b'\xff\xff'
    return bytes(head + body + b'\xff\xff' + b'\xff\xff')


def rsm_bytes(entries=ENTRIES) -> bytes:
    lines = ['ResourceMaster v3.0', '#C 2@0@0@0@', '#N 99@32@AZAaza___  _@@_@']
    for kind, index, obj, name in entries:
        if kind in (2, 3):
            lines.append(f'#T {index}@{1 if kind == 2 else 2}@{name}@@0@@')
            lines += [f'#O {o}@28@{n}@@' for k, i, o, n in entries if k == 'o' and i == index]
    lines.append('#c 1234@')
    return '\r\n'.join(lines).encode() + b'\r\n'


class NameFileTest(unittest.TestCase):
    def test_def_und_rsd(self):
        self.assertEqual(got(rsc.parse_def(def_bytes())), expected())
        self.assertEqual(got(rsc.parse_def(def_bytes(), 'RSD')), expected())

    def test_def_typ7_ist_freies_bild(self):
        e = [(7, 3, None, 'ARROW')]
        self.assertEqual(rsc.parse_def(def_bytes(e)).images, {3: 'ARROW'})

    def test_dfn(self):
        self.assertEqual(got(rsc.parse_dfn(dfn_bytes())), expected())

    def test_hrd(self):
        self.assertEqual(got(rsc.parse_hrd(hrd_bytes())), expected())
        with self.assertRaises(rsc.RscError):
            rsc.parse_hrd(b'\0\x02' + bytes(10))                # Version 2 gibt es nicht

    def test_rso(self):
        n = rsc.parse_rso(rso_bytes())
        self.assertEqual(got(n), expected())
        self.assertEqual(n.warnings, [])
        with self.assertRaises(rsc.RscError):
            rsc.parse_rso(b'XXXX' + bytes(20))

    def test_rso_unbekannte_art_und_abgeschnitten(self):
        data = rso_bytes()
        n = rsc.parse_rso(data[:-10])
        self.assertTrue(n.warnings)
        bubble = data[:330] + b'\x00' + struct.pack('>HH', 0, 8) + b'\x01B\x00' + b'\xff\xff'
        self.assertIn('BubbleGEM', rsc.parse_rso(bubble).warnings[0])

    def test_rsm(self):
        e = [x for x in ENTRIES if x[0] in (2, 3, 'o')]      # RSM: nur Bäume und Objekte bekannt
        self.assertEqual(got(rsc.parse_rsm(rsm_bytes())), expected(e))
        self.assertIn('Z', rsc.parse_rsm(rsm_bytes() + b'#Z 1@\r\n').warnings[0])

    def test_suchreihenfolge(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / 'TEST.RSC').write_bytes(common.sample_bytes())
            self.assertIsNone(rsc.find_names(d / 'TEST.RSC'))
            for name, data in (('test.rsm', rsm_bytes()), ('Test.rso', rso_bytes()), ('test.dfn', dfn_bytes()),
                               ('TEST.RSD', def_bytes()), ('test.def', def_bytes()), ('TEST.HRD', hrd_bytes())):
                (d / name).write_bytes(data)
                found = rsc.find_names(d / 'TEST.RSC')
                self.assertEqual(found.name, name)        # die zuletzt angelegte steht vorn
                self.assertEqual(got(rsc.parse_names(found))[0], expected()[0])


if __name__ == '__main__':
    unittest.main()

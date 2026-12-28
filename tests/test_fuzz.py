# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Christian Quante
"""
Fuzz-Test: veränderte Dateien dürfen nur RscError auslösen, nie eine andere Ausnahme;
was sich lesen lässt, muss sich aufteilen, auf Mauszeiger prüfen und zeichnen lassen.
Fester Startwert, damit ein Fehler wiederholbar ist.
"""

import random
import unittest

import common
import dialogs
import filemap
import mforms
import objdraw
import rsc
import rscbuild
import test_names

RUNS = 1500
DRAW_EVERY = 5                  # nur jeden fünften Lauf zeichnen (Laufzeit)


class FuzzTest(unittest.TestCase):
    def test_resourcen(self):
        rng = random.Random(20261228)
        bases = [common.sample_bytes(), common.sample_bytes(little=True), common.sample_bytes(large=True),
                 rscbuild.cursors().build()]
        mode = objdraw.SCREEN_MODES['vga16']
        for run in range(RUNS):
            data = bytearray(rng.choice(bases))
            for _ in range(rng.randint(1, 12)):
                data[rng.randrange(len(data))] = rng.randrange(256)
            if rng.random() < 0.1:
                data = data[:rng.randrange(36, len(data) + 1)]
            data = bytes(data)
            try:
                res = rsc.parse(data)
            except rsc.RscError:
                continue
            with self.subTest(run=run):
                fm = filemap.build(res, data)
                self.assertEqual(sum(r.size for r in fm.regions), len(data))
                mforms.find(res)
                if run % DRAW_EVERY == 0:
                    for t in res.trees:
                        lay = dialogs.layout(t, mode) if t.error is None else None
                        if lay is not None:
                            dialogs.draw(lay, mode)

    def test_namensdateien(self):
        rng = random.Random(7)
        cases = [(rsc.parse_def, test_names.def_bytes()), (rsc.parse_dfn, test_names.dfn_bytes()),
                 (rsc.parse_hrd, test_names.hrd_bytes()), (rsc.parse_rso, test_names.rso_bytes()),
                 (rsc.parse_rsm, test_names.rsm_bytes())]
        for run in range(4000):
            fn, base = rng.choice(cases)
            data = bytearray(base)
            for _ in range(rng.randint(1, 8)):
                data[rng.randrange(len(data))] = rng.randrange(256)
            if rng.random() < 0.2:
                data = data[:rng.randrange(len(data) + 1)]
            try:
                fn(bytes(data))
            except rsc.RscError:
                pass


if __name__ == '__main__':
    unittest.main()

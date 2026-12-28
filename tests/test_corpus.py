# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Christian Quante
"""
Echte RSC-Dateien, nur mit  python3 tests/run.py --corpus VERZEICHNIS[:VERZEICHNIS…]

Jede Datei (je Inhalt einmal) wird gelesen, aufgeteilt, auf Mauszeiger geprüft, mit ihrer
Namensdatei geladen, in drei Darstellungen gezeichnet und einmal durch die Oberfläche
geschickt. Die Prüfsummen der Zeichnungen stehen in tests/data/corpus_hashes.json,
geordnet nach dem SHA-1 der Datei (keine Pfade); neue Dateien werden mit
--update-hashes aufgenommen, geänderte Zeichnungen schlagen fehl.
"""

import hashlib
import json
import os
import unittest

import common
import dialogs
import filemap
import mforms
import objdraw
import rsc

CORPUS = common.corpus()
DRAW = (('vga16', True), ('st-high', False), ('st-low', True))
UPDATE = os.environ.get('RSC_UPDATE_HASHES') == '1'


def drawings(res: rsc.Resource) -> dict[str, str]:
    out = {}
    for mk, threed in DRAW:
        mode = objdraw.SCREEN_MODES[mk]
        for t in res.trees:
            if t.error is not None:
                continue
            lay = dialogs.layout(t, mode)
            if lay is not None:
                out[f'{t.index}/{mk}/{"3d" if threed else "flach"}'] = common.screen_hash(dialogs.draw(lay, mode, threed))
    return out


@unittest.skipUnless(CORPUS, 'keine Sammlung angegeben (python3 tests/run.py --corpus VERZEICHNISSE)')
class CorpusTest(unittest.TestCase):
    def test_lesen_aufteilen_namen(self):
        unreadable = []
        for f in CORPUS:
            data = f.read_bytes()
            try:
                res = rsc.parse(data)
            except rsc.RscError as e:
                unreadable.append(f'{f.name}: {e}')
                continue
            with self.subTest(datei=str(f)):
                fm = filemap.build(res, data)
                pos = 0
                for reg in fm.regions:
                    self.assertEqual(reg.start, pos)
                    pos = reg.end
                self.assertEqual(pos, len(data))
                mforms.find(res)
                names = rsc.find_names(f)
                if names is not None:
                    try:
                        rsc.parse_names(names)
                    except rsc.RscError:
                        pass
        if unreadable:
            print(f'\n  {len(unreadable)} von {len(CORPUS)} Dateien nicht lesbar, z. B. {unreadable[0]}')

    def test_zeichnungen_pruefsummen(self):
        known = json.loads(common.HASHES.read_text()) if common.HASHES.exists() else {}
        now: dict[str, dict[str, str]] = {}
        for f in CORPUS:
            data = f.read_bytes()
            try:
                res = rsc.parse(data)
            except rsc.RscError:
                continue
            now[hashlib.sha1(data).hexdigest()] = drawings(res)
        changed = [(sha, key) for sha, d in now.items() if sha in known
                   for key, h in d.items() if known[sha].get(key) not in (None, h)]
        new = [sha for sha in now if sha not in known]
        if UPDATE:
            known.update(now)
            common.HASHES.parent.mkdir(exist_ok=True)
            common.HASHES.write_text(json.dumps(known, indent=1, sort_keys=True) + '\n')
            print(f'\n  Prüfsummen für {len(now)} Dateien geschrieben nach {common.HASHES}')
            return
        if new:
            print(f'\n  {len(new)} Dateien ohne festgehaltene Prüfsummen (aufnehmen mit --update-hashes)')
        self.assertEqual(changed[:10], [], f'{len(changed)} Zeichnungen geändert')

    def test_oberflaeche(self):
        try:
            import test_viewer
            import viewer
        except ImportError:
            self.skipTest('PyQt6 fehlt')
        test_viewer.app()
        w = viewer.Viewer()
        w.resize(1100, 800)
        w.show()
        try:
            for f in CORPUS:
                try:
                    rsc.parse_file(f)
                except rsc.RscError:
                    continue
                with self.subTest(datei=str(f)):
                    w.load([str(f)])
                    for i in range(w.tabs.count()):
                        w.tabs.setCurrentIndex(i)
                        test_viewer.APP.processEvents()
                    for key in viewer.EXPORT_TABS:
                        for v in w.tab_views(key):
                            self.assertTrue(v.ensure())
        finally:
            w.close()


if __name__ == '__main__':
    unittest.main()

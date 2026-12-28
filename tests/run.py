#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Christian Quante
"""
Alle Tests ausführen.

  python3 tests/run.py                       Grundtests mit künstlichen RSC-Dateien
  python3 tests/run.py --corpus ~/Atari:~/src
                                             zusätzlich alle echten RSC-Dateien darunter:
                                             lesen, aufteilen, alle Bäume zeichnen, Oberfläche
  python3 tests/run.py --corpus … --update-hashes
                                             Prüfsummen der Zeichnungen neu festhalten
                                             (nach einer gewollten Änderung am Zeichnen)
  python3 tests/run.py -k mauszeiger         nur Tests, deren Name den Text enthält

Ohne Bildschirm: Qt läuft im Offscreen-Modus, es öffnet sich kein Fenster.
"""

import argparse
import os
import sys
import unittest
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description='Tests des GEM-RSC-Anzeigers')
    ap.add_argument('--corpus', help='Verzeichnisse mit echten RSC-Dateien, durch „:“ getrennt')
    ap.add_argument('--update-hashes', action='store_true',
                    help='Prüfsummen der Zeichnungen für die Sammlung neu schreiben')
    ap.add_argument('-k', dest='pattern', action='append', help='nur Tests, deren Name dies enthält')
    ap.add_argument('-v', '--verbose', action='store_true')
    args = ap.parse_args()

    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    if args.corpus:
        os.environ['RSC_CORPUS'] = args.corpus
    if args.update_hashes:
        os.environ['RSC_UPDATE_HASHES'] = '1'

    tests = Path(__file__).resolve().parent
    loader = unittest.TestLoader()
    if args.pattern:
        loader.testNamePatterns = [f'*{p}*' for p in args.pattern]
    suite = loader.discover(str(tests), pattern='test_*.py', top_level_dir=str(tests))
    result = unittest.TextTestRunner(verbosity=2 if args.verbose else 1).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    sys.exit(main())

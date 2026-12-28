# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Christian Quante
"""Gemeinsames für die Tests: Suchpfad zu src/, Testdateien, Sammlung echter RSC-Dateien."""

from __future__ import annotations

import atexit
import hashlib
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / 'tests'
for p in (ROOT / 'src', TESTS):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ['GEM_RSC_LANG'] = 'de'      # Tests erwarten deutsche Texte, unabhängig von der Systemsprache
# Der Offscreen-Modus meldet sonst ständig „does not support propagateSizeHints()“
os.environ.setdefault('QT_LOGGING_RULES', 'default.warning=false')

# Einstellungen des Viewers (QSettings) nie in das echte Profil schreiben
SETTINGS_DIR = tempfile.mkdtemp(prefix='gem-rsc-tests-')
os.environ['XDG_CONFIG_HOME'] = SETTINGS_DIR
atexit.register(shutil.rmtree, SETTINGS_DIR, True)

import rscbuild  # noqa: E402

CORPUS_ENV = 'RSC_CORPUS'           # Verzeichnisse mit echten RSC-Dateien, durch „:“ getrennt
HASHES = TESTS / 'data' / 'corpus_hashes.json'


def sample_bytes(**kw) -> bytes:
    return rscbuild.sample().build(**kw)


def corpus() -> list[Path]:
    """Echte RSC-Dateien aus $RSC_CORPUS, je Inhalt nur einmal (leer, wenn nicht gesetzt)."""
    dirs = [Path(d).expanduser() for d in os.environ.get(CORPUS_ENV, '').split(':') if d]
    seen: set[str] = set()
    out: list[Path] = []
    for d in dirs:
        files = [d] if d.is_file() else sorted(d.rglob('*'))
        for f in files:
            if f.suffix.lower() != '.rsc' or not f.is_file():
                continue
            try:
                digest = hashlib.sha1(f.read_bytes()).hexdigest()
            except OSError:
                continue
            if digest not in seen:
                seen.add(digest)
                out.append(f)
    return out


def screen_hash(scr) -> str:
    """Prüfsumme einer Zeichnung: Registerwerte und Deckung jedes Pixels."""
    return hashlib.md5(bytes(scr.px) + bytes(scr.cov)).hexdigest()

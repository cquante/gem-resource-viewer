# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Christian Quante
"""
Sprache der Oberfläche.

Die Texte stehen im Code auf Deutsch und dienen zugleich als Schlüssel; für jede
andere Sprache gilt die englische Fassung aus lang_en.py. Gewählt wird:
  1. set_language(), z. B. von  viewer.py --lang en
  2. die Umgebungsvariable GEM_RSC_LANG (de oder en)
  3. die Systemsprache (LANGUAGE, LC_ALL, LC_MESSAGES, LANG): Deutsch bei „de…“

  tr('Baum {n}', n=3)        übersetzen und Werte einsetzen
  N_('Bäume')                nur markieren (Tabellen); übersetzt wird bei der Anzeige mit tr()
  tr('Bilder|Reiter')        Zusatz hinter „|“ unterscheidet gleiche deutsche Wörter mit
                             verschiedener Übersetzung („Images“ als Reiter, „images“ beim Zählen);
                             angezeigt wird nur der Teil davor
  plural(3, 'Bild', 'Bilder') „3 Bilder“ bzw. „3 images“
  num(17902)                 „17.902“ bzw. „17,902“
"""

from __future__ import annotations

import os

from lang_en import EN

LANGUAGES = ('de', 'en')


def detect() -> str:
    forced = os.environ.get('GEM_RSC_LANG', '').strip().lower()
    if forced in LANGUAGES:
        return forced
    for var in ('LANGUAGE', 'LC_ALL', 'LC_MESSAGES', 'LANG'):
        value = os.environ.get(var, '')
        if value:
            return 'de' if value.split(':')[0].lower().startswith('de') else 'en'
    return 'en'


LANG = detect()


def set_language(code: str):
    global LANG
    if code not in LANGUAGES:
        raise ValueError(f'unknown language {code!r} (de, en)')
    LANG = code


def N_(text: str) -> str:
    return text


def tr(key: str, /, **values) -> str:
    out = key if LANG == 'de' else EN.get(key, key)
    out = out.split('|', 1)[0]
    return out.format(**values) if values else out


def num(n: int) -> str:
    s = f'{n:,}'
    return s.replace(',', '.') if LANG == 'de' else s


def quote(text: str) -> str:
    """Anführungszeichen der Sprache: „Text“ bzw. “text”."""
    return f'„{text}“' if LANG == 'de' else f'“{text}”'


def plural(n: int, one: str, many: str) -> str:
    return f'{num(n)} {tr(one) if n == 1 else tr(many)}'

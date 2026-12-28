"""
Mehrsprachige Texte

Einige Programme speichern mehrere Sprachen in einem Text, getrennt durch LF
(0x0A, im Atari-Zeichensatz als Glocke gezeichnet) – so ORCS von Thorsten Otto
für seine eigene Oberfläche: „English\\nDeutsch“. Das AES kennt das nicht und
zeichnet beide Teile samt Glocke; das Programm kürzt die Texte zur Laufzeit.

Ein Standard ist das nicht; üblich ist eine eigene RSC-Datei je Sprache. Weil LF
auch als echter Zeilenvorschub vorkommt (TeraDesk: „\\n\\rPress a key …“ für die
Konsole), gilt ein Text nur dann als mehrsprachig, wenn er genau ein LF enthält
und davor und danach Text steht.
"""

from __future__ import annotations

from dataclasses import replace

from rsc import Object, Resource, Tedinfo

ORIGINAL, FIRST, SECOND = 0, 1, 2
NAMES = {ORIGINAL: 'unverändert', FIRST: '1. Fassung', SECOND: '2. Fassung'}
F_TYPES = (29, 30)               # G_FTEXT, G_FBOXTEXT: te_ptext ist Eingabe, keine Übersetzung
HINT_MIN = 5                     # ab so vielen Texten weist die Infozeile darauf hin


def parts(raw: bytes | None) -> tuple[bytes, bytes] | None:
    if not raw or raw.count(b'\n') != 1:
        return None
    a, b = raw.split(b'\n')
    return (a, b) if a and b else None


def pick(raw: bytes | None, lang: int) -> bytes | None:
    """Gewählte Fassung eines Textes; nicht mehrsprachige Texte bleiben unverändert."""
    if not lang:
        return raw
    p = parts(raw)
    return raw if p is None else p[lang - 1]


def pick_ted(ted: Tedinfo | None, obj_type: int, lang: int) -> Tedinfo | None:
    if ted is None or not lang:
        return ted
    text = ted.text if obj_type in F_TYPES else pick(ted.text, lang)
    return replace(ted, text=text, template=pick(ted.template, lang))


def texts(obj: Object) -> list[bytes]:
    out = [obj.text] if obj.text else []
    if obj.ted is not None:
        if obj.type not in F_TYPES:
            out.append(obj.ted.text)
        out.append(obj.ted.template)
    return out


def count(res: Resource) -> int:
    """Anzahl mehrsprachiger Texte in Objekten und freien Strings."""
    n = sum(1 for o in res.objects for t in texts(o) if parts(t))
    return n + sum(1 for s in res.strings if parts(s.raw))

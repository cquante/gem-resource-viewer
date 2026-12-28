"""
Klartext-Beschreibungen für Objekte: Typ, Flags, Status, Koordinaten,
Farbwort, TEDINFO und ob_spec – für die Gliederung und die Statuszeile.
"""

from __future__ import annotations

import multilang
from palettes import VDI_NAMES
from rsc import OBJ_TYPES, Object, atari_chr

FLAG_NAMES = (
    (0x0001, 'SELECTABLE'), (0x0002, 'DEFAULT'), (0x0004, 'EXIT'), (0x0008, 'EDITABLE'),
    (0x0010, 'RBUTTON'), (0x0020, 'LASTOB'), (0x0040, 'TOUCHEXIT'), (0x0080, 'HIDETREE'),
    (0x0100, 'INDIRECT'), (0x0800, 'SUBMENU'),
)
FL3D_NAMES = {0x0200: 'FL3DIND', 0x0400: 'FL3DBAK', 0x0600: 'FL3DACT'}

STATE_NAMES = (
    (0x0001, 'SELECTED'), (0x0002, 'CROSSED'), (0x0004, 'CHECKED'), (0x0008, 'DISABLED'),
    (0x0010, 'OUTLINED'), (0x0020, 'SHADOWED'), (0x0040, 'WHITEBAK'), (0x0080, 'DRAW3D'),
)

FONT_NAMES = {0: 'GDOS proportional', 1: 'GDOS monospaced', 2: 'GDOS Bitmap', 3: 'IBM', 5: 'SMALL'}
JUST_NAMES = {0: 'links', 1: 'rechts', 2: 'zentriert'}
BOX_TYPES = (20, 25, 27)             # G_BOX, G_IBOX, G_BOXCHAR


def visible(raw: bytes) -> str:
    """Bytes im Atari-Zeichensatz, Steuerzeichen als ·."""
    return ''.join('·' if c < 0x20 else atari_chr(c) for c in raw)


def type_name(obj: Object) -> str:
    return OBJ_TYPES.get(obj.type, f'Typ {obj.type}')


def flag_names(flags: int) -> str:
    names = [n for bit, n in FLAG_NAMES if flags & bit]
    if flags & 0x0600:
        names.append(FL3D_NAMES[flags & 0x0600])
    rest = flags & ~(0x09FF | 0x0600)
    if rest:
        names.append(f'0x{rest:04X}')
    return ' '.join(names)


def state_names(state: int) -> str:
    names = [n for bit, n in STATE_NAMES if state & bit]
    if state & 0xFF00:
        names.append(f'0x{state & 0xFF00:04X}')
    return ' '.join(names)


def split_coord(v: int) -> tuple[int, int]:
    """Gespeicherte Koordinate -> (Zeichen, Pixelversatz) wie fix_chpos()."""
    chars, off = v & 0xFF, (v >> 8) & 0xFF
    return chars, off - 256 if off > 128 else off


def coord(v: int) -> str:
    chars, off = split_coord(v)
    return f'{chars}{off:+d}' if off else str(chars)


def position(obj: Object) -> str:
    return f'{coord(obj.x)}, {coord(obj.y)}'


def size(obj: Object) -> str:
    return f'{coord(obj.w)} × {coord(obj.h)}'


def pixels(obj: Object, wchar: int, hchar: int, screen_w: int = 640) -> tuple[int, int, int, int]:
    """Koordinaten in Pixeln wie rs_obfix(); Breite 80 Zeichen = Bildschirmbreite."""
    out = []
    for i, (v, cell) in enumerate(((obj.x, wchar), (obj.y, hchar), (obj.w, wchar), (obj.h, hchar))):
        chars, off = split_coord(v)
        base = screen_w if (i == 2 and chars == 80) else chars * cell
        out.append(base + off)
    return tuple(out)


def pen(n: int) -> str:
    return f'{n} ({VDI_NAMES[n & 15]})'


def color_word(c: int) -> str:
    """Farbwort wie gr_crack(): Rahmen, Text, Modus, Muster, Füllfarbe."""
    border, text, pattern, fill = (c >> 12) & 15, (c >> 8) & 15, (c >> 4) & 7, c & 15
    mode = 'deckend' if c & 0x80 else 'transparent'
    return f'Rahmenfarbe {pen(border)}, Text {pen(text)} {mode}, Muster {pattern}, Füllung {pen(fill)}'


def thickness(v: int) -> str:
    return f'Rahmen {v:+d}' if v else 'kein Rahmen'


def content(obj: Object, lang: int = multilang.ORIGINAL) -> str:
    """Kurzer Inhalt für die Spalte „Inhalt“ (lang: Fassung mehrsprachiger Texte)."""
    if obj.error:
        return f'Fehler: {obj.error}'
    if obj.text is not None:
        return f'„{visible(multilang.pick(obj.text, lang))}“'
    if obj.ted is not None:
        return f'„{visible(multilang.pick_ted(obj.ted, obj.type, lang).text)}“'
    if obj.type == 27:                                          # G_BOXCHAR
        ch = (obj.spec >> 24) & 0xFF
        return f'Zeichen „{atari_chr(ch)}“' if ch >= 0x20 else f'Zeichen 0x{ch:02X}'
    item = obj.item
    if item is not None:
        if item.kind == 'error':
            return f'Fehler: {item.error}'
        txt = f' „{item.text}“' if item.text else ''
        return f'Bild {item.w}×{item.h}{txt}'
    if obj.type == 24:                                          # G_USERDEF
        return '(zeichnet das Programm)'
    return ''


def details(obj: Object, lang: int = multilang.ORIGINAL) -> str:
    """Entschlüsselter ob_spec für die Spalte „ob_spec“."""
    if obj.error:
        return f'0x{obj.spec:08X}'
    if obj.type in BOX_TYPES:
        th = (obj.spec >> 16) & 0xFF
        return f'{thickness(th - 256 if th > 128 else th)}, {color_word(obj.spec & 0xFFFF)}'
    if obj.ted is not None:
        t = multilang.pick_ted(obj.ted, obj.type, lang)
        parts = [FONT_NAMES.get(t.font, f'Schrift {t.font}'), JUST_NAMES.get(t.just, f'Ausrichtung {t.just}'),
                 thickness(t.thickness), color_word(t.color)]
        if obj.type in (29, 30):                                # G_FTEXT, G_FBOXTEXT
            parts.append(f'Schablone „{visible(t.template)}“')
            parts.append(f'gültig „{visible(t.valid)}“')
        return ', '.join(parts)
    if obj.text is not None:
        return f'{len(multilang.pick(obj.text, lang))} Zeichen'
    item = obj.item
    if item is not None and item.kind != 'error':
        if item.kind == 'image':
            return f'BITBLK, Farbe {pen(item.color)}'
        desc = 'CICONBLK' if item.kind == 'cicon' else 'ICONBLK'
        extra = f', Farbstufen {", ".join(map(str, sorted(item.variants)))} Ebenen' if item.kind == 'cicon' else ''
        ch = f', Zeichen „{atari_chr(item.char)}“' if item.char else ''
        return f'{desc}, Farben {item.fg}/{item.bg}{ch}{extra}'
    return f'0x{obj.spec:08X}'


def tooltip(obj: Object, wchar: int, hchar: int, mode_name: str) -> str:
    x, y, w, h = pixels(obj, wchar, hchar)
    lines = [
        f'Objekt {obj.obj} (Index {obj.index} in der Datei, Offset 0x{obj.offset:04X})',
        f'ob_next {obj.next}, ob_head {obj.head}, ob_tail {obj.tail}',
        f'ob_type 0x{obj.ext_type << 8 | obj.type:04X}, ob_flags 0x{obj.flags:04X}, ob_state 0x{obj.state:04X}',
        f'ob_spec 0x{obj.raw_spec:08X}' + (f' → 0x{obj.spec:08X} (INDIRECT)' if obj.spec != obj.raw_spec else ''),
        f'In Pixeln bei {mode_name}: x {x}, y {y}, Breite {w}, Höhe {h}',
    ]
    if obj.ext_type:
        lines.insert(3, f'erweiterter Objekttyp {obj.ext_type}')
    return '\n'.join(lines)

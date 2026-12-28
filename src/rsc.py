# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Christian Quante
"""
Parser für GEM-Resource-Dateien (*.RSC)

- Atari-Format (Big-Endian) und PC-GEM-Format (Little-Endian), automatisch erkannt
- Bilder aus G_IMAGE (BITBLK), G_ICON (ICONBLK) und G_CICON (CICONBLK)
- Farb-Icon-Erweiterung (rsh_vrsn & 4), Aufbau wie in EmuTOS aes/gemrslib.c
- freie Bilder (rsh_frimg) und nicht referenzierte Bildblöcke
- Namen aus der zugehörigen Namensdatei (HRD, DEF, RSD, DFN, RSO, RSM; optional)

Alle Bitmaps liegen im Standardformat vor: Ebene für Ebene, Zeile für Zeile,
höchstwertiges Bit = linkes Pixel.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from i18n import tr

G_IMAGE, G_ICON, G_CICON = 23, 31, 33
INDIRECT = 0x0100

OBJ_TYPES = {
    20: 'G_BOX', 21: 'G_TEXT', 22: 'G_BOXTEXT', 23: 'G_IMAGE', 24: 'G_USERDEF',
    25: 'G_IBOX', 26: 'G_BUTTON', 27: 'G_BOXCHAR', 28: 'G_STRING', 29: 'G_FTEXT',
    30: 'G_FBOXTEXT', 31: 'G_ICON', 32: 'G_TITLE', 33: 'G_CICON',
}
IMAGE_TYPES = (G_IMAGE, G_ICON, G_CICON)
STRING_TYPES = (26, 28, 32)          # G_BUTTON, G_STRING, G_TITLE
TEXT_TYPES = (21, 22, 29, 30)        # G_TEXT, G_BOXTEXT, G_FTEXT, G_FBOXTEXT

HEADER_FIELDS = (
    'vrsn', 'object', 'tedinfo', 'iconblk', 'bitblk', 'frstr', 'string', 'imdata', 'frimg',
    'trindex', 'nobs', 'ntree', 'nted', 'nib', 'nbb', 'nstring', 'nimages', 'rssize',
)

SIZEOF_OBJECT, SIZEOF_TEDINFO, SIZEOF_ICONBLK, SIZEOF_BITBLK, SIZEOF_CICON = 24, 28, 34, 14, 22

# Atari-ST-Zeichensatz 0x80..0xA8 (entspricht weitgehend CP437, aber 0x9E = ß)
ATARI_HIGH = 'ÇüéâäàåçêëèïîìÄÅÉæÆôöòûùÿÖÜ¢£¥ßƒáíóúñÑªº¿'


class RscError(Exception):
    """Fehler beim Lesen einer Resource-Datei."""


def hexoff(n: int) -> str:
    return f'0x{n:04X}'


def atari_chr(c: int) -> str:
    """Zeichen des Atari-ST-Zeichensatzes."""
    if c < 0x80:
        return chr(c)
    return ATARI_HIGH[c - 0x80] if c - 0x80 < len(ATARI_HIGH) else '·'


def atari_decode(raw: bytes) -> str:
    return ''.join(map(atari_chr, raw))


# --------------------------------------------------------------------------- Datentypen

@dataclass(eq=False)
class Bitmap:
    w: int
    h: int
    stride: int          # Byte pro Zeile
    planes: int
    bits: bytes

    @cached_property
    def values(self) -> list[int]:
        """Pixelwerte (Ebenen zusammengesetzt), zeilenweise, Länge w*h."""
        w, h, s = self.w, self.h, self.stride
        out = [0] * (w * h)
        top = s * 8 - 1
        plane_bytes = s * h
        for p in range(self.planes):
            bit = 1 << p
            base = p * plane_bytes
            for y in range(h):
                row = int.from_bytes(self.bits[base + y * s:base + (y + 1) * s], 'big')
                if not row:
                    continue
                o = y * w
                for x in range(w):
                    if (row >> (top - x)) & 1:
                        out[o + x] |= bit
        return out

    def plane(self, p: int) -> Bitmap:
        """Eine einzelne Ebene als 1-Ebenen-Bitmap."""
        n = self.stride * self.h
        return Bitmap(self.w, self.h, self.stride, 1, self.bits[p * n:(p + 1) * n])


@dataclass(eq=False)
class Variant:
    """Eine Darstellung eines Bildes mit einer bestimmten Anzahl Ebenen."""
    planes: int
    data: Bitmap
    mask: Bitmap | None = None
    sel_data: Bitmap | None = None
    sel_mask: Bitmap | None = None
    mono: bool = False   # Mono-Ersatzicon eines Farb-Icons


@dataclass(eq=False)
class Item:
    label: str
    obj_type: str
    kind: str = 'error'          # 'image' | 'icon' | 'cicon' | 'error'
    tree: int | None = None
    obj: int | None = None       # Objektnummer innerhalb des Baums
    offset: int | None = None    # Dateioffset des Bildblocks
    end: int | None = None       # Ende des Blocks in der Datei (Farb-Icons: samt allen Daten)
    cicon_index: int | None = None
    w: int = 0
    h: int = 0
    text: str = ''
    char: int = 0
    fg: int = 1                  # VDI-Farben aus ib_char
    bg: int = 0
    xchar: int = 0
    ychar: int = 0
    xicon: int = 0               # Lage von Bild und Text im Objekt (ICONBLK)
    yicon: int = 0
    xtext: int = 0
    ytext: int = 0
    wtext: int = 0
    htext: int = 0
    text_raw: bytes = b''        # Icontext als Originalbytes
    color: int = 1               # bi_color eines BITBLK
    variants: dict[int, Variant] = field(default_factory=dict)
    error: str | None = None


@dataclass(eq=False)
class Group:
    kind: str                    # 'tree' | 'orphans' | 'free' | 'unref'
    title: str
    items: list[Item] = field(default_factory=list)
    index: int | None = None     # Baumnummer
    object_count: int = 0
    error: str | None = None


@dataclass(eq=False)
class Tedinfo:
    offset: int
    text: bytes                  # te_ptext
    template: bytes              # te_ptmplt
    valid: bytes                 # te_pvalid
    font: int = 3                # 3 = IBM, 5 = SMALL (AES 4: 0..2 = GDOS)
    fontid: int = 0
    just: int = 0                # 0 links, 1 rechts, 2 zentriert
    color: int = 0               # Farbwort wie bei G_BOX
    fontsize: int = 0
    thickness: int = 0
    txtlen: int = 0
    tmplen: int = 0


@dataclass(eq=False)
class Object:
    index: int                   # Index im Objektfeld der Datei
    offset: int                  # Dateioffset
    next: int                    # ob_next/ob_head/ob_tail, relativ zur Baumwurzel
    head: int
    tail: int
    type: int                    # ob_type & 0xFF
    ext_type: int                # ob_type >> 8
    flags: int
    state: int
    raw_spec: int                # ob_spec wie gespeichert
    x: int                       # ob_x … ob_height wie gespeichert:
    y: int                       #   Low-Byte Zeichen, High-Byte Pixel (vorzeichenbehaftet)
    w: int
    h: int
    spec: int = -1               # ob_spec nach Auflösen von INDIRECT
    tree: int | None = None
    obj: int | None = None       # Objektnummer im Baum
    text: bytes | None = None    # G_STRING, G_BUTTON, G_TITLE
    ted: Tedinfo | None = None   # G_TEXT, G_BOXTEXT, G_FTEXT, G_FBOXTEXT
    item: Item | None = None     # G_IMAGE, G_ICON, G_CICON
    error: str | None = None
    children: list[Object] = field(default_factory=list)

    def __post_init__(self):
        if self.spec == -1:
            self.spec = self.raw_spec


@dataclass(eq=False)
class Tree:
    index: int
    root: Object | None = None
    objects: list[Object] = field(default_factory=list)      # in Indexreihenfolge
    error: str | None = None


@dataclass(eq=False)
class FreeString:
    index: int
    offset: int
    raw: bytes                   # Originalbytes (Atari-Zeichensatz), ohne NUL
    error: str | None = None

    @property
    def text(self) -> str:
        return atari_decode(self.raw)


@dataclass(eq=False)
class Resource:
    endian: str
    header: dict[str, int]
    extended: bool
    file_size: int
    object_count: int
    cicon_count: int
    groups: list[Group]
    planes: list[int]
    warnings: list[str]
    strings: list[FreeString] = field(default_factory=list)
    large: bool = False          # großes Format mit 32-Bit-Offsets
    objects: list[Object] = field(default_factory=list)      # alle, in Dateireihenfolge
    trees: list[Tree] = field(default_factory=list)
    orphans: list[Object] = field(default_factory=list)      # zu keinem Baum gehörig
    bitblks: list[Item] = field(default_factory=list)        # alle BITBLKs in Tabellenreihenfolge


@dataclass(eq=False)
class DefNames:
    trees: dict[int, str]
    objects: dict[tuple[int, int], str]
    strings: dict[int, str] = field(default_factory=dict)     # freie Strings und Alerts
    images: dict[int, str] = field(default_factory=dict)      # freie Bilder
    tree_types: dict[int, int] = field(default_factory=dict)  # DEF_MENU, DEF_DIALOG …
    warnings: list[str] = field(default_factory=list)         # Auffälligkeiten beim Lesen


# --------------------------------------------------------------------------- Lesen

class Reader:
    def __init__(self, data: bytes, little: bool):
        self.data = data
        self.len = len(data)
        self.little = little
        e = '<' if little else '>'
        self._w, self._sw, self._l = struct.Struct(e + 'H'), struct.Struct(e + 'h'), struct.Struct(e + 'I')

    def check(self, o: int, n: int) -> None:
        if o < 0 or o + n > self.len:
            raise RscError(tr('Zugriff außerhalb der Datei (Offset {o}, {n} Byte)', o=hexoff(o), n=n))

    def b(self, o: int) -> int:
        self.check(o, 1)
        return self.data[o]

    def w(self, o: int) -> int:
        self.check(o, 2)
        return self._w.unpack_from(self.data, o)[0]

    def sw(self, o: int) -> int:
        self.check(o, 2)
        return self._sw.unpack_from(self.data, o)[0]

    def l(self, o: int) -> int:
        self.check(o, 4)
        return self._l.unpack_from(self.data, o)[0]

    def str(self, o: int, limit: int = 128) -> str:
        """Nullterminierte Zeichenkette im Atari-Zeichensatz."""
        if not o or o >= self.len:
            return ''
        return atari_decode(self.data[o:o + limit].split(b'\0', 1)[0])

    def raw(self, o: int, limit: int = 128) -> bytes:
        """Nullterminierte Zeichenkette als Bytes, ohne Fehler bei fehlendem Ende."""
        if not o or o >= self.len:
            return b''
        return self.data[o:o + limit].split(b'\0', 1)[0]

    def cstr(self, o: int, limit: int = 1024) -> bytes:
        """Nullterminierte Zeichenkette als Bytes; Fehler, wenn das Ende fehlt."""
        self.check(o, 1)
        end = self.data.find(b'\0', o, o + limit)
        if end < 0:
            raise RscError(tr('Zeichenkette bei {o} ohne Ende (NUL) innerhalb von {n} Byte', o=hexoff(o), n=limit))
        return self.data[o:end]

    def bitmap(self, o: int, w: int, h: int, stride: int, planes: int) -> Bitmap:
        """Bitmap lesen; bei PC-GEM (Little-Endian) sind die Bildwörter byteweise vertauscht."""
        n = stride * h * planes
        self.check(o, n)
        bits = self.data[o:o + n]
        if self.little and stride % 2 == 0:
            swapped = bytearray(n)
            swapped[0::2] = bits[1::2]
            swapped[1::2] = bits[0::2]
            bits = bytes(swapped)
        return Bitmap(w, h, stride, planes, bits)


def _read_header(r: Reader) -> dict[str, int]:
    """
    Standardkopf: 18 Wörter. Großes Format für Dateien über 64 KB (rsh_vrsn & 3 == 3,
    z. B. ORCS, ResourceMaster, Interface): Version, Kennung, dann 17 Langwörter.
    """
    vrsn = r.w(0)
    if vrsn & 3 == 3:
        h = {'vrsn': vrsn, 'extvrsn': r.w(2)}
        h.update({name: r.l(4 + 4 * i) for i, name in enumerate(HEADER_FIELDS[1:])})
        return h
    return {name: r.w(i * 2) for i, name in enumerate(HEADER_FIELDS)}


def _header_problems(h: dict[str, int], size: int) -> list[str]:
    p = []
    if h['vrsn'] & ~0x0007:
        p.append(tr('unbekannte Version {v}', v=hexoff(h['vrsn'])))
    if h['rssize'] > size:
        p.append(tr('rsh_rssize ({n}) größer als die Datei ({size})', n=h['rssize'], size=size))
    for off, cnt, sz in (('object', 'nobs', SIZEOF_OBJECT), ('tedinfo', 'nted', SIZEOF_TEDINFO),
                         ('iconblk', 'nib', SIZEOF_ICONBLK), ('bitblk', 'nbb', SIZEOF_BITBLK),
                         ('trindex', 'ntree', 4), ('frstr', 'nstring', 4), ('frimg', 'nimages', 4)):
        if h[off] > size or h[off] + h[cnt] * sz > size:
            p.append(tr('rsh_{off} + rsh_{cnt} liegt außerhalb der Datei', off=off, cnt=cnt))
    return p


def _read_object(r: Reader, base: int, i: int) -> Object:
    o = base + i * SIZEOF_OBJECT
    t = r.w(o + 6)
    return Object(i, o, r.sw(o), r.sw(o + 2), r.sw(o + 4), t & 0xff, t >> 8,
                  r.w(o + 8), r.w(o + 10), r.l(o + 12),
                  r.w(o + 16), r.w(o + 18), r.w(o + 20), r.w(o + 22))


def _parse_tedinfo(r: Reader, o: int) -> Tedinfo:
    r.check(o, SIZEOF_TEDINFO)
    ptext, ptmplt, pvalid = r.l(o), r.l(o + 4), r.l(o + 8)
    return Tedinfo(o, r.cstr(ptext) if ptext else b'', r.cstr(ptmplt) if ptmplt else b'',
                   r.cstr(pvalid) if pvalid else b'',
                   font=r.sw(o + 12), fontid=r.w(o + 14), just=r.sw(o + 16), color=r.w(o + 18),
                   fontsize=r.w(o + 20), thickness=r.sw(o + 22), txtlen=r.sw(o + 24),
                   tmplen=r.sw(o + 26))


def _decode_object(r: Reader, obj: Object) -> None:
    """ob_spec auflösen (INDIRECT) und String bzw. TEDINFO lesen."""
    try:
        if obj.flags & INDIRECT:
            obj.spec = r.l(obj.raw_spec)
        if obj.type in STRING_TYPES:
            obj.text = r.cstr(obj.spec)
        elif obj.type in TEXT_TYPES:
            obj.ted = _parse_tedinfo(r, obj.spec)
    except RscError as e:
        obj.error = str(e)


def _iconblk_fields(r: Reader, o: int) -> dict[str, int]:
    ch = r.w(o + 12)
    return dict(pmask=r.l(o), pdata=r.l(o + 4), ptext=r.l(o + 8),
                char=ch & 0xff, fg=(ch >> 12) & 15, bg=(ch >> 8) & 15,
                xchar=r.sw(o + 14), ychar=r.sw(o + 16),
                xicon=r.sw(o + 18), yicon=r.sw(o + 20), wicon=r.w(o + 22), hicon=r.w(o + 24),
                xtext=r.sw(o + 26), ytext=r.sw(o + 28), wtext=r.w(o + 30), htext=r.w(o + 32))


def _icon_stride(ib: dict[str, int], warnings: list[str], what: str) -> int:
    w, h = ib['wicon'], ib['hicon']
    if not (0 < w <= 1024 and 0 < h <= 1024):
        raise RscError(tr('unplausible Icongröße {w}×{h}', w=w, h=h))
    if w % 16:
        warnings.append(tr('{what}: Breite {w} ist kein Vielfaches von 16', what=what, w=w))
    return (w + 15) // 16 * 2


def _icon_attrs(ib: dict[str, int]) -> dict:
    return dict(w=ib['wicon'], h=ib['hicon'], char=ib['char'], fg=ib['fg'], bg=ib['bg'],
                xchar=ib['xchar'], ychar=ib['ychar'], xicon=ib['xicon'], yicon=ib['yicon'],
                xtext=ib['xtext'], ytext=ib['ytext'], wtext=ib['wtext'], htext=ib['htext'])


def _parse_bitblk(r: Reader, o: int) -> dict:
    pdata, wb, hl = r.l(o), r.w(o + 4), r.w(o + 6)
    if not (0 < wb <= 256 and 0 < hl <= 2048):
        raise RscError(tr('unplausible Bildgröße {wb} Byte × {hl} Zeilen', wb=wb, hl=hl))
    return dict(kind='image', offset=o, w=wb * 8, h=hl, color=r.w(o + 12) & 15,
                variants={1: Variant(1, r.bitmap(pdata, wb * 8, hl, wb, 1))})


def _parse_iconblk(r: Reader, o: int, warnings: list[str], what: str) -> dict:
    ib = _iconblk_fields(r, o)
    stride = _icon_stride(ib, warnings, what)
    w, h = ib['wicon'], ib['hicon']
    return dict(kind='icon', offset=o, text=r.str(ib['ptext'], 64), text_raw=r.raw(ib['ptext'], 64),
                **_icon_attrs(ib),
                variants={1: Variant(1, r.bitmap(ib['pdata'], w, h, stride, 1),
                                     r.bitmap(ib['pmask'], w, h, stride, 1))})


def _parse_cicons(r: Reader, h: dict[str, int], warnings: list[str]) -> list[dict]:
    """
    Farb-Icons. Hinter rsh_rssize steht ein Langwort-Feld:
      [0] Dateigröße, [1] Offset der CICONBLK-Tabelle, [2..] weitere, 0 = Ende.
    Die Tabelle enthält einen Platzhalter pro Icon und endet mit -1L; direkt
    danach folgen die CICONBLKs:
      ICONBLK (34) · Anzahl CICONs (4) · Mono-Daten · Mono-Maske · Text (12)
      je CICON: Kopf (22) · Daten (n Ebenen) · Maske · [Sel-Daten · Sel-Maske]
    """
    ext = h['rssize']
    if ext + 8 > r.len:
        warnings.append(tr('Erweitertes Format angekündigt, aber keine Erweiterungstabelle vorhanden'))
        return []
    table = r.l(ext + 4)
    if table in (0, 0xFFFFFFFF):
        return []

    n = 0
    while r.l(table + 4 * n) != 0xFFFFFFFF:
        n += 1
        if n > 4096:
            raise RscError(tr('CICONBLK-Tabelle ohne Endekennung (-1L)'))

    icons = []
    p = table + 4 * (n + 1)
    for i in range(n):
        what = tr('Farb-Icon {i}', i=i)
        start = p
        ib = _iconblk_fields(r, p)
        nres = r.l(p + SIZEOF_ICONBLK)
        if nres > 32:
            raise RscError(tr('{what}: unplausible Anzahl Farbstufen ({n})', what=what, n=nres))
        stride = _icon_stride(ib, warnings, what)
        w, hh = ib['wicon'], ib['hicon']
        pb = stride * hh                                     # Byte pro Ebene
        p += SIZEOF_ICONBLK + 4

        variants = {1: Variant(1, r.bitmap(p, w, hh, stride, 1),
                               r.bitmap(p + pb, w, hh, stride, 1), mono=True)}
        p += 2 * pb
        text, text_raw = r.str(p, 12), r.raw(p, 12)
        p += 12

        for _ in range(nres):
            planes = r.w(p)
            has_sel = r.l(p + 10) != 0
            if not 1 <= planes <= 32:
                raise RscError(tr('{what}: unplausible Ebenenzahl {n}', what=what, n=planes))
            p += SIZEOF_CICON
            v = Variant(planes, r.bitmap(p, w, hh, stride, planes),
                        r.bitmap(p + planes * pb, w, hh, stride, 1))
            p += (planes + 1) * pb
            if has_sel:
                v.sel_data = r.bitmap(p, w, hh, stride, planes)
                v.sel_mask = r.bitmap(p + planes * pb, w, hh, stride, 1)
                p += (planes + 1) * pb
            # Ein echtes 1-Ebenen-CICON ersetzt das Mono-Ersatzicon, denn das würde das AES nehmen.
            old = variants.get(planes)
            if old is not None and not old.mono:
                warnings.append(tr('{what}: Farbstufe mit {n} Ebenen doppelt vorhanden, nur die erste wird gezeigt',
                                   what=what, n=planes))
            else:
                variants[planes] = v

        icons.append(dict(kind='cicon', offset=start, end=p, cicon_index=i, text=text, text_raw=text_raw,
                          variants=variants, **_icon_attrs(ib)))
    return icons


def _build_tree(objects: list[Object], root: int, t: int, assigned: set[int], linked: set[int]) -> list[int]:
    """
    Objekte eines Baums (Durchlauf über head/next), in Indexreihenfolge.
    ob_head/ob_next zählen relativ zur Baumwurzel; der letzte Nachfolger zeigt
    mit ob_next zurück auf das Elternobjekt. Nebenbei werden Baumnummer,
    Objektnummer und die Kinderlisten eingetragen (schleifenfest, ohne Rekursion).
    """
    n = len(objects)
    seen: set[int] = set()                      # relative Indizes
    linked.add(root)                            # linked: in der ganzen Datei schon als Kind
    stack = [0]                                 # eingetragen; jedes nur einmal, damit kaputte
                                                # Verweise keine Rauten bilden
    while stack:
        rel = stack.pop()
        if rel < 0 or root + rel >= n or rel in seen:
            continue
        seen.add(rel)
        obj = objects[root + rel]
        mine = root + rel not in assigned
        if mine:
            assigned.add(root + rel)
            obj.tree, obj.obj, obj.children = t, rel, []
        c, guard = obj.head, 0
        while c >= 0 and c != rel and root + c < n and guard < n:
            if mine and root + c not in linked:
                linked.add(root + c)
                obj.children.append(objects[root + c])
            stack.append(c)
            c = objects[root + c].next
            guard += 1
    return sorted(root + rel for rel in seen)


# --------------------------------------------------------------------------- Hauptfunktionen

def parse(data: bytes) -> Resource:
    size = len(data)
    if size < 36:
        raise RscError(tr('Datei zu kurz für einen RSC-Header (36 Byte)'))

    candidates = []
    for little in (False, True):
        r = Reader(data, little)
        try:
            h = _read_header(r)
        except RscError as e:
            candidates.append((r, {}, [str(e)]))
            continue
        candidates.append((r, h, _header_problems(h, size)))
    try:
        r, h, _ = next(c for c in candidates if not c[2])
    except StopIteration:
        raise RscError(tr('Kein gültiger RSC-Header: {why}', why='; '.join(candidates[0][2]))) from None

    warnings: list[str] = []
    extended = bool(h['vrsn'] & 4)
    large = 'extvrsn' in h
    objects = [_read_object(r, h['object'], i) for i in range(h['nobs'])]

    # Manche Editoren (z. B. ResourceMaster 3) schreiben die Farb-Icon-Erweiterung,
    # ohne Bit 2 in rsh_vrsn zu setzen. Erkennbar ist sie an der Dateigröße, die
    # als erstes Langwort hinter rsh_rssize steht.
    if not extended and any(o.type == G_CICON for o in objects):
        ext = h['rssize']
        if ext + 8 <= size and r.l(ext) == size:
            extended = True
            warnings.append(tr('Farb-Icon-Erweiterung vorhanden, obwohl rsh_vrsn sie nicht ankündigt'))

    cicons: list[dict] = []
    if extended:
        try:
            cicons = _parse_cicons(r, h, warnings)
        except RscError as e:
            warnings.append(tr('Farb-Icons konnten nicht gelesen werden: {e}', e=e))

    for obj in objects:
        _decode_object(r, obj)

    used_bitblk: set[int] = set()
    used_iconblk: set[int] = set()
    used_cicon: set[int] = set()

    def image_for_object(obj: Object) -> dict:
        spec = obj.spec
        if obj.type == G_IMAGE:
            used_bitblk.add(spec)
            return _parse_bitblk(r, spec)
        if obj.type == G_ICON:
            used_iconblk.add(spec)
            return _parse_iconblk(r, spec, warnings, tr('Objekt {n}', n=obj.index))
        # G_CICON: ob_spec ist der Index in die CICONBLK-Tabelle
        if spec >= len(cicons):
            raise RscError(tr('verweist auf Farb-Icon {n}, vorhanden sind {count}', n=spec, count=len(cicons)))
        used_cicon.add(spec)
        return cicons[spec]

    def make_item(item: Item, fn) -> Item:
        try:
            for k, v in fn().items():
                setattr(item, k, v)
        except RscError as e:
            warnings.append(f'{item.label}: {e}')
            item.kind, item.error, item.variants = 'error', str(e), {}
        return item

    groups: list[Group] = []
    trees: list[Tree] = []
    in_tree: set[int] = set()
    assigned: set[int] = set()
    linked: set[int] = set()

    # Bäume in der Reihenfolge von rsh_trindex
    for t in range(h['ntree']):
        group = Group('tree', tr('Baum {n}', n=t), index=t)
        groups.append(group)
        tree = Tree(t)
        trees.append(tree)
        root_off = r.l(h['trindex'] + 4 * t)
        rel = root_off - h['object']
        if rel < 0 or rel % SIZEOF_OBJECT or rel // SIZEOF_OBJECT >= h['nobs']:
            group.error = tree.error = tr('Wurzelobjekt bei {o} ist kein gültiges Objekt', o=hexoff(root_off))
            warnings.append(tr('Baum {n}: {error}', n=t, error=group.error))
            continue
        root = rel // SIZEOF_OBJECT
        members = _build_tree(objects, root, t, assigned, linked)
        group.object_count = len(members)
        tree.root = objects[root]
        tree.objects = [objects[i] for i in members]
        for idx in members:
            in_tree.add(idx)
            obj = objects[idx]
            if obj.type in IMAGE_TYPES:
                item = make_item(
                    Item(f'Obj {idx - root}', OBJ_TYPES[obj.type], tree=t, obj=idx - root),
                    lambda obj=obj: image_for_object(obj))
                group.items.append(item)
                if obj.item is None:
                    obj.item = item

    # Objekte, die zu keinem Baum gehören
    orphan_objects = [o for o in objects if o.index not in in_tree]
    orphans = [o for o in orphan_objects if o.type in IMAGE_TYPES]
    if orphans:
        items = []
        for o in orphans:
            o.item = make_item(Item(tr('Objekt {n}', n=o.index), OBJ_TYPES[o.type]), lambda o=o: image_for_object(o))
            items.append(o.item)
        groups.append(Group('orphans', tr('Objekte außerhalb aller Bäume'), items))

    # Freie Bilder
    if h['nimages']:
        def free_image(i: int) -> dict:
            o = r.l(h['frimg'] + 4 * i)
            used_bitblk.add(o)
            return _parse_bitblk(r, o)
        groups.append(Group('free', tr('Freie Bilder'), [
            make_item(Item(tr('Bild {n}', n=i), 'BITBLK'), lambda i=i: free_image(i))
            for i in range(h['nimages'])]))

    # Bildblöcke, auf die nichts verweist
    unref: list[Item] = []
    for i in range(h['nib']):
        o = h['iconblk'] + i * SIZEOF_ICONBLK
        if o not in used_iconblk:
            unref.append(make_item(Item(f'ICONBLK {i}', 'ICONBLK'),
                                   lambda o=o, i=i: _parse_iconblk(r, o, warnings, f'ICONBLK {i}')))
    for i in range(h['nbb']):
        o = h['bitblk'] + i * SIZEOF_BITBLK
        if o not in used_bitblk:
            unref.append(make_item(Item(f'BITBLK {i}', 'BITBLK'), lambda o=o: _parse_bitblk(r, o)))
    for i, c in enumerate(cicons):
        if i not in used_cicon:
            unref.append(make_item(Item(f'CICONBLK {i}', 'CICONBLK'), lambda c=c: c))
    if unref:
        groups.append(Group('unref', tr('Nicht referenzierte Bildblöcke'), unref))

    planes = {1}
    for g in groups:
        for it in g.items:
            planes.update(it.variants)

    # Freie Strings (darunter die Alerts)
    strings: list[FreeString] = []
    for i in range(h['nstring']):
        o = 0
        try:
            o = r.l(h['frstr'] + 4 * i)
            strings.append(FreeString(i, o, r.cstr(o)))
        except RscError as e:
            warnings.append(tr('Freier String {n}: {e}', n=i, e=e))
            strings.append(FreeString(i, o, b'', str(e)))

    # Alle BITBLKs in der Reihenfolge der Tabelle (so nummeriert sie z. B. EmuTOS
    # beim Laden der Mauszeiger); Fehler sind oben schon als Warnung gemeldet
    bitblks: list[Item] = []
    for i in range(h['nbb']):
        item = Item(f'BITBLK {i}', 'BITBLK')
        try:
            for k, v in _parse_bitblk(r, h['bitblk'] + i * SIZEOF_BITBLK).items():
                setattr(item, k, v)
        except RscError as e:
            item.kind, item.error, item.offset = 'error', str(e), h['bitblk'] + i * SIZEOF_BITBLK
        bitblks.append(item)

    return Resource(
        endian='Little-Endian (PC-GEM)' if r.little else 'Big-Endian (Atari)',
        header=h, extended=extended, file_size=size,
        object_count=len(objects), cicon_count=len(cicons),
        groups=groups, planes=sorted(planes), warnings=warnings, strings=strings, large=large,
        objects=objects, trees=trees, orphans=orphan_objects, bitblks=bitblks,
    )


DEF_UNKNOWN, DEF_PANEL, DEF_MENU, DEF_DIALOG, DEF_ALERT, DEF_STRING, DEF_IMAGE = range(7)


NAME_SUFFIXES = ('.hrd', '.def', '.rsd', '.dfn', '.rso', '.rsm')   # Namensdateien, gesucht in dieser Reihenfolge
DEF_IMAGE_ALT = 7          # „Mauszeiger“ (RT_MOUSE bei ORCS), ein freies Bild; erd kennt ihn nicht


def parse_def(data: bytes, what: str = 'DEF') -> DefNames:
    """
    *.DEF des Atari-RCS (und *.RSD, gleiches Format): Wort Anzahl, dann je Eintrag 16 Byte:
      +0 Wort (unbenutzt) · +2 Wort Index · +4 Art · +5 Typ · +6 Name (bis 8 Zeichen + NUL)
    Art 1 = Objekt, Index = Baum·256 + Objekt.
    Art 0 = Baum oder freies Element, je nach Typ:
      0 unbekannt, 1 Panel, 2 Menü, 3 Dialog (Index = Baumnummer),
      4 Alert, 5 freier String (Index in rsh_frstr), 6 freies Bild (Index in rsh_frimg);
      7 Mauszeiger, ebenfalls ein freies Bild (so schreibt es ORCS, RT_MOUSE).
    Manche RCS (z. B. das von EmuTOS) lassen die letzten 2 Byte des letzten Eintrags weg;
    erd liest die Einträge deshalb ab Offset 0 mit 4 Byte Vorspann (EmuTOS tools/erd.c, load_def).
    """
    r = Reader(data, little=False)
    count = r.w(0)
    if count * 16 > r.len:
        raise RscError(tr('{what}-Datei: Anzahl der Einträge passt nicht zur Dateigröße', what=what))
    names = DefNames({}, {})
    for i in range(count):
        e = 2 + i * 16
        index, kind, typ = r.w(e + 2), r.b(e + 4), r.b(e + 5)
        name = r.str(e + 6, 9)
        if not name:
            continue
        if kind == 1:
            names.objects[(index >> 8, index & 0xff)] = name
        elif typ in (DEF_ALERT, DEF_STRING):
            names.strings[index] = name
        elif typ in (DEF_IMAGE, DEF_IMAGE_ALT):
            names.images[index] = name
        else:
            names.trees[index] = name
            names.tree_types[index] = typ
    return names


def parse_dfn(data: bytes) -> DefNames:
    """
    *.DFN, eine vereinfachte Form der DEF (EmuTOS tools/erd.c, load_dfn): Wort Anzahl
    (Little-Endian), die Einträge zu 14 Byte ab Offset 0, also mit 2 Byte Vorspann:
      +0 (Vorspann, beim ersten Eintrag die Anzahl) · +2 Objekt · +3 Baum · +4 Typ ·
      +5 Kennung · +6 Name (8 Zeichen)
    Typ 0 Objekt, 1 freier String, 2 Menü (Kennung 0) oder freies Bild (Kennung ≠ 0),
    3 Dialog, 4 Alert. Bäume und freie Elemente: Index = Baum·256 + Objekt.
    """
    r = Reader(data, little=True)
    count = r.w(0)
    if count * 14 > r.len:
        raise RscError(tr('{what}-Datei: Anzahl der Einträge passt nicht zur Dateigröße', what='DFN'))
    names = DefNames({}, {})
    for i in range(count):
        e = i * 14
        obj, tree, typ, ind = data[e + 2], data[e + 3], data[e + 4], data[e + 5]
        name = data[e + 6:e + 14].split(b'\0', 1)[0].decode('latin-1')
        index = tree << 8 | obj
        if not name:
            continue
        if typ == 0:
            names.objects[(tree, obj)] = name
        elif typ in (1, 4):
            names.strings[index] = name
        elif typ == 2 and ind:
            names.images[index] = name
        elif typ in (2, 3):
            names.trees[index] = name
            names.tree_types[index] = DEF_MENU if typ == 2 else DEF_DIALOG
    return names


HRD_DIALOG, HRD_MENU, HRD_ALERT, HRD_FREESTR, HRD_FREEBIT, HRD_OBJECT, HRD_EOF, HRD_PREFIX = range(8)


def parse_hrd(data: bytes) -> DefNames:
    """
    *.HRD (EmuTOS tools/erd.c, load_hrd), Big-Endian: Kopf 8 Byte (Wort Version = 1),
    dann je Eintrag: Typ (Byte) · Füllbyte · Wort Baum · Wort Objekt · Name mit NUL
    (bis 16 Zeichen, Groß- und Kleinschreibung). Typ 0 Dialog, 1 Menü, 2 Alert,
    3 freier String, 4 freies Bild, 5 Objekt, 6 Dateiende, 7 Präfix.
    Bei Alerts, freien Strings und Bildern steht der Index im Wort „Baum“.
    """
    r = Reader(data, little=False)
    if r.len < 8:
        raise RscError(tr('HRD-Datei: zu kurz für den Kopf (8 Byte)'))
    version = r.w(0)
    if version != 1:
        raise RscError(tr('HRD-Datei: unbekannte Version {v}', v=version))
    names = DefNames({}, {})
    pos = 8
    while pos + 6 <= r.len:
        typ, tree, obj = data[pos], r.w(pos + 2), r.w(pos + 4)
        if typ == HRD_EOF:
            break
        end = data.find(b'\0', pos + 6)
        if end < 0:
            end = r.len
        name = data[pos + 6:end][:64].decode('latin-1')
        pos = end + 1
        if not name:
            continue
        if typ == HRD_OBJECT:
            names.objects[(tree, obj)] = name
        elif typ in (HRD_ALERT, HRD_FREESTR):
            names.strings[tree] = name
        elif typ == HRD_FREEBIT:
            names.images[tree] = name
        elif typ in (HRD_DIALOG, HRD_MENU):
            names.trees[tree] = name
            names.tree_types[tree] = DEF_MENU if typ == HRD_MENU else DEF_DIALOG
    return names


RSO_MAGIC = 0x52534F48      # „RSOH“
RSO_ENDMARK = 0xFFFF
RT_BUBBLEMORE = 8          # BubbleGEM-Sammlungen in RSO-Dateien: Aufbau nicht bekannt


def parse_rso(data: bytes) -> DefNames:
    """
    *.RSO von ORCS (Thorsten Otto), Aufbau nach rscview src/fileio.c (rso_load), Big-Endian:
      Kopf: Magic „RSOH“ · Langwort Kopfgröße · Wort Version … (Version 1: 262 Byte)
      Kommentare der Datei
      je Eintrag: Wort Index · Wort Art · Name · Kommentare;
                  bei Bäumen (Art 0–3) danach je Objekt: Wort Objekt · Name · Kommentare,
                  Ende mit 0xFFFF
      Ende mit 0xFFFF; danach folgen BubbleGEM-Hilfetexte (hier nicht gelesen)
    Namen: Längenbyte und Text; Kommentare: solche Zeilen bis zur Länge 0.
    Die Arten zählen wie in DEF: 0 unbekannt, 1 frei, 2 Menü, 3 Dialog, 4 Alert,
    5 freier String, 6 freies Bild, 7 Mauszeiger (freies Bild).
    """
    r = Reader(data, little=False)
    if r.len < 10 or r.l(0) != RSO_MAGIC:
        raise RscError(tr('RSO-Datei: Kennung „RSOH“ fehlt'))
    version = r.w(8)
    pos = 262 if version == 1 else r.l(4)
    names = DefNames({}, {})

    def text() -> str:
        nonlocal pos
        n = r.b(pos)
        r.check(pos + 1, n)
        value = atari_decode(data[pos + 1:pos + 1 + n])
        pos += 1 + n
        return value

    def skip_comments():
        nonlocal pos
        while True:
            n = r.b(pos)
            pos += 1 + n
            if n == 0:
                return

    def word() -> int:
        nonlocal pos
        v = r.w(pos)
        pos += 2
        return v

    try:
        skip_comments()
        while (index := word()) != RSO_ENDMARK:
            kind = word()
            name = text()
            skip_comments()
            if kind <= DEF_DIALOG:
                if name:
                    names.trees[index] = name
                    names.tree_types[index] = kind
                while (obj := word()) != RSO_ENDMARK:
                    oname = text()
                    skip_comments()
                    if oname:
                        names.objects[(index, obj)] = oname
            elif kind in (DEF_ALERT, DEF_STRING):
                if name:
                    names.strings[index] = name
            elif kind in (DEF_IMAGE, DEF_IMAGE_ALT):
                if name:
                    names.images[index] = name
            else:
                names.warnings.append(tr('RSO-Datei: Einträge der Art {kind} sind nicht bekannt; der Rest wurde nicht gelesen',
                                         kind=f'{kind} (BubbleGEM)' if kind >= RT_BUBBLEMORE else kind))
                break
    except RscError:
        names.warnings.append(tr('RSO-Datei endet vorzeitig; gelesen wurde, was vollständig war'))
    return names


RSM_KINDS = {1: DEF_MENU, 2: DEF_DIALOG}     # Baumart in #T-Zeilen von ResourceMaster


def parse_rsm(data: bytes) -> DefNames:
    """
    *.RSM von ResourceMaster: Textdatei, erste Zeile „ResourceMaster v3.x“, dann Zeilen
    „#Kennbuchstabe Feld@Feld@…“. Ausgewertet werden (erschlossen aus vorhandenen Dateien,
    eine Beschreibung des Formats liegt nicht vor):
      #T Baum@Art@Name@…@Objektanzahl@…   Art 1 Menü, 2 Dialog
      #O Objekt@Objekttyp@Name@…          Objekt im zuletzt genannten Baum
    Andere Zeilen (Kopf, Namensregeln, Prüfsumme) und mögliche Einträge für freie
    Strings oder Bilder werden übergangen.
    """
    lines = data.replace(b'\r', b'').split(b'\n')
    if not lines or not lines[0].startswith(b'ResourceMaster'):
        raise RscError(tr('RSM-Datei: erste Zeile „ResourceMaster …“ fehlt'))
    names = DefNames({}, {})
    tree = None
    unknown: set[str] = set()
    for line in lines[1:]:
        if not line.startswith(b'#') or len(line) < 3:
            continue
        tag, fields = line[1:2].decode('latin-1'), line[3:].split(b'@')
        try:
            if tag == 'T':
                tree = int(fields[0])
                name = atari_decode(fields[2])
                if name:
                    names.trees[tree] = name
                    kind = RSM_KINDS.get(int(fields[1]))
                    if kind is not None:
                        names.tree_types[tree] = kind
            elif tag == 'O' and tree is not None:
                name = atari_decode(fields[2])
                if name:
                    names.objects[(tree, int(fields[0]))] = name
            elif tag not in 'CNRMcF':
                unknown.add(tag)
        except (ValueError, IndexError):
            names.warnings.append(tr('RSM-Datei: Zeile nicht lesbar: {line}', line=atari_decode(line[:40])))
    if unknown:
        names.warnings.append(tr('RSM-Datei: Zeilen der Art {kinds} nicht ausgewertet', kinds=', '.join(sorted(unknown))))
    return names


def parse_names(path: str | Path) -> DefNames:
    """Namensdatei nach ihrer Endung lesen: HRD, DEF, RSD, DFN, RSO oder RSM."""
    p = Path(path)
    data = p.read_bytes()
    suffix = p.suffix.lower()
    if suffix == '.hrd':
        return parse_hrd(data)
    if suffix == '.dfn':
        return parse_dfn(data)
    if suffix == '.rso':
        return parse_rso(data)
    if suffix == '.rsm':
        return parse_rsm(data)
    return parse_def(data, 'RSD' if suffix == '.rsd' else 'DEF')


def parse_file(path: str | Path) -> Resource:
    return parse(Path(path).read_bytes())


def find_names(rsc_path: str | Path) -> Path | None:
    """
    Sucht die zur RSC gehörende Namensdatei (gleicher Name, beliebige Schreibweise),
    in derselben Reihenfolge wie erd: HRD, DEF, RSD, DFN.
    """
    p = Path(rsc_path)
    stem = p.stem.lower()
    try:
        found = {c.suffix.lower(): c for c in p.parent.iterdir()
                 if c.stem.lower() == stem and c.suffix.lower() in NAME_SUFFIXES}
    except OSError:
        return None
    return next((found[s] for s in NAME_SUFFIXES if s in found), None)

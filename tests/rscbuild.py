# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Christian Quante
"""
Kleiner RSC-Erzeuger für die Tests: baut Resource-Dateien aus einer Beschreibung,
im Atari-Format (Big-Endian), im PC-GEM-Format (Little-Endian) und im großen Format
(32-Bit-Offsets), auf Wunsch mit Farb-Icon-Erweiterung.

Ein Objekt wird als Node beschrieben; Verweise auf Strings, TEDINFOs, Bildblöcke und
Farb-Icons werden erst beim Bauen in Dateioffsets umgerechnet.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

G_BOX, G_TEXT, G_BOXTEXT, G_IMAGE, G_USERDEF, G_IBOX, G_BUTTON, G_BOXCHAR, G_STRING = range(20, 29)
G_FTEXT, G_FBOXTEXT, G_ICON, G_TITLE, G_CICON = range(29, 34)
SELECTABLE, DEFAULT, EXIT, EDITABLE, LASTOB = 0x01, 0x02, 0x04, 0x08, 0x20
OUTLINED, SHADOWED = 0x10, 0x20


@dataclass
class Node:
    type: int
    x: int = 0
    y: int = 0
    w: int = 1
    h: int = 1
    flags: int = 0
    state: int = 0
    spec: object = 0          # Zahl, bytes (String), Ted, ('bitblk', n), ('iconblk', n), ('cicon', n)
    children: list['Node'] = field(default_factory=list)


@dataclass
class Ted:
    text: bytes
    template: bytes = b''
    valid: bytes = b''
    font: int = 3
    just: int = 0
    color: int = 0x1180
    thickness: int = 0
    txtlen: int = 0           # 0 = Länge des Textes + 1
    tmplen: int = 0


@dataclass
class Bitblk:
    data: bytes               # wb * hl Byte
    wb: int
    hl: int
    color: int = 1


@dataclass
class Iconblk:
    data: bytes               # (w+15)//16*2 * h Byte
    mask: bytes
    text: bytes
    w: int = 32
    h: int = 32
    char: int = 0x1000        # Zeichen | (fg << 12) | (bg << 8); voreingestellt Schwarz auf Weiß
    xchar: int = 0
    ychar: int = 0
    xicon: int = 0
    yicon: int = 0
    xtext: int = 0
    ytext: int = 32
    wtext: int = 32
    htext: int = 8


@dataclass
class Cicon:
    icon: Iconblk             # Mono-Teil
    planes: int               # eine Farbstufe
    data: bytes               # planes * Ebenenbytes
    mask: bytes


class RscBuilder:
    def __init__(self):
        self.trees: list[Node] = []
        self.frstr: list[bytes] = []
        self.frimg: list[int] = []          # Nummern in bitblks
        self.bitblks: list[Bitblk] = []
        self.iconblks: list[Iconblk] = []
        self.cicons: list[Cicon] = []

    # ------------------------------------------------------------------ Beschreibung

    def bitblk(self, b: Bitblk) -> tuple[str, int]:
        self.bitblks.append(b)
        return ('bitblk', len(self.bitblks) - 1)

    def iconblk(self, ib: Iconblk) -> tuple[str, int]:
        self.iconblks.append(ib)
        return ('iconblk', len(self.iconblks) - 1)

    def cicon(self, c: Cicon) -> tuple[str, int]:
        self.cicons.append(c)
        return ('cicon', len(self.cicons) - 1)

    # ------------------------------------------------------------------ Bauen

    def build(self, little: bool = False, large: bool = False, extra: bytes | None = None) -> bytes:
        """extra: Daten am Dateiende, auf die ein dritter Eintrag der Erweiterungstabelle zeigt
        (wie die Farbpalette mancher Editoren); nur zusammen mit Farb-Icons."""
        e = '<' if little else '>'
        W = lambda v: struct.pack(e + 'H', v & 0xFFFF)
        L = lambda v: struct.pack(e + 'I', v & 0xFFFFFFFF)

        # Objekte flach machen (Vorordnung), Verweise relativ zur Baumwurzel
        objects: list[tuple[Node, int, int, int]] = []        # Node, next, head, tail
        roots = []
        teds: list[Ted] = []
        for tree in self.trees:
            base = len(objects)
            roots.append(base)
            flat: list[Node] = []
            parent: dict[int, int] = {}

            def walk(n: Node, par: int):
                i = len(flat)
                flat.append(n)
                parent[i] = par
                for c in n.children:
                    walk(c, i)
            walk(tree, -1)
            index = {id(n): i for i, n in enumerate(flat)}
            for i, n in enumerate(flat):
                kids = [index[id(c)] for c in n.children]
                head, tail = (kids[0], kids[-1]) if kids else (-1, -1)
                par = parent[i]
                if par < 0:
                    nxt = -1
                else:
                    sib = [index[id(c)] for c in flat[par].children]
                    k = sib.index(i)
                    nxt = sib[k + 1] if k + 1 < len(sib) else par
                objects.append((n, nxt, head, tail))
                if isinstance(n.spec, Ted):
                    teds.append(n.spec)
            last = objects[-1]
            last[0].flags |= LASTOB

        # Aufteilung: Kopf, Strings, Bilddaten, Objekte, TEDINFOs, ICONBLKs, BITBLKs, Indizes
        head_size = 4 + 17 * 4 if large else 36
        strings = bytearray()
        str_off: dict[int, int] = {}

        def add_str(key, s: bytes) -> int:
            if key not in str_off:
                str_off[key] = head_size + len(strings)
                strings.extend(s + b'\0')
            return str_off[key]

        for n, *_ in objects:
            if isinstance(n.spec, bytes):
                add_str(('o', id(n)), n.spec)
        for t in teds:
            for k, s in enumerate((t.text, t.template, t.valid)):
                buf = s.ljust((t.txtlen if k == 0 else t.tmplen if k == 1 else 0) - 1, b'\0') if s or k < 2 else s
                add_str(('t', id(t), k), buf)
        for i, ib in enumerate(self.iconblks):
            add_str(('i', i), ib.text)
        for i, s in enumerate(self.frstr):
            add_str(('f', i), s)
        if len(strings) % 2:
            strings.append(0)

        def swap(b: bytes) -> bytes:           # PC-GEM: Bildwörter byteweise vertauscht
            if not little:
                return b
            out = bytearray(b)
            out[0::2], out[1::2] = b[1::2], b[0::2]
            return bytes(out)

        imdata = head_size + len(strings)
        images = bytearray()
        bb_data, ib_data = [], []
        for b in self.bitblks:
            bb_data.append(imdata + len(images))
            images.extend(swap(b.data))
        for ib in self.iconblks:
            ib_data.append((imdata + len(images), imdata + len(images) + len(ib.data)))
            images.extend(swap(ib.data) + swap(ib.mask))

        o_obj = imdata + len(images)
        o_ted = o_obj + 24 * len(objects)
        o_ib = o_ted + 28 * len(teds)
        o_bb = o_ib + 34 * len(self.iconblks)
        o_tr = o_bb + 14 * len(self.bitblks)
        o_fs = o_tr + 4 * len(roots)
        o_fi = o_fs + 4 * len(self.frstr)
        rssize = o_fi + 4 * len(self.frimg)
        ted_index = {id(t): i for i, t in enumerate(teds)}

        def spec_of(n: Node) -> int:
            s = n.spec
            if isinstance(s, bytes):
                return str_off[('o', id(n))]
            if isinstance(s, Ted):
                return o_ted + 28 * ted_index[id(s)]
            if isinstance(s, tuple):
                kind, k = s
                return {'bitblk': o_bb + 14 * k, 'iconblk': o_ib + 34 * k, 'cicon': k}[kind]
            return s

        body = bytearray()
        for n, nxt, hd, tl in objects:
            body += W(nxt) + W(hd) + W(tl) + W(n.type) + W(n.flags) + W(n.state) + L(spec_of(n))
            body += W(n.x) + W(n.y) + W(n.w) + W(n.h)
        for t in teds:
            p = [str_off[('t', id(t), k)] for k in range(3)]
            body += L(p[0]) + L(p[1]) + L(p[2]) + W(t.font) + W(0) + W(t.just) + W(t.color) + W(0)
            body += W(t.thickness) + W(t.txtlen or len(t.text) + 1) + W(t.tmplen or len(t.template) + 1)

        def iconblk_bytes(ib: Iconblk, pdata: int, pmask: int, ptext: int) -> bytes:
            return (L(pmask) + L(pdata) + L(ptext) + W(ib.char) + W(ib.xchar) + W(ib.ychar)
                    + W(ib.xicon) + W(ib.yicon) + W(ib.w) + W(ib.h) + W(ib.xtext) + W(ib.ytext)
                    + W(ib.wtext) + W(ib.htext))

        for i, ib in enumerate(self.iconblks):
            body += iconblk_bytes(ib, ib_data[i][0], ib_data[i][1], str_off[('i', i)])
        for i, b in enumerate(self.bitblks):
            body += L(bb_data[i]) + W(b.wb) + W(b.hl) + W(0) + W(0) + W(b.color)
        for r in roots:
            body += L(o_obj + 24 * r)
        for i in range(len(self.frstr)):
            body += L(str_off[('f', i)])
        for k in self.frimg:
            body += L(o_bb + 14 * k)

        out = bytearray(head_size) + strings + images + body
        assert len(out) == rssize

        # Farb-Icon-Erweiterung hinter rsh_rssize: [Dateigröße, CICONBLK-Tabelle, 0]
        vrsn = 0
        if self.cicons:
            vrsn |= 4
            ext = len(out)
            slots = 4 if extra is not None else 3
            table = ext + 4 * slots
            out += L(0) + L(table) + (L(0) if extra is not None else b'') + L(0)
            out += b''.join(L(0) for _ in self.cicons) + L(0xFFFFFFFF)
            for c in self.cicons:
                ib = c.icon
                out += iconblk_bytes(ib, 0, 0, 0) + L(1)
                out += swap(ib.data) + swap(ib.mask) + ib.text[:11].ljust(12, b'\0')
                out += W(c.planes) + L(0) + L(0) + L(0) + L(0) + L(0)
                out += swap(c.data) + swap(c.mask)
            if extra is not None:
                out[ext + 8:ext + 12] = L(len(out))
                out += extra
            out[ext:ext + 4] = L(len(out))

        h = [vrsn, o_obj, o_ted, o_ib, o_bb, o_fs, head_size, imdata, o_fi, o_tr,
             len(objects), len(roots), len(teds), len(self.iconblks), len(self.bitblks),
             len(self.frstr), len(self.frimg), rssize]
        if large:
            out[0:4] = W(vrsn | 3) + W(0x4F52)
            out[4:head_size] = b''.join(L(v) for v in h[1:])
        else:
            out[0:36] = b''.join(W(v) for v in h)
        return bytes(out)


# ---------------------------------------------------------------------- Beispiele

def pattern(n: int, seed: int) -> bytes:
    return bytes((i * 37 + seed * 11 + (i >> 3)) & 0xFF for i in range(n))


def sample() -> RscBuilder:
    """Eine Resource mit Dialog, Menü, Alert, freien Strings und Bildern, Icon und Farb-Icon."""
    b = RscBuilder()
    icon = Iconblk(pattern(128, 1), bytes([0xFF]) * 128, b'ICON', char=ord('A') | 0x1000)
    image = b.bitblk(Bitblk(pattern(32, 2), 2, 16))
    cicon_mono = Iconblk(pattern(128, 3), bytes([0xFF]) * 128, b'FARBE')
    dialog = Node(G_BOX, 0, 0, 40, 12, state=OUTLINED, spec=0x00021100, children=[
        Node(G_STRING, 2, 1, 20, 1, spec=b'Hallo Welt'),
        Node(G_FTEXT, 2, 3, 20, 1, flags=EDITABLE,
             spec=Ted(b'abc', b'Name: ________', b'XXXXXXXX', txtlen=9, tmplen=15)),
        Node(G_BOXTEXT, 2, 5, 12, 1, spec=Ted(b'Kasten', just=2, color=0x1172)),
        Node(G_IMAGE, 30, 1, 2, 1, spec=image),
        Node(G_ICON, 24, 3, 4, 3, spec=b.iconblk(icon)),
        Node(G_CICON, 30, 4, 4, 3, spec=b.cicon(Cicon(cicon_mono, 4, pattern(512, 4), bytes([0xFF]) * 128))),
        Node(G_BOXCHAR, 2, 7, 2, 1, spec=(ord('X') << 24) | 0x00011180),
        Node(G_BUTTON, 28, 10, 8, 1, flags=SELECTABLE | DEFAULT | EXIT, spec=b'OK'),
    ])
    menu = Node(G_IBOX, 0, 0, 80, 25, children=[
        Node(G_BOX, 0, 0, 80, 0x0201, spec=0x00001100, children=[
            Node(G_IBOX, 2, 0, 14, 0x0301, children=[
                Node(G_TITLE, 0, 0, 6, 0x0301, spec=b' Desk '),
                Node(G_TITLE, 6, 0, 6, 0x0301, spec=b' File '),
            ]),
        ]),
        Node(G_IBOX, 0, 0x0301, 80, 19, children=[
            Node(G_BOX, 2, 0, 20, 8, spec=0x00FF1100, children=[
                Node(G_STRING, 0, 0, 20, 1, spec=b'  Info...'),
                Node(G_STRING, 0, 1, 20, 1, state=0x08, spec=b'--------------------'),
                Node(G_STRING, 0, 2, 20, 1, spec=b'  Desk Accessory 1'),
            ]),
            Node(G_BOX, 8, 0, 12, 2, spec=0x00FF1100, children=[
                Node(G_STRING, 0, 0, 12, 1, spec=b'  Open'),
                Node(G_STRING, 0, 1, 12, 1, spec=b'  Quit'),
            ]),
        ]),
    ])
    b.trees = [dialog, menu]
    b.frstr = [b'[1][Achtung:|Das ist ein Test.][OK|Abbruch]', b'freier String']
    b.frimg = [b.bitblk(Bitblk(pattern(64, 5), 4, 16))[1]]
    return b


ARROW_MASK = (0xC000, 0xE000, 0xF000, 0xF800, 0xFC00, 0xFE00, 0xFF00, 0xFF80,
              0xFFC0, 0xFE00, 0xEF00, 0xCF00, 0x8780, 0x0780, 0x0380, 0x0000)
ARROW_DATA = (0x0000, 0x4000, 0x6000, 0x7000, 0x7800, 0x7C00, 0x7E00, 0x7F00,
              0x7F80, 0x7C00, 0x6C00, 0x4600, 0x0600, 0x0300, 0x0300, 0x0000)


def mform(xhot: int = 0, yhot: int = 0, mask_color: int = 0, data_color: int = 1) -> bytes:
    """MFORM wie in EmuTOS: Hotspot, Ebenen, Maskenfarbe (mf_bg), Datenfarbe (mf_fg), Maske, Daten."""
    return struct.pack('>5h32H', xhot, yhot, 1, mask_color, data_color, *ARROW_MASK, *ARROW_DATA)


def cursors(count: int = 8) -> RscBuilder:
    """Zeigerdatei wie EMUCURS.RSC: nur BITBLKs mit 2 × 37 Byte, als freie Bilder eingetragen."""
    b = RscBuilder()
    for i in range(count):
        b.frimg.append(b.bitblk(Bitblk(mform(i, i), 2, 37))[1])
    return b

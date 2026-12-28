# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Christian Quante
"""
Objekte zeichnen wie das AES – Übertragung von EmuTOS aes/gemoblib.c (just_draw,
add_3d_effect, draw_3d_outline, ob_format), aes/gemgraf.c (gr_box, gr_rect,
gr_gtext, gr_gicon …) und aes/gemrslib.c (best_match, expand_cicondata) auf
einen virtuellen Bildschirm mit Bitebenen.

Der Bildschirm speichert Hardware-Registernummern, nicht Farben: Nur so verhalten
sich XOR-Füllungen (Status SELECTED) und das ODER-Blitten der Farb-Icons wie auf
dem Atari. Erst zum Schluss werden die Register über die Palette zu Farben.

Alle Objekttypen außer G_USERDEF (zeichnet das Programm, hier ein Platzhalter),
alle Objektstatus, Rahmen, Füllmuster und die 3D-Erweiterungen von EmuTOS.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from fonts import FONT_6X6, FONT_8X8, FONT_8X16, Font
from i18n import N_, tr
from palettes import VDI_TO_HW
from render import Rendered, hw_palette, rgb_hex
from rsc import Bitmap, Item, Tedinfo, Variant, atari_chr

# Objekttypen (obdefs.h)
G_BOX, G_TEXT, G_BOXTEXT, G_IMAGE, G_USERDEF, G_IBOX, G_BUTTON, G_BOXCHAR, \
    G_STRING, G_FTEXT, G_FBOXTEXT, G_ICON, G_TITLE, G_CICON = range(20, 34)
TEXT_TYPES = (G_TEXT, G_BOXTEXT, G_FTEXT, G_FBOXTEXT)

# Objektflags
SELECTABLE, DEFAULT, EXIT, EDITABLE, RBUTTON, LASTOB, TOUCHEXIT, HIDETREE, INDIRECT = \
    0x0001, 0x0002, 0x0004, 0x0008, 0x0010, 0x0020, 0x0040, 0x0080, 0x0100
FL3DOBJ, FL3DMASK = 0x0200, 0x0600
FL3DNONE, FL3DIND, FL3DBAK, FL3DACT = 0x0000, 0x0200, 0x0400, 0x0600

# Objektstatus
NORMAL, SELECTED, CROSSED, CHECKED, DISABLED, OUTLINED, SHADOWED, WHITEBAK = \
    0x00, 0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40

# VDI-Farben, Schreibmodi, Füllarten, Schriften, Ausrichtung
WHITE, BLACK, RED, GREEN, BLUE, CYAN, YELLOW, MAGENTA, \
    LWHITE, LBLACK, LRED, LGREEN, LBLUE, LCYAN, LYELLOW, LMAGENTA = range(16)
MD_REPLACE, MD_TRANS, MD_XOR, MD_ERASE = 1, 2, 3, 4
FIS_HOLLOW, FIS_SOLID, FIS_PATTERN = 0, 1, 2
IP_HOLLOW, IP_4PATT, IP_SOLID = 0, 4, 7
IBM, SMALL = 3, 5
TE_LEFT, TE_RIGHT, TE_CNTR = 0, 1, 2

ADJ3DSTD, ADJ3DOUT, ADJ3DSHA = 2, 3, 2
MAX_DEPTH = 8              # ob_draw zeichnet höchstens so tief (obdefs.h)

# VDI-Füllmuster 1..8 (vdi/vdi_fill.c, DITHER), je 4 Zeilen
DITHER = (
    (0x0000, 0x4444, 0x0000, 0x1111), (0x0000, 0x5555, 0x0000, 0x5555),
    (0x8888, 0x5555, 0x2222, 0x5555), (0xAAAA, 0x5555, 0xAAAA, 0x5555),
    (0xAAAA, 0xDDDD, 0xAAAA, 0x7777), (0xAAAA, 0xFFFF, 0xAAAA, 0xFFFF),
    (0xEEEE, 0xFFFF, 0xBBBB, 0xFFFF), (0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF),
)

# Komplementfarben für 3D-Auswahl (gemoblib.c)
VDI4COMP = (BLACK, WHITE, GREEN, RED)
VDI16COMP = (BLACK, WHITE, LCYAN, LMAGENTA, LYELLOW, LRED, LBLUE, LGREEN,
             LBLACK, LWHITE, CYAN, MAGENTA, YELLOW, RED, BLUE, GREEN)

COVERED = 0xFF             # Deckung eines bemalten Pixels


@dataclass(frozen=True)
class ScreenMode:
    key: str
    name: str
    planes: int
    font: Font
    width: int             # Bildschirmbreite (Objektbreite 80 Zeichen = volle Breite)
    height: int
    aspect: int = 1        # Pixelhöhe im Verhältnis zur Breite (ST-Mittel: 2)

    @property
    def ncolors(self) -> int:
        return 1 << self.planes


SCREEN_MODES = {m.key: m for m in (
    ScreenMode('vga16', N_('TT/Falcon · 16 Farben · 8×16'), 4, FONT_8X16, 640, 480),
    ScreenMode('vga256', N_('TT/Falcon · 256 Farben · 8×16'), 8, FONT_8X16, 640, 480),
    ScreenMode('st-high', N_('ST-Hoch · monochrom · 8×16'), 1, FONT_8X16, 640, 400),
    ScreenMode('st-mid', N_('ST-Mittel · 4 Farben · 8×8'), 2, FONT_8X8, 640, 200, aspect=2),
    ScreenMode('st-low', N_('ST-Niedrig · 16 Farben · 8×8'), 4, FONT_8X8, 320, 200),
)}


@dataclass(eq=False)
class Obj:
    """Ein Objekt mit Pixelkoordinaten relativ zum Elternobjekt."""
    type: int
    x: int = 0
    y: int = 0
    w: int = 0
    h: int = 0
    flags: int = 0
    state: int = 0
    spec: int = 0                     # ob_spec bei G_BOX/G_IBOX/G_BOXCHAR: Zeichen, Rahmen, Farbwort
    text: bytes = b''                 # G_STRING, G_TITLE, G_BUTTON
    ted: Tedinfo | None = None        # Textobjekte
    icon: Item | None = None          # G_ICON, G_CICON
    image: Bitmap | None = None       # G_IMAGE (BITBLK)
    image_color: int = BLACK
    label: str = ''                   # Beschreibung für die Statuszeile
    key: object = None                # Rückgabe von Rendered.hit (z. B. Objektindex)
    children: list[Obj] = field(default_factory=list)


def cdiv(a: int, b: int) -> int:
    """Ganzzahlige Division wie in C (Richtung null)."""
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b > 0) else -q


def inside(r: tuple[int, int, int, int], th: int) -> tuple[int, int, int, int]:
    """gr_inside: Rechteck um th Pixel verkleinern (negativ: vergrößern)."""
    x, y, w, h = r
    return x + th, y + th, w - 2 * th, h - 2 * th


def gr_crack(color: int) -> tuple[int, int, int, int, int]:
    """Farbwort zerlegen: Rahmen, Text, Muster, Füllfarbe, Textmodus."""
    return ((color >> 12) & 15, (color >> 8) & 15, (color >> 4) & 7, color & 15,
            MD_REPLACE if color & 0x80 else MD_TRANS)


def ob_format(just: int, raw: bytes, tmpl: bytes) -> bytes:
    """ob_format: Text in die Schablone einsetzen ('_' = Eingabestelle, '@' = leer)."""
    if raw[:1] == b'@':
        raw = b''
    ptlen, prlen = len(tmpl), len(raw)
    out = bytearray(ptlen)
    inc, pf, pt, pr = 1, 0, 0, 0
    if just == TE_RIGHT:
        inc, pf, pt, pr = -1, ptlen - 1, ptlen - 1, prlen - 1
    ptend, prend = pt + inc * ptlen, pr + inc * prlen
    while pt != ptend:
        if tmpl[pt] != 0x5F:                          # '_'
            out[pf] = tmpl[pt]
        elif pr != prend:
            out[pf] = raw[pr]
            pr += inc
        else:
            out[pf] = 0x5F
        pf += inc
        pt += inc
    return bytes(out)


class Screen:
    """Virtueller Bildschirm: Registerwerte und Deckung (0 = nie bemalt, durchsichtig)."""

    def __init__(self, w: int, h: int, mode: ScreenMode):
        self.w, self.h = w, h
        self.mode = mode
        self.ncolors = mode.ncolors
        self.top = self.ncolors - 1
        self.px = bytearray(w * h)
        self.cov = bytearray(w * h)
        self.hits: list[tuple[tuple[int, int, int, int], Obj]] = []
        self._xor = bytes(v ^ self.top for v in range(256))

    # -------------------------------------------------------------- Farben

    def reg(self, pen: int) -> int:
        """VDI-Farbstift -> Register (validate_color_index + MAP_COL)."""
        if not 0 <= pen < self.ncolors:
            pen = BLACK
        if pen == BLACK:
            return self.top
        if pen < 16:
            return VDI_TO_HW[pen] & self.top
        return 15 if pen == 255 else pen

    def _put(self, i: int, fg: bool, mode: int, reg: int) -> None:
        if fg:
            if mode == MD_XOR:
                self.px[i] ^= self.top
            elif mode == MD_ERASE:
                return
            else:
                self.px[i] = reg
        elif mode == MD_REPLACE:
            self.px[i] = 0
        elif mode == MD_ERASE:
            self.px[i] = reg
        else:
            return
        self.cov[i] = COVERED

    # -------------------------------------------------------------- Grundformen

    def fill(self, x: int, y: int, w: int, h: int, pen: int, fis: int,
             style: int = 0, mode: int = MD_REPLACE) -> None:
        """vr_recfl mit Füllart und Muster (Muster am Bildschirm ausgerichtet)."""
        x0, y0 = max(x, 0), max(y, 0)
        x1, y1 = min(x + w, self.w), min(y + h, self.h)
        n = x1 - x0
        if n <= 0 or y0 >= y1:
            return
        reg = self.reg(pen)
        solid, full = bytes((reg,)) * n, bytes((COVERED,)) * n
        for yy in range(y0, y1):
            if fis == FIS_SOLID:
                word = 0xFFFF
            elif fis == FIS_PATTERN:
                word = DITHER[min(max(style, 1), 8) - 1][yy & 3]
            else:
                word = 0
            a = yy * self.w + x0
            b = a + n
            if word == 0xFFFF and mode in (MD_REPLACE, MD_TRANS):
                self.px[a:b] = solid
            elif word == 0xFFFF and mode == MD_XOR:
                self.px[a:b] = self.px[a:b].translate(self._xor)
            elif word == 0 and mode == MD_REPLACE:
                self.px[a:b] = bytes(n)
            elif mode == MD_REPLACE:
                pat = bytes(reg if (word >> (15 - i)) & 1 else 0 for i in range(16))
                start = x0 & 15
                self.px[a:b] = (pat * (n // 16 + 2))[start:start + n]
            else:
                for xx in range(x0, x1):
                    self._put(yy * self.w + xx, bool((word >> (15 - (xx & 15))) & 1), mode, reg)
                continue
            self.cov[a:b] = full

    def line(self, x1: int, y1: int, x2: int, y2: int, pen: int, mode: int = MD_REPLACE) -> None:
        reg = self.reg(pen)
        if y1 == y2 and mode in (MD_REPLACE, MD_TRANS):
            if not 0 <= y1 < self.h:
                return
            a, b = max(min(x1, x2), 0), min(max(x1, x2) + 1, self.w)
            if a < b:
                o = y1 * self.w
                self.px[o + a:o + b] = bytes((reg,)) * (b - a)
                self.cov[o + a:o + b] = bytes((COVERED,)) * (b - a)
            return
        if x1 == x2 and mode in (MD_REPLACE, MD_TRANS):
            if not 0 <= x1 < self.w:
                return
            a, b = max(min(y1, y2), 0), min(max(y1, y2) + 1, self.h)
            if a < b:                          # Slice mit Schrittweite = eine Bildschirmzeile
                start, stop = a * self.w + x1, (b - 1) * self.w + x1 + 1
                self.px[start:stop:self.w] = bytes((reg,)) * (b - a)
                self.cov[start:stop:self.w] = bytes((COVERED,)) * (b - a)
            return
        dx, dy = abs(x2 - x1), -abs(y2 - y1)
        sx, sy = (1 if x1 < x2 else -1), (1 if y1 < y2 else -1)
        err = dx + dy
        while True:
            if 0 <= x1 < self.w and 0 <= y1 < self.h:
                self._put(y1 * self.w + x1, True, mode, reg)
            if x1 == x2 and y1 == y2:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x1 += sx
            if e2 <= dx:
                err += dx
                y1 += sy

    def pline(self, pts: list[int], pen: int, mode: int = MD_REPLACE) -> None:
        for i in range(0, len(pts) - 2, 2):
            self.line(pts[i], pts[i + 1], pts[i + 2], pts[i + 3], pen, mode)

    def box(self, x: int, y: int, w: int, h: int, pen: int) -> None:
        """gsx_box: Rechteckumriss als Linienzug."""
        x2, y2 = x + w - 1, y + h - 1
        self.pline([x, y, x2, y, x2, y2, x, y2, x, y], pen)

    def text(self, x: int, y: int, s: bytes, pen: int, mode: int, font: Font | None = None) -> None:
        """gsx_tblt: Zeichenzelle mit linker oberer Ecke bei (x, y)."""
        font = font or self.mode.font
        reg, put, w = self.reg(pen), self._put, self.w
        for n, c in enumerate(s):
            cx = x + n * font.width
            for gy in range(font.height):
                yy = y + gy
                if not 0 <= yy < self.h:
                    continue
                bits = font.row(c, gy)
                if not bits and mode != MD_REPLACE:
                    continue
                base = yy * w
                for gx in range(font.width):
                    xx = cx + gx
                    if 0 <= xx < w:
                        put(base + xx, bool(bits & (0x80 >> gx)), mode, reg)

    def blit(self, bm: Bitmap, x: int, y: int, pen: int, bits: list[int] | None = None) -> None:
        """gsx_blt im Modus MD_TRANS: gesetzte Bits in `pen`, der Rest bleibt."""
        reg = self.reg(pen)
        vals = bits if bits is not None else bm.values
        for yy in range(bm.h):
            ty = y + yy
            if not 0 <= ty < self.h:
                continue
            row = yy * bm.w
            for xx in range(bm.w):
                tx = x + xx
                if vals[row + xx] and 0 <= tx < self.w:
                    i = ty * self.w + tx
                    self.px[i] = reg
                    self.cov[i] = COVERED

    def blit_or(self, vals: list[int], w: int, h: int, x: int, y: int) -> None:
        """vro_cpyfm(S_OR_D): Registerwerte ins Bild odern."""
        for yy in range(h):
            ty = y + yy
            if not 0 <= ty < self.h:
                continue
            row = yy * w
            for xx in range(w):
                v = vals[row + xx]
                tx = x + xx
                if v and 0 <= tx < self.w:
                    i = ty * self.w + tx
                    self.px[i] |= v
                    self.cov[i] = COVERED

    def gr_box(self, x: int, y: int, w: int, h: int, th: int, pen: int) -> None:
        """gr_box: Rahmen der Stärke th (positiv innen, negativ außen)."""
        if th == 0:
            return
        if th < 0:
            th -= 1
        while True:
            th += -1 if th > 0 else 1
            self.box(*inside((x, y, w, h), th), pen)
            if th == 0:
                break

    def gr_rect(self, icol: int, ipat: int, r: tuple[int, int, int, int]) -> None:
        fis = FIS_HOLLOW if ipat == IP_HOLLOW else FIS_SOLID if ipat == IP_SOLID else FIS_PATTERN
        self.fill(*r, icol, fis, ipat, MD_REPLACE)

    # -------------------------------------------------------------- Ausgabe

    def object_at(self, x: int, y: int) -> Obj | None:
        for (r, o) in reversed(self.hits):
            if r[0] <= x < r[0] + r[2] and r[1] <= y < r[1] + r[3]:
                return o
        return None

    def rendered(self, pal: tuple[int, ...]) -> Rendered:
        hp = hw_palette(pal, self.mode.planes)
        px, cov = bytes(self.px), bytes(self.cov)

        def describe(x: int, y: int) -> str:
            i = y * self.w + x
            hit = self.object_at(x, y)
            parts = [hit.label] if hit is not None and hit.label else []
            parts.append(tr('Wert {v} → {rgb}', v=px[i], rgb=rgb_hex(hp[px[i]])) if cov[i] else tr('durchsichtig'))
            return ' · '.join(parts)

        def hit(x: int, y: int):
            o = self.object_at(x, y)
            return o.key if o is not None else None

        return Rendered(self.w, self.h, None, describe, indexed=(px, cov, hp), hit=hit)


class Drawer:
    """Zeichenumgebung: Auflösung, 3D-Einstellungen, Objekt-Zeichenroutine."""

    def __init__(self, mode: ScreenMode, threed: bool = True):
        self.mode = mode
        self.threed = threed                    # CONF_WITH_3D_OBJECTS
        self.nicelines = threed                 # CONF_WITH_NICELINES: Trennlinien statt Strichen
        self.extended = threed                  # CONF_WITH_EXTENDED_OBJECTS: unterstrichene Strings
        self.ncolors = mode.ncolors
        self.wchar, self.hchar = mode.font.width, mode.font.height
        # init_3d()
        self.indtxtmove, self.indcolchange = 0, 1
        self.acttxtmove, self.actcolchange = 1, 0
        self.backgrcol = self.actbutcol = self.indbutcol = WHITE if self.ncolors <= LWHITE else LWHITE

    def font(self, font: int) -> Font:
        return FONT_6X6 if font == SMALL else self.mode.font

    def xor_color(self, color: int) -> int:
        if color >= 16 or color >= self.ncolors:
            return WHITE
        return VDI4COMP[color] if self.ncolors <= 4 else VDI16COMP[color]

    def xor_is_ok(self, obj: Obj, flags: int) -> bool:
        if obj.type in (G_IBOX, G_STRING, G_TITLE):
            return True
        if obj.type == G_IMAGE or flags & FL3DOBJ:
            return False
        if self.ncolors <= 16:
            return True
        if obj.type in TEXT_TYPES:
            word = obj.ted.color if obj.ted else 0
        elif obj.type in (G_BOX, G_BOXCHAR):
            word = obj.spec & 0xFFFF
        else:
            return True
        return (word & 15) <= BLACK and ((word >> 8) & 15) <= BLACK

    @staticmethod
    def thickness(obj: Obj) -> int:
        """Rahmenstärke wie ob_sst()."""
        th = 0
        if obj.type == G_TITLE:
            th = 1
        elif obj.type in TEXT_TYPES:
            th = obj.ted.thickness if obj.ted else 0
        elif obj.type in (G_BOX, G_BOXCHAR, G_IBOX):
            th = (obj.spec >> 16) & 0xFF
        elif obj.type == G_BUTTON:
            th = -1
            if obj.flags & EXIT:
                th -= 1
            if obj.flags & DEFAULT:
                th -= 1
        if th > 128:
            th -= 256
        return th

    # -------------------------------------------------------------- Text

    def gr_gtext(self, scr: Screen, just: int, font: int, text: bytes,
                 r: tuple[int, int, int, int], color: int, mode: int) -> None:
        """gr_gtext/gr_just/gsx_tcalc: ausrichten, auf die Breite kürzen, zeichnen."""
        f = self.font(font)
        x, y, w, h = r
        n = len(text)
        tw, th = min(w, n * f.width), min(h, f.height)
        if th // f.height == 0:
            return                              # Objekt niedriger als eine Zeichenzeile
        n = min(n, tw // f.width)
        if n <= 0:
            return
        if h - th > 0:
            y += (h - th + 1) // 2
        if w - tw > 0:
            if just == TE_CNTR:
                x += (w - tw + 1) // 2
            elif just == TE_RIGHT:
                x += w - tw
        scr.text(x, y, text[:n], color, mode, f)

    # -------------------------------------------------------------- Icons

    def best_cicon(self, item: Item) -> Variant | None:
        """best_match: gleiche Ebenenzahl, sonst die größte kleinere."""
        cands = {p: v for p, v in item.variants.items() if not v.mono}
        planes = self.mode.planes
        if planes in cands:
            return cands[planes]
        lower = [p for p in cands if p < planes]
        return cands[max(lower)] if lower else None

    def cicon_values(self, v: Variant, data: Bitmap, mask: Bitmap) -> list[int]:
        """transform_cicon + expand_cicondata: Werte für die Bildschirm-Ebenenzahl."""
        src, dst = v.planes, self.mode.planes
        vals = data.values
        if src == dst:
            return vals
        black = (1 << src) - 1
        extra = ((1 << dst) - 1) ^ black
        m = mask.values
        return [(val | extra if val == black else val) if mk else 0 for val, mk in zip(vals, m)]

    def gr_gicon(self, scr: Screen, state: int, item: Item, ox: int, oy: int) -> None:
        fg, bg, ch = item.fg, item.bg, item.char
        px, py, pw, ph = ox + item.xicon, oy + item.yicon, item.w, item.h
        pt = (ox + item.xtext, oy + item.ytext, item.wtext, item.htext)

        cicon = self.best_cicon(item) if item.kind == 'cicon' else None
        if cicon is not None:
            use_sel = bool(state & SELECTED) and cicon.sel_data is not None
            data, mask = (cicon.sel_data, cicon.sel_mask) if use_sel else (cicon.data, cicon.mask)
        else:
            mono = next((v for v in item.variants.values() if v.mono or item.kind == 'icon'), None)
            if mono is None or mono.mask is None:
                return
            if state & SELECTED:
                fg, bg = bg, fg
            data, mask = mono.data, mono.mask

        if not (state & WHITEBAK and bg == WHITE):
            scr.blit(mask, px, py, bg)
            if item.text_raw:
                scr.gr_rect(fg if (cicon is not None and state & SELECTED) else bg, IP_SOLID, pt)

        if cicon is not None:
            scr.blit_or(self.cicon_values(cicon, data, mask), pw, ph, px, py)
            if state & SELECTED:
                fg, bg = bg, fg
                if cicon.sel_data is None:      # abdunkeln mit Schachbrettraster
                    m = mask.values
                    bits = [mk and (i % pw + i // pw) & 1 for i, mk in enumerate(m)]
                    scr.blit(mask, px, py, BLACK, bits)
        else:
            scr.blit(data, px, py, fg)

        if ch:
            scr.text(px + item.xchar, py + item.ychar, bytes((ch,)), fg, MD_TRANS, FONT_6X6)
        self.gr_gtext(scr, TE_CNTR, SMALL, item.text_raw, pt, fg, MD_TRANS)

    # -------------------------------------------------------------- Baum

    def draw(self, scr: Screen, root: Obj, x: int = 0, y: int = 0, depth: int = 1) -> None:
        """ob_draw/everyobj: Objekt, dann seine Kinder bis zur Tiefe MAX_DEPTH."""
        self.just_draw(scr, root, x, y)
        if not (root.flags & HIDETREE) and depth <= MAX_DEPTH:
            for child in root.children:
                self.draw(scr, child, x + child.x, y + child.y, depth + 1)

    def just_draw(self, scr: Screen, obj: Obj, sx: int, sy: int) -> None:
        flags = obj.flags if self.threed else obj.flags & ~FL3DMASK
        state, obtype, spec = obj.state, obj.type, obj.spec
        th = self.thickness(obj)
        if flags & HIDETREE:
            return

        t = (sx, sy, obj.w, obj.h)
        effect_th = th
        movetext = changecol = False
        if self.threed:
            if flags & FL3DOBJ:
                t = inside(t, -ADJ3DSTD)
                if (flags & FL3DMASK) == FL3DACT:
                    movetext, changecol = bool(self.acttxtmove), bool(self.actcolchange)
                else:
                    movetext, changecol = bool(self.indtxtmove), bool(self.indcolchange)
            else:
                changecol = not self.xor_is_ok(obj, flags)
        c = t
        scr.hits.append((inside(t, -3) if state & OUTLINED else t, obj))

        bcol, icol = BLACK, WHITE
        if obtype != G_STRING:
            tmpth = max(th, 0)
            ipat, tcol, tmode = IP_HOLLOW, BLACK, MD_REPLACE
            ted = obj.ted

            if obtype in TEXT_TYPES and ted is not None:
                bcol, tcol, ipat, icol, tmode = gr_crack(ted.color)
                # farbiger Hintergrund von Textobjekten im 3D-Modus
                if self.threed and flags & FL3DMASK and ipat == IP_HOLLOW and icol == WHITE:
                    ipat, icol = IP_SOLID, self.backgrcol
                    if tmode == MD_REPLACE:
                        tmode = MD_TRANS
                        if obtype == G_TEXT:
                            obtype, tmpth, th = G_BOXTEXT, 0, 0
                        elif obtype == G_FTEXT:
                            obtype, tmpth, th = G_FBOXTEXT, 0, 0

            if obtype in (G_BOX, G_BOXCHAR, G_IBOX):
                bcol, tcol, ipat, icol, tmode = gr_crack(spec & 0xFFFF)
                if self.threed and obtype != G_IBOX and ipat == IP_HOLLOW and icol == WHITE:
                    kind = flags & FL3DMASK
                    if kind == FL3DIND:
                        ipat, icol = IP_SOLID, self.indbutcol
                    elif kind == FL3DACT:
                        ipat, icol = IP_SOLID, self.actbutcol
                    elif kind == FL3DBAK:
                        ipat, icol = IP_SOLID, self.backgrcol
            if obtype == G_BUTTON:
                bcol = BLACK
                if self.threed and flags & FL3DOBJ:
                    ipat = IP_SOLID
                    icol = self.actbutcol if (flags & FL3DMASK) == FL3DACT else self.indbutcol
                else:
                    ipat, icol = IP_HOLLOW, WHITE

            if obtype in (G_BOX, G_BOXCHAR, G_IBOX, G_BUTTON, G_BOXTEXT, G_FBOXTEXT):
                if th != 0:
                    scr.gr_box(*t, th, bcol)
                if obtype != G_IBOX:
                    if changecol and state & SELECTED:
                        if ipat == IP_HOLLOW:
                            ipat, icol = IP_SOLID, BLACK
                        else:
                            icol = self.xor_color(icol)
                    scr.gr_rect(icol, ipat, inside(t, tmpth))

            if changecol and state & SELECTED:
                tmode, tcol = MD_TRANS, self.xor_color(tcol)

            text = None
            just, font = TE_CNTR, IBM
            if obtype in TEXT_TYPES and ted is not None:
                just, font = ted.just, ted.font
                text = ob_format(just, ted.text, ted.template) if obtype in (G_FTEXT, G_FBOXTEXT) else ted.text
            elif obtype == G_BOXCHAR:
                text = bytes(((spec >> 24) & 0xFF,))
            if text is not None:
                r = inside(t, tmpth)
                if movetext and not state & SELECTED:
                    r = (r[0] - 1, r[1] - 1, r[2], r[3])
                self.gr_gtext(scr, just, font, text, r, tcol, tmode)
            elif obtype == G_IMAGE and obj.image is not None:
                color = obj.image_color
                if self.threed and state & SELECTED:
                    scr.fill(*t, BLACK, FIS_SOLID, mode=MD_XOR)
                    color = self.xor_color(color)
                scr.blit(obj.image, t[0], t[1], color)
            elif obtype in (G_ICON, G_CICON) and obj.icon is not None:
                self.gr_gicon(scr, state, obj.icon, t[0], t[1])
                state &= ~SELECTED
            elif obtype == G_USERDEF:
                self.draw_userdef(scr, t)

        x, y, w, h = t
        if obtype in (G_STRING, G_TITLE, G_BUTTON) and obj.text:
            n = len(obj.text)
            tcol = WHITE if (obtype == G_BUTTON and changecol and state & SELECTED) else BLACK
            tmpx, tmpy = x, y + cdiv(h - self.hchar, 2)
            if obtype == G_BUTTON:
                tmpx += cdiv(w - n * self.wchar, 2)
                if movetext and not state & SELECTED:
                    tmpx, tmpy = tmpx - 1, tmpy - 1
            if (self.nicelines and obtype == G_STRING and state & DISABLED
                    and obj.text.strip(b'-') == b''):
                scr.line(x, y + h // 2, x + w - 1, y + h // 2, BLACK)
            else:
                scr.text(tmpx, tmpy, obj.text, tcol, MD_TRANS)
            if self.extended and obtype == G_STRING and state & WHITEBAK and (state & 0xFF00) == 0xFF00:
                scr.line(x, y + h + 2, x + w, y + h + 2, LBLACK)
                if self.threed:
                    scr.line(x, y + h + 1, x + w, y + h + 1, WHITE)

        if state:
            if state & OUTLINED:
                if self.threed and (flags & FL3DMASK) == FL3DBAK:
                    self.draw_3d_outline(scr, t)
                else:
                    scr.gr_box(x - 3, y - 3, w + 6, h + 6, 1, BLACK)
                    scr.gr_box(x - 2, y - 2, w + 4, h + 4, 2, WHITE)
            if th > 0:
                x, y, w, h = inside((x, y, w, h), th)
            else:
                th = -th
            if state & SHADOWED and th:
                scr.fill(x, y + h + th, w + th, 2 * th, bcol, FIS_SOLID)
                scr.fill(x + w + th, y, 2 * th, h + 3 * th, bcol, FIS_SOLID)
            if state & CHECKED:
                scr.text(x + 2, y, b'\x08', BLACK, MD_TRANS)
            if state & CROSSED:
                scr.line(x, y, x + w - 1, y + h - 1, WHITE, MD_TRANS)
                scr.line(x, y + h - 1, x + w - 1, y, WHITE, MD_TRANS)
            if state & DISABLED:
                col = self.backgrcol if self.threed and (flags & FL3DMASK) == FL3DBAK else WHITE
                scr.fill(x, y, w, h, col, FIS_PATTERN, IP_4PATT, MD_TRANS)
            if state & SELECTED and not (self.threed and (flags & FL3DOBJ or changecol)):
                scr.fill(x, y, w, h, BLACK, FIS_SOLID, mode=MD_XOR)

        if self.threed and flags & FL3DOBJ:
            self.add_3d_effect(scr, c, state, effect_th, icol)

    def draw_userdef(self, scr: Screen, t: tuple[int, int, int, int]) -> None:
        """Platzhalter: G_USERDEF zeichnet das Programm selbst."""
        x, y, w, h = t
        scr.fill(x, y, w, h, LBLACK, FIS_PATTERN, 2, MD_TRANS)
        scr.box(x, y, w, h, LBLACK)
        self.gr_gtext(scr, TE_CNTR, SMALL, b'USERDEF', t, BLACK, MD_TRANS)

    # -------------------------------------------------------------- 3D

    def add_3d_effect(self, scr: Screen, r: tuple[int, int, int, int], state: int, th: int, color: int) -> None:
        if th > 0:
            r = inside(r, th)
        x, y, w, h = r
        # hell: unten links -> oben links -> oben rechts
        scr.pline([x, y + h - 2, x, y, x + w - 2, y], BLACK if state & SELECTED else WHITE)
        # dunkel: unten links -> unten rechts -> oben rechts
        col = LWHITE if state & SELECTED else LBLACK
        if col == color or self.ncolors < col:
            col = WHITE if state & SELECTED else BLACK
        scr.pline([x + 1, y + h - 1, x + w - 1, y + h - 1, x + w - 1, y + 1], col)

    def draw_3d_outline(self, scr: Screen, r: tuple[int, int, int, int]) -> None:
        x, y, w, h = r
        p = [x - 3, y + h + 2, x + w + 2, y + h + 2, x + w + 2, y - 3]
        scr.pline(p, LBLACK)
        for _ in range(2):
            p = [p[0] + 1, p[1] - 1, p[2] - 1, p[3] - 1, p[4] - 1, p[5] + 1]
            scr.pline(p, LBLACK)
        p = [x - 3, y + h + 2, x - 3, y - 3, x + w + 2, y - 3]
        scr.pline(p, LBLACK)
        for _ in range(2):
            p = [p[0] + 1, p[1] - 1, p[2] + 1, p[3] + 1, p[4] - 1, p[5] + 1]
            scr.pline(p, WHITE)


def text_label(s: bytes) -> str:
    return ''.join(atari_chr(c) for c in s)

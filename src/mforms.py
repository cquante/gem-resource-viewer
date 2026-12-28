# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Christian Quante
"""
Mauszeiger (MFORM) in einer Resource, wie EmuTOS sie verwendet.

EmuTOS legt jeden Mauszeiger als Bildblock (BITBLK) mit 2 Byte × 37 Zeilen ab;
die 74 Byte sind eine MFORM-Struktur (include/aesdefs.h):

  Wort 0  mf_xhot      Hotspot x
  Wort 1  mf_yhot      Hotspot y
  Wort 2  mf_nplanes   Ebenenzahl (EmuTOS wertet sie nicht aus)
  Wort 3  mf_bg        Maskenfarbe (VDI-Farbe)
  Wort 4  mf_fg        Datenfarbe  (VDI-Farbe)
  Wort 5–20            Maske, 16 Zeilen
  Wort 21–36           Daten, 16 Zeilen

So lädt das AES beim Start eine eigene EMUCURS.RSC (aes/geminit.c,
load_mouse_cursors): genau 8 BITBLKs, jeder 2 × 37, rsh_rssize höchstens
1024 Byte; BITBLK i wird Mauszeiger i (graf_mouse: ARROW … OUTLN_CROSS).
Dasselbe Format hat aes/mform.rsc, aus dem erd die eingebauten Zeiger macht.

Gezeichnet wird wie vom VDI (vdi/vdi_mouse.c): wo ein Maskenbit gesetzt ist,
die Maskenfarbe, darüber, wo ein Datenbit gesetzt ist, die Datenfarbe; die
übrigen Pixel bleiben durchsichtig. Farben wie set_mouse_form():
validate_color_index, dann MAP_COL; der Hotspot zählt nur mit den unteren 4 Bit.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

import render
from i18n import tr
from rsc import Bitmap, Item, Resource

NUM_MOUSE_CURSORS = 8          # aes/geminit.c
CURSOR_RSC_SIZE = 1024
CURSOR_WIDTH = 2               # Byte je Zeile im BITBLK
CURSOR_HEIGHT = 37             # Zeilen im BITBLK (= 37 Wörter MFORM)
SIZE = 16                      # Zeiger: 16 × 16 Pixel
CURSOR_NAMES = ('ARROW', 'TEXT_CRSR', 'HOURGLASS', 'POINT_HAND',
                'FLAT_HAND', 'THIN_CROSS', 'THICK_CROSS', 'OUTLN_CROSS')   # include/aesdefs.h


@dataclass(eq=False)
class MouseForm:
    index: int                           # Nummer des BITBLK (= graf_mouse-Nummer beim Laden)
    item: Item                           # der Bildblock selbst
    free_index: int | None = None        # Nummer als freies Bild (für DEF-Namen)
    xhot: int = 0
    yhot: int = 0
    nplanes: int = 1
    mask_color: int = 0                  # mf_bg
    data_color: int = 1                  # mf_fg
    mask: tuple[int, ...] = ()
    data: tuple[int, ...] = ()
    error: str | None = None             # kein Mauszeiger: warum nicht

    @property
    def name(self) -> str:
        return CURSOR_NAMES[self.index] if self.index < len(CURSOR_NAMES) else ''

    @property
    def hot(self) -> tuple[int, int]:
        """Hotspot, wie das VDI ihn verwendet."""
        return self.xhot & 0x0F, self.yhot & 0x0F

    def notes(self) -> list[str]:
        """Auffälligkeiten, die das VDI stillschweigend behandelt."""
        out = []
        if self.hot != (self.xhot, self.yhot):
            out.append(tr('Hotspot ({x}, {y}): EmuTOS nimmt nur die unteren 4 Bit → ({hx}, {hy})',
                          x=self.xhot, y=self.yhot, hx=self.hot[0], hy=self.hot[1]))
        if self.nplanes != 1:
            out.append(tr('mf_nplanes = {n}: vorgeschrieben ist 1, EmuTOS wertet es nicht aus', n=self.nplanes))
        return out


@dataclass(eq=False)
class CursorSet:
    forms: list[MouseForm]               # alle BITBLKs der Datei in Tabellenreihenfolge
    problems: list[str] = field(default_factory=list)   # warum EmuTOS die Datei nicht lädt

    @property
    def valid(self) -> list[MouseForm]:
        return [f for f in self.forms if f.error is None]


def _is_cursor(item: Item) -> bool:
    return item.kind == 'image' and item.w == CURSOR_WIDTH * 8 and item.h == CURSOR_HEIGHT


def find(res: Resource) -> CursorSet | None:
    """
    Mauszeiger der Datei, oder None, wenn sie keine Zeigerdatei ist. Als Zeigerdatei
    gilt sie, wenn mindestens ein BITBLK die Zeigergröße hat und entweder alle BITBLKs
    sie haben (wie erd es verlangt) oder die Datei keine Objektbäume enthält.
    """
    bbs = res.bitblks
    ok = [_is_cursor(b) for b in bbs]
    if not any(ok) or (res.header['ntree'] and not all(ok)):
        return None

    free = next((g for g in res.groups if g.kind == 'free'), None)
    free_of = {it.offset: i for i, it in enumerate(free.items)} if free else {}

    forms = []
    for i, b in enumerate(bbs):
        f = MouseForm(i, b, free_of.get(b.offset))
        if b.kind == 'error':
            f.error = b.error
        elif not ok[i]:
            f.error = tr('{wb} Byte × {hl} Zeilen statt {w} × {h}: kein Mauszeiger',
                         wb=b.w // 8, hl=b.h, w=CURSOR_WIDTH, h=CURSOR_HEIGHT)
        else:
            # Bitmap.bits liegt immer in Atari-Reihenfolge vor (PC-GEM schon getauscht)
            w = struct.unpack('>5h32H', b.variants[1].data.bits)
            f.xhot, f.yhot, f.nplanes, f.mask_color, f.data_color = w[:5]
            f.mask, f.data = w[5:21], w[21:37]
        forms.append(f)
    return CursorSet(forms, _load_problems(res))


def _load_problems(res: Resource) -> list[str]:
    """Prüfungen von load_mouse_cursors() in aes/geminit.c, dazu was es voraussetzt."""
    h = res.header
    out = []
    if res.large:
        out.append(tr('großes Format (32 Bit): EmuTOS liest nur den Standardkopf'))
    if res.endian.startswith('Little'):
        out.append(tr('Little-Endian (PC-GEM): EmuTOS liest die Wörter in Atari-Reihenfolge'))
    if h['nbb'] != NUM_MOUSE_CURSORS:
        out.append(tr('{n} Bildblöcke statt {want} („Wrong number of mouse cursors“)', n=h['nbb'], want=NUM_MOUSE_CURSORS))
    if h['rssize'] > CURSOR_RSC_SIZE:
        out.append(tr('rsh_rssize {n} Byte, erlaubt sind {max} („Mouse cursor file is too big“)',
                      n=h['rssize'], max=CURSOR_RSC_SIZE))
    for i, b in enumerate(res.bitblks[:NUM_MOUSE_CURSORS]):
        if not _is_cursor(b):
            size = f'{b.w // 8} × {b.h}' if b.kind == 'image' else tr('unlesbar')
            out.append(tr('BITBLK {i}: {size} statt {w} × {h} („Invalid mouse cursor dimensions“)',
                          i=i, size=size, w=CURSOR_WIDTH, h=CURSOR_HEIGHT))
    return out


def register(pen: int, planes: int) -> int:
    """VDI-Farbe -> Register wie set_mouse_form(): validate_color_index, MAP_COL, vorhandene Ebenen."""
    if pen < 0 or pen >= 1 << planes:
        pen = render.BLACK                         # ungültig: 1 (Schwarz)
    if pen < 16:
        return render.vdi_to_hw(pen, planes)
    return (15 if pen == 255 else pen) & ((1 << planes) - 1)     # EXTENDED_PALETTE


def bits(words: tuple[int, ...]) -> Bitmap:
    """16 Zeilen à ein Wort als 16 × 16-Bitmap (für die Einzelansicht von Maske und Daten)."""
    return Bitmap(SIZE, SIZE, 2, 1, struct.pack('>16H', *words))


def render_form(f: MouseForm, planes: int, pal: tuple[int, ...]) -> render.Rendered:
    """Den Zeiger zeichnen, wie das VDI ihn auf einen Bildschirm mit `planes` Ebenen setzt."""
    hp = render.hw_palette(pal, planes)
    mreg, dreg = register(f.mask_color, planes), register(f.data_color, planes)
    colors: list[int | None] = []
    regs: list[int | None] = []
    for y in range(SIZE):
        for x in range(SIZE):
            bit = 0x8000 >> x
            reg = dreg if f.data[y] & bit else mreg if f.mask[y] & bit else None
            regs.append(reg)
            colors.append(None if reg is None else hp[reg])

    def describe(x: int, y: int) -> str:
        bit = 0x8000 >> x
        parts = []
        if f.data[y] & bit:
            parts.append(tr('Daten über Maske') if f.mask[y] & bit else tr('Daten'))
        elif f.mask[y] & bit:
            parts.append(tr('Maske'))
        else:
            parts.append(tr('durchsichtig'))
        reg = regs[y * SIZE + x]
        if reg is not None:
            parts.append(f'Register {reg} ({render.rgb_hex(hp[reg])})')
        if (x, y) == f.hot:
            parts.append(tr('Hotspot'))
        return ' · '.join(parts)

    return render.Rendered(SIZE, SIZE, colors, describe)

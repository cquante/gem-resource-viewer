# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Christian Quante
"""
Alerts: zerlegen und als Alertbox zeichnen wie form_alert() in EmuTOS
(aes/gemfmalt.c: fm_strbrk, fm_parse, fm_build, fm_alert).

Aufbau eines Alert-Strings:  [Symbol][Zeile|Zeile|…][Knopf|Knopf|…]
  Symbol 0 = keins, 1 = NOTE (!), 2 = WAIT (?), sonst STOP
  bis 5 Zeilen à 40 Zeichen, bis 3 Knöpfe à 20 Zeichen
  „||“ bzw. „]]“ stehen für ein echtes „|“ bzw. „]“
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import alerticons
from i18n import N_, tr
from objdraw import (ADJ3DSTD, BLACK, DEFAULT, EXIT, FL3DACT, FL3DBAK, G_BOX, G_BUTTON, G_IMAGE,
                     G_STRING, LASTOB, OUTLINED, SELECTABLE, WHITE, Drawer, Obj, Screen,
                     ScreenMode, text_label)
from render import Rendered
from rsc import Bitmap

MAX_LINENUM, MAX_LINELEN = 5, 40          # tools/erd.c
MAX_BUTNUM, MAX_BUTLEN = 3, 20
TOS_MAX_LINELEN, TOS_MAX_BUTLEN = 32, 10  # Grenzen des Atari-TOS (nur Warnung)

# Wurzel des Baums DIALERT in EmuTOS aes/gem.rsc
ROOT_FLAGS, ROOT_STATE, ROOT_SPEC = FL3DBAK, OUTLINED, 0x00011100

MARGIN = 4                                # Platz für Umriss und 3D-Rahmen

_ALERT_RE = re.compile(rb'^\[[0-9]\]\[.*\]\[.*\]', re.DOTALL)
_ICONS = [Bitmap(alerticons.WIDTH, alerticons.HEIGHT, alerticons.STRIDE, 1, b)
          for b in alerticons.ICONS]


@dataclass(eq=False)
class Alert:
    icon: int
    lines: list[bytes]
    buttons: list[bytes]
    warnings: list[str] = field(default_factory=list)

    @property
    def icon_name(self) -> str:
        if self.icon == 0:
            return tr('kein Symbol')
        return alerticons.ICON_NAMES[min(self.icon, 3) - 1]


def is_alert(raw: bytes) -> bool:
    return bool(_ALERT_RE.match(raw))


def _strbrk(s: bytes, p: int, maxnum: int, maxlen: int, what: tuple[str, str],
            warnings: list[str]) -> tuple[list[bytes], int]:
    """fm_strbrk: Teilstrings bis ']' lesen, getrennt durch '|'."""
    at = lambda i: s[i] if i < len(s) else 0
    endstring = lambda ch: ch in (0x5D, 0)            # ]
    endsub = lambda ch: ch in (0x7C, 0x5D, 0)         # | ]

    out: list[bytes] = []
    if at(p) == 0x5B:                                 # führendes [ überspringen
        p += 1
    i = 0
    while i < maxnum:
        buf = bytearray()
        for _ in range(maxlen):
            ch = at(p)
            if endsub(ch):
                if ch != 0 and at(p + 1) == ch:       # || oder ]] → ein Zeichen
                    p += 1
                else:
                    break
            buf.append(at(p))
            p += 1
        out.append(bytes(buf))
        if not endsub(at(p)):
            warnings.append(tr(what[0], n=i + 1, max=maxlen))
            while not endsub(at(p)):
                p += 1
        if endstring(at(p)):
            break
        i += 1
        p += 1
    if i >= maxnum:
        warnings.append(tr(what[1], max=maxnum))
    while not endstring(at(p)):
        p += 1
    if at(p):
        p += 1
    return out[:maxnum], p


def parse(raw: bytes) -> Alert:
    """fm_parse."""
    warnings: list[str] = []
    icon = raw[1] - 0x30
    lines, p = _strbrk(raw, 3, MAX_LINENUM, MAX_LINELEN,
                       (N_('Zeile {n} länger als {max} Zeichen, abgeschnitten'),
                        N_('mehr als {max} Zeilen, der Rest wird ignoriert')), warnings)
    buttons, _ = _strbrk(raw, p, MAX_BUTNUM, MAX_BUTLEN,
                         (N_('Knopf {n} länger als {max} Zeichen, abgeschnitten'),
                          N_('mehr als {max} Knöpfe, der Rest wird ignoriert')), warnings)
    if max(map(len, lines), default=0) > TOS_MAX_LINELEN:
        warnings.append(tr('Zeile länger als {max} Zeichen (Grenze des Atari-TOS)', max=TOS_MAX_LINELEN))
    if max(map(len, buttons), default=0) > TOS_MAX_BUTLEN:
        warnings.append(tr('Knopftext länger als {max} Zeichen (Grenze des Atari-TOS)', max=TOS_MAX_BUTLEN))
    return Alert(icon, lines, buttons, warnings)


def build(alert: Alert, drawer: Drawer, default_button: int = 0) -> Obj:
    """fm_build + fm_alert: Objektbaum der Alertbox in Pixelkoordinaten."""
    wchar, hchar = drawer.wchar, drawer.hchar
    nummsg, numbut = len(alert.lines), len(alert.buttons)
    mlenmsg = max(map(len, alert.lines), default=0)
    mlenbut = max(map(len, alert.buttons), default=0) + 1   # je ½ Zeichen Rand

    # Maße in Zeichen: al = Box, ms = erste Zeile, bt = erster Knopf, ic = Symbol
    al = [0, 0, 1, 1]
    ms = [1, 1, mlenmsg, 1]
    bt = [1, 2 + nummsg, mlenbut, 1]
    ic = [0, 0, 0, 0]
    if alert.icon:
        hicon = (alerticons.HEIGHT + hchar - 1) // hchar
        ic = [1, 1, 4, hicon]
        al[2] += ic[2] + 1
        ms[0] = ic[0] + ic[2] + 1
    allbut = numbut * mlenbut + 2 * (numbut - 1)
    if mlenmsg + al[2] > allbut + 1:
        al[2] += mlenmsg + 1
        bt[0] = (al[2] - allbut) // 2
    else:
        al[2] = allbut + 2
        bt[0] = 1
    bt[1] = max(ic[1] + ic[3], nummsg + 1) + 1
    al[3] = max(bt[1] + bt[3], ic[1] + ic[3]) + 1

    px = lambda r: (r[0] * wchar, r[1] * hchar, r[2] * wchar, r[3] * hchar)   # rs_obfix

    spec = ROOT_SPEC
    if drawer.threed:
        color = drawer.backgrcol if drawer.backgrcol < drawer.ncolors else WHITE
        spec = (spec & 0xFFFFFF80) | 0x70 | (color & 0x0F)
    root = Obj(G_BOX, *px(al), flags=ROOT_FLAGS, state=ROOT_STATE, spec=spec, label=tr('Alertbox'))

    if alert.icon:
        x, y, _, _ = px(ic)
        icon = min(alert.icon, 3) - 1
        root.children.append(Obj(G_IMAGE, x, y, alerticons.WIDTH, alerticons.HEIGHT,
                                 image=_ICONS[icon], image_color=BLACK,
                                 label=tr('Symbol {name}', name=alerticons.ICON_NAMES[icon])))
    for i, line in enumerate(alert.lines):
        root.children.append(Obj(G_STRING, *px([ms[0], ms[1] + i, ms[2], 1]), text=line,
                                 label=tr('Zeile {n}: „{text}“', n=i + 1, text=text_label(line))))
    for i, button in enumerate(alert.buttons):
        x, y, w, h = px([bt[0] + i * (mlenbut + 2), bt[1], bt[2], bt[3]])
        flags = SELECTABLE | EXIT | FL3DACT
        if i + 1 == default_button:
            flags |= DEFAULT
        if drawer.threed:
            y, h = y - ADJ3DSTD, h + 2 * ADJ3DSTD - 1
        root.children.append(Obj(G_BUTTON, x, y, w, h, flags=flags, text=button,
                                 label=tr('Knopf {n}: „{text}“', n=i + 1, text=text_label(button))))
    if root.children:
        root.children[-1].flags |= LASTOB
    return root


def render(raw: bytes, mode: ScreenMode, pal: tuple[int, ...], threed: bool = True,
           default_button: int = 0) -> tuple[Alert, Rendered]:
    alert = parse(raw)
    drawer = Drawer(mode, threed)
    root = build(alert, drawer, default_button)
    scr = Screen(root.w + 2 * MARGIN, root.h + 2 * MARGIN, mode)
    drawer.draw(scr, root, MARGIN, MARGIN)
    return alert, scr.rendered(pal)

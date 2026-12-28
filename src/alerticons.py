# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Christian Quante
# Alert-Symbole aus EmuTOS (aes/gem.rsc): Copyright (C) 2001-2022 The EmuTOS development team
"""
Die drei Alert-Symbole aus EmuTOS aes/gem.rsc (freie Bilder NOTEBB, QUESTBB,
STOPBB), je 32×32 Pixel, 4 Byte pro Zeile. form_alert zeichnet sie in BLACK.
"""

ICON_NAMES = ('NOTE', 'WAIT', 'STOP')     # [1], [2], [3] im Alert-String
WIDTH = HEIGHT = 32
STRIDE = 4

ICONS = (
    # NOTEBB
    bytes.fromhex(
        '00000000000180000002400000024000000420000005a00000099000000bd000'
        '0013c8000017e80000266400002c3400004c3200005c3a00009c390000bc3d00'
        '013c3c80017e7e80027e7e4002fe7f4004fe7f2005fe7fa009ffff900bffffd0'
        '13fe7fc817fc3fe827fc3fe42ffe7ff44ffffff2400000027ffffffe00000000'
    ),
    # QUESTBB
    bytes.fromhex(
        '000000007ffffffe400000024ffffff22ffffff427f83fe417e01fe813c00fc8'
        '0bc307d009e7879005ff87a004ff872002ff0f40027e1e40017c3e80013c7c80'
        '00bc7d00009ff900005e7a00004c3200002c3400002664000017e8000013c800'
        '000bd000000990000005a0000004200000024000000240000001800000000000'
    ),
    # STOPBB
    bytes.fromhex(
        '0000000000000000003ffc0000400200009ff900013ffc80027ffe4004ffff20'
        '09ffff9013ffffc827eff7e42fc7e3f42fe3c7f42ff18ff42ff81ff42ffc3ff4'
        '2ffc3ff42ff81ff42ff18ff42fe3c7f42fc7e3f427eff7e413ffffc809ffff90'
        '04ffff20027ffe40013ffc80009ff90000400200003ffc000000000000000000'
    ),
)

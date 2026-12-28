"""
Aufbau einer RSC-Datei: Kopffelder mit Bedeutung und ein Belegungsplan, der
jedem Byte zuordnet, wofür es da ist – oder zeigt, dass nichts darauf verweist.

Erfasst werden alle Strukturen und alles, worauf sie verweisen:
  Kopf, Objekte, TEDINFOs, ICONBLKs, BITBLKs, Baumindex, Index der freien Strings
  und Bilder; Strings der Objekte (G_STRING, G_BUTTON, G_TITLE), der TEDINFOs
  (Text, Maske, Gültigkeit) und der ICONBLKs; Bilddaten der BITBLKs und ICONBLKs;
  freie Strings; INDIRECT-Zeiger; Erweiterungstabelle, CICONBLK-Tabelle und Farb-Icons.
Bytes ohne Verweis heißen „ungenutzt“; ein einzelnes Nullbyte vor einer geraden
Adresse gilt als Füllbyte zur Wortausrichtung.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from rsc import (HEADER_FIELDS, INDIRECT, SIZEOF_BITBLK, SIZEOF_ICONBLK, SIZEOF_OBJECT,
                 SIZEOF_TEDINFO, STRING_TYPES, TEXT_TYPES, Reader, Resource, RscError, atari_chr)

# Kategorien in der Reihenfolge der Legende, mit Farbe für den Balken
CATEGORIES = {
    'header': ('Kopf', 0x404040),
    'struct': ('Strukturen', 0x3070C0),
    'index': ('Indextabellen', 0x60A0E0),
    'string': ('Strings', 0x40A040),
    'image': ('Bilddaten', 0xD08020),
    'cicon': ('Farb-Icons', 0xC04080),
    'ext': ('Erweiterung', 0x8060C0),
    'pad': ('Füllbyte', 0xB0B0B0),
    'unused': ('ungenutzt', 0xE03030),
}

HEADER_MEANING = {
    'vrsn': 'Version',
    'object': 'Beginn der Objekte',
    'tedinfo': 'Beginn der TEDINFOs',
    'iconblk': 'Beginn der ICONBLKs',
    'bitblk': 'Beginn der BITBLKs',
    'frstr': 'Beginn des Index der freien Strings',
    'string': 'Beginn der Strings',
    'imdata': 'Beginn der Bilddaten',
    'frimg': 'Beginn des Index der freien Bilder',
    'trindex': 'Beginn des Baumindex',
    'nobs': 'Anzahl Objekte',
    'ntree': 'Anzahl Bäume',
    'nted': 'Anzahl TEDINFOs',
    'nib': 'Anzahl ICONBLKs',
    'nbb': 'Anzahl BITBLKs',
    'nstring': 'Anzahl freier Strings',
    'nimages': 'Anzahl freier Bilder',
    'rssize': 'Größe der Resource (ohne Erweiterung)',
}


@dataclass
class HeaderField:
    name: str            # rsh_…
    offset: int          # Lage im Kopf
    size: int            # 2 oder 4 Byte
    value: int
    meaning: str


@dataclass
class Claim:
    start: int
    end: int             # exklusiv
    cat: str
    label: str


@dataclass
class Region:
    start: int
    end: int
    cat: str
    labels: list[str] = field(default_factory=list)
    note: str = ''       # Vorschau ungenutzter Bytes, Überlappung …

    @property
    def size(self) -> int:
        return self.end - self.start

    @property
    def name(self) -> str:
        return CATEGORIES[self.cat][0]


@dataclass
class FileMap:
    header: list[HeaderField]
    extension: list[HeaderField]     # Langwort-Feld hinter rsh_rssize (Farb-Icons)
    regions: list[Region]
    size: int

    def total(self, cat: str) -> int:
        return sum(r.size for r in self.regions if r.cat == cat)


def _header(res: Resource) -> list[HeaderField]:
    h = res.header
    out = []
    if res.large:
        out.append(HeaderField('rsh_vrsn', 0, 2, h['vrsn'], _version(h['vrsn'], True)))
        ev = h['extvrsn']
        chars = bytes((ev >> 8, ev & 0xFF))
        tag = f' („{chars.decode("latin-1")}“)' if all(0x20 <= c < 0x7F for c in chars) else ''
        out.append(HeaderField('rsh_extvrsn', 2, 2, ev, f'Kennung des großen Formats{tag}'))
        for i, name in enumerate(HEADER_FIELDS[1:]):
            out.append(HeaderField(f'rsh_{name}', 4 + 4 * i, 4, h[name], HEADER_MEANING[name]))
    else:
        for i, name in enumerate(HEADER_FIELDS):
            meaning = _version(h['vrsn'], False) if name == 'vrsn' else HEADER_MEANING[name]
            out.append(HeaderField(f'rsh_{name}', 2 * i, 2, h[name], meaning))
    return out


def _version(v: int, large: bool) -> str:
    parts = ['Version']
    if large:
        parts.append('Bits 0–1 = 3: großes Format (32-Bit-Offsets)')
    if v & 4:
        parts.append('Bit 2: Farb-Icon-Erweiterung')
    return ', '.join(parts)


def _cstr_end(r: Reader, o: int, limit: int = 4096) -> int:
    end = r.data.find(b'\0', o, o + limit)
    if end < 0:
        raise RscError('ohne Ende')
    return end + 1


def build(res: Resource, data: bytes) -> FileMap:
    r = Reader(data, res.endian.startswith('Little'))
    h = res.header
    size = len(data)
    claims: list[Claim] = []

    def claim(start: int, end: int, cat: str, label: str):
        start, end = max(0, start), min(size, end)
        if start < end:
            claims.append(Claim(start, end, cat, label))

    def claim_str(o: int, cat: str, label: str, buffer: int = 0):
        """Zeichenkette samt NUL; `buffer`: reservierte Länge (te_txtlen, te_tmplen), falls größer."""
        if o and 0 < o < size:
            try:
                end = _cstr_end(r, o)
                if 0 < buffer <= 1024:
                    end = max(end, o + buffer)
                claim(o, end, cat, label)
            except RscError:
                pass

    claim(0, 4 + 17 * 4 if res.large else 36, 'header', 'Kopf')
    for off, cnt, sz, label in (('object', 'nobs', SIZEOF_OBJECT, 'Objekte'),
                                ('tedinfo', 'nted', SIZEOF_TEDINFO, 'TEDINFOs'),
                                ('iconblk', 'nib', SIZEOF_ICONBLK, 'ICONBLKs'),
                                ('bitblk', 'nbb', SIZEOF_BITBLK, 'BITBLKs')):
        if h[cnt]:
            claim(h[off], h[off] + h[cnt] * sz, 'struct', f'{h[cnt]} {label}')
    for off, cnt, label in (('trindex', 'ntree', 'Baumindex'), ('frstr', 'nstring', 'Index freie Strings'),
                            ('frimg', 'nimages', 'Index freie Bilder')):
        if h[cnt]:
            claim(h[off], h[off] + 4 * h[cnt], 'index', f'{label} ({h[cnt]})')

    # Objekte: Strings und INDIRECT-Zeiger
    teds = {h['tedinfo'] + i * SIZEOF_TEDINFO for i in range(h['nted'])}
    for obj in res.objects:
        where = f'Objekt {obj.index}'
        if obj.flags & INDIRECT:
            claim(obj.raw_spec, obj.raw_spec + 4, 'index', f'INDIRECT-Zeiger von {where}')
        if obj.type in STRING_TYPES and obj.error is None:
            claim_str(obj.spec, 'string', f'String von {where}')
        elif obj.type in TEXT_TYPES and obj.ted is not None:
            teds.add(obj.ted.offset)

    # TEDINFOs: Text (Puffer te_txtlen), Maske (te_tmplen), Gültigkeit
    for o in sorted(teds):
        try:
            txtlen, tmplen = r.sw(o + 24), r.sw(o + 26)
            for k, (what, buffer) in enumerate((('Text', txtlen), ('Maske', tmplen), ('Gültigkeit', 0))):
                claim_str(r.l(o + 4 * k), 'string', f'{what} der TEDINFO bei 0x{o:04X}', buffer)
        except RscError:
            pass

    # ICONBLKs und BITBLKs: Bilddaten, Icontexte
    for i in range(h['nib']):
        o = h['iconblk'] + i * SIZEOF_ICONBLK
        try:
            pmask, pdata, ptext = r.l(o), r.l(o + 4), r.l(o + 8)
            w, hh = r.w(o + 22), r.w(o + 24)
            n = (w + 15) // 16 * 2 * hh
            if 0 < n <= 1 << 20:
                claim(pdata, pdata + n, 'image', f'Daten von ICONBLK {i}')
                claim(pmask, pmask + n, 'image', f'Maske von ICONBLK {i}')
            claim_str(ptext, 'string', f'Text von ICONBLK {i}')
        except RscError:
            pass
    for i in range(h['nbb']):
        o = h['bitblk'] + i * SIZEOF_BITBLK
        try:
            pdata, wb, hl = r.l(o), r.w(o + 4), r.w(o + 6)
            if 0 < wb * hl <= 1 << 20:
                claim(pdata, pdata + wb * hl, 'image', f'Daten von BITBLK {i}')
        except RscError:
            pass

    # Freie Strings
    for i in range(h['nstring']):
        try:
            claim_str(r.l(h['frstr'] + 4 * i), 'string', f'freier String {i}')
        except RscError:
            pass

    # Erweiterung: Langwort-Feld hinter rsh_rssize, CICONBLK-Tabelle, Farb-Icons
    extension: list[HeaderField] = []
    if res.extended:
        ext = h['rssize']
        meanings = ('Dateigröße', 'Beginn der CICONBLK-Tabelle')
        k = 0
        try:
            while k < 16:
                v = r.l(ext + 4 * k)
                meaning = meanings[k] if k < len(meanings) else 'weiterer Eintrag'
                if k == 0:
                    meaning += ' (stimmt)' if v == size else f' (Datei hat {size} Byte)'
                extension.append(HeaderField(f'Erweiterung [{k}]', ext + 4 * k, 4, v,
                                             'Ende der Tabelle' if v == 0 and k else meaning))
                k += 1
                if v == 0 and k > 1:
                    break
        except RscError:
            pass
        claim(ext, ext + 4 * k, 'ext', 'Erweiterungstabelle')
        cicons = {it.cicon_index: it for g in res.groups for it in g.items
                  if it.kind == 'cicon' and it.cicon_index is not None}
        if len(extension) > 1 and extension[1].value not in (0, 0xFFFFFFFF):
            table = extension[1].value
            claim(table, table + 4 * (res.cicon_count + 1), 'ext', f'CICONBLK-Tabelle ({res.cicon_count})')
        for i, it in sorted(cicons.items()):
            if it.end:
                claim(it.offset, it.end, 'cicon', f'Farb-Icon {i}')
        # Weitere Einträge verweisen auf Daten, die das AES nicht auswertet; der Block reicht
        # bis zum nächsten bekannten Bereich bzw. bis zum Dateiende
        for e in extension[2:]:
            if 0 < e.value < size:
                end = min([c.start for c in claims if c.start > e.value] + [size])
                what = _palette(r, e.value, end)
                e.meaning = f'verweist auf {end - e.value} Byte bei 0x{e.value:04X}: {what}'
                claim(e.value, end, 'ext', f'Daten von {e.name}: {what}')

    return FileMap(_header(res), extension, _regions(claims, data), size)


def _palette(r: Reader, start: int, end: int) -> str:
    """Erkennt eine Farbpalette: 256 Einträge zu Rot, Grün, Blau (0–1000) und Farbindex."""
    if end - start == 256 * 8:
        try:
            ents = [(r.sw(start + 8 * i), r.sw(start + 8 * i + 2), r.sw(start + 8 * i + 4), r.sw(start + 8 * i + 6))
                    for i in range(256)]
        except RscError:
            ents = []
        if ents and all(0 <= v <= 1000 for e in ents for v in e[:3]) and all(0 <= e[3] < 256 for e in ents):
            return 'Farbpalette, 256 Einträge zu Rot, Grün, Blau (0–1000) und Farbindex'
    return 'Inhalt unbekannt'


def _preview(data: bytes) -> str:
    if not any(data):
        return 'nur Nullbytes'
    text = ''.join(atari_chr(c) if 0x20 <= c < 0x7F or c >= 0x80 else '·' for c in data[:48])
    return f'„{text}“' + ('…' if len(data) > 48 else '')


def _regions(claims: list[Claim], data: bytes) -> list[Region]:
    """Ansprüche zu Bereichen zusammenfassen; Lücken als ungenutzt oder Füllbyte."""
    size = len(data)
    out: list[Region] = []
    pos = 0                       # bis hierhin ist alles zugeordnet

    def gap(start: int, end: int):
        chunk = data[start:end]
        if end - start == 1 and chunk[0] == 0 and end % 2 == 0:
            out.append(Region(start, end, 'pad', ['Füllbyte zur Wortausrichtung']))
            return
        note = _preview(chunk)
        if chunk.startswith(b'RMXH'):
            note = f'Kennung „RMXH“, vermutlich Zusatzkopf von ResourceMaster: {note}'
        elif not any(chunk) and out and out[-1].cat == 'string':
            note = 'nur Nullbytes direkt hinter einem String (vermutlich dafür reservierter Platz)'
        out.append(Region(start, end, 'unused', [], note))

    for c in sorted(claims, key=lambda c: (c.start, -c.end)):
        if c.end <= pos and out and out[-1].cat == c.cat and c.start >= out[-1].start:
            out[-1].labels.append(c.label)            # vollständig enthalten (z. B. geteilter String)
            continue
        if c.start > pos:
            gap(pos, c.start)
        last = out[-1] if out else None
        if last is not None and last.cat == c.cat and c.start <= last.end:
            last.end = max(last.end, c.end)
            last.labels.append(c.label)
        elif last is not None and last.cat == 'pad' and len(out) > 1 and out[-2].cat == c.cat:
            out.pop()                                  # Füllbyte innerhalb eines Bereichs
            out[-1].end = max(out[-1].end, c.end)
            out[-1].labels.append(c.label)
        else:
            reg = Region(max(c.start, pos), max(c.end, pos), c.cat, [c.label])
            if c.start < pos and last is not None:
                reg.note = f'überlappt mit {last.name} ab 0x{c.start:04X}'
            if reg.end > reg.start:
                out.append(reg)
            elif last is not None:
                last.note = (last.note + '; ' if last.note else '') + f'enthält auch: {c.label}'
        pos = max(pos, c.end)
    if pos < size:
        gap(pos, size)
    return out

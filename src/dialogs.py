# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Christian Quante
"""
Objektbäume als Bild: aus dem Baum des Parsers Zeichenbäume in Pixeln bauen
(wie rs_obfix) und mit objdraw zeichnen.

  Dialoge  wie ob_draw ab der Wurzel
  Menüs    wie mn_bar (Leiste) und menu_down (je Titel ein Menükasten),
           die Menükästen nebeneinander unter der Leiste; auf Wunsch das
           Desk-Menü wie nach menu_fixup ohne Accessories
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import objinfo
from objdraw import (ADJ3DOUT, ADJ3DSTD, BLACK, G_BOX, G_IBOX, G_IMAGE, G_TITLE, HIDETREE, MAX_DEPTH,
                     OUTLINED, SHADOWED, Drawer, Obj, Screen, ScreenMode)
from rsc import DEF_MENU, DefNames, Object, Tree

MAX_SIZE = 2048            # größte Bildkante; kaputte Koordinaten werden so begrenzt
MENU_GAP = 12              # Abstand zwischen nebeneinandergelegten Menükästen

Box = tuple[int, int, int, int]       # x0, y0, x1, y1 (absolut)


@dataclass(eq=False)
class Layout:
    parts: list[tuple[Obj, int, int]]                 # Teilbaum und seine absolute Lage
    x0: int = 0                                       # linke obere Ecke der Ausdehnung
    y0: int = 0
    w: int = 1
    h: int = 1
    lines: list[tuple[int, int, int, int]] = field(default_factory=list)   # schwarze Linien
    menu: int = 0                                     # Anzahl Menükästen (0 = kein Menü)
    desk_fixup: bool = False                          # Desk-Menü wie nach menu_fixup


def label(o: Object, names: DefNames | None) -> str:
    parts = [f'Obj {o.obj}']
    name = names.objects.get((o.tree, o.obj)) if names and o.tree is not None else None
    if name:
        parts.append(name)
    parts.append(objinfo.type_name(o))
    content = objinfo.content(o)
    if content:
        parts.append(content)
    for desc in (objinfo.flag_names(o.flags), objinfo.state_names(o.state)):
        if desc:
            parts.append(desc)
    return ' · '.join(parts)


def _convert(o: Object, mode: ScreenMode, names: DefNames | None) -> Obj:
    x, y, w, h = objinfo.pixels(o, mode.font.width, mode.font.height, mode.width)
    item = o.item if o.item is not None and o.item.kind != 'error' else None
    ob = Obj(o.type, x, y, w, h, flags=o.flags, state=o.state, spec=o.spec,
             text=o.text or b'', ted=o.ted, label=label(o, names), key=o.index)
    if item is not None:
        if o.type == G_IMAGE:
            ob.image, ob.image_color = item.variants[1].data, item.color
        else:
            ob.icon = item
    return ob


def _extent(ob: Obj, ax: int, ay: int) -> list[Box]:
    """Fläche, die ein Objekt samt Umriss, Schatten, 3D-Rand und Icontext belegen kann."""
    th = abs(Drawer.thickness(ob))
    m = 3 + 3 * th + ADJ3DSTD + (ADJ3DOUT if ob.state & OUTLINED else 0)
    s = 2 * th if ob.state & SHADOWED else 0
    boxes = [(ax - m, ay - m, ax + ob.w + m + s, ay + ob.h + m + s)]
    if ob.icon is not None:
        it = ob.icon
        for rx, ry, rw, rh in ((it.xicon, it.yicon, it.w, it.h), (it.xtext, it.ytext, it.wtext, it.htext)):
            boxes.append((ax + rx, ay + ry, ax + rx + rw, ay + ry + rh))
    return boxes


def _subtree(o: Object, mode: ScreenMode, names: DefNames | None,
             ax: int | None = None, ay: int | None = None) -> tuple[Obj, list[Box]]:
    """
    Teilbaum ab `o` umwandeln, wie ob_draw(tree, o, MAX_DEPTH) ihn zeichnet.
    (ax, ay): absolute Lage von `o`; ohne Angabe seine eigenen Koordinaten.
    """
    top = _convert(o, mode, names)
    ax = top.x if ax is None else ax
    ay = top.y if ay is None else ay
    boxes: list[Box] = []
    todo = [(top, o, ax, ay, 1)]
    while todo:
        ob, src, x, y, depth = todo.pop()
        boxes.extend(_extent(ob, x, y))
        if depth <= MAX_DEPTH and not ob.flags & HIDETREE:
            for c in src.children:
                cob = _convert(c, mode, names)
                ob.children.append(cob)
                todo.append((cob, c, x + cob.x, y + cob.y, depth + 1))
    return top, boxes


def _finish(lay: Layout, boxes: list[Box]) -> Layout:
    for x1, y1, x2, y2 in lay.lines:
        boxes.append((min(x1, x2), min(y1, y2), max(x1, x2) + 1, max(y1, y2) + 1))
    lay.x0 = min(b[0] for b in boxes)
    lay.y0 = min(b[1] for b in boxes)
    lay.w = max(1, min(max(b[2] for b in boxes) - lay.x0, MAX_SIZE))
    lay.h = max(1, min(max(b[3] for b in boxes) - lay.y0, MAX_SIZE))
    return lay


def menu_parts(tree: Tree) -> tuple[Object, Object, list[Object]] | None:
    """
    Aufbau einer Menüleiste wie in gemmnlib.c: Wurzel (THESCREEN) mit Objekt 1
    als Leiste (THEBAR) und Objekt 2 (THEACTIVE) mit den Titeln; das letzte Kind
    der Wurzel (THEMENUS) enthält je Titel einen Menükasten.
    """
    root = tree.root
    if root is None or len(root.children) < 2:
        return None
    bar, menus = root.children[0], root.children[-1]
    if bar.obj != 1 or bar.type != G_BOX or not bar.children:
        return None
    active = bar.children[0]
    if active.obj != 2 or active.type != G_IBOX or not any(c.type == G_TITLE for c in active.children):
        return None
    if menus.type != G_IBOX or not menus.children:
        return None
    return bar, menus, menus.children


def is_menu(tree: Tree, names: DefNames | None = None) -> bool:
    if names and tree.index in names.tree_types and names.tree_types[tree.index] != DEF_MENU:
        return False
    return menu_parts(tree) is not None


def menu_fixup(tree: Tree, dabox: Object) -> Object | None:
    """
    Desk-Menü wie menu_fixup() in gemmnlib.c, das mn_bar() beim Anzeigen der Leiste
    aufruft, hier ohne geladene Accessories: Der erste Menükasten verliert alle Kinder
    und bekommt nur das Objekt mit der nächsten Nummer zurück (dabox+1, „Über …“);
    seine Höhe wird eine Zeichenhöhe. Mit Accessories kämen noch die Trennlinie
    (dabox+2) und ab dabox+3 deren Namen dazu. None, wenn es dabox+1 nicht gibt.
    """
    about = next((o for o in tree.objects if o.obj == dabox.obj + 1), None)
    if about is None:
        return None
    return replace(dabox, h=1, children=[about])     # h: 1 Zeichen, kein Pixelversatz


def layout(tree: Tree, mode: ScreenMode, names: DefNames | None = None,
           as_menu: bool = True, desk_fixup: bool = False) -> Layout | None:
    """
    Zeichenbäume und Ausdehnung bestimmen (noch ohne zu zeichnen).
    desk_fixup: bei Menüs das Desk-Menü so zeigen, wie mn_bar() es ohne Accessories einrichtet.
    """
    if tree.root is None:
        return None
    if as_menu and is_menu(tree, names):
        return _menu_layout(tree, mode, names, desk_fixup)
    root, boxes = _subtree(tree.root, mode, names)
    return _finish(Layout([(root, root.x, root.y)]), boxes)


def _menu_layout(tree: Tree, mode: ScreenMode, names: DefNames | None, desk_fixup: bool = False) -> Layout:
    """
    Menüleiste aufgefächert: jeder Menükasten (menu_down) möglichst an seiner echten
    Position, nur so weit nach rechts geschoben, dass er den vorigen nicht überdeckt;
    sein Titel wandert mit und steht mit dem gleichen Versatz wie in der Datei über ihm.
    Zuordnung wie menu_sub(): n-ter Titel unter THEACTIVE ↔ n-ter Kasten in THEMENUS.
    """
    bar_o, menus_o, boxes_o = menu_parts(tree)
    desk = menu_fixup(tree, boxes_o[0]) if desk_fixup else None
    if desk is not None:
        boxes_o = [desk] + boxes_o[1:]
    root = _convert(tree.root, mode, names)
    menus = _convert(menus_o, mode, names)

    # mn_bar: die Leiste – die Titel werden unten einzeln mit ihren Kästen gesetzt
    pos = _convert(bar_o, mode, names)
    bx, by = root.x + pos.x, root.y + pos.y
    bar, boxes = _subtree(bar_o, mode, names, bx, by)
    active = bar.children[0]
    titles = [c for c in active.children if c.type == G_TITLE]
    active.children = [c for c in active.children if c.type != G_TITLE]
    ax0, ay0 = bx + active.x, by + active.y              # Lage von THEACTIVE
    lay = Layout([(bar, bx, by)], menu=len(boxes_o), desk_fixup=desk is not None)

    base_x, base_y = root.x + menus.x, root.y + menus.y
    box_cursor = title_cursor = None
    right = bx + mode.width - bar.x                      # mindestens Bildschirmbreite
    for i in range(max(len(titles), len(boxes_o))):
        title = titles[i] if i < len(titles) else None
        box_o = boxes_o[i] if i < len(boxes_o) else None
        box_pos = _convert(box_o, mode, names) if box_o is not None else None
        orig_box = base_x + box_pos.x if box_pos is not None else None
        orig_title = ax0 + title.x if title is not None else None

        # Verschiebung gegenüber der Datei: Kasten und Titel dürfen nichts überdecken
        shift = 0
        if box_pos is not None and box_cursor is not None:
            shift = max(shift, box_cursor - orig_box)
        if title is not None and title_cursor is not None:
            shift = max(shift, title_cursor - orig_title)

        if title is not None:
            tx, ty = orig_title + shift, ay0 + title.y
            lay.parts.append((title, tx, ty))
            boxes.extend(_extent(title, tx, ty))
            title_cursor = tx + title.w
            right = max(right, title_cursor)
        if box_o is not None:
            x, y = orig_box + shift, base_y + box_pos.y
            sub, ext = _subtree(box_o, mode, names, x, y)
            lay.parts.append((sub, x, y))
            boxes.extend(ext)
            box_cursor = max(b[2] for b in ext) + MENU_GAP
            right = max(right, x + sub.w)

    # Leiste und Trennlinie über alles, was verschoben wurde (mindestens Bildschirmbreite)
    bar.w = right - bx
    boxes.extend(_extent(bar, bx, by))
    hbox = mode.font.height + 3
    lay.lines.append((0, hbox - 1, max(mode.width, right) - 1, hbox - 1))
    return _finish(lay, boxes)


def draw(lay: Layout, mode: ScreenMode, threed: bool = True) -> Screen:
    scr = Screen(lay.w, lay.h, mode)
    drawer = Drawer(mode, threed)
    for ob, ax, ay in lay.parts:
        drawer.draw(scr, ob, ax - lay.x0, ay - lay.y0)
    for x1, y1, x2, y2 in lay.lines:
        scr.line(x1 - lay.x0, y1 - lay.y0, x2 - lay.x0, y2 - lay.y0, BLACK)
    return scr

"""
Objektbäume als Bild: aus dem Baum des Parsers einen Zeichenbaum in Pixeln
bauen (wie rs_obfix) und mit objdraw zeichnen (wie ob_draw ab der Wurzel).
"""

from __future__ import annotations

from dataclasses import dataclass

import objinfo
from objdraw import (ADJ3DOUT, ADJ3DSTD, G_IMAGE, MAX_DEPTH, OUTLINED, SHADOWED, Drawer, Obj,
                     Screen, ScreenMode)
from rsc import DefNames, Object, Tree

MAX_SIZE = 2048            # größte Bildkante; kaputte Koordinaten werden so begrenzt


@dataclass(eq=False)
class Layout:
    root: Obj
    x0: int                # linke obere Ecke der Ausdehnung (absolut)
    y0: int
    w: int
    h: int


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


def layout(tree: Tree, mode: ScreenMode, names: DefNames | None = None) -> Layout | None:
    """Zeichenbaum und Ausdehnung bestimmen (noch ohne zu zeichnen)."""
    if tree.root is None:
        return None
    root = _convert(tree.root, mode, names)
    boxes = []
    todo = [(root, tree.root, root.x, root.y, 1)]
    while todo:
        ob, o, ax, ay, depth = todo.pop()
        th = abs(Drawer.thickness(ob))
        m = 3 + 3 * th + ADJ3DSTD + (ADJ3DOUT if ob.state & OUTLINED else 0)
        boxes.append((ax - m, ay - m, ax + ob.w + m + (2 * th if ob.state & SHADOWED else 0),
                      ay + ob.h + m + (2 * th if ob.state & SHADOWED else 0)))
        if ob.icon is not None:
            it = ob.icon
            for rx, ry, rw, rh in ((it.xicon, it.yicon, it.w, it.h), (it.xtext, it.ytext, it.wtext, it.htext)):
                boxes.append((ax + rx, ay + ry, ax + rx + rw, ay + ry + rh))
        if depth <= MAX_DEPTH and not ob.flags & 0x0080:          # HIDETREE
            for c in o.children:
                cob = _convert(c, mode, names)
                ob.children.append(cob)
                todo.append((cob, c, ax + cob.x, ay + cob.y, depth + 1))
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    x1 = max(b[2] for b in boxes)
    y1 = max(b[3] for b in boxes)
    return Layout(root, x0, y0, max(1, min(x1 - x0, MAX_SIZE)), max(1, min(y1 - y0, MAX_SIZE)))


def draw(lay: Layout, mode: ScreenMode, threed: bool = True) -> Screen:
    scr = Screen(lay.w, lay.h, mode)
    Drawer(mode, threed).draw(scr, lay.root, lay.root.x - lay.x0, lay.root.y - lay.y0)
    return scr

"""Where wires run on the canvas, and where they meet the parts."""

import math
from time import perf_counter

from PySide6.QtCore import QPointF, QRectF, Qt

from . import ends, symbols, view as V
from .geometry import clear, gap, level, line_up, through, upright
from .items import LineItem, PartItem
from .route import MARGIN, crosses, find, joints
from .tools import Pan

CLOSE = 8                   # how near the mouse must be to a dot or a line, in pixels
SLICE = 0.012               # seconds of routing between two screen updates

GONE_BENDS = object()


class Routing:
    """The part of the canvas that keeps the picture up to date with the drawing."""

    # -- keeping the picture up to date --------------------------------------------

    def _changed(self, before):
        if self.tool:               # an undo in the middle of a drag: what was held may be gone
            if isinstance(self.tool, Pan):
                self.under = None
            else:
                self._use(None)
            self.moving, self.bent = {}, {}
        self.sync()

    def part(self, key):
        return self.moving.get(key) or self.document.view.parts.get(key)

    def sync(self):
        """Make the picture match the document, touching only what is different."""
        view = self.document.view
        shift = []                              # places where something now is
        for key in [k for k in self.drawn if k not in view.parts]:
            self.scene().removeItem(self.items_of.pop(key))
            self.drawn.pop(key)
            self._block(key, None)
        for key in view.parts:
            part = self.part(key)
            if self.drawn.get(key) != part:
                if key not in self.items_of or self.items_of[key].part.group != part.group:
                    if key in self.items_of:
                        self.scene().removeItem(self.items_of[key])
                    self.items_of[key] = PartItem(self, part)
                    self.scene().addItem(self.items_of[key])
                self.items_of[key].show_part(part)
                if key not in self.drawn or self.drawn[key].rect != part.rect or self.drawn[key].pins != part.pins \
                        or self.drawn[key].label != part.label:
                    shift.append(key)
                self.drawn[key] = part
                self._block(key, part)
        for key in [k for k in self.lines_of if k not in view.lines]:
            item = self.lines_of.pop(key)
            self.landing_at |= {item.line.a: None, item.line.b: None}
            self.spots.pop((key, 0), None), self.spots.pop((key, 1), None)
            self.scene().removeItem(item)
            self.lanes.drop(key)
            self.waiting.pop(key, None)

        self.touching, self.wired, self.families = {}, {}, {}
        bends, new = self.document.state["bends"], []
        for key, line in view.lines.items():
            for end, pin in ((line.a, line.a_pin), (line.b, line.b_pin)):
                self.touching.setdefault(end, set()).add(key)
                if pin:
                    self.wired.setdefault(end, set()).add(pin)
            self.families.setdefault((line.a, line.a_pin), []).append(key)
            item = self.lines_of.get(key)
            if item is None:
                item = self.lines_of[key] = LineItem(self, line)
                item.bends = GONE_BENDS
                self.scene().addItem(item)
            old, item.line = item.line, line
            path = bends.get(key)
            if item.bends is not path or (old.site, old.a, old.b, old.a_pin, old.b_pin) != \
                    (line.site, line.a, line.b, line.a_pin, line.b_pin):
                item.bends = path
                new.append(key)
                self.landing_at |= {old.a: None, old.b: None}
            item.update()
        self._tint()
        self._reroute(new, shift)
        self.selection = self.selection & (set(view.parts) | set(view.lines))
        self.scene().update()
        self.viewport().update()

    def _block(self, key, part):
        """Wires go around a part's body and, separately, around its name below it."""
        name = None
        if part and part.group in ("cell", "device"):
            half = max(len(part.label) * 3.3, 10)
            name = (part.x - half, part.y + V.BODY + 1, part.x + half, part.y + V.BODY + V.NAME)
        self.blocks.set(key, part and part.rect[:3] + (part.y + V.BODY if name else part.rect[3],))
        self.blocks.set(key + "\n", name)

    def _reroute(self, keys, moved):
        """New paths for these lines, for those at moved parts, and for those now in the way."""
        need = dict.fromkeys(keys)
        for key in moved:
            need |= dict.fromkeys(sorted(self.touching.get(key, ())))
        if len(moved) < 200:
            rects = [self.blocks.rects[n] for k in moved for n in (k, k + "\n") if n in self.blocks.rects]
            for key, item in self.lines_of.items():
                if key in need or item.bends or not item.points or not rects:
                    continue
                box = item.box
                for r in rects:
                    if box.left() < r[2] and box.right() > r[0] and box.top() < r[3] and box.bottom() > r[1] and \
                            any(crosses(p, q, r, 1) for p, q in zip(item.points, item.points[1:])):
                        need[key] = None
                        break
        for key in need:
            self.lanes.drop(key)
            self.waiting[key] = None
            if not self.lines_of[key].points:
                a, b = self.part(self.lines_of[key].line.a), self.part(self.lines_of[key].line.b)
                self.lines_of[key].show_points([(a.x, a.y), (b.x, b.y)])
        self._route_some()

    def _route_some(self, seconds=SLICE):
        if self.waiting and len(self.waiting) > 300:       # the ones on the screen go first
            seen = self.mapToScene(self.viewport().rect()).boundingRect()
            self.waiting = dict.fromkeys(sorted(self.waiting, key=lambda k: not seen.intersects(self.lines_of[k].box)))
        stop = perf_counter() + seconds
        while self.waiting and perf_counter() < stop:
            key = next(iter(self.waiting))
            del self.waiting[key]
            self._route(key)
        while self.landing_at and not self.waiting and perf_counter() < stop:
            key = next(iter(self.landing_at))
            del self.landing_at[key]
            if self.part(key):
                self._land(key)
        if self.waiting or self.landing_at:
            self.router.start()
        else:
            self.router.stop()

    def finish_routes(self):
        self._route_some(1e9)

    def _route(self, key):
        item = self.lines_of[key]
        line = item.line
        starts = self.ports(self.part(line.a), line.a_pin, out=True)
        goals = self.ports(self.part(line.b), line.b_pin, line.site)
        bends = self.bent.get(key, item.bends)
        family, trunk = (line.a, line.a_pin), []
        if bends:
            points = through(starts, bends, goals, self.blocks)
        else:
            for other in self.families.get(family, ()):         # wires from one part share a path
                there = self.lines_of.get(other)
                if there and other != key and other not in self.waiting and there.raw and \
                        not self.bent.get(other, there.bends):
                    trunk += zip(there.raw, there.raw[1:])
            if line.a == line.b:
                starts = starts[:1]
                goals = [g for g in goals if g != starts[0]][:2] or goals
            points = find(starts, line_up(starts, goals), self.blocks, trunk)
            points = self.lanes.slide(points, self.blocks, (bool(line.a_pin) or self.part(line.a).group == "pin",
                                                            bool(line.b_pin) or self.part(line.b).group == "pin"),
                                      family)
        self.lanes.add(key, points, family if not bends else None)
        item.raw = points
        item.branches = set(joints(points, trunk))
        self._show(item)
        self.landing_at |= {line.a: None, line.b: None}

    def _spot(self, item, end):
        """(side, way) where this end of a line meets its part, or None where it has a fixed place."""
        line = item.line
        part = self.part(line.b if end else line.a)
        if part.group in ("chip", "pin") or len(item.raw) < 2:
            return None
        (x, y), beside = item.raw[-1 if end else 0], item.raw[-2 if end else 1]
        if end and line.site != "soma" and part.stem:
            return ("tip", 1) if not self.dendrites and y <= part.y - V.BODY - V.STEM + 1 else None
        if upright((x, y), beside) and y < part.y and not level((x, y), beside):
            return "top", 1
        return ("right" if x > part.x else "left"), 0

    def _land(self, key):
        """Share out the spots on each side of a part among the wires there."""
        part, sides, where = self.part(key), {}, {}
        lines = sorted(k for k in self.touching.get(key, ()) if k in self.lines_of)
        for k in lines:
            item = self.lines_of[k]
            for end in (0, 1):
                self.spots.pop((k, end), None) if (item.line.b if end else item.line.a) == key else None
                if (item.line.b if end else item.line.a) != key or k in self.waiting:
                    continue
                spot = self._spot(item, end)
                if spot is None:
                    continue
                side, way = spot
                if side == "tip":
                    self.spots[k, end] = way, part.x
                    continue
                # Everything a part sends out on one side leaves from one spot.
                name = ("", "") if not end else (item.line.a, k)
                turn = ends.turn(item.raw[::-1] if end else item.raw, way)
                sides.setdefault((side, way), {}).setdefault(name, []).append(turn)
                where[k, end] = (side, way), name
        for (side, way), groups in sides.items():
            low, high = ends.room(part.kind, side == "top")
            sides[side, way] = ends.spread(*ends.order(groups), low, high)
        for spot, (side, name) in where.items():
            self.spots[spot] = side[1], (part.x if side[1] else part.y) + sides[side][name]
        for k in lines:
            if k not in self.waiting:
                self._show(self.lines_of[k])

    def _show(self, item):
        """Draw a line from its path, with each end brought to its spot on the outline."""
        points, line = list(item.raw), item.line
        was = dict(zip(points, points))
        for end in (0, 1):
            way, place = self.spots.get((line.key, end), (None, None))
            spot = self._spot(item, end)
            if way is None or len(points) < 2 or spot is None:      # an old spot, from before it changed
                continue
            part = self.part(line.b if end else line.a)
            points = points[::-1] if end else points
            here, beside = points[0], points[1]
            if not (upright if way else level)(here, beside) or abs(here[1 - way] - place) < 0.01:
                points = points[::-1] if end else points
                continue
            moved = ends.shift(points, way, place) if spot[0] != "tip" else None
            if moved:
                n = len([p for p, q in zip(points, moved) if p != q])
                stretch = [*moved[:n], *moved[n:n + 1]]
                box = [f(p[i] for p in stretch) + by for f, by in ((min, -1), (max, 1)) for i in (0, 1)]
                own = {line.a, line.b, line.a + "\n", line.b + "\n"}
                old = points[:n + 1]
                own = [self.blocks.rects.get(k) for k in own]
                if any(any(crosses(p, q, r, 0.5) for p, q in zip(stretch, stretch[1:])) and
                       not any(crosses(p, q, r, 0.5) for p, q in zip(old, old[1:]))
                       for r in self.blocks.near(box) if r not in own):
                    moved = None
            if moved:
                for p, q in zip(points, moved):
                    was[p] = q
            else:                       # a small step just before the part
                far = 1 if beside[way] > here[way] else -1
                at = here[way] + far * min(MARGIN, abs(beside[way] - here[way]) / 2)
                step = [(here[way], place), (at, place), (at, here[1 - way])]
                moved = [p if way == 0 else p[::-1] for p in step] + points[1:]
            points = moved[::-1] if end else moved
        item.laid = points
        item.joints = [was[p] for p in item.branches if p in was]
        item.show_points(self._trim(points, line))

    def show_bends(self, key, bends):
        """Show a wire with these bends while they are being moved. Returns the bends to keep."""
        item = self.lines_of[key]
        line = item.line
        starts = self.ports(self.part(line.a), line.a_pin, out=True)
        goals = self.ports(self.part(line.b), line.b_pin, line.site)
        if bends:
            a, b = self.part(line.a), self.part(line.b)
            bends = clear(bends, starts, (a.x, a.y))
            bends = clear(bends[::-1], goals, (b.x, b.y))[::-1]
            bends = [(round(x, 1), round(y, 1)) for x, y in bends]          # as the file keeps them
            item.raw = through(starts, bends, goals, self.blocks)
            item.branches = set()
        for part in {line.a, line.b}:
            self._land(part)
        return bends

    def _trim(self, points, line):
        """Bring both ends right up to the outlines."""
        points = [tuple(p) for p in points]
        for end, key in ((0, line.a), (-1, line.b)):
            part = self.part(key)
            if part.group in ("chip", "pin") or (end and line.site != "soma" and part.stem) or len(points) < 2:
                continue
            (x, y), beside = points[end], points[-2 if end else 1]
            if level((x, y), beside):
                side = 1 if x > part.x else -1
                points[end] = (part.x + side * symbols.edge(part.kind, side, y - part.y), y)
            elif upright((x, y), beside) and y < part.y:
                points[end] = (x, part.y - symbols.edge(part.kind, -1, x - part.x, True))
        return points

    # -- where wires meet parts ------------------------------------------------------

    def stem_top(self, part):
        """The top of a dendrite: a short stem, or all the way up to L1."""
        if self.dendrites and part.stem:
            band = self.document.view.band(part.band)
            top = self.document.view.band("L1")
            if band and band.layer in V.USUAL and top:
                return top.top + 8
        return part.y - V.BODY - V.STEM

    def ports(self, part, pin="", site="soma", out=False):
        """Where a line can meet a part, as (x, y, way x, way y)."""
        if part.group == "chip":
            spot = V.pin_spot(part, pin)
            if not spot:
                x0, _, x1, _ = part.rect
                return [(x1, part.y, 1, 0), (x0, part.y, -1, 0)]
            return [(spot[0] + 4 * spot[2], spot[1], spot[2], 0)]
        if part.group == "pin":
            side = 1 if part.kind == "in" else -1
            return [(part.x + side * V.TAG_WIDTH / 2, part.y, side, 0)]
        x0, y0, x1, _ = part.rect
        if site != "soma" and part.stem and not out:
            y = self._site_height(part, site)
            sides = [(part.x + 1, y, 1, 0), (part.x - 1, y, -1, 0)]
            if not self.dendrites and y <= part.y - V.BODY - V.STEM + 1:
                return [(part.x, y, 0, -1)]
            return sides
        found = [(x1, part.y, 1, 0), (x0, part.y, -1, 0)]
        return found if part.stem else [*found, (part.x, y0, 0, -1)]

    def _site_height(self, part, site):
        top, base = self.stem_top(part), part.y - V.BODY
        if isinstance(site, dict) and "distance" in site:
            return base + (top - base) * max(0, min(1, V.number(site["distance"], 1)))
        if isinstance(site, dict) and self.dendrites:
            band = next((b for b in self.document.view.bands if site.get("layer") in (b.id, b.layer)), None)
            if band:
                return max(top + 4, min(base - 4, band.top + band.height / 2))
        return top

    def dots(self, part):
        """The dots a wire can start from: (point, port, pin)."""
        far = 8 / self.zoom_now
        if part.group == "chip":
            return [(QPointF(s[0], s[1]), (s[0] + 4 * s[2], s[1], s[2], 0), p[0])
                    for p in part.pins for s in [V.pin_spot(part, p[0])]]
        return [(QPointF(p[0] + p[2] * far, p[1] + p[3] * far), p, "") for p in self.ports(part, out=True)]

    def dot_at(self, where):
        reach = max(CLOSE / self.zoom_now, 5)
        near = [self.hover] if self.hover in self.drawn else []
        spread = 24 / self.zoom_now
        box = (where.x() - spread, where.y() - spread, where.x() + spread, where.y() + spread)
        near += [k for k in self._parts_near(box) if k not in near]
        best = None
        for key in near[:40]:
            for point, port, pin in self.dots(self.part(key)):
                far = math.dist((point.x(), point.y()), (where.x(), where.y()))
                if far <= reach and (best is None or far < best[0]):
                    best = far, key, pin, port
        return best[1:] if best else None

    def _parts_near(self, box):
        """Keys of the parts in a rectangle, the ones drawn on top first."""
        found = self.scene().items(QRectF(box[0], box[1], box[2] - box[0], box[3] - box[1]))
        return [i.part.key for i in found if isinstance(i, PartItem)]

    def part_at(self, where, wide=0):
        for key in self._parts_near((where.x() - wide, where.y() - wide, where.x() + wide + 0.01,
                                     where.y() + wide + 0.01)):
            x0, y0, x1, y1 = self.part(key).rect
            if x0 - wide <= where.x() <= x1 + wide and y0 - wide <= where.y() <= y1 + wide:
                return key
        return None

    def line_at(self, where):
        """(key, piece, bend) of the closest line. `bend` is None away from one."""
        reach = CLOSE / self.zoom_now
        box = QRectF(where.x() - reach, where.y() - reach, 2 * reach, 2 * reach)
        best = None
        for item in self.scene().items(box, Qt.ItemSelectionMode.IntersectsItemBoundingRect):
            if not isinstance(item, LineItem) or self.only and not (
                    item.line.key in self.lit):
                continue
            for i, (a, b) in enumerate(zip(item.points, item.points[1:])):
                far = gap(where, a, b)
                chosen = item.line.key in self.selection
                if far <= reach and (best is None or (not chosen, far) < best[0]):
                    best = (not chosen, far), item, i
        if not best:
            return None
        _, item, piece = best
        bend = next((i for i in range(1, len(item.points) - 1)
                     if math.dist(item.points[i], (where.x(), where.y())) <= reach), None)
        return item.line.key, piece, bend

    def lines_here(self, where):
        """Every line under the mouse. Wires from one part can share a path."""
        reach = CLOSE / self.zoom_now
        return sorted(k for k, i in self.lines_of.items() if i.points and i.box.contains(where)
                      and any(gap(where, a, b) <= reach for a, b in zip(i.points, i.points[1:])))

    def landing(self, where, start):
        """What a wire dropped here would reach: (key, pin, site), or None."""
        key = self.part_at(where, 4 / self.zoom_now)
        view = self.document.view
        if self.dendrites and (key is None or self.part(key).group == "cell"):
            reach = max(CLOSE / self.zoom_now, 6)
            for part in view.parts.values():
                part = self.part(part.key)
                if part.stem and abs(part.x - where.x()) <= reach and \
                        self.stem_top(part) <= where.y() < part.y - V.BODY:
                    band = view.band_at(where.y())
                    long = self.stem_top(part) < part.y - V.BODY - V.STEM
                    return part.key, "", {"layer": band.id} if long else {"distance": 1}
        if key is None:
            return None
        part = self.part(key)
        if part.group == "chip":
            role = self.document.role(*start)
            want = "in" if role in ("start", "both") else "out"
            pins = [p[0] for p in part.pins if p[2] == want]
            if not pins:
                return None
            return key, min(pins, key=lambda p: abs(V.pin_spot(part, p)[1] - where.y())), "soma"
        if part.stem and where.y() < part.y - V.BODY + 2:
            return key, "", {"distance": 1}
        return key, "", "soma"

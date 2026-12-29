"""Tools: what the mouse is doing between a press and a release."""

import math
from dataclasses import replace

from PySide6.QtCore import QPointF, QRectF, Qt

from . import view as V
from .geometry import gap, level, line_up, through, upright
from .route import MARGIN, crosses, find, tidy



class Tool:
    follows = False         # the view follows the mouse past the edge

    def __init__(self, canvas):
        self.canvas = canvas

    def move(self, where, pixel, keys):
        pass

    def release(self, where, keys):
        self.canvas._use(None)


class Pan(Tool):
    def __init__(self, canvas, pixel):
        super().__init__(canvas)
        self.last = pixel

    def move(self, where, pixel, keys):
        self.canvas.pan(pixel - self.last)
        self.last = pixel


class Box(Tool):
    """Drag over empty canvas to select parts and wires.

    To the right, it takes what is completely inside. To the left, everything it touches.
    """
    follows = True

    def __init__(self, canvas, where, keep, under=None):
        super().__init__(canvas)
        self.under = under          # what a plain click here would add or take away
        self.from_, self.keep, self.rect, self.touch = where, keep, None, False

    def move(self, where, pixel, keys):
        if self.rect is None and (where - self.from_).manhattanLength() * self.canvas.zoom_now < 4:
            return
        self.rect, self.touch = QRectF(self.from_, where).normalized(), where.x() < self.from_.x()
        c, box = self.canvas, self.rect
        takes = box.intersects if self.touch else box.contains
        inside = {k for k, p in c.drawn.items()
                  if takes(QRectF(p.x - V.BODY, p.y - V.BODY, 2 * V.BODY, 2 * V.BODY) if p.group in ("cell", "device")
                           else QRectF(QPointF(*p.rect[:2]), QPointF(*p.rect[2:])))}
        rect = box.left(), box.top(), box.right(), box.bottom()
        for k, item in c.lines_of.items():
            if not item.points:
                continue
            if self.touch:
                if box.intersects(item.box) and any(crosses(a, b, rect) for a, b in zip(item.points, item.points[1:])):
                    inside.add(k)
            elif all(rect[0] <= x <= rect[2] and rect[1] <= y <= rect[3] for x, y in item.points):
                inside.add(k)
        c.selection = self.keep | inside
        c.scene().update()

    def release(self, where, keys):
        if self.rect is None:
            self.canvas.selection = self.keep ^ ({self.under} if self.under else set())
        self.canvas._use(None)
        self.canvas.scene().update()
        self.canvas.chosen.emit()


class Move(Tool):
    """Drag the selected parts."""
    follows = True

    def __init__(self, canvas, where):
        super().__init__(canvas)
        self.from_, self.by = where, None
        self.keys = [k for k in canvas.selection if k in canvas.drawn]
        shaped = canvas.document.state["bends"]
        at = {k for part in self.keys for k in canvas.touching.get(part, ()) if shaped.get(k)}
        self.shaped = {k: (shaped[k], canvas.lines_of[k].points) for k in at}

    def move(self, where, pixel, keys):
        c, by = self.canvas, where - self.from_
        if self.by is None and by.manhattanLength() * c.zoom_now < 4:
            return
        parts = c.document.view.parts
        if len(self.keys) == 1 and not keys & Qt.KeyboardModifier.ShiftModifier:
            by = self._line_up(parts[self.keys[0]], by)
        self.by = by
        c.moving = {k: replace(parts[k], x=parts[k].x + by.x(), y=parts[k].y + by.y()) for k in self.keys}
        c.bent = self._stretched()
        c.sync()

    def release(self, where, keys):
        c = self.canvas
        c.moving, c.bent = {}, {}
        if self.by is not None:
            parts = c.document.view.parts
            places = {k: (parts[k].x + self.by.x(), parts[k].y + self.by.y()) for k in self.keys}
            with c.document.step("Move"):
                for key, bends in self._stretched().items():
                    c.document.bend(key, bends)
                c.document.move(places)
        c._use(None)
        c.sync()
        c.chosen.emit()

    def _line_up(self, part, by):
        """Click into line with a part it is wired to, so the wire between them is straight."""
        c, near = self.canvas, 6 / max(self.canvas.zoom_now, 0.5)
        if part.group not in ("cell", "device"):
            return by
        x, y = part.x + by.x(), part.y + by.y()
        joined = {end for k in c.touching.get(part.key, ()) for end in (c.lines_of[k].line.a, c.lines_of[k].line.b)}
        others = [c.part(k) for k in sorted(joined - {part.key}) if c.part(k).group in ("cell", "device")]
        for other in sorted(others, key=lambda o: abs(o.y - y))[:1]:
            y = other.y if abs(other.y - y) <= near else y
        for other in sorted(others, key=lambda o: abs(o.x - x))[:1]:
            x = other.x if abs(other.x - x) <= near else x
        return QPointF(x - part.x, y - part.y)

    def _stretched(self):
        """Wires shaped by hand keep their shape. Only the end at a moved part follows it."""
        out, moved = {}, set(self.keys)
        dx, dy = self.by.x(), self.by.y()
        for key, (bends, points) in self.shaped.items():
            line = self.canvas.lines_of[key].line
            bends = [list(b) for b in bends]
            if line.a in moved and line.b in moved:
                bends = [[x + dx, y + dy] for x, y in bends]
            else:
                bend, end = (bends[0], points[0]) if line.a in moved else (bends[-1], points[-1])
                if level(end, bend):
                    bend[1] += dy
                elif upright(end, bend):
                    bend[0] += dx
            out[key] = bends
        return out


class Wire(Tool):
    """From a dot: drag for an automatic path, or click to draw it by hand."""
    follows = True

    def __init__(self, canvas, key, pin, port, pixel):
        super().__init__(canvas)
        self.start, self.port, self.pixel = (key, pin), port, pixel
        self.dragged = False

    def move(self, where, pixel, keys):
        c = self.canvas
        if not self.dragged and (pixel - self.pixel).manhattanLength() < 6:
            return
        self.dragged = True
        c.target = self.aim_at(where)
        part = c.part(self.start[0])
        starts = c.ports(part, self.start[1], out=True)
        if c.target:
            key, pin, site = c.target
            goals = c.ports(c.part(key), pin, site)
            if key == self.start[0]:
                starts = starts[:1]
                goals = [g for g in goals if g not in starts][:2] or goals
            c.sketch = find(starts, line_up(starts, goals), c.blocks)
        else:
            dx, dy = where.x() - self.port[0], where.y() - self.port[1]
            way = (-1 if dx > 0 else 1, 0) if abs(dx) > abs(dy) else (0, -1 if dy > 0 else 1)
            goal = (where.x(), where.y(), *way)
            c.sketch = find([self.port], [goal], c.blocks)

    def aim_at(self, where):
        """The target here, if a line from the start to it makes sense."""
        c = self.canvas
        target = c.landing(where, self.start)
        if not target:
            return None
        roles = {c.document.role(*self.start), c.document.role(target[0], target[1])}
        if roles in ({"start"}, {"stop"}, {"watch"}) or roles == {"start", "watch"}:
            return None
        return target

    def release(self, where, keys):
        c = self.canvas
        if not self.dragged:
            c._use(HandWire(c, *self.start, self.port, self.pixel))
            c.said.emit("Click to make a bend, click a part to finish. Backspace takes one back, Escape cancels.")
            return
        target = self.aim_at(where)
        c._use(None)
        if target:
            c.join_up(self.start, target)
        else:
            c.said.emit("Let go on a part or a pin to connect it.")


class HandWire(Wire):
    """Each click adds a bend, until a click on a target."""

    def __init__(self, canvas, key, pin, port, pixel):
        super().__init__(canvas, key, pin, port, pixel)
        self.bends = []
        self.left = False           # the mouse has been away from the start

    def _stub(self):
        """Just outside the dot, where the wire can first turn."""
        x, y, dx, dy = self.port[:4]
        return x + dx * MARGIN, y + dy * MARGIN

    def _path(self, where, keys):
        """(bends, end): the corners so far and where the wire is now.

        A click fixes the stretch being drawn, but not how far along it the wire turns. So the
        last corner follows the mouse along its stretch until the next click. The wire always
        leaves straight out of the dot it was started from.
        """
        point = (where.x(), where.y())
        x, y, dx, dy = self.port[:4]
        free = bool(keys & Qt.KeyboardModifier.ShiftModifier)
        if self.bends:
            bends = list(self.bends)
            before, last = bends[-2] if len(bends) > 1 else (x, y), bends[-1]
            if free:
                return bends, point
            if not level(before, last) and not upright(before, last):
                flat = abs(point[0] - last[0]) >= abs(point[1] - last[1])
                return bends, (point[0], last[1]) if flat else (last[0], point[1])
            way = 0 if level(before, last) else 1
            along = point[way]
            if len(bends) == 1:                     # not back into the part it comes from
                out = (dx, dy)[way]
                along = max(along * out, (x, y)[way] * out + MARGIN) * out
            bends[-1] = (along, last[1]) if way == 0 else (last[0], along)
            return bends, (along, point[1]) if way == 0 else (point[0], along)
        stub = self._stub()
        if free:
            return [stub], point
        ahead = (point[0] - x) * dx + (point[1] - y) * dy
        aside = abs(point[1] - y) if dx else abs(point[0] - x)
        if ahead >= MARGIN and ahead >= aside:
            return [], (point[0], y) if dx else (x, point[1])
        return [stub], (stub[0], point[1]) if dx else (point[0], stub[1])

    def _finish(self, target, keys):
        """(the bends to keep, the whole path). The last piece finds its own way to the target."""
        c = self.canvas
        starts = c.ports(c.part(self.start[0]), self.start[1], out=True)
        goals = c.ports(c.part(target[0]), *target[1:])
        if not self.bends:
            if target[0] == self.start[0]:
                starts, goals = starts[:1], goals[1:] or goals
            return [], find(starts, line_up(starts, goals), c.blocks)
        bends = list(self.bends)
        last, before = bends[-1], bends[-2] if len(bends) > 1 else self.port[:2]
        if keys & Qt.KeyboardModifier.ShiftModifier:        # a short straight piece joins a slanted one
            x, y, dx, dy = max(goals, key=lambda p: (last[0] - p[0]) * p[2] + (last[1] - p[1]) * p[3])[:4]
            bends.append((x + dx * MARGIN, y + dy * MARGIN))
            return bends, through(starts, bends, goals, c.blocks)
        tries = [bends]
        for x, y, dx, dy in (g[:4] for g in goals):         # turn where that leads straight into the target
            if level(before, last):
                turn = [(x + dx * MARGIN, last[1]), (x + dx * MARGIN, y)] if dx else [(x, last[1])]
            elif upright(before, last):
                turn = [(last[0], y)] if dx else [(last[0], y + dy * MARGIN), (x, y + dy * MARGIN)]
            else:
                continue
            tries.append([*bends[:-1], *turn])

        def cost(bends):
            path = through(starts, bends, goals, c.blocks)
            box = [f(p[i] for p in path) for f in (min, max) for i in (0, 1)]
            near = c.blocks.near(box)
            pieces = list(zip(path, path[1:]))
            return sum(math.dist(a, b) for a, b in pieces) + 45 * len(path) + \
                4000 * sum(crosses(a, b, r, 1) for a, b in pieces for r in near)
        best = min(tries, key=cost)
        path = through(starts, best, goals, c.blocks)
        return best, path

    def move(self, where, pixel, keys):
        c = self.canvas
        part = c.part_at(where, 4 / c.zoom_now)
        self.left |= part != self.start[0]
        c.target = self.aim_at(where) if part != self.start[0] or self.left else None
        if c.target:
            c.sketch = self._finish(c.target, keys)[1]
        else:
            bends, end = self._path(where, keys)
            c.sketch = [self.port[:2], *bends, end]

    def press(self, where, keys):
        c = self.canvas
        self.move(where, None, keys)
        if c.target:
            target, (bends, _) = c.target, self._finish(c.target, keys)
            c._use(None)
            c.join_up(self.start, target, bends)
        elif c.part_at(where) != self.start[0]:
            bends, end = self._path(where, keys)
            if math.dist(end, bends[-1] if bends else self.port[:2]) > 1:
                self.bends = [*bends, end]
        c.viewport().update()

    def release(self, where, keys):
        pass

    def take_back(self):
        if self.bends:
            self.bends.pop()
            if self.bends == [self._stub()]:        # it came with the first click
                self.bends = []
            self.move(self.canvas.mouse, None, Qt.KeyboardModifier.NoModifier)
            self.canvas.viewport().update()
        else:
            self.canvas.cancel()


class Bend(Tool):
    """Slide a straight stretch of a wire, or move one of its bends."""
    follows = True

    def __init__(self, canvas, where, key, piece, bend, again=False):
        super().__init__(canvas)
        self.again = again          # it was already selected, so a plain click means the next one
        self.key, self.piece, self.bend, self.from_ = key, piece, bend, where
        self.points = points = list(canvas.lines_of[key].laid)      # from the edge of the parts, not their outline
        # Selecting the wire can have laid it out again, so find the piece on the path it has now.
        if len(points) > 1:
            self.piece = min(range(len(points) - 1), key=lambda i: gap(where, points[i], points[i + 1]))
        if bend is not None:
            inner = range(1, len(points) - 1)
            self.bend = min(inner, key=lambda i: math.dist(points[i], (where.x(), where.y())), default=None)
        self.new = None

    def move(self, where, pixel, keys):
        by = where - self.from_
        if self.new is None and by.manhattanLength() * self.canvas.zoom_now < 4 or len(self.points) < 2:
            return
        free = keys & Qt.KeyboardModifier.ShiftModifier
        self.new = tidy(self._bend(by, free) if self.bend is not None else self._slide(by))[1:-1]
        self.new = self.canvas.show_bends(self.key, self.new)        # what you see is what is kept

    def _stub(self, i, j):
        """A point just outside a part, so the wire still leaves it straight."""
        a, b = self.points[i], self.points[j]
        far = min(MARGIN, math.dist(a, b) / 3)
        size = math.dist(a, b) or 1
        return a[0] + (b[0] - a[0]) * far / size, a[1] + (b[1] - a[1]) * far / size

    def _slide(self, by):
        points, i = self.points, self.piece
        a, b = points[i], points[i + 1]
        size = math.dist(a, b) or 1
        across = (-(b[1] - a[1]) / size, (b[0] - a[0]) / size)
        far = by.x() * across[0] + by.y() * across[1]
        dx, dy = across[0] * far, across[1] * far
        before, after = points[:i + 1], points[i + 1:]
        if i == 0:
            stub = self._stub(0, 1)
            before, a = [points[0], stub], stub
        elif self._same_way(points[i - 1], a, a, b):
            before = points[:i + 1]
        else:
            before = points[:i]
        if i == len(points) - 2:
            stub = self._stub(-1, -2)
            after, b = [stub, points[-1]], stub
        elif self._same_way(a, b, b, points[i + 2]):
            after = points[i + 1:]
        else:
            after = points[i + 2:]
        return [*before, (a[0] + dx, a[1] + dy), (b[0] + dx, b[1] + dy), *after]

    @staticmethod
    def _same_way(a, b, c, d):
        return level(a, b) and level(c, d) or upright(a, b) and upright(c, d)

    def _bend(self, by, free):
        points, i = list(self.points), self.bend
        old = points[i]
        new = points[i] = (old[0] + by.x(), old[1] + by.y())
        if free or self._same_way(points[i - 1], old, old, points[i + 1]):
            return points
        extra = {}
        for j in (i - 1, i + 1):
            flat = level(points[j], old)
            if j in (0, len(points) - 1):
                x, y = self._stub(0 if j == 0 else -1, i)
                extra[j] = [(x, y), (x, new[1])] if flat else [(x, y), (new[0], y)]
            else:
                points[j] = (points[j][0], new[1]) if flat else (new[0], points[j][1])
        if i + 1 in extra:
            points[i + 1:i + 1] = extra[i + 1][::-1]
        if i - 1 in extra:
            points[i:i] = extra[i - 1]
        return points

    def release(self, where, keys):
        c = self.canvas
        c._use(None)
        if self.new is not None:
            c.document.bend(self.key, self.new or None)
            c.sync()
        elif self.again:
            here = c.lines_here(where)
            if self.key in here and len(here) > 1:
                c.choose(here[(here.index(self.key) + 1) % len(here)])

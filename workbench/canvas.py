"""The canvas: layers as bands, parts, wires, and everything the mouse does to them."""

import math
from dataclasses import replace
from time import perf_counter

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QGraphicsItem, QGraphicsScene, QGraphicsView, QMenu

from . import ends, symbols
from . import view as V
from .document import Refused
from .route import MARGIN, SLIDE, Blocks, Lanes, corner, crosses, find, joints, tidy
from .theme import PAINTS, paint

PART_DATA = "application/x-workbench-part"
CLOSE = 8                   # how near the mouse must be to a dot or a line, in pixels
CLEAR = 8                   # how close to a part a stretch can be pushed
FARTHEST, CLOSEST = 0.0001, 40     # only where the arithmetic of the screen gives out
NONE, SHIFT = Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier
RUN_KEYS = {(Qt.Key.Key_Right, NONE): "step", (Qt.Key.Key_Right, SHIFT): "long", (Qt.Key.Key_Home, NONE): "start",
            (Qt.Key.Key_P, NONE): "pulse"}
SLICE = 0.012               # seconds of routing between two screen updates


class PartItem(QGraphicsItem):
    def __init__(self, canvas, part):
        super().__init__()
        self.canvas, self.part = canvas, part
        self.setZValue(3 if part.group == "chip" else 4)

    def show_part(self, part):
        self.prepareGeometryChange()
        self.part = part
        self.setPos(part.x, part.y)

    def boundingRect(self):
        x0, y0, x1, y1 = self.part.rect
        wide = max(0, len(self.part.label) * 4 - (x1 - x0) / 2) + 6
        up = 28 if self.part.group == "chip" else 24        # room for the lights and the glow
        return QRectF(x0 - self.part.x - wide - 20, y0 - self.part.y - up, x1 - x0 + 2 * wide + 40, y1 - y0 + up + 6)

    def paint(self, painter, option, widget=None):
        c = self.canvas
        if c.selection and self.part.key not in c.near and not c.live:
            painter.setOpacity(0.4)
        key, scale = self.part.key, option.levelOfDetailFromTransform(painter.worldTransform())
        lit = c.glow.get(key, 0) if self.part.group == "cell" else 0
        if lit:
            symbols.halo(painter, self.part, c.theme, lit, c.tints.get(key))
        symbols.draw(painter, self.part, c.theme, scale, key in c.selection, c.wired.get(key, ()), c.tints.get(key), lit)
        if self.part.group == "chip":
            symbols.lights(painter, self.part, c.theme, scale, c.lights.get(key, {}) if c.live else {}, key in c.calmed)


class LineItem(QGraphicsItem):
    def __init__(self, canvas, line):
        super().__init__()
        self.canvas, self.line = canvas, line
        self.points, self.path = [], QPainterPath()
        self.raw, self.laid, self.joints = [], [], []       # as routed, with its ends moved to their spots
        self.branches = set()
        self.setZValue(2)

    def show_points(self, points):
        self.prepareGeometryChange()
        self.points = points
        self.path = rounded(points)
        self.box = self.path.controlPointRect().adjusted(-14, -14, 14, 14)

    def boundingRect(self):
        return self.box if self.points else QRectF()

    def paint(self, painter, option, widget=None):
        scale = option.levelOfDetailFromTransform(painter.worldTransform())
        c, line = self.canvas, self.line
        chosen = line.key in c.selection
        lit = line.key in c.lit or line.key in c.partners
        if c.only and not lit and not c.live:
            return
        chosen = chosen and len(c.selection) == 1       # with more, each keeps its own colour
        color = c.theme.color("accent" if chosen else "rule") if chosen or line.paused \
            or c.selection and not lit and not c.live \
            else c.color_of(line)
        wide = chosen or lit
        pen = QPen(color, max(2.4 if chosen else 2 if lit else 1.4, (1.6 if wide else 0.9) / scale))
        if line.kind == "record" or line.paused:
            pen.setDashPattern([5, 4])
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(self.path)
        if len(self.points) < 2:
            return
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        if line.kind != "record" and scale > 0.12:
            _end(painter, self.points[-2], self.points[-1], line.excites)
        for x, y in self.joints if scale > 0.2 else ():      # where it leaves a shared path
            painter.drawEllipse(QPointF(x, y), 2.6, 2.6)
        if line.learning and scale > 0.12:
            x, y = middle(self.points)
            painter.drawRect(QRectF(x - 5, y - 5, 10, 10))
        if chosen and scale > 0.25:
            painter.setPen(QPen(c.theme.color("accent"), 1.4 / scale))
            painter.setBrush(c.theme.color("canvas"))
            r = 3.6 / scale
            for x, y in self.points[1:-1]:
                painter.drawEllipse(QPointF(x, y), r, r)


def _end(painter, a, b, excites):
    if not excites:
        painter.drawEllipse(QPointF(*b), 4.5, 4.5)
        return
    angle = math.atan2(b[1] - a[1], b[0] - a[0])
    points = [QPointF(b[0] - 10 * math.cos(angle + t), b[1] - 10 * math.sin(angle + t)) for t in (-0.42, 0.42)]
    painter.drawPolygon(QPolygonF([QPointF(*b), *points]))


def middle(points):
    """The point halfway along a path."""
    lengths = [math.dist(a, b) for a, b in zip(points, points[1:])]
    left = sum(lengths) / 2
    for (a, b), length in zip(zip(points, points[1:]), lengths):
        if left <= length and length:
            return a[0] + (b[0] - a[0]) * left / length, a[1] + (b[1] - a[1]) * left / length
        left -= length
    return points[0]


def rounded(points, radius=8):
    path = QPainterPath()
    if not points:
        return path
    path.moveTo(*points[0])
    for a, b, c in zip(points, points[1:], points[2:]):
        before, after = math.dist(a, b), math.dist(b, c)
        r = min(radius, before / 2, after / 2)
        if r < 0.5:
            path.lineTo(*b)
            continue
        path.lineTo(b[0] + (a[0] - b[0]) * r / before, b[1] + (a[1] - b[1]) * r / before)
        path.quadTo(b[0], b[1], b[0] + (c[0] - b[0]) * r / after, b[1] + (c[1] - b[1]) * r / after)
    path.lineTo(*points[-1])
    return path


class Canvas(QGraphicsView):
    chosen = Signal()               # the selection changed
    said = Signal(str)              # a sentence for the status bar
    opened = Signal(str)            # a chip was double-clicked
    asked_cells = Signal(str, bool) # a group was double-clicked, and whether to put it beside the one that is open
    asked_split = Signal(str)       # a layer that needs names for its sublayers
    asked_run = Signal(str)         # a key of the run bar: run, step, long, start or pulse

    def __init__(self, document, theme, parent=None):
        super().__init__(parent)
        self.document, self.theme = document, theme
        self.setScene(QGraphicsScene(self))
        self.setSceneRect(-1e7, -1e7, 2e7, 2e7)
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        for bar in (self.setHorizontalScrollBarPolicy, self.setVerticalScrollBarPolicy):
            bar(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTransformationAnchor(self.ViewportAnchor.NoAnchor)
        self.setResizeAnchor(self.ViewportAnchor.NoAnchor)
        self.setViewportUpdateMode(self.ViewportUpdateMode.FullViewportUpdate)
        self.setFrameShape(self.Shape.NoFrame)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.grabGesture(Qt.GestureType.PinchGesture)

        self.lines_of, self.touching = {}, {}
        self.selection, self.wired = set(), {}
        self.colors = "effect"          # how wires are coloured: plain, effect, layer or part
        self.only = False               # show no wires but those of what is selected
        self.tints = {}                 # part key -> its colour, when it is not the usual one
        self.live = False               # a run is going on or is paused, so nothing steps back
        self.glow = {}                  # part key -> how lit it is, 0 to 1
        self.lights = {}                # box -> {layer: how lit it is}
        self.calmed = set()             # boxes that hold a calmed column
        self.about = None               # gives words about a part during a run
        self.partners = {}              # line key -> how many cells the ringed one reaches through it
        self.looking = False            # frozen, but groups can be selected and the run can be used
        self.frozen = False             # only for looking, as with an old checkpoint
        self.items_of = {}                          # part key -> its item, as lines_of has for lines
        self.drawn = {}                             # key -> the Part as it is on the screen
        self.moving = {}                            # key -> a Part being dragged
        self.bent = {}                              # line key -> its bends while a part is dragged
        self.blocks, self.lanes = Blocks(), Lanes()
        self.waiting = {}                           # lines that still need a path
        self.landing_at = {}                        # parts whose wires still need their spots
        self.spots = {}                             # (line key, end) -> where it meets its part
        self.router = QTimer(self, interval=0, timeout=self._route_some)
        self.edge = QTimer(self, interval=16, timeout=self._follow_edge)

        self.tool = None                # what the mouse is doing now
        self.hover = None               # the part whose dots show
        self.target = None              # (key, pin, site) under a wire being drawn
        self.sketch = []                # that wire's points
        self.ghosts = []                # bands shown while a cell is dragged in
        self.mouse = QPointF()
        self.space = self.tapped = False
        self.dendrites = False
        self.wheel = "auto"             # or zoom, or move
        self.buttons = []               # Split and Join: (rectangle, layer, words)
        self.ready = False
        document.watchers.append(self._changed)
        self.sync()

    @property
    def selection(self):
        return self._selection

    @selection.setter
    def selection(self, keys):
        """What is selected is lit, and the rest steps back.

        With only parts selected, all their wires are lit. With wires selected too, only those are.
        """
        self._selection = set(keys)
        view = self.document.view
        parts = {k for k in self._selection if k in view.parts}
        lines = self._selection - parts
        self.lit = set(lines) if lines else {k for p in parts for k in self.touching.get(p, ())}
        self.near = parts | {end for k in self.lit if k in view.lines for end in (view.lines[k].a, view.lines[k].b)}
        for item in self.lines_of.values():
            on = item.line.key in self.lit
            item.setZValue(2.5 if on else 2)

    # -- colours -------------------------------------------------------------------

    def color_by(self, way):
        self.colors = way
        self._tint()
        self.scene().update()
        self.viewport().update()

    def _tint(self):
        """The colour of each part: the one it was given, or one for its layer or for itself."""
        view, given = self.document.view, self.document.state["colors"]
        names, self.tints = list(PAINTS), {}
        layers = [b.id for b in view.bands]
        sources = dict.fromkeys(line.a for line in view.lines.values())
        turn = {}
        for part in view.parts.values():
            name = given.get(part.id)
            if name is None and self.colors == "layer" and part.band in layers:
                name = names[layers.index(part.band) % len(names)]
            elif name is None and self.colors == "part" and part.key in sources:
                name = names[turn.setdefault(part.id, len(turn)) % len(names)]
            color = paint(name, self.theme)
            if color:
                self.tints[part.key] = color

    def color_of(self, line):
        """A wire has its own colour, or that of the part it comes from."""
        own = paint(self.document.state["colors"].get(line.id), self.theme) if line.kind == "wire" else None
        if own or line.a in self.tints:
            return own or self.tints[line.a]
        if self.colors == "effect" and line.kind in ("wire", "out"):
            return self.theme.color("excite" if line.excites else "inhibit")
        return self.theme.color("wire")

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

    # -- looking around ----------------------------------------------------------------

    @property
    def zoom_now(self):
        return self.transform().m11()

    def default_zoom(self):
        """All layers of a new column fit the height of the window."""
        return max(0.5, min(1.6, self.viewport().height() / (V.STANDARD_HEIGHT + 24)))

    def zoom_to(self, scale, pixel=None):
        """Zoom, keeping the point under `pixel` where it is."""
        scale = max(FARTHEST, min(CLOSEST, scale))
        pixel = QPointF(pixel if pixel is not None else self.viewport().rect().center())
        inverse, _ = self.viewportTransform().inverted()
        spot = inverse.map(pixel)
        self.setTransform(self.transform().fromScale(scale, scale))
        self._put(spot, pixel)

    def _put(self, spot, pixel):
        """Scroll until the scene point `spot` is at `pixel`."""
        now = self.viewportTransform().map(QPointF(spot))
        self.pan(pixel - now)

    def pan(self, by):
        h, v = self.horizontalScrollBar(), self.verticalScrollBar()
        h.setValue(round(h.value() - by.x()))
        v.setValue(round(v.value() - by.y()))

    def home(self):
        """The default size, showing the start of the column."""
        self.setTransform(self.transform().fromScale(*[self.default_zoom()] * 2))
        bands = self.document.view.bands
        box = self.contents()
        if len(bands) > 1:
            box = QRectF(box.left(), 0, box.width(), V.STANDARD_HEIGHT)
        elif box.height() * self.zoom_now > self.viewport().height():
            return self.fit()
        middle = self.viewport().rect().center()
        left = (box.left() - 40) * self.zoom_now
        wide = box.width() * self.zoom_now + 80 * self.zoom_now
        x = box.center().x() if wide < self.viewport().width() else (left + self.viewport().width() / 2) / self.zoom_now
        self._put(QPointF(x, box.center().y()), QPointF(middle))

    def contents(self):
        rects = [p.rect for p in self.document.view.parts.values()]
        bands = self.document.view.bands
        if not rects:
            rects = [(-150, 0, 650, 100)]
        top = min([r[1] for r in rects] + [b.top for b in bands[:1]])
        low = max([r[3] for r in rects] + [b.bottom for b in bands[-1:]])
        return QRectF(QPointF(min(r[0] for r in rects), top), QPointF(max(r[2] for r in rects), low))

    def fit(self):
        """Show everything."""
        box = self.contents().adjusted(-30, -20, 30, 20)
        view = self.viewport().rect()
        scale = min(view.width() / box.width(), view.height() / box.height(), 2)
        self.setTransform(self.transform().fromScale(*[max(FARTHEST, scale)] * 2))
        self._put(box.center(), QPointF(view.center()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not self.ready and self.isVisible():
            self.home()

    def showEvent(self, event):
        super().showEvent(event)
        if not self.ready:
            self.home()

    def wheelEvent(self, event):
        self.ready = True
        turn, pixels = event.angleDelta(), event.pixelDelta()
        keys = event.modifiers()
        pinch = keys & Qt.KeyboardModifier.ControlModifier
        # A wheel turns in whole clicks of 120. A trackpad sends small amounts, or says so itself.
        pad = event.phase() != Qt.ScrollPhase.NoScrollPhase or turn.x() or turn.y() % 120
        move = {"auto": pad, "zoom": False, "move": True}[self.wheel]
        if keys & Qt.KeyboardModifier.ShiftModifier and not pinch:
            self.pan(QPointF(turn.y() or turn.x(), 0))
        elif move and not pinch:
            self.pan(QPointF(pixels) if not pixels.isNull() else QPointF(turn) / 2)
        else:
            self.zoom_to(self.zoom_now * math.exp((turn.y() or turn.x()) / 600), event.position())
        event.accept()
        self._mouse_at(event.position())

    def viewportEvent(self, event):
        if event.type() == QEvent.Type.NativeGesture and \
                event.gestureType() == Qt.NativeGestureType.ZoomNativeGesture:
            self.ready = True
            self.zoom_to(self.zoom_now * (1 + event.value()), event.position())
            return True
        if event.type() == QEvent.Type.Gesture:
            pinch = event.gesture(Qt.GestureType.PinchGesture)
            if pinch:
                self.ready = True
                self.zoom_to(self.zoom_now * pinch.scaleFactor(),
                             self.viewport().mapFromGlobal(pinch.centerPoint().toPoint()))
                return True
        if event.type() == QEvent.Type.Leave and not self.tool:
            self.hover = None
            self.viewport().update()
        return super().viewportEvent(event)

    def _follow_edge(self):
        """While something is dragged to the edge of the window, move the view along."""
        spot = self.viewport().mapFromGlobal(self.cursor().pos())
        area = self.viewport().rect()
        by = QPointF(max(0, 24 - spot.x()) - max(0, spot.x() - area.width() + 24),
                     max(0, 24 - spot.y()) - max(0, spot.y() - area.height() + 24))
        if not by.isNull() and self.tool:
            self.pan(QPointF(max(-24, min(24, by.x())), max(-24, min(24, by.y()))) / 2)
            self._mouse_at(QPointF(spot))

    # -- the mouse ---------------------------------------------------------------------

    def scene_point(self, pixel):
        inverse, _ = self.viewportTransform().inverted()
        return inverse.map(QPointF(pixel))

    def _use(self, tool):
        self.tool = tool
        self.edge.start() if tool and tool.follows else self.edge.stop()
        if tool is None:
            self.sketch, self.target = [], None
        self.viewport().update()

    def mousePressEvent(self, event):
        self.ready = True
        self.tapped = False             # the space bar is for moving the view now
        self.setFocus()
        where, pixel = self.scene_point(event.position()), event.position()
        self.mouse = where
        if self.looking and event.button() == Qt.MouseButton.LeftButton and not self.space:
            key = self.part_at(where)
            more = bool(event.modifiers() & (Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier))
            if key or not more:
                self.choose(key, more)
            if key:
                return
        if event.button() == Qt.MouseButton.MiddleButton or \
                ((self.space or self.frozen) and event.button() == Qt.MouseButton.LeftButton):
            self.under, self.tool = self.tool, Pan(self, pixel)
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if isinstance(self.tool, HandWire):
            return self.tool.press(where, event.modifiers())
        for rect, layer, words in self.buttons:
            if rect.contains(pixel):
                return self.split_or_join(layer)
        more = bool(event.modifiers() & (Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier))
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:     # a box from anywhere, or one more by a click
            line = self.line_at(where)
            return self._use(Box(self, where, set(self.selection), self.part_at(where) or line and line[0]))
        dot = self.dot_at(where)
        if dot:
            return self._use(Wire(self, *dot, pixel))
        key = self.part_at(where)
        if key:
            self.choose(key, more)
            return self._use(Move(self, where)) if key in self.selection else None
        line = self.line_at(where)
        if line:
            again = line[0] in self.selection and len(self.selection) == 1 and not more
            self.choose(line[0], more)
            return self._use(Bend(self, where, *line, again)) if line[0] in self.selection else None
        self._use(Box(self, where, set(self.selection) if more else set()))

    def mouseMoveEvent(self, event):
        self._mouse_at(event.position(), event.modifiers())

    def _mouse_at(self, pixel, keys=None):
        keys = QGuiApplication.keyboardModifiers() if keys is None else keys
        self.mouse = where = self.scene_point(pixel)
        if self.tool:
            self.tool.move(where, pixel, keys)
        else:
            key = self.part_at(where, 20 / self.zoom_now)
            if key != self.hover:
                self.hover = key
        self.viewport().update()

    def mouseReleaseEvent(self, event):
        tool = self.tool
        if isinstance(tool, Pan):
            self.tool = self.under
            self.viewport().unsetCursor()
            self.viewport().update()
        elif tool and event.button() == Qt.MouseButton.LeftButton:
            tool.release(self.scene_point(event.position()), event.modifiers())

    def mouseDoubleClickEvent(self, event):
        where = self.scene_point(event.position())
        if isinstance(self.tool, HandWire) or event.button() != Qt.MouseButton.LeftButton \
                or self.frozen and not self.looking or not self.frozen and self.dot_at(where):
            return self.mousePressEvent(event)
        key = self.part_at(where)
        if key:
            if self.part(key).group == "chip":
                self.opened.emit(self.part(key).id)
            elif self.part(key).group == "cell" or self.part(key).kind == "probe":
                self.asked_cells.emit(key, bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier))
            return
        line = self.line_at(where)
        if line and not self.frozen:
            self.toggle_bend(where, *line)

    def toggle_bend(self, where, key, piece, bend):
        points = list(self.lines_of[key].points)
        if bend is not None:
            del points[bend]
        else:
            a, b = points[piece], points[piece + 1]
            points.insert(piece + 1, nearest(where, a, b))
        self.document.bend(key, points[1:-1] or None)

    def keyPressEvent(self, event):
        key, keys = event.key(), event.modifiers()
        plain = keys in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.KeypadModifier)
        if key == Qt.Key.Key_Space:
            if not event.isAutoRepeat():
                self.space = self.tapped = True
                self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
        elif isinstance(self.tool, HandWire) and key == Qt.Key.Key_Backspace:
            self.tool.take_back()
        elif key == Qt.Key.Key_Escape:
            self.cancel()
        elif key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and plain and not self.tool and not self.frozen:
            self.delete()
        elif key == Qt.Key.Key_0 and plain:
            self.ready = True
            self.zoom_to(self.default_zoom(), self.viewport().mapFromGlobal(self.cursor().pos())
                         if self.underMouse() else None)
        elif key == Qt.Key.Key_F and plain:
            self.ready = True
            self.fit()
        elif (self.looking or not self.frozen) and (key, keys & ~Qt.KeyboardModifier.KeypadModifier) in RUN_KEYS:
            self.asked_run.emit(RUN_KEYS[key, keys & ~Qt.KeyboardModifier.KeypadModifier])
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self.space = False
            if not isinstance(self.tool, Pan):
                self.viewport().unsetCursor()
            if self.tapped and (self.looking or not self.frozen):
                self.asked_run.emit("run")
            self.tapped = False
        super().keyReleaseEvent(event)

    def focusOutEvent(self, event):
        self.space = self.tapped = False
        super().focusOutEvent(event)

    def cancel(self):
        if self.tool:
            self.moving, self.bent = {}, {}
            for key in ([self.tool.key] if isinstance(self.tool, Bend) else []):
                self.waiting[key] = None
            self._use(None)
            self.sync()
            self._route_some()
        else:
            self.choose(None)

    def contextMenuEvent(self, event):
        if self.tool or self.frozen:
            return self.cancel()
        where = self.scene_point(event.pos())
        key, line = self.part_at(where), None
        if not key:
            line = self.line_at(where)
            key = line and line[0]
        menu = QMenu(self)
        if key and key not in self.selection:
            self.choose(key)
        if key:
            view = self.document.view
            if line:
                if self.document.state["bends"].get(key):
                    menu.addAction("Route again", lambda: self.document.bend(key, None))
                if self.can_divide(key):
                    menu.addAction("Divide wire", lambda: self.divide(key))
            elif view.parts[key].group == "chip":
                menu.addAction("Open this column", lambda: self.opened.emit(view.parts[key].id))
            colors = menu.addMenu("Colour")
            for name in (None, *PAINTS):
                action = colors.addAction(name.capitalize() if name else "None",
                                          lambda n=name: self.document.paint(sorted(self.selection), n))
                if name:
                    swatch = QPixmap(14, 14)
                    swatch.fill(paint(name, self.theme))
                    action.setIcon(QIcon(swatch))
            menu.addAction("Copy", self.copy)
            menu.addAction("Delete", self.delete)
        else:
            band = next((b for b in self.document.view.bands if b.top <= where.y() < b.bottom), None)
            if band:
                name = "Join" if band.part else "Split"
                menu.addAction(f"{name} this layer", lambda: self.split_or_join(band.layer))
            menu.addAction("Paste", lambda: self.paste(where))
        menu.exec(event.globalPos())

    # -- doing things ---------------------------------------------------------------------

    def choose(self, key, more=False):
        old = set(self.selection)
        if key is None:
            self.selection = set()
        elif more:
            self.selection ^= {key}
        elif key not in self.selection:
            self.selection = {key}
        if self.selection != old:
            self.scene().update()
            self.chosen.emit()

    def choose_all(self):
        self.selection = set(self.document.view.parts)
        self.scene().update()
        self.chosen.emit()

    def delete(self):
        if self.selection:
            self.document.delete(sorted(self.selection))
            self.chosen.emit()

    def copy(self):
        text = self.document.copy(self.selection)
        if '"items": {}' not in text:
            QGuiApplication.clipboard().setText(text)

    def paste(self, where=None):
        """Add what is on the clipboard, beside the original or with its middle at `where`."""
        if self.frozen:
            return
        try:
            new = self.document.paste(QGuiApplication.clipboard().text(), at=where and where.x())
        except Refused as error:
            return self.said.emit(str(error))
        if new:
            self.selection = set(new)
            self.scene().update()
            self.chosen.emit()

    def can_divide(self, key):
        line = self.document.view.lines.get(key)
        if not line or line.kind != "wire":
            return False
        item = self.document.find(line.id)[2]
        whole = [r for r in (item.get("from"), item.get("to")) if r in self.document.view.whole]
        return bool(whole) and "sub" not in item and item.get("cells") != "one_to_one"

    def divide(self, key):
        line = self.document.view.lines[key]
        self.document.set((*self.document.at(key), "sub"), [])
        self.said.emit(f"{line.id} is divided. Set each part under sub in the settings.")

    def split_or_join(self, layer):
        document = self.document
        if any(b.part and b.layer == layer for b in document.view.bands):
            return document.join(layer)
        if len(V.sublayers_of(V.layers_of(document.chip).get(layer))) > 1:
            return document.split(layer)
        self.asked_split.emit(layer)

    def show_dendrites(self, on):
        self.dendrites = on
        ends = [k for k, line in self.document.view.lines.items() if line.site != "soma"]
        self._reroute(ends, [])
        self.scene().update()
        self.viewport().update()

    def place(self, kind, where):
        """Drop a new part. The place is a point on the canvas."""
        if self.frozen:
            return
        add = self.document.add_device if kind in ("background", "stimulator", "recorder", "probe") \
            else self.document.add_cell
        key = add(kind, where.x(), where.y())
        self.selection = {key}
        self.scene().update()
        self.chosen.emit()
        return key

    def join_up(self, start, target, bends=None):
        """Finish a wire. `start` is (key, pin) and `target` is (key, pin, site)."""
        try:
            key = self.document.connect(start[0], target[0], start[1], target[1], target[2], bends)
        except Refused as error:
            self.said.emit(str(error))
            return None
        self.selection = {key} if key in self.document.view.lines else set()
        self.scene().update()
        self.chosen.emit()
        return key

    # -- dragging in from the parts list ----------------------------------------------------

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(PART_DATA) and not self.frozen:
            kind = bytes(event.mimeData().data(PART_DATA)).decode()
            self.dragging = kind
            if kind not in ("background", "stimulator", "recorder", "probe"):
                self.ghosts = self.document.bands_for(kind)
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        self.mouse = self.scene_point(event.position())
        event.acceptProposedAction()
        self.viewport().update()

    def dragLeaveEvent(self, event):
        self.ghosts, self.dragging = [], None
        self.viewport().update()

    def dropEvent(self, event):
        kind, self.ghosts, self.dragging = self.dragging, [], None
        self.ready = True
        self.place(kind, self.scene_point(event.position()))
        self.setFocus()
        event.acceptProposedAction()

    dragging = None

    # -- drawing ------------------------------------------------------------------------------

    def drawBackground(self, painter, rect):
        painter.fillRect(rect, self.theme.color("canvas"))
        self._bands(painter, rect, self.document.view.bands if not self.ghosts else self.ghosts)
        if self.dendrites:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for part in self.drawn.values():
                top = self.stem_top(part) if part.stem else 0
                if part.stem and top < part.y - V.BODY - V.STEM:
                    base = part.y - V.BODY
                    name = "accent" if part.key in self.selection else \
                        "inhibit" if part.kind in V.F.INHIBITS else "excite"
                    color = self.tints.get(part.key) if name != "accent" else None
                    painter.setPen(QPen(color or self.theme.color(name, 190), max(2, 1 / self.zoom_now)))
                    painter.drawLine(QPointF(part.x, base), QPointF(part.x, top))
                    marks = min(part.parts, 400)
                    for i in range(1, marks):
                        y = base + (top - base) * i / (marks - 1)
                        painter.drawLine(QPointF(part.x - 5, y), QPointF(part.x + 5, y))

    def _bands(self, painter, rect, bands):
        for i, band in enumerate(bands):
            if i % 2 and band.bottom > rect.top() and band.top < rect.bottom():
                painter.fillRect(QRectF(rect.left(), band.top, rect.width(), band.height), self.theme.color("band"))
        if self.ghosts:
            here = V.View(bands=bands).band_at(self.mouse.y())
            painter.fillRect(QRectF(rect.left(), here.top, rect.width(), here.height),
                             self.theme.color("accent", 26))

    def drawForeground(self, painter, rect):
        painter.save()
        self._overlay(painter)
        painter.restore()
        painter.save()
        painter.resetTransform()
        self._labels(painter)
        painter.restore()

    def _overlay(self, painter):
        """The dots around a part, the wire being drawn, and the selection box."""
        scale = self.zoom_now
        accent = self.theme.color("accent")
        keys = set() if self.frozen else {self.hover} if not self.tool else {self.tool.start[0]} if isinstance(self.tool, Wire) else set()
        painter.setPen(QPen(accent, 1.6 / scale))
        painter.setBrush(self.theme.color("canvas"))
        for key in keys & self.drawn.keys():
            part = self.part(key)
            for point, _, _ in self.dots(part) if part.group != "chip" or not self.tool else []:
                painter.drawEllipse(point, max(4.5 / scale, 2), max(4.5 / scale, 2))
        if self.target and self.target[0] in self.drawn:
            part = self.part(self.target[0])
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(accent, 2.4 / scale))
            if self.target[1]:
                x, y, _ = V.pin_spot(part, self.target[1])
                painter.drawEllipse(QPointF(x, y), max(8, 6 / scale), max(8, 6 / scale))
            elif self.target[2] != "soma" and part.stem:
                y = self._site_height(part, self.target[2])
                painter.drawEllipse(QPointF(part.x, y), max(7, 6 / scale), max(7, 6 / scale))
            else:
                x0, y0, x1, y1 = part.rect
                painter.drawRoundedRect(QRectF(x0 - 3, part.y - V.BODY - 4 if part.group != "chip" else y0 - 3,
                                               x1 - x0 + 6, 2 * V.BODY + 8 if part.group in ("cell", "device")
                                               else y1 - y0 + 6), 8, 8)
        if len(self.sketch) > 1:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(accent, max(2, 1.6 / scale)))
            painter.drawPath(rounded(self.sketch))
        if isinstance(self.tool, Box) and self.tool.rect:
            touch = self.tool.touch
            painter.setPen(QPen(paint("green", self.theme) if touch else accent, 1.2 / scale,
                                Qt.PenStyle.DashLine if touch else Qt.PenStyle.SolidLine))
            fill = QColor(paint("green", self.theme) if touch else accent)
            fill.setAlpha(24)
            painter.setBrush(fill)
            painter.drawRect(self.tool.rect)
        if self.dragging:
            painter.setOpacity(0.6)
            painter.translate(self.mouse)
            group = "device" if self.dragging in ("background", "stimulator", "recorder", "probe") else "cell"
            symbols.draw(painter, V.Part("", "", group, self.dragging, "", 0, 0, stem=self.dragging == "pyramidal"),
                         self.theme, scale)

    def _say_partners(self, painter):
        """On each wire, how many cells the ringed cell reaches through it."""
        for key, count in self.partners.items():
            item = self.lines_of.get(key)
            if item and len(item.points) > 1:
                spot, words = self.viewportTransform().map(QPointF(*middle(item.points))), f"{count:,}"
                wide = painter.fontMetrics().horizontalAdvance(words) + 10
                box = QRectF(spot.x() - wide / 2, spot.y() - 9, wide, 18)
                painter.setPen(QPen(self.theme.color("accent"), 1))
                painter.setBrush(self.theme.color("panel"))
                painter.drawRoundedRect(box, 9, 9)
                painter.setPen(self.theme.color("ink"))
                painter.drawText(box, Qt.AlignmentFlag.AlignCenter, words)

    def _say_about(self, painter):
        """How much the group under the mouse fires."""
        part = self.part(self.hover) if self.live and self.about and self.hover and not self.tool else None
        words = self.about(part) if part and self.underMouse() else ""
        if words:
            spot = self.viewportTransform().map(QPointF(part.x, part.rect[1]))
            wide = painter.fontMetrics().horizontalAdvance(words) + 16
            box = QRectF(spot.x() - wide / 2, spot.y() - 30, wide, 22)
            painter.setPen(QPen(self.theme.color("rule"), 1))
            painter.setBrush(self.theme.color("panel"))
            painter.drawRoundedRect(box, 5, 5)
            painter.setPen(self.theme.color("ink"))
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, words)

    def _labels(self, painter):
        """Layer names stay at the left of the window, however far you move."""
        self.buttons = []
        font = QFont(self.font())
        font.setPixelSize(12)
        painter.setFont(font)
        self._say_about(painter)
        self._say_partners(painter)
        bands = self.ghosts or self.document.view.bands
        width = self.viewport().width()
        to = self.viewportTransform()
        for band in bands:
            top, low = to.map(QPointF(0, band.top)).y(), to.map(QPointF(0, band.bottom)).y()
            if low < 0 or top > self.viewport().height() or low - top < 13:
                continue
            y = max(top, 0) + 5 if low - max(top, 0) > 22 else low - 17
            painter.setPen(self.theme.color("faded"))
            painter.drawText(QPointF(10, y + 11), band.label)
            can = len(V.sublayers_of(V.layers_of(self.document.chip).get(band.layer))) > 1
            over = band.top <= self.mouse.y() < band.bottom and self.underMouse()
            if band.first and not self.ghosts and (can or over) and not self.tool and not self.frozen:
                words = "Join" if band.part else "Split"
                wide = painter.fontMetrics().horizontalAdvance(words) + 16
                rect = QRectF(width - wide - 10, y - 2, wide, 19)
                painter.setPen(QPen(self.theme.color("rule"), 1))
                painter.setBrush(self.theme.color("panel"))
                painter.drawRoundedRect(rect, 5, 5)
                painter.setPen(self.theme.color("ink"))
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, words)
                self.buttons.append((rect, band.layer, words))


GONE_BENDS = object()


# -- small sums ------------------------------------------------------------------------------

def nearest(where, a, b):
    """The point of a piece closest to the mouse."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    size = dx * dx + dy * dy
    t = 0 if not size else max(0, min(1, ((where.x() - a[0]) * dx + (where.y() - a[1]) * dy) / size))
    return a[0] + t * dx, a[1] + t * dy


def gap(where, a, b):
    return math.dist(nearest(where, a, b), (where.x(), where.y()))


def aim(ports, toward, fixed=None):
    """The port that faces a point best, slid along its side to line up with it."""
    fixed = len(ports) == 1 if fixed is None else fixed

    def turn(p):
        dx, dy = toward[0] - p[0], toward[1] - p[1]
        return (dx * p[2] + dy * p[3]) / (math.hypot(dx, dy) or 1)

    x, y, dx, dy = max(ports, key=turn)
    if fixed:
        return x, y
    if dx:
        return x, max(y - SLIDE, min(y + SLIDE, toward[1]))
    return max(x - SLIDE, min(x + SLIDE, toward[0])), y


def line_up(starts, goals):
    """Move a side goal a little if that puts it level with the start, for one straight line."""
    y = starts[0][1]
    return [(g[0], y, g[2], g[3]) if g[2] and len(goals) > 1 and abs(g[1] - y) <= SLIDE else g for g in goals]


def through(starts, bends, goals, blocks):
    """A path shaped by hand: from a start, through every bend, to a goal.

    The bends stay exactly where they are. Only the way from each part to its nearest bend is
    found for you, when a straight line would be slanted or would cut through the part.
    """
    bends = [tuple(b) for b in bends]
    ends = [*bends, bends[-1]]
    first = leg(starts, bends[0], ends[1] if len(bends) > 1 else None, blocks)
    if len(bends) == 1:
        away = first[-2]
        last = leg(goals, bends[0], away, blocks)
    else:
        last = leg(goals, bends[-1], bends[-2], blocks)
    return [*first, *bends[1:], *last[::-1][1:]]


def leg(ports, bend, beyond, blocks):
    """From a part to a bend. `beyond` is where the path goes after it."""
    straight = [p for p in ports for q in [aim([p], bend, len(ports) == 1)]
                if level(q, bend) and (bend[0] - q[0]) * p[2] > 0 or upright(q, bend) and (bend[1] - q[1]) * p[3] > 0]
    if straight:
        port = min(straight, key=lambda p: math.dist(p[:2], bend))
        spot = aim([port], bend, len(ports) == 1)
        return [(spot[0], bend[1]) if port[2] else (bend[0], spot[1]), bend]
    return find(ports, corner(bend, beyond) if beyond else corner(bend), blocks)


def clear(bends, ports, middle):
    """Keep the first bend, and the stretch it is on, just outside the part it is joined to."""
    for way in (0, 1):                  # a port on the side, then one on top
        across = [p for p in ports if p[2 + way] and abs(bends[0][1 - way] - p[1 - way]) <= (SLIDE if len(ports) > 1 else 1)]
        inside = [p for p in across if min(p[way] + p[2 + way] * CLEAR, middle[way]) - 0.01
                  < bends[0][way] < max(p[way] + p[2 + way] * CLEAR, middle[way]) + 0.01]
        if inside:
            port = inside[0]
            old, new = bends[0][way], port[way] + port[2 + way] * CLEAR
            kept = list(bends)
            for i, bend in enumerate(bends):
                if abs(bend[way] - old) > 0.01:
                    break
                kept[i] = (new, bend[1]) if way == 0 else (bend[0], new)
            return kept
    return bends


def level(a, b):
    return abs(a[1] - b[1]) < 1


def upright(a, b):
    return abs(a[0] - b[0]) < 1


# -- tools: what the mouse is doing between a press and a release -----------------------------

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

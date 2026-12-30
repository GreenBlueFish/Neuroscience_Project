"""The canvas: layers as bands, parts, wires, and everything the mouse does to them."""

import math

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QGraphicsScene, QGraphicsView, QMenu

from . import view as V
from .document import Refused
from .geometry import nearest
from .painting import Painting
from .route import Blocks, Lanes
from .routing import Routing
from .theme import PAINTS, paint
from .view import DEVICES
from .tools import Bend, Box, HandWire, Move, Pan, Wire

PART_DATA = "application/x-workbench-part"
FARTHEST, CLOSEST = 0.0001, 40     # only where the arithmetic of the screen gives out
NONE, SHIFT = Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier
RUN_KEYS = {(Qt.Key.Key_Right, NONE): "step", (Qt.Key.Key_Right, SHIFT): "long", (Qt.Key.Key_Home, NONE): "start",
            (Qt.Key.Key_P, NONE): "pulse"}


class Canvas(Routing, Painting, QGraphicsView):
    chosen = Signal()               # the selection changed
    said = Signal(str)              # a sentence for the status bar
    opened = Signal(str)            # a chip was double-clicked
    asked_cells = Signal(str, bool) # a group was double-clicked, and whether to put it beside the one that is open
    asked_weights = Signal(str)     # a learning wire whose weights should join the chart, or leave it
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
        if self.tool or self.frozen and not self.looking:
            return self.cancel()
        where = self.scene_point(event.pos())
        if self.frozen:
            line = None if self.part_at(where) else self.line_at(where)
            line = line and self.document.view.lines[line[0]]
            if line and line.learning:
                menu = QMenu(self)
                menu.addAction("Watch its weights", lambda: self.asked_weights.emit(line.id))
                menu.exec(event.globalPos())
            return None
        key, line = self.part_at(where), None
        if not key:
            line = self.line_at(where)
            key = line and line[0]
        menu = QMenu(self)
        if line and self.document.view.lines[key].learning:
            menu.addAction("Watch its weights", lambda: self.asked_weights.emit(self.document.view.lines[key].id))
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
        add = self.document.add_device if kind in DEVICES \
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
            if kind not in DEVICES:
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

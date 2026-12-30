"""Cells: one dot for each cell of a group, and the connections of one of them."""

import html
import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QFont, QImage, QPainter, QPen
from PySide6.QtWidgets import (QFormLayout, QHBoxLayout, QLabel, QLineEdit, QScrollArea, QSplitter, QToolButton,
                               QVBoxLayout, QWidget)

from .activity import Places
from .boxes import LABELS
from .fields_form import UNITS
from .symbols import color_of

GAP, HEAD = 12, 22


def together(cells, weight, delay, first=None):
    """One row for each partner: (cells, how many connections, their total weight, mean delay, weight at the start)."""
    who, back, count = np.unique(cells, return_inverse=True, return_counts=True)
    first = weight if first is None else first
    return who, count, np.bincount(back, weight, len(who)), np.bincount(back, delay, len(who)) / np.maximum(count, 1), \
        np.bincount(back, first, len(who))


def layout(cells, wide, high):
    """(columns, rows, size of one place) of the grid that fills this space best."""
    if cells < 1 or wide < 1 or high < 1:
        return 1, 1, 1.0
    columns = max(1, min(cells, math.ceil(math.sqrt(cells * wide / high))))
    best = max(range(max(1, columns - 2), min(cells, columns + 2) + 1),
               key=lambda c: min(wide / c, high / math.ceil(cells / c)))
    rows = math.ceil(cells / best)
    return best, rows, min(wide / best, high / rows)


class Dots(QWidget):
    clicked = Signal(str, int)              # a group and a cell

    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.zoom, self.shift = 1.0, QPointF(0, 0)
        self.held = self.point = self.pressed = None
        self.setMouseTracking(True)
        self.setMinimumSize(120, 120)

    # -- where things are ----------------------------------------------------------------

    def frames(self):
        """(group, its cells, x, y, columns, rows, size of a place) for each open group, as zoomed."""
        groups = [g for g in self.panel.groups if g in self.panel.sizes]
        if not groups:
            return []
        across = self.width() > 1.3 * self.height()
        n, out = len(groups), []
        wide = (self.width() - GAP * (n + 1)) / n if across else self.width() - 2 * GAP
        high = self.height() - HEAD - GAP if across else (self.height() - GAP) / n - HEAD
        for i, group in enumerate(groups):
            cells = self.panel.sizes[group]
            columns, rows, size = layout(cells, wide, high)
            x, y = (GAP + i * (wide + GAP), HEAD) if across else (GAP, HEAD + i * (high + HEAD))
            out.append((group, cells, x * self.zoom + self.shift.x(), y * self.zoom + self.shift.y(), columns, rows,
                        size * self.zoom))
        return out

    def spot(self, frame, cells):
        """The middle of these cells on the screen."""
        _, _, x, y, columns, _, size = frame
        return x + (cells % columns + 0.5) * size, y + (cells // columns + 0.5) * size

    def cell_at(self, point):
        for frame in self.frames():
            group, cells, x, y, columns, rows, size = frame
            column, row = math.floor((point.x() - x) / size), math.floor((point.y() - y) / size)
            if 0 <= column < columns and 0 <= row < rows and row * columns + column < cells:
                return group, row * columns + column
        return None

    def show_cell(self, group, cell):
        """Zoom in until this cell can be seen well."""
        self.zoom, self.shift = 1.0, QPointF(0, 0)
        frame = next((f for f in self.frames() if f[0] == group), None)
        if frame and frame[6] < 9:
            self._zoom_to(9 / frame[6], QPointF(*self.spot(frame, cell)))
            x, y = self.spot(next(f for f in self.frames() if f[0] == group), cell)
            self.shift += QPointF(self.width() / 2 - x, self.height() / 2 - y)
        self.update()

    def _zoom_to(self, zoom, at):
        zoom = min(max(zoom, 1), 400)
        self.shift = at - (at - self.shift) * (zoom / self.zoom)
        self.zoom = zoom
        if zoom == 1:
            self.shift = QPointF(0, 0)

    # -- the mouse -------------------------------------------------------------------------

    def wheelEvent(self, event):
        self._zoom_to(self.zoom * 1.2 ** ((event.angleDelta().y() or event.pixelDelta().y()) / 120), event.position())
        self.update()
        event.accept()

    def mousePressEvent(self, event):
        self.held = event.position(), self.shift, False
        self.pressed = self.cell_at(event.position())

    def mouseMoveEvent(self, event):
        self.point = event.position()
        if self.held:
            start, shift, moved = self.held
            by = event.position() - start
            if moved or by.manhattanLength() > 5:
                self.held = start, shift, True
                if self.zoom > 1:
                    self.shift = shift + by
        self.update()

    def mouseReleaseEvent(self, event):
        held, self.held = self.held, None
        if held and not held[2] and event.button() == Qt.MouseButton.LeftButton:
            found = self.cell_at(event.position())
            if found:
                self.clicked.emit(*found)

    def mouseDoubleClickEvent(self, event):
        if self.pressed:                    # the first click can have moved the dots, so go by what it hit
            self.panel.asked_probe.emit(*self.pressed)
        else:
            self.zoom, self.shift = 1.0, QPointF(0, 0)
            self.update()

    def leaveEvent(self, event):
        self.point = None
        self.update()

    # -- drawing -----------------------------------------------------------------------------

    def paintEvent(self, event):
        painter, panel, t = QPainter(self), self.panel, self.panel.theme
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), t.color("canvas"))
        font = QFont(self.font())
        font.setPixelSize(12)
        painter.setFont(font)
        frames = self.frames()
        if not frames:
            painter.setPen(t.color("faded"))
            painter.drawText(self.rect().adjusted(16, 0, -16, 0), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                             "Double-click a group on the canvas to see its cells")
            return
        for frame in frames:
            painter.setPen(t.color("ink"))
            painter.drawText(QPointF(max(frame[2], 4), frame[3] - 7), f"{frame[0]}, {frame[1]:,} cells")
        self._lines(painter, frames)            # under the dots, so that every flash can be seen
        for frame in frames:
            self._group(painter, frame)
        for group, cell in panel.live.probe_at.values() if panel.live else ():
            for frame in frames:
                if frame[0] == group:               # a square around each cell with a probe
                    x, y = self.spot(frame, cell)
                    r = max(frame[6] * 0.55, 4)
                    painter.setPen(QPen(t.color("ink"), 1.4))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawRect(QRectF(x - r, y - r, 2 * r, 2 * r))
        if panel.ring:
            for frame in frames:
                if frame[0] == panel.ring[0]:
                    x, y = self.spot(frame, panel.ring[1])
                    painter.setPen(QPen(t.color("accent"), 2.2))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    r = max(frame[6] * 0.62, 5)
                    painter.drawEllipse(QPointF(x, y), r, r)
        self._words(painter, frames)

    def _group(self, painter, frame):
        """Every cell that can be seen, as one picture."""
        group, cells, x, y, columns, rows, size = frame
        a, b = max(0, math.floor(-x / size)), min(columns, math.ceil((self.width() - x) / size))
        c, d = max(0, math.floor(-y / size)), min(rows, math.ceil((self.height() - y) / size))
        if a >= b or c >= d:
            return
        t = self.panel.theme
        lit = np.zeros(columns * rows)
        lit[:cells] = 0.13 + 0.87 * self.panel.bright(group)
        there = np.zeros(columns * rows)
        there[:cells] = 1
        lit = (lit * there).reshape(rows, columns)[c:d, a:b]
        ratio = self.devicePixelRatioF()
        k = max(1, min(64, round(size * ratio)))
        if k >= 4:                                      # round dots with a little room between them
            at = (np.arange(k) + 0.5 - k / 2) ** 2
            shape = np.clip(k * 0.42 + 0.5 - np.sqrt(at[:, None] + at[None, :]), 0, 1)
            lit = np.kron(lit, shape) if k > 1 else lit
        color = color_of(self.panel.kind_of(group), t)
        out = np.empty((*lit.shape, 4), np.uint8)
        for i, part in enumerate((color.blue(), color.green(), color.red(), 255)):
            out[..., i] = lit * part
        image = QImage(out.data, lit.shape[1], lit.shape[0], lit.shape[1] * 4, QImage.Format.Format_ARGB32_Premultiplied)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, k >= 4)
        painter.drawImage(QRectF(x + a * size, y + c * size, (b - a) * size, (d - c) * size), image)

    def _ends(self, frames):
        """The lines of the ringed cell: (its place, [(frame, partners as from `together`, xs, ys)])."""
        panel = self.panel
        home = panel.ring and next((f for f in frames if f[0] == panel.ring[0]), None)
        if not home or not panel.partners:
            return None, []
        out = []
        for frame in frames:
            rows = panel.partners.get(frame[0])
            if rows:
                out.append((frame, rows, *self.spot(frame, rows[0])))
        return self.spot(home, panel.ring[1]), out

    def _lines(self, painter, frames):
        start, ends = self._ends(frames)
        most = max((rows[2].max() for _, rows, _, _ in ends), default=0) or 1
        many = sum(len(xs) for _, _, xs, _ in ends)
        for _, (who, count, weight, _, first), xs, ys in ends:
            seen = min(150, max(22, 9000 // max(many, 1)))          # the more lines, the fainter, so the dots stay visible
            thin = 0.5 if many > 150 else 1
            level = np.ceil(weight / most * 4).astype(int)          # a few widths are enough, and much quicker
            moved = np.sign(weight - first) * (np.abs(weight - first) > 0.01 * np.maximum(first, 1e-9))
            for step, way in ((step, way) for step in range(5) for way in (0, -1, 1)):
                mine = (level == step) & (moved == way)
                if not mine.any():
                    continue
                color = self.panel.theme.color({0: "accent", 1: "excite", -1: "inhibit"}[way])       # grown or shrunk
                color.setAlpha(min(255, round(seen * (1 + step / 3))))
                painter.setPen(QPen(color, 0.6 + 0.6 * thin * step))
                painter.drawLines([p for x, y in zip(xs[mine].tolist(), ys[mine].tolist())
                                   for p in (QPointF(*start), QPointF(x, y))])
            if 0 < (count > 1).sum() <= 60:
                painter.setPen(self.panel.theme.color("ink"))
                for x, y, times in zip(xs[count > 1].tolist(), ys[count > 1].tolist(), count[count > 1].tolist()):
                    painter.drawText(QPointF(start[0] + (x - start[0]) * 0.72 + 3, start[1] + (y - start[1]) * 0.72 - 3), str(times))

    def pointed(self):
        """Words about the cell or the line under the mouse."""
        if self.point is None or self.held and self.held[2]:
            return ""
        frames = self.frames()
        start, ends = self._ends(frames)
        found = self.cell_at(self.point)
        for frame, (who, count, weight, delay, first), xs, ys in ends:
            i = None
            if found and found[0] == frame[0]:
                hit = np.flatnonzero(who == found[1])
                i = hit[0] if len(hit) else None
            if i is None and len(xs):
                dx, dy = xs - start[0], ys - start[1]
                long = np.maximum(dx * dx + dy * dy, 1e-9)
                part = np.clip(((self.point.x() - start[0]) * dx + (self.point.y() - start[1]) * dy) / long, 0, 1)
                away = np.hypot(start[0] + part * dx - self.point.x(), start[1] + part * dy - self.point.y())
                near = int(away.argmin())
                i = near if away[near] < 3 and not (found and found == self.panel.ring) else None
            if i is not None:
                times = f", connected {count[i]} times, together" if count[i] > 1 else ","
                return f"Cell {who[i]} of {frame[0]}{times} {weight[i]:,.4g} pA, {delay[i]:.3g} ms" + \
                    (f", {first[i]:,.4g} pA at the start" if not math.isclose(first[i], weight[i], rel_tol=1e-4) else "")
        return f"Cell {found[1]} of {found[0]}" if found else ""

    def _words(self, painter, frames):
        words = self.pointed()
        if words:
            t = self.panel.theme
            wide = painter.fontMetrics().horizontalAdvance(words) + 14
            x = min(max(self.point.x() - wide / 2, 2), self.width() - wide - 2)
            y = self.point.y() - 28 if self.point.y() > 32 else self.point.y() + 16
            painter.setPen(QPen(t.color("rule"), 1))
            painter.setBrush(t.color("panel"))
            painter.drawRoundedRect(QRectF(x, y, wide, 20), 4, 4)
            painter.setPen(t.color("ink"))
            painter.drawText(QRectF(x, y, wide, 20), Qt.AlignmentFlag.AlignCenter, words)


class CellsPanel(QWidget):
    asked = Signal()                        # it needs the connections of the ringed cell
    asked_probe = Signal(str, int)
    asked_set = Signal(str, int, str, float)
    closed = Signal()

    def __init__(self, theme):
        super().__init__(objectName="page")
        self.theme = theme
        self.live = self.places = None
        self.groups, self.sizes = [], {}
        self.ring, self.incoming = None, False
        self.partners, self.everywhere = {}, []         # {group: rows}, and what the engine gave
        self.asked_and_known = False                    # the engine has answered for this cell
        self.dots = Dots(self)
        self.dots.clicked.connect(self.choose)
        self.hint = QLabel("Click a cell to see its connections. Double-click to add a probe", objectName="note")
        self.out = QToolButton(text="Connects to", objectName="tab", checkable=True, checked=True,
                               toolTip="Show the cells that the ringed cell sends spikes to")
        self.into = QToolButton(text="Gets input from", objectName="tab", checkable=True,
                                toolTip="Show the cells that send spikes to the ringed cell")
        self.out.clicked.connect(lambda: self.turn(False))
        self.into.clicked.connect(lambda: self.turn(True))
        self.probe = QToolButton(text="Add a probe here", objectName="tab", toolTip="Record the voltage of the ringed cell")
        self.probe.clicked.connect(lambda: self.ring and self.asked_probe.emit(*self.ring))
        shut = QToolButton(text="\u00d7", objectName="close", toolTip="Close these groups")
        shut.clicked.connect(self.closed.emit)
        head = QHBoxLayout()
        head.setContentsMargins(8, 4, 6, 2)
        head.addWidget(self.hint), head.addWidget(self.out), head.addWidget(self.into), head.addWidget(self.probe), head.addStretch(1), head.addWidget(shut)
        self.note = QLabel("Cells are in the order of their numbers. Their places mean nothing.", objectName="note")
        self.note.setWordWrap(True)
        self.note.setContentsMargins(12, 0, 12, 4)
        self.title = QLabel(objectName="title")
        self.facts = QLabel(objectName="note")
        self.facts.setWordWrap(True)
        self.reach = QLabel(objectName="note", wordWrap=True, textFormat=Qt.TextFormat.RichText,
                            toolTip="Click a group to open it here and see the lines to its cells")
        self.reach.linkActivated.connect(self.beside)
        self.rows = QFormLayout()
        inside = QWidget(objectName="page")
        column = QVBoxLayout(inside)
        column.setContentsMargins(12, 8, 12, 12)
        column.addWidget(self.title), column.addWidget(self.reach), column.addWidget(self.facts), column.addLayout(self.rows), column.addStretch(1)
        self.under = QScrollArea(widgetResizable=True)
        self.under.setFrameShape(QScrollArea.Shape.NoFrame)
        self.under.setWidget(inside)
        self.fields, self.names = {}, None
        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(self.dots), split.addWidget(self.under)
        split.setStretchFactor(0, 3), split.setStretchFactor(1, 2)
        split.setSizes([420, 260])
        split.setChildrenCollapsible(False)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        box.addLayout(head), box.addWidget(self.note), box.addWidget(split, 1)
        self._show_ring()

    # -- what it shows ---------------------------------------------------------------------

    def look_at(self, live, flat):
        """Take the network as it is now. Groups that are gone are closed."""
        self.live = live
        self.places = live.places if live and live.places else Places(flat) if flat else None
        self.sizes = {p: sum(high - low for _, low, high in pieces) for p, pieces in self.places.parts.items()} \
            if self.places else {}
        if self.places:
            self.groups = [g for g in self.groups if self.sizes.get(g)]
            if self.ring and (self.ring[0] not in self.groups or self.ring[1] >= self.sizes[self.ring[0]]):
                self.ring = None
                self._show_ring()
        self.dots.update()

    def open(self, group, beside=False):
        if not self.sizes.get(group):
            return
        if group not in self.groups:
            self.groups = [*self.groups[-1:], group] if beside else [group]
            self.dots.zoom, self.dots.shift = 1.0, QPointF(0, 0)
        elif not beside:
            self.groups = [group]
        if self.ring and self.ring[0] not in self.groups:
            self.choose(None, 0)
        self._sort()
        self.dots.update()

    def clear(self):
        self.groups = []
        self.choose(None, 0)

    def choose(self, group, cell):
        """Ring a cell. The same one again, or none, takes the ring away."""
        self.ring = None if group is None or self.ring == (group, cell) else (group, cell)
        self.partners, self.everywhere, self.asked_and_known = {}, [], False
        self._show_ring()
        self.asked.emit()
        self.dots.update()

    def show_cell(self, group, cell):
        """Open this group and ring this cell, large enough to be seen."""
        self.open(group)
        if self.ring != (group, cell):
            self.choose(group, cell)
        self.dots.show_cell(group, cell)

    def turn(self, incoming):
        """Show what sends to the ringed cell, or what it sends to."""
        self.out.setChecked(not incoming), self.into.setChecked(incoming)
        if incoming != self.incoming:
            self.incoming = incoming
            self.partners, self.everywhere, self.asked_and_known = {}, [], False
            self._show_facts()
            self.asked.emit()

    def beside(self, group):
        """Open a group next to the one with the ringed cell, so the lines between them can be seen."""
        if self.ring and self.sizes.get(group):
            self.groups = list(dict.fromkeys([self.ring[0], group]))
            self.dots.zoom, self.dots.shift = 1.0, QPointF(0, 0)
            self._sort()
            self.dots.update()

    def counts(self):
        """{group: how many of its cells the ringed cell has connections with}, the most first."""
        out = {}
        for path, [(whole, low, high)] in self.places.parts.items() if self.everywhere else ():
            cells = [w["cells"] for w in self.everywhere if w["population"] == whole]
            some = np.unique(np.concatenate(cells)) if cells else np.empty(0)
            many = int(((some >= low) & (some < high)).sum())
            if many:
                out[path] = many
        return dict(sorted(out.items(), key=lambda item: -item[1]))

    def found(self, everywhere):
        fresh, self.asked_and_known = not self.everywhere, True
        self.everywhere = everywhere
        self._sort()
        if fresh and everywhere and not self.partners:      # none of the open groups has any, so open one that does
            self.beside(next(iter(self.counts())))
        self._show_facts()
        self.dots.update()

    def _sort(self):
        """The partners in the open groups, one row for each cell."""
        self.partners = {}
        for group in self.groups:
            [(whole, low, high)] = self.places.parts[group]
            mine = [(w["cells"][keep] - low, w["weight"][keep], w["delay"][keep], w.get("first", w["weight"])[keep]) for w in self.everywhere
                    if w["population"] == whole for keep in [(w["cells"] >= low) & (w["cells"] < high)]]
            if mine and sum(len(c) for c, *_ in mine):
                self.partners[group] = together(*(np.concatenate(x) for x in zip(*mine)))

    def kind_of(self, group):
        return self.places.kind[group]

    def bright(self, group):
        """How lit each cell is, from its last spike."""
        out = np.zeros(self.sizes[group])
        if self.live and self.live.places:
            [(whole, low, high)] = self.places.parts[group]
            now, fade = self.live.at, self.live.get("fade")
            times, cells = self.live.history.get(whole, now - 8 * fade, now, low, high)
            last = np.full(len(out), -np.inf)
            last[cells] = times                         # they are in order, so the last one stays
            out = np.exp((last - now) / fade)
        return out

    # -- the ringed cell ----------------------------------------------------------------------

    def _show_ring(self):
        self.under.setVisible(self.ring is not None)
        self.hint.setVisible(self.ring is None)
        for button in (self.out, self.into, self.probe):
            button.setVisible(self.ring is not None)
        self.title.setText(f"Cell {self.ring[1]} of {self.ring[0]}" if self.ring else "")
        self._show_facts()

    def _show_facts(self):
        if not self.ring:
            return
        words, reach = [], "It gets input from no cells." if self.incoming else "It connects to no cells."
        if self.everywhere:
            total, groups = sum(len(w["cells"]) for w in self.everywhere), self.counts()
            color = self.theme.color("accent").name()
            reach = f"{total:,} connections {'from' if self.incoming else 'to'} {sum(groups.values()):,} cells: " + ", ".join(
                f'{n:,} in <a style="color: {color}" href="{html.escape(g)}">{html.escape(g)}</a>' for g, n in groups.items()) + "."
        elif not self.asked_and_known:
            reach = "Looking for its connections."
        if reach != self.reach.text():
            self.reach.setText(reach)
        live = self.live
        if live and live.places:
            [(whole, low, _)] = self.places.parts[self.ring[0]]
            times = live.history.get(whole, live.at - 1000, live.at, low + self.ring[1], low + self.ring[1] + 1)[0]
            words.append("Last spikes: " + (", ".join(f"{t:,.1f}" for t in times[-6:]) + " ms." if len(times)
                                            else "none in the last second."))
        self.facts.setText("\n".join(words))

    def refresh(self, now):
        """The values of the ringed cell, as the runner fetched them."""
        self.dots.update()
        if not self.ring:
            return
        self._show_facts()
        if not now or now[0] is None or (now[0], now[1]) != self.ring:
            return
        _, _, _, volts, settings = now
        past = self.live.moment is not None
        if past:
            volts = self.live.voltage(self.ring, self.live.moment)
        values = {"v": None if volts is None else float(volts[0])} | \
            {f"dendrite {i}": None if volts is None else float(v) for i, v in enumerate(volts[1:] if volts is not None else (), 1)} | settings
        if past and volts is None:
            values = {"v": None} | settings
        if self.names != list(values):
            self._make(values)
        for name, field in self.fields.items():
            value = values[name]
            field.setEnabled(not past and not name.startswith("dendrite"))
            field.setPlaceholderText("only recorded with a probe" if value is None else "")
            if not field.hasFocus():
                field.setText("" if value is None else f"{value:.6g}")

    def _make(self, values):
        while self.rows.rowCount():
            self.rows.removeRow(0)
        self.names, self.fields = list(values), {}
        self.rows.addRow(QLabel("A value you type changes only this cell, and only in the run. The drawing keeps its own.",
                                objectName="note", wordWrap=True))
        for name in values:
            field = QLineEdit(objectName=f"cell {name}")
            field.returnPressed.connect(lambda n=name, f=field: self._typed(n, f))
            label = "Voltage" if name == "v" else LABELS.get(name, name.replace("_", " ").capitalize())
            unit = "mV" if name == "v" or name.startswith("dendrite") else UNITS.get(name, "")
            self.rows.addRow(QLabel(f"{label}, {unit}" if unit else label), field)
            self.fields[name] = field

    def _typed(self, name, field):
        try:
            value = float(field.text())
        except ValueError:
            value = math.nan
        field.clearFocus()
        if math.isfinite(value) and self.ring:
            self.asked_set.emit(*self.ring, name, value)

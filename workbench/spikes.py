"""The spike chart: a dot for every spike or a line for the rate of each group, probe voltages, and weights.

It has a marker for looking back in time. What each chart shows is decided in charts.py.
"""

import math
from bisect import bisect_left

import numpy as np
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QFont, QImage, QKeySequence, QPainter, QPen, QPolygonF, QShortcut
from PySide6.QtWidgets import QLineEdit, QScrollBar, QWidget

from .symbols import color_of

LEFT, RIGHT, FOOT = 118, 68, 20         # room for the names, the largest rates, and the time
GROUP, PROBE = 11, 44                   # the smallest height of a row. When they do not fit, the chart scrolls


def ticks(start, end, most):
    """Round times for the axis, at most this many."""
    step = 10 ** math.floor(math.log10(max(end - start, 1e-9) / most))
    step *= next(m for m in (1, 2, 5, 10) if (end - start) / (step * m) <= most)
    first = math.ceil(start / step - 1e-9)
    return [round(i * step, 9) for i in range(first, math.floor(end / step + 1e-9) + 1)]


def grid(times, rows, start, end, wide, high, size):
    """How many spikes fall on each pixel. `size` is how many pixels a dot is across and down."""
    x = np.minimum(((times - start) / (end - start) * wide).astype(np.int64), wide - 1)
    y = np.minimum((rows * high).astype(np.int64), high - 1)
    counts = np.bincount(y * wide + x, minlength=wide * high).reshape(high, wide)
    out = counts.copy()
    for across in range(min(size[0], wide)):
        for down in range(min(size[1], high)):
            if across or down:
                out[down:, across:] += counts[:high - down, :wide - across]
    return out


class SpikeChart(QWidget):
    moved = Signal()                    # it follows the present, or stopped doing so
    looked = Signal(float)              # the marker was put at this moment
    picked = Signal(str, int, float)    # a spike was clicked: its group, cell and moment
    named = Signal(str, str)            # a probe was given a name
    wanted = Signal(str)                # a probe was clicked, to see its cell
    asked = Signal(str, QPoint)         # a right click on this row, or on "", at this place on the screen

    def __init__(self, theme):
        super().__init__()
        self.theme = theme
        self.live = None                # the run it shows
        self.rows = []                  # the groups and probes it shows. Groups come first, as dots
        self.marked = set()             # the rows that are selected on the canvas
        self.tints, self.labels = {}, {}        # the colours of groups and the names of probes, if they have one
        self.empty = "Press Run, and every spike becomes a dot here"
        self.span = 200.0               # ms from left to right
        self.end = None                 # the time at the right edge, or None to follow the present
        self.rates, self.window_ms = False, 10
        self.held = None
        self.scroll = QScrollBar(Qt.Orientation.Vertical, self)
        self.scroll.valueChanged.connect(lambda: self.update())
        self.scroll.hide()
        self.setMinimumHeight(0)
        self.setMouseTracking(True)
        self.setToolTip("Turn the wheel to zoom in time, and drag to move. Click a spike to see its cell. "
                        "Drag along the times at the bottom to look back in time. Click a probe to see "
                        "its cell, and double-click its name to change it")

    def range(self):
        """The times at the two edges."""
        now = self.live.time if self.live else 0
        end = max(now if self.end is None else self.end, self.span)
        return end - self.span, end

    def follow(self, on=True):
        self.end = None if on else self.range()[1]
        self.moved.emit()
        self.update()

    def show_rates(self, on):
        self.rates = on
        self.update()

    def label(self, name):
        return self.labels.get(name, name)

    def wheelEvent(self, event):
        turn = event.angleDelta().y() or event.pixelDelta().y()
        if event.position().x() < LEFT and self.scroll.maximum():       # over the names it scrolls
            self.scroll.setValue(self.scroll.value() - turn // 2)
            return event.accept()
        start, end = self.range()
        wide = max(self.width() - LEFT - RIGHT, 1)
        at = min(max((event.position().x() - LEFT) / wide, 0), 1)
        here = start + at * self.span
        self.span = min(max(self.span * 0.85 ** (turn / 120), 0.5), 1e7)
        if self.end is not None:
            self.end = here + (1 - at) * self.span
        self.update()
        event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.live:
            x, y = event.position().x(), event.position().y()
            if y >= self.height() - FOOT or abs(x - self._x(self.live.at)) < 5 and x > LEFT:
                self.held = "marker"
                self.looked.emit(self._time(x))
            else:
                self.held = x, self.range()[1], [x]

    def _x(self, time):
        start, _ = self.range()
        return LEFT + (time - start) / self.span * max(self.width() - LEFT - RIGHT, 1)

    def _time(self, x):
        start, _ = self.range()
        return start + (x - LEFT) / max(self.width() - LEFT - RIGHT, 1) * self.span

    def mouseMoveEvent(self, event):
        spot = event.position()
        if self.live and not self.held:
            there = spot.y() >= self.height() - FOOT or abs(spot.x() - self._x(self.live.at)) < 5 and spot.x() > LEFT
            self.setCursor(Qt.CursorShape.SizeHorCursor if there else Qt.CursorShape.ArrowCursor)
        if self.held == "marker":
            self.looked.emit(self._time(spot.x()))
        elif self.held and self.live:
            x, end, moved = self.held
            if not moved[1:] and abs(spot.x() - x) < 4:
                return
            moved.append(spot.x())
            by = (event.position().x() - x) / max(self.width() - LEFT - RIGHT, 1) * self.span
            end = max(end - by, self.span)
            was, self.end = self.end, None if end >= max(self.live.time, self.span) else end
            if (was is None) != (self.end is None):
                self.moved.emit()
            self.update()

    def mouseReleaseEvent(self, event):
        held, self.held = self.held, None
        if held and held != "marker" and not held[2][1:]:
            found = self.spike_at(event.position())
            name = self.row_at(event.position())[0]
            if found:
                self.picked.emit(*found)
            elif name and name in self.live.probed and event.button() == Qt.MouseButton.LeftButton:
                self.wanted.emit(name)

    def spike_at(self, spot):
        """(group, cell, moment) of the spike nearest to a point, or None."""
        path, top, high = self.row_at(spot)
        if path in self.live.places.parts and spot.x() >= LEFT and not self.rates:
            [(group, low, up)] = self.live.places.parts[path]
            if up > low:
                near = 6 / max(self.width() - LEFT - RIGHT, 1) * self.span
                at = self._time(spot.x())
                times, cells = self.live.history.get(group, at - near, at + near, low, up)
                if len(times):
                    away = np.hypot((times - at) / near * 6, top + (cells + 0.5) / (up - low) * high - spot.y())
                    i = int(away.argmin())
                    if away[i] < 8:
                        return path, int(cells[i]), float(times[i])
        return None

    def mouseDoubleClickEvent(self, event):
        name, *_ = self.row_at(event.position())
        if name and name in self.live.probed and event.position().x() < LEFT:
            self.edit_name(name)
        else:
            self.follow()

    def contextMenuEvent(self, event):
        self.asked.emit(self.row_at(QPointF(event.pos()))[0], event.globalPos())

    def edit_name(self, name):
        """A box to type in, on top of the name of a probe. Enter keeps the new name, and Escape the old one."""
        top, high = next((top, high) for row, top, high in self.bands() if row == name)
        box = QLineEdit(self.label(name), self)
        box.setGeometry(4, round(top + high / 2 - 13), LEFT + 60, 26)

        def done(keep):
            box.blockSignals(True)                  # hiding it takes the focus away, which ends it once more
            box.hide(), box.deleteLater()
            if keep:
                self.named.emit(name, box.text())
        box.editingFinished.connect(lambda: done(True))
        QShortcut(QKeySequence("Escape"), box, lambda: done(False), context=Qt.ShortcutContext.WidgetShortcut)
        box.selectAll(), box.show(), box.setFocus()

    def bands(self):
        """(name, top, height) for each row: the groups, and the probes and watched wires below them.

        A row whose group, probe or wire is not in the network now is left out until it is back.
        """
        if not self.live:
            return []
        groups = [row for row in self.rows if row in self.live.places.parts]
        probes = [row for row in self.rows if row in self.live.probed or row in self.live.watched]
        room = max(self.height() - FOOT, 1)
        low = (min(64 * len(probes), room / 2) if groups else room) if probes else 0        # what the probes get
        out, top = [], -self.scroll.value()
        for names, part, least in (groups, room - low, GROUP), (probes, low, PROBE):
            for name in names:
                high = max(part / len(names), least)
                out.append((name, top, high))
                top += high
        return out

    def fit(self):
        """Show the scroll bar only when the rows need more room than there is."""
        rows, room = self.bands(), max(self.height() - FOOT, 1)
        over = round(sum(high for *_, high in rows) - room)
        self.scroll.setRange(0, max(over, 0))
        self.scroll.setPageStep(room)
        self.scroll.setGeometry(self.width() - 11, 0, 11, room)
        self.scroll.setVisible(over > 0)

    def resizeEvent(self, event):
        self.fit()

    def row_at(self, spot):
        """(name, top, height) of the row at a point. The name is "" away from one."""
        return next((row for row in self.bands() if spot.y() < self.height() - FOOT and row[1] <= spot.y() < row[1] + row[2]), ("", 0, 0))

    def paintEvent(self, event):
        painter, t = QPainter(self), self.theme
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), t.color("panel"))
        font = QFont(self.font())
        font.setPixelSize(12)
        painter.setFont(font)
        rows = self.bands()
        if not rows:
            painter.setPen(t.color("faded"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.empty)
            return
        start, end = self.range()
        wide = self.width() - LEFT - RIGHT
        if wide < 10 or self.height() < FOOT + 10:
            return
        foot = self.height() - FOOT
        rows = [(i, *row) for i, row in enumerate(rows) if row[1] < foot and row[1] + row[2] > 0]     # those in sight
        painter.setClipRect(QRectF(0, 0, self.width(), foot))
        for i, name, top, high in rows:
            if i % 2 and name in self.live.places.parts:
                painter.fillRect(QRectF(0, top, self.width(), high), t.color("band"))
        painter.setClipping(False)
        for time in ticks(start, end, max(wide // 90, 2)):
            x = LEFT + (time - start) / self.span * wide
            painter.setPen(QPen(t.color("rule"), 1))
            painter.drawLine(QPointF(x, 0), QPointF(x, foot))
            painter.setPen(t.color("faded"))
            painter.drawText(QRectF(x - 60, foot + 2, 120, 16), Qt.AlignmentFlag.AlignHCenter, f"{time:,g} ms")
        painter.setClipRect(QRectF(0, 0, self.width(), foot))
        for _, name, top, high in rows:
            font.setPixelSize(int(max(7, min(12, high - 1))))
            painter.setFont(font)
            painter.setPen(t.color("accent" if name in self.marked else "ink"))
            words = painter.fontMetrics().elidedText(self.label(name), Qt.TextElideMode.ElideLeft, LEFT - 18)
            probe = name not in self.live.places.parts
            side = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight
            painter.drawText(QRectF(8, top - 8 * probe, LEFT - 16, high), side, words)
            if probe:                                       # and under its name, what it shows
                font.setPixelSize(10)
                painter.setFont(font)
                painter.setPen(t.color("faded"))
                watched = name not in self.live.probed
                words = "its weights" if watched else "cell {1} of {0}".format(*self.live.probe_at[name])
                words = painter.fontMetrics().elidedText(words, Qt.TextElideMode.ElideMiddle, LEFT - 12)
                painter.drawText(QRectF(4, top + 7, LEFT - 12, high), side, words)
                (self._weights if watched else self._voltage)(painter, name, top, high, start, end)
                continue
            [(group, low, up)] = self.live.places.parts[name]
            color = color_of(self.live.places.kind[name], t, self.tints.get(name))
            if up > low:
                (self._rate if self.rates else self._dots)(painter, group, low, up, top, high, start, end, color)
        painter.setClipping(False)
        moment = self.live.moment
        if moment is not None and LEFT <= self._x(moment) <= LEFT + wide:
            x = self._x(moment)
            painter.setPen(QPen(t.color("accent"), 2))
            painter.drawLine(QPointF(x, 0), QPointF(x, foot))
            painter.setBrush(t.color("accent"))
            painter.drawPolygon(QPolygonF([QPointF(x, foot), QPointF(x - 6, foot - 10), QPointF(x + 6, foot - 10)]))
            painter.setBrush(Qt.BrushStyle.NoBrush)
        now = LEFT + (self.live.time - start) / self.span * wide
        if LEFT <= now <= LEFT + wide + 1:
            painter.setPen(QPen(t.color("accent" if moment is None else "faded"), 1.4))
            painter.drawLine(QPointF(now, 0), QPointF(now, foot))
            if moment is None:                      # the marker rests at the present
                painter.setBrush(t.color("accent"))
                painter.drawPolygon(QPolygonF([QPointF(now, foot), QPointF(now - 5, foot - 9), QPointF(now + 5, foot - 9)]))

    def _voltage(self, painter, name, top, high, start, end):
        """One line for each part of a probed cell, the soma thickest, with a mark at each spike."""
        t, wide, (group, cell) = self.theme, self.width() - LEFT - RIGHT, self.live.probed[name]
        painter.setPen(QPen(t.color("rule"), 1))
        painter.drawLine(QPointF(0, top), QPointF(self.width(), top))
        began, rows = self.live.runner.traces.get(name, (0, np.empty((0, 1))))
        h = self.live.flat["run"]["step"]
        a, b = max(0, math.floor((start - began) / h) - 1), min(len(rows), math.ceil((end - began) / h) + 1)
        if b <= a:
            return
        some, times = rows[a:b], began + np.arange(a + 1, b + 1) * h
        jump = max(1, len(some) // (2 * max(wide, 1)))              # no more points than can be seen
        some, times = some[::jump], times[::jump]
        low, up = float(some.min()), float(some.max())
        up = max(up, low + 1)
        painter.setPen(t.color("faded"))
        painter.drawText(QRectF(LEFT + wide + 4, top + 2, RIGHT - 16, 16), Qt.AlignmentFlag.AlignLeft, f"{up:.0f} mV")
        painter.drawText(QRectF(LEFT + wide + 4, top + high - 17, RIGHT - 16, 16), Qt.AlignmentFlag.AlignLeft, f"{low:.0f} mV")
        xs = LEFT + (times - start) / self.span * wide
        room = high - 16                                            # with space above for the spikes
        painter.save()
        painter.setClipRect(QRectF(LEFT, top, wide, high), Qt.ClipOperation.IntersectClip)
        color = color_of(self.live.kind_of(group), t)
        for part in reversed(range(some.shape[1])):
            shade = color.__class__(color)
            shade.setAlpha(255 if part == 0 else 110)
            ys = top + high - 4 - (some[:, part] - low) / (up - low) * room
            painter.setPen(QPen(shade, 1.8 if part == 0 else 1))
            painter.drawPolyline(QPolygonF([QPointF(x, y) for x, y in zip(xs.tolist(), ys.tolist())]))
        painter.setPen(QPen(color, 1.8))
        for time in self.live.history.get(group, max(start, began), end, cell, cell + 1)[0].tolist():
            x = LEFT + (time - start) / self.span * wide
            painter.drawLine(QPointF(x, top + 2), QPointF(x, top + high - 4 - 0.55 * room))
        painter.restore()

    def _weights(self, painter, name, top, high, start, end):
        """The mean weight of a wire as a line, in a band that holds the middle half of its weights."""
        t, wide = self.theme, self.width() - LEFT - RIGHT
        painter.setPen(QPen(t.color("rule"), 1))
        painter.drawLine(QPointF(0, top), QPointF(self.width(), top))
        rows = self.live.runner.weights.rows.get(name) or [(0.0, 0.0, 0.0, 0.0)]
        a = max(0, bisect_left(rows, (start,)) - 1)
        rows = rows[a:bisect_left(rows, (end,)) + 1]
        rows = np.array(rows[::max(1, len(rows) // (2 * max(wide, 1)))]).reshape(-1, 4)
        if not len(rows) or not rows.any():
            return
        most = max(float(rows[:, 1:].max()), 1e-9)              # it starts at 0, so that growing looks like growing
        xs = (LEFT + (rows[:, 0] - start) / self.span * wide).tolist()
        ys = (top + high - 4 - rows[:, 1:] / most * (high - 8)).T.tolist()
        painter.setPen(t.color("faded"))
        painter.drawText(QRectF(LEFT + wide + 9, top + 2, RIGHT - 10, 16), Qt.AlignmentFlag.AlignLeft, f"{most:,.4g} pA")
        painter.drawText(QRectF(LEFT + wide + 9, top + high - 17, RIGHT - 10, 16), Qt.AlignmentFlag.AlignLeft, "0 pA")
        painter.save()
        painter.setClipRect(QRectF(LEFT, top, wide, high), Qt.ClipOperation.IntersectClip)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(t.color("accent", 60))
        painter.drawPolygon(QPolygonF([QPointF(*p) for p in [*zip(xs, ys[1]), *zip(xs[::-1], ys[2][::-1])]]))
        painter.setPen(QPen(t.color("accent"), 1.8))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolyline(QPolygonF([QPointF(x, y) for x, y in zip(xs, ys[0])]))
        painter.restore()

    def _dots(self, painter, group, low, up, top, high, start, end, color):
        times, cells = self.live.history.get(group, start, end, low, up)
        if not len(times):
            return
        ratio = self.devicePixelRatioF()
        w, h = round((self.width() - LEFT - RIGHT) * ratio), max(1, round((high - 2) * ratio))
        size = max(1, round(1.6 * ratio)), max(1, min(round(3 * ratio), h // (up - low)))
        counts = grid(times, cells / (up - low), start, end, w, h, size)
        alpha = np.where(counts, 0.45 + 0.55 * np.minimum((counts - 1) / 3, 1), 0)
        out = np.zeros((h, w, 4), np.uint8)
        for i, part in enumerate((color.blue(), color.green(), color.red(), 255)):
            out[..., i] = alpha * part                          # already multiplied, as this format wants
        image = QImage(out.data, w, h, w * 4, QImage.Format.Format_ARGB32_Premultiplied)
        painter.drawImage(QRectF(LEFT, top + 1, w / ratio, h / ratio), image)

    def _rate(self, painter, group, low, up, top, high, start, end, color):
        starts, rates = self.rate(group, low, up, start, end)
        most = rates.max(initial=0)
        wide = self.width() - LEFT - RIGHT
        painter.setPen(self.theme.color("faded"))
        painter.drawText(QRectF(LEFT + wide + 4, top, RIGHT - 16, high), Qt.AlignmentFlag.AlignVCenter, f"{most:,.3g} Hz")
        if len(starts):
            middle = LEFT + (starts + self.window_ms / 2 - start) / self.span * wide
            tall = top + high - 2 - rates / (most or 1) * (high - 5)
            painter.save()
            painter.setClipRect(QRectF(LEFT, top, wide, high), Qt.ClipOperation.IntersectClip)
            painter.setPen(QPen(color, 1.8))
            painter.drawPolyline(QPolygonF([QPointF(x, y) for x, y in zip(middle.tolist(), tall.tolist())]))
            painter.restore()

    def rate(self, group, low, up, start, end):
        """(where each window starts, spikes per second per cell). Windows count from 0 ms."""
        width = max(self.window_ms, self.span / 4000)
        now = min(end, self.live.time)
        first, last = math.floor(max(start, self.live.kept_from) / width), math.floor(now / width + 1e-9)
        if last <= first:
            return np.empty(0), np.empty(0)
        times, _ = self.live.history.get(group, first * width, last * width, low, up)
        # A spike at the very end of a window belongs to it, because spikes carry the time a step ends.
        slot = np.clip(np.ceil(times / width - 1e-9).astype(np.int64) - 1 - first, 0, last - first - 1)
        counts = np.bincount(slot, minlength=last - first)
        return (first + np.arange(last - first)) * width, counts / (width / 1000 * (up - low))

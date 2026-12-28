"""The spike chart: a dot for every spike, or a line for the rate of each group."""

import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QFont, QImage, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from .symbols import color_of

LEFT, RIGHT, FOOT = 118, 58, 20         # room for the names, the largest rates, and the time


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

    def __init__(self, theme):
        super().__init__()
        self.theme = theme
        self.live = None                # the run it shows
        self.shown = []                 # the paths of the groups, from top to bottom
        self.tints = {}
        self.span = 200.0               # ms from left to right
        self.end = None                 # the time at the right edge, or None to follow the present
        self.rates, self.window_ms = False, 10
        self.held = None
        self.setMinimumHeight(0)
        self.setToolTip("Turn the wheel to zoom in time, and drag to look back. Double-click to follow the present")

    def range(self):
        """The times at the two edges."""
        now = self.live.time if self.live else 0
        end = max(now if self.end is None else self.end, self.span)
        return end - self.span, end

    def follow(self, on=True):
        self.end = None if on else self.range()[1]
        self.moved.emit()
        self.update()

    def wheelEvent(self, event):
        turn = event.angleDelta().y() or event.pixelDelta().y()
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
        if event.button() == Qt.MouseButton.LeftButton:
            self.held = event.position().x(), self.range()[1]

    def mouseMoveEvent(self, event):
        if self.held and self.live:
            x, end = self.held
            by = (event.position().x() - x) / max(self.width() - LEFT - RIGHT, 1) * self.span
            end = max(end - by, self.span)
            was, self.end = self.end, None if end >= max(self.live.time, self.span) else end
            if (was is None) != (self.end is None):
                self.moved.emit()
            self.update()

    def mouseReleaseEvent(self, event):
        self.held = None

    def mouseDoubleClickEvent(self, event):
        self.follow()

    def bands(self):
        """(path, top, height) for each group."""
        high = max(self.height() - FOOT, 1) / max(len(self.shown), 1)
        return [(path, i * high, high) for i, path in enumerate(self.shown)]

    def paintEvent(self, event):
        painter, t = QPainter(self), self.theme
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), t.color("panel"))
        font = QFont(self.font())
        font.setPixelSize(12)
        painter.setFont(font)
        if not self.live or not self.shown:
            painter.setPen(t.color("faded"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Press Run, and every spike becomes a dot here")
            return
        start, end = self.range()
        wide = self.width() - LEFT - RIGHT
        if wide < 10 or self.height() < FOOT + 10:
            return
        for i, (path, top, high) in enumerate(self.bands()):
            if i % 2:
                painter.fillRect(QRectF(0, top, self.width(), high), t.color("band"))
        foot = self.height() - FOOT
        for time in ticks(start, end, max(wide // 90, 2)):
            x = LEFT + (time - start) / self.span * wide
            painter.setPen(QPen(t.color("rule"), 1))
            painter.drawLine(QPointF(x, 0), QPointF(x, foot))
            painter.setPen(t.color("faded"))
            painter.drawText(QRectF(x - 60, foot + 2, 120, 16), Qt.AlignmentFlag.AlignHCenter, f"{time:,g} ms")
        for path, top, high in self.bands():
            [(group, low, up)] = self.live.places.parts[path]
            color = color_of(self.live.places.kind[path], t, self.tints.get(path))
            font.setPixelSize(int(max(7, min(12, high - 1))))
            painter.setFont(font)
            painter.setPen(t.color("ink"))
            name = painter.fontMetrics().elidedText(path, Qt.TextElideMode.ElideLeft, LEFT - 18)
            painter.drawText(QRectF(8, top, LEFT - 16, high), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, name)
            if up > low:
                (self._rate if self.rates else self._dots)(painter, group, low, up, top, high, start, end, color)
        now = LEFT + (self.live.time - start) / self.span * wide
        if LEFT <= now <= LEFT + wide + 1:
            painter.setPen(QPen(t.color("accent"), 1.4))
            painter.drawLine(QPointF(now, 0), QPointF(now, foot))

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
        painter.drawText(QRectF(LEFT + wide + 4, top, RIGHT - 6, high), Qt.AlignmentFlag.AlignVCenter, f"{most:,.3g} Hz")
        if len(starts):
            middle = LEFT + (starts + self.window_ms / 2 - start) / self.span * wide
            tall = top + high - 2 - rates / (most or 1) * (high - 5)
            painter.save()
            painter.setClipRect(QRectF(LEFT, top, wide, high))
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

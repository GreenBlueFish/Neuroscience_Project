"""How one part and one wire look on the canvas."""

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QGraphicsItem

from . import symbols
from .geometry import middle, rounded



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
        if line.kind in ("record", "play") or line.paused:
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

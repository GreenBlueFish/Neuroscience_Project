"""What the canvas draws behind and in front of the parts and wires."""


from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPen

from . import symbols, view as V
from .geometry import middle, rounded
from .theme import paint
from .tools import Box, Wire



class Painting:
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

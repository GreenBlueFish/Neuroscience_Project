"""One small drawing for each kind of part. Shape says what it is, and colour repeats it."""

import math

from colfile import fields as F
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainterPath, QPen, QPolygonF, QRadialGradient, QTransform

from .view import BODY, CHIP_HEAD, CHIP_WIDTH, DEVICES, STEM, TAG_HEIGHT, TAG_WIDTH, USUAL, chip_height, pin_spot

B = BODY
FONT = 11


def outline(kind):
    """The body of a cell or a device around (0, 0)."""
    path = QPainterPath()
    if kind == "pyramidal":
        path.addPolygon(QPolygonF([QPointF(0, -B), QPointF(B, B), QPointF(-B, B)]))
        path.closeSubpath()
    elif kind == "stellate":
        points = [QPointF(math.sin(math.pi * i / 5) * r, -math.cos(math.pi * i / 5) * r)
                  for i, r in enumerate([B, B * 0.46] * 5)]
        path.addPolygon(QPolygonF(points))
        path.closeSubpath()
    elif kind in ("pv", "relay_first", "relay_higher"):
        path.addEllipse(QPointF(0, 0), B - 2, B - 2)
    elif kind == "reticular":
        path.addEllipse(QPointF(0, 0), B + 8, B - 7)
    elif kind in DEVICES:
        path.addRect(QRectF(-B + 1, -B + 1, 2 * B - 2, 2 * B - 2))
    else:
        path.addRoundedRect(QRectF(-B - 7, -B + 2, 2 * B + 14, 2 * B - 4), 9, 9)
    return path


OUTLINES = {}


def body(kind):
    if kind not in OUTLINES:
        OUTLINES[kind] = outline(kind)
    return OUTLINES[kind]


EDGES = {}


def edge(kind, side, at, top=False):
    """How far from the middle the outline is, on one side at one height, or on top at one place across."""
    key = kind, side, round(at, 1), top
    if key not in EDGES:
        best = 0
        for polygon in body(kind).toSubpathPolygons(QTransform.fromScale(8, 8)):
            points = [(p.x() / 8, p.y() / 8) for p in polygon]
            for a, b in zip(points, points[1:]):
                if top:
                    a, b = a[::-1], b[::-1]
                if min(a[1], b[1]) <= at <= max(a[1], b[1]):
                    t = (at - a[1]) / (b[1] - a[1]) if b[1] != a[1] else 0
                    best = max(best, (a[0] + (b[0] - a[0]) * t) * side)
        EDGES[key] = best
    return EDGES[key]


def draw(painter, part, theme, scale, selected=False, wired=(), tint=None, lit=0):
    """Draw a part around its own middle. `wired` holds the chip pins that have a wire."""
    if part.group == "chip":
        return _chip(painter, part, theme, scale, selected, wired, tint)
    if part.group == "pin":
        return _tag(painter, part, theme, scale, selected, tint)
    name = "device" if part.group == "device" else "inhibit" if part.kind in F.INHIBITS else "excite"
    color = theme.color("accent") if selected else tint or theme.color(name)
    fill = QColor(color)
    fill.setAlpha(round((60 if selected else 34) + lit * (255 - 60)))
    pen = QPen(color, max(2.2 if selected else 1.5, 1 / scale))
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    if part.stem:
        painter.drawLine(QPointF(0, -B), QPointF(0, -B - STEM))
    painter.setBrush(theme.color("canvas"))
    painter.drawPath(body(part.kind))
    painter.setBrush(fill)
    painter.drawPath(body(part.kind))
    if scale > 0.3:
        _marks(painter, part.kind, theme.color("canvas") if lit > 0.6 else color, theme)
    if scale * FONT > 5.5:
        _text(painter, theme.color("ink"), 0, B + 3, part.label, Qt.AlignmentFlag.AlignHCenter)


def color_of(kind, theme, tint=None):
    return tint or theme.color("inhibit" if kind in F.INHIBITS else "excite")


def halo(painter, part, theme, lit, tint=None):
    """Light around a group whose cells just fired."""
    color = QColor(color_of(part.kind, theme, tint))
    shine = QRadialGradient(QPointF(0, 0), B + 20)
    for at, alpha in ((0, 190), (0.55, 150), (1, 0)):
        color.setAlpha(round(alpha * lit))
        shine.setColorAt(at, color)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(shine)
    painter.drawEllipse(QPointF(0, 0), B + 20, B + 20)


def lights(painter, part, theme, scale, layers, calmed):
    """One light for each layer of a column drawn as a box, above it, and the sign that it is calmed."""
    top = -chip_height(part) / 2
    for i, (name, lit) in enumerate(layers.items()):
        x, y = -CHIP_WIDTH / 2 + CHIP_WIDTH * (i + 0.5) / len(layers), top - 13
        label = USUAL.get(name, name)
        wide = 7 * len(label) if scale * FONT > 5.5 else 0
        color = theme.color("excite")
        painter.setPen(QPen(color, 1.2))
        color.setAlpha(round(20 + 235 * lit))
        painter.setBrush(color)
        painter.drawEllipse(QPointF(x - wide / 2, y), 6, 6)
        if wide:
            _text(painter, theme.color("ink"), x - wide / 2 + 9, y - 8, label, Qt.AlignmentFlag.AlignLeft)
    if calmed:
        box = QRectF(-21, top + CHIP_HEAD + 2, 42, 16)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme.color("accent"))
        painter.drawRoundedRect(box, 8, 8)
        if scale * FONT > 5.5:
            _text(painter, QColor("#ffffff"), 0, top + CHIP_HEAD + 2, "calm", Qt.AlignmentFlag.AlignHCenter, size=10)


def _marks(painter, kind, color, theme):
    painter.setBrush(Qt.BrushStyle.NoBrush)
    if kind == "pv":
        painter.setBrush(color)
        painter.drawEllipse(QPointF(0, 0), 3.5, 3.5)
    elif kind == "relay_higher":
        painter.drawEllipse(QPointF(0, 0), B * 0.5, B * 0.5)
    elif kind == "background":
        for x, y in ((-12, 9), (-7, -4), (-1, 5), (4, -8), (9, 3), (13, -2)):
            painter.drawLine(QPointF(x, y - 4), QPointF(x, y + 4))
    elif kind == "stimulator":
        painter.drawPolyline([QPointF(*p) for p in ((-13, 8), (-6, 8), (-6, -8), (6, -8), (6, 8), (13, 8))])
    elif kind == "patterns":            # two rows of cells, with other ones filled in each
        for x, y, full in ((-9, -7, 1), (0, -7, 0), (9, -7, 1), (-9, 7, 0), (0, 7, 1), (9, 7, 1)):
            painter.setBrush(color if full else Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(x, y), 3, 3)
    elif kind == "recorder":
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        for x, y in ((-10, -8), (-3, -8), (8, -8), (-7, 0), (3, 0), (11, 0), (-11, 8), (0, 8), (6, 8)):
            painter.drawEllipse(QPointF(x, y), 1.8, 1.8)
    elif kind == "probe":
        points = ((-14, 6), (-7, 4), (-3, -1), (0, -12), (3, 11), (7, 7), (14, 6))
        painter.drawPolyline([QPointF(*p) for p in points])
    elif kind in ("sst", "vip", "inhibitory"):
        name = {"inhibitory": "INH"}.get(kind, kind.upper())
        _text(painter, theme.color("ink"), 0, -8, name, Qt.AlignmentFlag.AlignHCenter, bold=True)


def _text(painter, color, x, y, text, align, bold=False, size=FONT, width=400):
    font = QFont(painter.font())
    font.setPixelSize(size)
    font.setBold(bold)
    painter.setFont(font)
    painter.setPen(color)
    left = {Qt.AlignmentFlag.AlignHCenter: x - width / 2, Qt.AlignmentFlag.AlignRight: x - width}.get(align, x)
    painter.drawText(QRectF(left, y, width, size + 6), int(align | Qt.AlignmentFlag.AlignTop), text)


def _chip(painter, part, theme, scale, selected, wired, tint):
    w, h = CHIP_WIDTH, chip_height(part)
    box = QRectF(-w / 2, -h / 2, w, h)
    color = tint if tint and not selected else theme.color("accent" if selected else "bad" if part.missing else "wire")
    painter.setPen(QPen(color, max(2.2 if selected else 1.4, 1 / scale)))
    painter.setBrush(theme.color("panel"))
    painter.drawRoundedRect(box, 9, 9)
    if selected:
        painter.setBrush(theme.color("accent", 28))
        painter.drawRoundedRect(box, 9, 9)
    readable = scale * FONT > 5.5
    left, right = Qt.AlignmentFlag.AlignLeft, Qt.AlignmentFlag.AlignRight
    # The name grows as you zoom out, as far as the box allows, so it stays readable from far away.
    size = round(max(13, min(11 / scale, h * 0.5, 1.5 * w / max(len(part.label), 1))))
    if size * scale > 4:
        _text(painter, theme.color("ink"), -w / 2 + 12, -h / 2 + (10 if size < 20 else 14), part.label, left, True,
              size, w - 16)
    if readable:
        _text(painter, theme.color("faded"), w / 2 - 12, -h / 2 + 12, part.detail, right, width=w / 2)
        painter.setPen(QPen(theme.color("rule"), 1))
        painter.drawLine(QPointF(-w / 2 + 12, -h / 2 + CHIP_HEAD - 5), QPointF(w / 2 - 12, -h / 2 + CHIP_HEAD - 5))
        if part.missing:
            _text(painter, theme.color("bad"), 0, -h / 2 + CHIP_HEAD + 5, "File not found or broken",
                  Qt.AlignmentFlag.AlignHCenter)
    for pin, label, _, _ in part.pins:
        x, y, side = pin_spot(part, pin)
        x, y = x - part.x, y - part.y
        used = pin in wired
        painter.setPen(QPen(theme.color("ink" if used else "wire"), 1.4))
        painter.setBrush(theme.color("ink" if used else "canvas"))
        painter.drawEllipse(QPointF(x, y), 4.5, 4.5)
        if readable:
            _text(painter, theme.color("ink" if used else "faded"), x - side * 11, y - 8, label,
                  right if side > 0 else left, width=w / 2 - 10)


def _tag(painter, part, theme, scale, selected, tint):
    w, h, tip = TAG_WIDTH / 2, TAG_HEIGHT / 2, 9
    points = [(-w, -h), (w - tip, -h), (w, 0), (w - tip, h), (-w, h)]
    painter.setPen(QPen(tint if tint and not selected else theme.color("accent" if selected else "wire"), max(2 if selected else 1.3, 1 / scale)))
    painter.setBrush(theme.color("panel"))
    painter.drawPolygon(QPolygonF([QPointF(*p) for p in points]))
    if scale * FONT > 5.5:
        _text(painter, theme.color("ink"), -tip / 2, -8, part.label, Qt.AlignmentFlag.AlignHCenter)


def icon(kind, theme, size=26):
    """The same symbol, small, for the parts list."""
    from PySide6.QtGui import QIcon, QPainter, QPixmap
    from .view import Part
    picture = QPixmap(size * 2, size * 2)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(size, size + (5 if kind == "pyramidal" else 0))
    zoom = size / (B + (18 if kind == "pyramidal" else 12))
    painter.scale(zoom, zoom)
    group = "device" if kind in DEVICES else "cell"
    part = Part(kind, kind, group, kind, "", 0, 0, stem=kind == "pyramidal")
    draw(painter, part, theme, 1)
    painter.end()
    picture.setDevicePixelRatio(2)
    return QIcon(picture)

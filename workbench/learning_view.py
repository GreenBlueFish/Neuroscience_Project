"""What the settings panel shows about a wire that learns: its rule as a curve, how its weights are
spread out, and whether the cells behind it fire often enough. The numbers come from weights.py."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QCheckBox, QLabel, QVBoxLayout, QWidget

from .weights import advice, curve

SPIKE_COST = 0.003
ADAPTIVE = {"step": 1, "tau": 5000}


class Chart(QWidget):
    """A small chart with a title above it and words under it."""
    title = ""

    def __init__(self, theme, high=120):
        super().__init__()
        self.theme = theme
        self.setFixedHeight(high)

    def words(self, painter, x, y, text, align, color="faded", wide=170):
        painter.setPen(self.theme.color(color))
        left = {Qt.AlignmentFlag.AlignRight: x - wide, Qt.AlignmentFlag.AlignHCenter: x - wide / 2}.get(align, x)
        painter.drawText(QRectF(left, y, wide, 15), align | Qt.AlignmentFlag.AlignTop, text)

    def begin(self):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont(self.font())
        font.setPixelSize(11)
        painter.setFont(font)
        self.words(painter, 0, 0, self.title, Qt.AlignmentFlag.AlignLeft, "ink", self.width())
        return painter


class Curve(Chart):
    title = "One pair of spikes changes the weight by"

    def __init__(self, theme, rule):
        super().__init__(theme)
        self.rule = rule

    def paintEvent(self, event):
        painter = self.begin()
        left, right, top, foot = 6, self.width() - 6, 20, self.height() - 18
        middle, reach = (left + right) / 2, 5 * max(self.rule["tau_plus"], self.rule["tau_minus"])
        (late, down), (early, up) = curve(self.rule, reach)
        most = max(up.max(), -down.min(), 1e-12)
        zero = top + (foot - top) / 2

        def line(times, change):
            return QPolygonF([QPointF(middle + t / reach * (right - middle), zero - c / most * (zero - top))
                              for t, c in zip(times.tolist(), change.tolist())])
        painter.setPen(QPen(self.theme.color("rule"), 1))
        painter.drawLine(QPointF(left, zero), QPointF(right, zero))
        painter.drawLine(QPointF(middle, top), QPointF(middle, foot))
        for points, color in ((line(late, down), "inhibit"), (line(early, up), "excite")):
            painter.setPen(QPen(self.theme.color(color), 2))
            painter.drawPolyline(points)
        L, R = Qt.AlignmentFlag.AlignLeft, Qt.AlignmentFlag.AlignRight
        self.words(painter, middle + 5, top - 2, f"+{self.rule['a_plus']:.3g} of the largest", L)
        self.words(painter, middle - 5, foot - 14, f"\u2212{self.rule['a_minus']:.3g} of the largest", R)
        self.words(painter, left, foot + 3, "Input came too late", L)
        self.words(painter, right, foot + 3, f"Input came first, {reach:g} ms", R)


class Spread(Chart):
    title = "How many connections have which weight"

    def __init__(self, theme):
        super().__init__(theme)
        self.seen = None                # (now, at the start, the weight at the right edge), or None

    def paintEvent(self, event):
        painter = self.begin()
        left, right, top, foot = 6, self.width() - 6, 20, self.height() - 18
        painter.setPen(QPen(self.theme.color("rule"), 1))
        painter.drawLine(QPointF(left, foot), QPointF(right, foot))
        if not self.seen:
            return self.words(painter, (left + right) / 2, (top + foot) / 2 - 8, "Shown once the network runs",
                              Qt.AlignmentFlag.AlignHCenter)
        now, first, edge = self.seen
        most, wide = max(now.max(), first.max(), 1), (right - left) / len(now)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self.theme.color("excite", 170))
        for i, count in enumerate(now.tolist()):
            high = max(count / most * (foot - top), 1.5 if count else 0)        # even one can be seen
            painter.drawRect(QRectF(left + i * wide + 0.5, foot - high, max(wide - 1, 1), high))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(self.theme.color("ink"), 1.3))
        steps = [QPointF(left + (i + side) * wide, foot - count / most * (foot - top))
                 for i, count in enumerate(first.tolist()) for side in (0, 1)]
        painter.drawPolyline(QPolygonF([QPointF(left, foot), *steps, QPointF(right, foot)]))
        L, R = Qt.AlignmentFlag.AlignLeft, Qt.AlignmentFlag.AlignRight
        self.words(painter, left, foot + 3, "0", L)
        self.words(painter, right, foot + 3, f"{edge:,.4g} pA", R)
        self.words(painter, (left + right) / 2, foot + 3, "bars: now, line: at the start", Qt.AlignmentFlag.AlignHCenter)


class LearningView(QWidget):
    """The charts, the advice and the two helpers of one learning wire."""

    def __init__(self, theme, wire, rule, helpers):
        super().__init__()
        self.wire, self.rule, self.said = wire, rule, None
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 4, 0, 4)
        box.setSpacing(6)
        for name, words, on, change in helpers:
            tick = QCheckBox(words, objectName=name, checked=on)
            tick.clicked.connect(change)
            box.addWidget(tick)
        if rule.get("rule") == "stdp":
            self.curve = Curve(theme, rule)
            box.addWidget(self.curve)
        self.spread = Spread(theme)
        self.mean = QLabel(objectName="note", wordWrap=True)
        self.fires = QLabel(objectName="fires", wordWrap=True)
        box.addWidget(self.spread), box.addWidget(self.mean), box.addWidget(self.fires)
        self.show_run(None)

    def show_run(self, runner):
        """Take in what the runner knows about this wire now."""
        seen = runner.wire_now if runner and runner.net else None
        if seen and seen[0] == self.wire:
            _, time, (mean, low, high), (now, first), top = seen
            self.spread.seen = now, first, top
            self.mean.setText(f"At {time:,.0f} ms the mean is {mean:,.4g} pA, and half of the {now.sum():,} weights are "
                              f"between {low:,.4g} and {high:,.4g} pA.")
        elif not seen:
            self.spread.seen = None
            self.mean.setText("")
        self.spread.update()
        words, verdict = self._advice(runner)
        if words != self.said:
            self.said = words
            self.fires.setText(words)
            self.fires.setProperty("verdict", verdict)
            self.fires.style().unpolish(self.fires), self.fires.style().polish(self.fires)

    def _advice(self, runner):
        found = [count for path, count in (runner.firing.items() if runner and runner.net else ())
                 if path == self.wire or path.startswith((self.wire + ":", self.wire + "@"))]
        if not found:
            return ("Press Run to see whether its cells fire often enough to learn. That needs a Patterns part, which "
                    "says when each pattern begins."), ""
        cells = sum(count.cells for count in found)
        results = [(count.result(), count.cells / cells) for count in found]
        return advice((min(r[0] for r, _ in results), sum(r[1] * part for r, part in results),
                       sum(r[2] for r, _ in results), sum(r[3] * part for r, part in results)), self.rule)

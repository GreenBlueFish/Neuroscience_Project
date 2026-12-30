"""The whole app, driven by a simulated mouse and keyboard."""

import json
import math
import os
import random
import time

import pytest
from colfile import check, flatten, read, read_canvas
from colfile import fields as F
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QMouseEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit, QPlainTextEdit, QPushButton, QToolButton
from workbench import checkpoints, ends, symbols
from workbench import view as V
from workbench.canvas import PART_DATA, Canvas
from workbench.document import without_probes
from workbench.geometry import gap, level, upright
from workbench.route import crosses
from workbench.tools import Bend, HandWire

LEFT, MIDDLE = Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton
NONE, SHIFT = Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier


class Hand:
    """Moves the mouse in scene coordinates, the way a person would."""

    def __init__(self, window):
        self.window = window

    @property
    def c(self):
        return self.window.canvas

    def pixel(self, spot):
        return self.c.viewportTransform().map(QPointF(*spot))

    def send(self, kind, spot, button=LEFT, held=None, keys=NONE):
        pixel = self.pixel(spot)
        held = held if held is not None else (button if kind != QMouseEvent.Type.MouseButtonRelease else Qt.MouseButton.NoButton)
        event = QMouseEvent(kind, pixel, self.c.viewport().mapToGlobal(pixel), button, held, keys)
        QApplication.sendEvent(self.c.viewport(), event)

    def move(self, spot, held=Qt.MouseButton.NoButton, keys=NONE):
        self.send(QMouseEvent.Type.MouseMove, spot, Qt.MouseButton.NoButton, held, keys)

    def press(self, spot, keys=NONE, button=LEFT):
        self.move(spot, keys=keys)
        self.send(QMouseEvent.Type.MouseButtonPress, spot, button, keys=keys)

    def release(self, spot, keys=NONE, button=LEFT):
        self.send(QMouseEvent.Type.MouseButtonRelease, spot, button, keys=keys)

    def click(self, spot, keys=NONE):
        self.press(spot, keys)
        self.release(spot, keys)

    def double(self, spot, keys=NONE):
        self.click(spot, keys)
        self.send(QMouseEvent.Type.MouseButtonDblClick, spot, keys=keys)
        self.release(spot)

    def drag(self, a, b, keys=NONE, steps=6, button=LEFT):
        self.press(a, keys, button)
        for i in range(1, steps + 1):
            self.move((a[0] + (b[0] - a[0]) * i / steps, a[1] + (b[1] - a[1]) * i / steps), button, keys)
        self.release(b, keys, button)

    def drop(self, kind, spot):
        """Drag a part in from the list."""
        data = QMimeData()
        data.setData(PART_DATA, kind.encode())
        pixel = self.pixel(spot).toPoint()
        self.c.dragEnterEvent(QDragEnterEvent(pixel, Qt.DropAction.CopyAction, data, LEFT, NONE))
        event = QDropEvent(QPointF(self.pixel(spot)), Qt.DropAction.CopyAction, data, LEFT, NONE)
        self.c.dragMoveEvent(event)
        self.c.dropEvent(event)
        return next(iter(self.c.selection))

    def key(self, key, keys=NONE):
        QTest.keyClick(self.c, key, keys)

    def dot(self, key, side=1, pin=""):
        part = self.c.part(key)
        self.move((part.x, part.y))
        return next((p.x(), p.y()) for p, port, name in self.c.dots(part) if name == pin and (pin or port[2] == side))

    def wheel(self, turn, spot, keys=NONE, phase=Qt.ScrollPhase.NoScrollPhase, across=0):
        pixel = self.pixel(spot)
        event = QWheelEvent(pixel, self.c.viewport().mapToGlobal(pixel), QPoint(), QPoint(across, turn),
                            Qt.MouseButton.NoButton, keys, phase, False)
        QApplication.sendEvent(self.c.viewport(), event)


@pytest.fixture
def hand(window):
    return Hand(window)


def settle(window):
    for _ in range(4):
        QApplication.processEvents()
    if window.canvas:
        window.canvas.finish_routes()


def box(window, name, kind=QLineEdit):
    settle(window)
    found = window.inspector.widget().findChild(kind, name)
    assert found, (name, [w.objectName() for w in window.inspector.widget().findChildren(kind)])
    return found


def enter(window, name, text):
    line = box(window, name)
    line.setFocus()
    line.selectAll()
    QTest.keyClicks(line, text) if text else QTest.keyClick(line, Qt.Key.Key_Delete)
    QTest.keyClick(line, Qt.Key.Key_Return)
    settle(window)


def pick(window, name, text):
    combo = box(window, name, QComboBox)
    combo.setCurrentText(text)
    assert combo.currentText() == text
    combo.activated.emit(combo.currentIndex())
    settle(window)


def tap(window, name):
    box(window, name, QToolButton).click()
    settle(window)


def straight(points):
    return all(abs(a[0] - b[0]) < 0.6 or abs(a[1] - b[1]) < 0.6 for a, b in zip(points, points[1:]))


# -- drawing pair ------------------------------------------------------------------------

def test_draw_pair_by_hand(window, hand, tmp_path):
    """Requirements 1.1 to 1.3, 2.1 and 2.3: the same network as the example, built with the mouse."""
    window.make(str(tmp_path / "pair.col.json"))
    settle(window)
    band = window.document.view.band("L5")
    y = band.top + 64
    a, b = hand.drop("pyramidal", (40, y)), hand.drop("pv", (300, y))
    assert (a, b) == ("L5.exc", "L5.pv")

    hand.click((40, y))
    tap(window, "swap"), enter(window, "share", "4")
    pick(window, "model", "lif")
    hand.click((300, y))
    tap(window, "swap"), enter(window, "share", "1")
    pick(window, "model", "lif")
    hand.click((160, band.bottom + 150))                 # nothing selected: the whole column
    enter(window, "n", "100")

    hand.drag(hand.dot(a), (300, y))
    assert window.canvas.selection == {"w1"}
    enter(window, "p", "0.06")
    enter(window, "delay/mean", "1.5")
    tap(window, "spread delay")
    settle(window)

    original = read_example("pair")
    made = flatten(window.document.path, window.document.chip)
    wanted = flatten("x.col.json", original)
    for wire in made["wires"] + wanted["wires"]:
        wire["weight"].pop("source")
    assert made == wanted

    pytest.importorskip("colengine", reason="the engine is not installed here")
    from colengine import Engine
    spikes = []
    for chip in (window.document.chip, original):
        chip = chip | {"devices": [{"id": "push", "kind": "stimulator", "pattern": "current", "start": 5,
                                    "length": 100, "size": 450}],
                       "wires": [*chip["wires"], {"id": "in", "from": "push", "to": a, "weight": 1, "delay": 0.1}]}
        net = Engine("x.col.json", chip)
        net.run(100)
        spikes.append([list(map(float, x)) for x in net[a].spikes])
    assert spikes[0] == spikes[1] and len(spikes[0][0]) > 80

    window.save_all()
    window.close_tab(0)
    assert flatten(tmp_path / "pair.col.json")["populations"] == wanted["populations"]


def read_example(name):
    from .conftest import ROOT
    return read(ROOT / "examples" / f"{name}.col.json")


# -- wires -----------------------------------------------------------------------------------

@pytest.fixture
def two(window, hand, tmp_path):
    """A column with a pyramidal cell in L5, a stellate cell in L4, and an interneuron between."""
    window.make(str(tmp_path / "two.col.json"))
    settle(window)
    view = window.document.view
    low, high = view.band("L5").top + 64, view.band("L4").top + 64
    a, b, c = hand.drop("pyramidal", (0, low)), hand.drop("pv", (160, low)), hand.drop("stellate", (320, low - 120))
    assert view.band("L4").top + 64 == high
    window.canvas.choose(None)
    return a, b, c


def test_dragging_routes_around_parts(window, hand, two):
    a, b, c = two
    e = hand.drop("pv", (320, window.canvas.part(b).y))
    hand.drag(hand.dot(a), (320, window.canvas.part(b).y))          # b is in the way
    line = window.canvas.lines_of["w1"]
    assert straight(line.points) and 4 <= len(line.points) <= 5 and line.line.b == e
    assert not any(crosses(p, q, window.canvas.part(b).rect, 1) for p, q in zip(line.points, line.points[1:]))
    assert "w1" not in window.document.state["bends"]


def test_the_path_shows_while_dragging(window, hand, two):
    a, b, _ = two
    start = hand.dot(a)
    hand.press(start)
    hand.move((80, start[1] + 90), LEFT)
    assert len(window.canvas.sketch) >= 2 and window.canvas.target is None
    hand.move((160, start[1]), LEFT)
    assert window.canvas.target == (b, "", "soma")
    hand.release((160, start[1] + 400))
    assert window.document.chip["wires"] == [] and window.canvas.tool is None and not window.canvas.sketch


def test_clicking_draws_by_hand(window, hand, two):
    """Requirement 7.3."""
    a, b, c = two
    y = window.canvas.part(a).y
    hand.click(hand.dot(a))
    assert isinstance(window.canvas.tool, HandWire)
    hand.click((90, y + 3))                     # snaps level with the part
    hand.click((93, y - 60))                    # upright, and the corner before it comes along
    hand.click((500, y - 60))
    hand.key(Qt.Key.Key_Backspace)
    hand.click((240, y - 58))
    hand.click((320, window.canvas.part(c).y))
    [bends] = window.document.state["bends"].values()
    assert bends[:2] == [[93, y], [93, y - 58]] and straight(bends)
    points = window.canvas.lines_of["w1"].points
    assert straight(points) and points[1:3] == [tuple(p) for p in bends[:2]]
    hand.click(hand.dot(b))
    hand.click((160, y + 90), SHIFT), hand.click((230, y + 130), SHIFT)
    hand.key(Qt.Key.Key_Escape)
    assert window.canvas.tool is None and len(window.document.chip["wires"]) == 1


def test_by_hand_without_a_bend_and_onto_itself(window, hand, two):
    a, b, _ = two
    y = window.canvas.part(b).y
    hand.click(hand.dot(a)), hand.click((160, y))
    assert window.document.state["bends"] == {} and len(window.canvas.lines_of["w1"].points) == 2
    hand.click(hand.dot(b)), hand.click((220, y)), hand.click((220, y - 58)), hand.click((160, y - 58))
    hand.click((160, y))
    assert window.document.chip["wires"][1]["from"] == window.document.chip["wires"][1]["to"] == b
    assert straight(window.canvas.lines_of["w2"].points)


def test_landing_on_the_body_or_the_stem(window, hand, two):
    """Requirement 1.2."""
    a, b, c = two
    part = window.canvas.part(a)
    hand.drag(hand.dot(b, -1), (part.x, part.y + 5))
    hand.drag(hand.dot(b, -1), (part.x, part.y - V.BODY - 15))
    wires = window.document.chip["wires"]
    assert "site" not in wires[0] and wires[1]["site"] == {"distance": 1}
    window.dendrites.trigger()
    hand.drag(hand.dot(c, -1), (part.x, 30))
    hand.drag(hand.dot(c, -1), (part.x, window.document.view.band("L23").top + 50))
    assert [w.get("site") for w in window.document.chip["wires"][2:]] == [{"layer": "L1"}, {"layer": "L23"}]
    assert check(window.document.path, window.document.chip) == []


def test_changing_a_path(window, hand, two):
    """Requirements 7.4 and 7.7."""
    a, b, c = two
    hand.drag(hand.dot(a), (window.canvas.part(c).x - 5, window.canvas.part(c).y))
    chip = window.document.chip
    points = window.canvas.lines_of["w1"].points
    i = next(i for i in range(len(points) - 1) if abs(points[i][0] - points[i + 1][0]) < 1)
    middle = (points[i][0], (points[i][1] + points[i + 1][1]) / 2)
    hand.drag(middle, (middle[0] + 40, middle[1]))
    moved = window.canvas.lines_of["w1"].points
    assert straight(moved) and any(abs(p[0] - points[i][0] - 40) < 1 for p in moved)
    assert window.document.chip is chip and window.document.state["bends"]["w1"]
    for j in range(len(moved) - 1):             # every stretch and every bend can be moved
        a_, b_ = window.canvas.lines_of["w1"].points[j:j + 2]
        spot = ((a_[0] + b_[0]) / 2, (a_[1] + b_[1]) / 2)
        if math.dist(a_, b_) > 40:
            hand.drag(spot, (spot[0] + 12, spot[1] + 12))
            assert straight(window.canvas.lines_of["w1"].points), j
    for j in range(1, len(window.canvas.lines_of["w1"].points) - 1):
        bend = window.canvas.lines_of["w1"].points[j]
        hand.drag(bend, (bend[0] + 9, bend[1] - 9))
        assert straight(window.canvas.lines_of["w1"].points), j
    ya, yc = window.canvas.part(a).y, window.canvas.part(c).y
    window.document.bend("w1", [[80, ya], [80, yc]])
    hand.double((80, 325))
    assert len(window.document.state["bends"]["w1"]) == 3
    hand.double((80, 325))
    assert window.document.state["bends"]["w1"] == [[80, ya], [80, yc]]


def test_a_path_shaped_by_hand_is_never_rerouted(window, hand, two):
    """Requirements 7.5 and 7.6."""
    a, b, c = two
    y = window.canvas.part(a).y
    hand.click(hand.dot(a)), hand.click((90, y)), hand.click((90, y - 60)), hand.click((250, y - 60))
    hand.click((320, window.canvas.part(c).y))
    before = window.canvas.lines_of["w1"].points
    window.document.add_device("background", 170, y - 60)
    settle(window)
    assert window.canvas.lines_of["w1"].points == before
    hand.drag((0, y), (0, y + 20))                      # only the end at the part follows
    after = window.canvas.lines_of["w1"].points
    assert straight(after) and after[2:] == before[2:] and after[1] == (90, before[1][1] + 20)
    window.save_all()
    path = window.document.path
    window.close_tab(0)
    window.open(path)
    settle(window)
    assert window.canvas.lines_of["w1"].points == after
    window.canvas.choose("w1")
    settle(window)
    window.inspector._route_again(["w1"])
    assert window.document.state["bends"] == {}


@pytest.mark.parametrize("name", ["pair", "pd14", "two-areas"])
@pytest.mark.parametrize("busy", [False, True])
def test_every_wire_is_level_or_upright(window, folder, name, busy):
    """In the examples, and after their parts have been thrown about."""
    window.open(folder / f"{name}.col.json")
    rnd, c = random.Random(4), window.canvas
    for i in range(12 if busy else 1):
        if busy:
            key = rnd.choice(list(c.drawn))
            part = c.part(key)
            window.document.move({key: (part.x + rnd.uniform(-200, 300), part.y + rnd.uniform(-40, 40))})
        settle(window)
        for key, line in c.lines_of.items():
            assert straight(line.points), key
    c.finish_routes()


def test_a_wire_drawn_by_hand_does_not_go_behind_a_box(window, hand, folder):
    """From below a column to a pin on its left, the last piece goes around the box."""
    window.open(folder / "two-areas.col.json")
    settle(window)
    c = window.canvas
    relay, box_ = c.part("relay_first"), c.part("area1")
    hand.click(hand.dot("relay_first"))
    hand.click((relay.x + 60, relay.y)), hand.click((relay.x + 60, box_.y + 110)), hand.click((box_.x, box_.y + 110))
    x, y, _ = V.pin_spot(box_, "lateral_in")
    hand.click((x + 4, y))
    [key] = window.document.state["bends"]
    points = c.lines_of[key].points
    assert straight(points) and window.document.find(key)[2]["to"] == "area1/lateral_in"
    assert not any(crosses(p, q, box_.rect, 5) for p, q in zip(points, points[1:]))
    hand.drag((relay.x, relay.y), (relay.x - 90, relay.y + 30))
    assert straight(c.lines_of[key].points)


@pytest.mark.parametrize("side", [0, 1, 2])
@pytest.mark.parametrize("by", [(150, 9), (150, -12), (-20, 75), (9, 120), (-6, -130)])
def test_a_wire_drawn_by_hand_starts_at_its_dot(window, two, hand, side, by):
    """Not a little above or below it, whatever the mouse does next."""
    c = window.canvas
    part = c.part("L5.pv")
    dot, port, _ = c.dots(part)[side]
    hand.click((dot.x(), dot.y()))
    spot = QPointF(part.x + by[0], part.y + by[1])
    hand.move((spot.x(), spot.y()))
    for _ in range(2):
        first, second = c.sketch[:2]
        assert first == port[:2] and straight(c.sketch)
        assert (second[0] - first[0]) * port[2] + (second[1] - first[1]) * port[3] > 0       # straight out
        assert level(first, second) if port[2] else upright(first, second)
        hand.click((spot.x(), spot.y()))
        assert isinstance(c.tool, HandWire)
    hand.key(Qt.Key.Key_Backspace), hand.key(Qt.Key.Key_Backspace)
    assert c.tool.bends == []


@pytest.mark.parametrize("name", ["pair", "pd14", "two-areas"])
def test_moving_a_wire_shows_what_will_be_kept(window, folder, name):
    window.open(folder / f"{name}.col.json")
    settle(window)
    c, rnd = window.canvas, random.Random(name)
    for _ in range(60):
        key = rnd.choice(list(c.lines_of))
        points = c.lines_of[key].points
        piece = rnd.randrange(len(points) - 1)
        bend = piece if piece and rnd.random() < 0.4 else None
        (ax, ay), (bx, by) = points[piece:piece + 2]
        at = QPointF((ax + bx) / 2, (ay + by) / 2) if bend is None else QPointF(ax, ay)
        to = at + QPointF(rnd.uniform(-120, 120), rnd.uniform(-120, 120))
        c.selection = {key}
        tool = Bend(c, at, key, piece, bend)
        c._use(tool)
        tool.move(to, None, Qt.KeyboardModifier.NoModifier)
        shown = list(c.lines_of[key].points)
        tool.release(to, Qt.KeyboardModifier.NoModifier)
        settle(window)
        kept = c.lines_of[key].points
        assert all(min(gap(QPointF(*p), *e) for e in zip(b, b[1:])) < 0.5
                   for a, b in ((shown, kept), (kept, shown)) for p in a), (key, shown, kept)


def test_wires_from_one_part_share_a_path(window, folder):
    window.open(folder / "pd14.col.json")
    settle(window)
    c = window.canvas
    lengths = {}
    for item in c.lines_of.values():
        for p, q in zip(item.raw, item.raw[1:]):
            lengths.setdefault((item.line.a, item.line.a_pin), []).append((p, q))
    assert sum(len(i.joints) for i in c.lines_of.values()) > 10
    family = [i for i in c.lines_of.values() if i.line.a == "L4.exc" and i.line.kind == "wire"]
    assert len({i.raw[0] for i in family}) < len(family)
    spot = next(((p[0] + q[0]) / 2, (p[1] + q[1]) / 2) for i in family for p, q in [i.points[:2]]
                if len(c.lines_here(QPointF((p[0] + q[0]) / 2, (p[1] + q[1]) / 2))) > 2)
    hand, seen = Hand(window), set()
    for _ in c.lines_here(QPointF(*spot)):
        hand.click(spot)
        seen |= c.selection
    assert seen == set(c.lines_here(QPointF(*spot)))            # each click picks the next one


@pytest.mark.parametrize("name", ["pair", "pd14", "two-areas", "split-layers"])
def test_wires_land_on_the_outline_and_apart(window, folder, name):
    """Every end touches its part, and no two wires from different parts land on one spot."""
    window.open(folder / f"{name}.col.json")
    settle(window)
    c, spots = window.canvas, {}
    for key, item in c.lines_of.items():
        line = item.line
        for end, part in ((0, c.part(line.a)), (-1, c.part(line.b))):
            if part.group not in ("cell", "device"):
                continue
            x, y = item.points[end]
            x, y = x - part.x, y - part.y
            if end and line.site != "soma" and part.stem:
                assert abs(x) <= 1.01 and y <= -V.BODY, key
                continue
            path = symbols.body(part.kind)
            assert not path.contains(QPointF(x * 1.08, y * 1.08)) and path.contains(QPointF(x * 0.92, y * 0.92)), key
            if end:
                spots.setdefault(part.key, []).append((x, y))
            else:
                spots.setdefault(part.key, []).append((x, y)) if (x, y) not in spots.get(part.key, []) else None
    for key, found in spots.items():
        assert all(math.dist(p, q) > 3.5 for i, p in enumerate(found) for q in found[:i]), key


def test_one_wire_lands_in_the_middle_and_more_spread_evenly():
    assert ends.spread(["a"], [], [], -14, 14) == {"a": 0}
    assert ends.spread(["a"], ["b"], ["c", "d"], -14, 14) == {"a": -8, "b": 0, "c": 8, "d": 14} or \
        [round(v, 6) for v in ends.spread(["a"], ["b"], ["c", "d"], -14, 14).values()] == [-10, -2, 6, 14]
    many = list(ends.spread([], list(range(9)), [], -14, 14).values())
    assert many[0] == -14 and many[-1] == 14 and len({round(b - a, 6) for a, b in zip(many, many[1:])}) == 1


def test_the_last_corner_follows_the_mouse(window, two, hand):
    """Draw level, click, then go up: the corner slides along until the next click."""
    c = window.canvas
    x, y = c.part("L5.pv").x, c.part("L5.pv").y
    hand.click(hand.dot("L5.pv"))
    hand.click((x + 120, y))
    for across in (90, 160, 131):
        hand.move((x + across, y - 70))
        assert [tuple(map(round, p)) for p in c.sketch[1:]] == [(x + across, y), (x + across, y - 70)]
    hand.click((x + 131, y - 70))
    hand.move((x + 200, y - 95))
    assert [tuple(map(round, p)) for p in c.sketch[1:]] == [(x + 131, y), (x + 131, y - 95), (x + 200, y - 95)]
    hand.key(Qt.Key.Key_Escape)


def test_a_moved_part_clicks_into_line(window, two, hand):
    a, b, _ = two
    c = window.canvas
    hand.drag(hand.dot(a), (c.part(b).x, c.part(b).y))
    x, y = c.part(b).x, c.part(b).y
    hand.drag((x, y), (x + 40, y + 4))
    assert c.part(b).y == c.part(a).y and len(c.lines_of["w1"].points) == 2
    hand.drag((c.part(b).x, y), (c.part(b).x, y + 4), SHIFT)
    hand.drag((c.part(b).x, c.part(b).y), (c.part(b).x + 40, c.part(b).y + 30))
    assert c.part(b).y >= y + 29


def test_box_to_the_right_and_to_the_left(window, folder, hand):
    window.open(folder / "pd14.col.json")
    settle(window)
    c, view = window.canvas, window.document.view
    exc, inh = c.part("L4.exc"), c.part("L4.inh")
    corner = (exc.x - 45, exc.y - 45), (inh.x + 60, inh.y + 45)
    hand.drag(*corner)
    assert {k for k in c.selection if k in view.parts} == {"L4.exc", "L4.inh"}
    lines = {k for k in c.selection if k in view.lines}
    assert lines and all({view.lines[k].a, view.lines[k].b} <= {"L4.exc", "L4.inh"} for k in lines)
    assert c.lit == lines and c.near == {"L4.exc", "L4.inh"}
    pick(window, "wire color", "Green")
    assert set(window.document.state["colors"].values()) == {"green"}
    c.choose(None)
    hand.drag((exc.x + 30, exc.y + 30), (exc.x + 10, exc.y - 30), Qt.KeyboardModifier.ControlModifier)
    assert "L4.exc" in c.selection and "L4.inh" not in c.selection
    assert {k for k in c.selection if k in view.lines} > {k for k in lines if view.lines[k].a != view.lines[k].b}
    hand.click((inh.x, inh.y), Qt.KeyboardModifier.ControlModifier)         # and a click adds one more
    assert "L4.inh" in c.selection
    hand.click((-600, -300))
    assert not c.selection and not c.lit


def test_panels_can_be_put_away(window, folder):
    window.open(folder / "pair.col.json")
    window.show()
    settle(window)
    wide = window.canvas.width()
    usual = ("parts", "settings", "problems")
    window.panel_acts["spikes"].trigger()               # it shares its place with the problems
    assert window.panel_shown("spikes") and not window.panel_shown("problems")
    assert window.panel_acts["spikes"].isChecked() and not window.panel_acts["problems"].isChecked()
    settle(window)
    high = window.down.sizes()[1]
    window.only_drawing(), window.only_drawing()
    settle(window)
    assert window.panel_shown("spikes") and abs(window.down.sizes()[1] - high) < 5 and high > 200
    window.panel_acts["problems"].trigger()
    assert window.panel_shown("problems") and not window.panel_shown("spikes")
    window.settings.remove("panels")
    for name in usual:
        window.panel_acts[name].trigger()
        assert not window.panel_shown(name)
    settle(window)
    assert window.canvas.width() > wide + 400 and window.settings.value("panel/parts") == "off"
    window.only_drawing()
    assert all(window.panel_shown(n) for n in usual)
    settle(window)
    assert abs(window.canvas.width() - wide) < 30
    window.down.setSizes([2000, 0]), window._panels_dragged()
    assert not window.panel_shown("problems") and not window.panel_acts["problems"].isChecked()
    window.panel_acts["problems"].trigger()
    settle(window)
    assert window.panel_shown("problems") and window.down.sizes()[1] > 60
    window.panel_acts["settings"].trigger()
    window.only_drawing(), window.only_drawing()
    assert window.panel_shown("parts") and not window.panel_shown("settings")
    window.hide()


def test_only_wires_in_the_way_move(window, hand, two):
    a, b, c = two
    y = window.canvas.part(a).y
    hand.drag(hand.dot(a), (160, y)), hand.drag(hand.dot(b), (window.canvas.part(c).x, window.canvas.part(c).y))
    one, two_ = (window.canvas.lines_of[k].points for k in ("w1", "w2"))
    window.document.add_device("background", 80, y)
    settle(window)
    assert window.canvas.lines_of["w1"].points != one and window.canvas.lines_of["w2"].points[-1] == two_[-1]


# -- moving parts and the view -----------------------------------------------------------------

def test_pressing_a_part_moves_it_and_never_starts_a_wire(window, hand, two):
    """Requirements 1.4, 1.5 and 7.8."""
    a, b, c = two
    chip = window.document.chip
    for dx in (-14, -7, 0, 7, 14):
        y = window.canvas.part(a).y
        x = window.canvas.part(a).x
        hand.drag((x + dx, y + 8), (x + dx + 10, y + 12))
        assert window.canvas.part(a).x == pytest.approx(x + 10) and window.document.chip is chip
    n = len(window.document.done)
    part = window.canvas.part(a)
    hand.drag((part.x, part.y), (part.x, window.document.view.band("L6").top + 60))
    assert window.document.find(a)[2]["layer"] == "L6" and len(window.document.done) == n + 1


def test_box_select_and_moving_several(window, hand, two):
    a, b, c = two
    y = window.canvas.part(a).y
    hand.drag((-60, y - 50), (220, y + 50))
    assert window.canvas.selection == {a, b}
    hand.click((window.canvas.part(c).x, window.canvas.part(c).y), SHIFT)
    assert window.canvas.selection == {a, b, c}
    before = [window.canvas.part(k).x for k in two]
    hand.drag((0, y), (30, y))
    assert [window.canvas.part(k).x for k in two] == pytest.approx([x + 30 for x in before])
    hand.key(Qt.Key.Key_Delete)
    assert window.document.chip["populations"] == []
    window.document.undo(), window.document.undo()
    assert [window.canvas.part(k).x for k in two] == before


@pytest.mark.parametrize("turn", [120, -120, 360, 240])
def test_zoom_keeps_the_point_under_the_mouse(window, hand, folder, turn):
    """Requirements 8.1 and 8.3."""
    window.open(folder / "pd14.col.json")
    settle(window)
    c = window.canvas
    spot, before = (133, 217), c.zoom_now
    pixel = hand.pixel(spot)
    for i in range(25):
        hand.wheel(turn, spot)
        now = c.scene_point(pixel)
        assert abs(now.x() - spot[0]) * c.zoom_now < 1.5 and abs(now.y() - spot[1]) * c.zoom_now < 1.5
        spot = now.x(), now.y()
    assert (c.zoom_now > before) == (turn > 0)


def test_zoom_and_move_while_drawing(window, hand, two):
    a, b, _ = two
    y = window.canvas.part(b).y
    hand.press(hand.dot(a))
    hand.move((80, y), LEFT)
    hand.wheel(-120, (80, y)), hand.wheel(-120, (80, y))
    assert window.canvas.tool.dragged
    hand.move((160, y), LEFT), hand.release((160, y))
    assert len(window.document.chip["wires"]) == 1
    hand.click(hand.dot(b))
    hand.click((220, y))
    at = window.canvas.scene_point(QPointF(100, 100))
    hand.drag((300, y), (350, y + 40), button=MIDDLE)
    assert window.canvas.scene_point(QPointF(100, 100)) != at and len(window.canvas.tool.bends) == 1
    QTest.keyPress(window.canvas, Qt.Key.Key_Space)
    hand.drag((300, y), (350, y + 40))
    QTest.keyRelease(window.canvas, Qt.Key.Key_Space)
    assert len(window.canvas.tool.bends) == 1


def test_trackpads_and_the_scrolling_setting(window, hand, two):
    c = window.canvas
    zoom, at = c.zoom_now, c.scene_point(QPointF(0, 0))
    hand.wheel(37, (0, 300)), hand.wheel(0, (0, 300), across=40)
    assert c.zoom_now == zoom and c.scene_point(QPointF(0, 0)) != at
    hand.wheel(30, (0, 300), Qt.KeyboardModifier.ControlModifier)       # a pinch
    assert c.zoom_now > zoom
    window._set_wheel("move")
    zoom = c.zoom_now
    hand.wheel(120, (0, 300))
    assert c.zoom_now == zoom
    window._set_wheel("zoom")
    hand.wheel(37, (0, 300))
    assert c.zoom_now > zoom


def test_a_new_column_fits_the_window(window, tmp_path):
    """Requirements 8.5 and 8.6."""
    for size in ((1280, 840), (1000, 640), (1900, 1000)):
        window.resize(*size)
        window.make(str(tmp_path / f"{size[0]}.col.json"))
        settle(window)
        c = window.canvas
        bands = window.document.view.bands
        top, low = (c.viewportTransform().map(QPointF(0, y)).y() for y in (0, bands[-1].bottom))
        assert -1 <= top and low <= c.viewport().height() + 1 and c.zoom_now * 11 > 5.5
        zoom = c.zoom_now
        for i in range(12):
            c.place("pv", QPointF(i * 3, bands[2].top + 60))
        assert c.zoom_now == zoom
        c.zoom_to(0.1)
        QTest.keyClick(c, Qt.Key.Key_0)
        assert c.zoom_now == pytest.approx(c.default_zoom())


def test_far_out_and_far_away(window, hand, two):
    """Requirements 8.4 and 8.7: there are no edges, and wires can be drawn at any zoom."""
    a, b, _ = two
    c = window.canvas
    far = c.place("pv", QPointF(2600, c.part(a).y))
    for zoom in (0.05, 0.2, 3):
        b = far if zoom < 0.1 else two[1]
        c.zoom_to(zoom)
        c._put(QPointF(80, window.canvas.part(a).y), QPointF(c.viewport().rect().center()))
        n = len(window.document.chip["wires"])
        hand.drag(hand.dot(a), (c.part(b).x, c.part(b).y))
        assert len(window.document.chip["wires"]) == n + 1, zoom
    c.zoom_to(1)
    c._put(QPointF(250000, 300), QPointF(200, 200))
    key = c.place("pv", c.scene_point(QPointF(200, 200)))
    assert c.part(key).x == pytest.approx(250000, abs=2)
    QTest.keyClick(c, Qt.Key.Key_F)
    assert c.mapToScene(c.viewport().rect()).boundingRect().contains(QPointF(250000, 300))


# -- settings -------------------------------------------------------------------------------------

def every_field(field, path=()):
    """(path, field) for each single value in a table."""
    if isinstance(field, F.Partial):
        field = field.inner
    if isinstance(field, F.Object) and field is not F.SPREAD:
        for name, inner in field.fields.items():
            yield from every_field(inner, (*path, name))
    else:
        yield path, field


KINDS = {
    "populations": ("L5.exc", F.POPULATION, {"sub", "cells"}),
    "wires": ("w1", F.WIRE, {"count", "p_scale", "chips"}),
}


@pytest.mark.parametrize("kind", KINDS)
def test_every_field_has_a_box(window, folder, kind):
    """Requirements 2.1 and 2.4."""
    window.open(folder / "pair.col.json")
    name, table, elsewhere = KINDS[kind]
    window.canvas.choose(name)
    window.inspector.open_groups |= {"dendrite", "model"}
    window.inspector.rebuild()
    shown = {w.objectName() for w in window.inspector.widget().findChildren(QLineEdit)}
    shown |= {w.objectName() for w in window.inspector.widget().findChildren(QComboBox)}
    shown |= {w.objectName() for w in window.inspector.widget().findChildren(QPlainTextEdit)}
    shown |= {w.objectName() for w in window.inspector.widget().children()}
    shown |= {n.removeprefix("spread ").removeprefix("group ") for n in
              (w.objectName() for w in window.inspector.widget().findChildren(QToolButton))}
    for path, _ in every_field(table):
        if path[0] not in elsewhere:
            assert "/".join(path) in shown, path


@pytest.mark.parametrize("kind", ["background", "stimulator", "recorder", "probe"])
def test_every_device_field_has_a_box(window, two, kind):
    window.canvas.place(kind, QPointF(-200, 100))
    settle(window)
    for name in F.DEVICE.kinds[kind].fields:
        if name != "kind":
            assert window.inspector.widget().findChild(object, name) is not None, name


def test_a_new_field_appears_by_itself(window, folder, monkeypatch):
    """Requirement 2.2."""
    monkeypatch.setitem(F.POPULATION.fields, "brightness", F.Number(low=0))
    window.open(folder / "pair.col.json")
    window.canvas.choose("L5.exc")
    enter(window, "brightness", "7")
    assert window.document.find("L5.exc")[2]["brightness"] == 7


def test_setting_one_field_changes_only_that_field(window, folder):
    window.open(folder / "pair.col.json")
    window.canvas.choose("L5.exc")
    window.inspector.open_groups.add("dendrite")
    window.inspector.rebuild()
    before = json.dumps(window.document.find("L5.exc")[2])
    for name, text, at, value in (("model/C", "300", ("model", "C"), 300), ("parts", "9", ("parts",), 9),
                                  ("start_voltage", "-61.5", ("start_voltage",), -61.5),
                                  ("dendrite/length", "620", ("dendrite", "length"), 620)):
        enter(window, name, text)
        item = window.document.find("L5.exc")[2]
        found = item
        for key in at:
            found = found[key]
        assert found == value
        window.document.undo()
        assert json.dumps(window.document.find("L5.exc")[2]) == before
        settle(window)


def test_defaults_are_faded_and_reset_goes_back(window, folder):
    window.open(folder / "pd14.col.json")
    window.canvas.choose("L4.exc")
    line = box(window, "model/threshold")
    assert line.property("faded") and line.text() == "-50"
    enter(window, "model/threshold", "-48")
    assert window.document.find("L4.exc")[2]["model"] == {"name": "lif", "threshold": -48}
    assert not box(window, "model/threshold").property("faded") and window.document.check()[0] == []
    tap(window, "reset model/threshold")
    assert window.document.find("L4.exc")[2]["model"] == {"name": "lif"}


def test_wrong_values(window, folder):
    window.open(folder / "pair.col.json")
    window.canvas.choose("w1")
    enter(window, "p", "1.5")
    assert box(window, "p").property("bad") and "at most 1" in box(window, "p").toolTip()
    window._check()
    assert "E10" in window.problems.item(0).text() and window.problem_title.text() == "Problems: 1"
    window.canvas.choose(None)
    window._go_to_problem(window.problems.item(0))
    assert window.canvas.selection == {"w1"}
    line = box(window, "p")
    line.setText("abc"), line.done()
    assert line.property("bad") and window.document.find("w1")[2]["p"] == 1.5


def test_spreads(window, folder):
    window.open(folder / "pair.col.json")
    window.canvas.choose("L5.pv")
    tap(window, "spread start_voltage")
    enter(window, "start_voltage/mean", "-62"), enter(window, "start_voltage/variance", "9")
    assert window.document.find("L5.pv")[2]["start_voltage"] == {"dist": "gaussian", "mean": -62, "variance": 9}
    tap(window, "spread start_voltage")
    assert window.document.find("L5.pv")[2]["start_voltage"] == -62


def test_editing_an_inherited_spread_copies_it_first(window, folder):
    window.open(folder / "pd14.col.json")
    window.canvas.choose("L4.exc")
    enter(window, "start_voltage/mean", "-60")
    assert window.document.find("L4.exc")[2]["start_voltage"] == {
        "dist": "gaussian", "mean": -60, "variance": 25, "source": "estimate"}


def test_your_own_neuron_model(window, folder):
    """Requirement 2.5."""
    window.open(folder / "pair.col.json")
    window.canvas.choose("L5.exc")
    pick(window, "model", "Your own")
    enter(window, "plugin name", "quadratic")
    enter(window, "add setting", "k")
    enter(window, "model/k", "0.7")
    enter(window, "add setting", "rest")
    tap(window, "spread model/rest")
    model = window.document.find("L5.exc")[2]["model"]
    assert model["name"] == "plugin:quadratic" and model["k"] == 0.7 and model["rest"]["dist"] == "gaussian"
    assert window.document.check()[0] == []


def test_methods_offered_fit_the_model(window, folder):
    window.open(folder / "pair.col.json")
    window.canvas.choose("L5.exc")
    options = lambda: [box(window, "solver", QComboBox).itemText(i) for i in range(box(window, "solver", QComboBox).count())]
    assert options() == ["auto", "exact", "exponential_euler", "rk2", "rk4", "implicit"]
    pick(window, "model", "izhikevich")
    assert options() == ["auto", "rk2", "rk4", "implicit"]


def test_several_at_once(window, folder):
    window.open(folder / "pd14.col.json")
    window.canvas.selection = {"L4.exc", "L5.exc", "L6.exc"}
    window.canvas.chosen.emit()
    assert box(window, "parts").placeholderText() == "mixed"
    enter(window, "parts", "4")
    assert [window.document.find(k)[2]["parts"] for k in ("L4.exc", "L5.exc", "L6.exc")] == [4, 4, 4]
    window.document.undo()
    assert "parts" not in (window.document.find("L5.exc")[2]) or window.document.find("L5.exc")[2]["parts"] == 2


def test_renaming_from_the_panel(window, folder):
    window.open(folder / "pair.col.json")
    window.canvas.choose("L5.exc")
    enter(window, "id", "big")
    assert window.canvas.selection == {"big"} and window.document.find("w1")[2]["from"] == "big"
    enter(window, "id", "L5.pv")
    assert window.document.find("big")[0] and box(window, "id").text() in ("big", "L5.pv")


def test_every_example_and_selection_opens_in_the_panel(window, folder):
    """Nothing in the examples, the broken ones included, can upset the panel."""
    from .conftest import ROOT
    for path in [*sorted(folder.glob("*.col.json")), *sorted((ROOT / "examples" / "broken").glob("E*.col.json"))]:
        if path.name[:3] in ("E01", "E02"):
            assert window.open(path) is None and window.told
            continue
        before = path.read_bytes()
        window.open(path)
        window.inspector.open_groups |= {"dendrite", "defaults", "defaults/population", "defaults/wire"}
        view = window.document.view
        for key in [None, *view.parts, *view.lines]:
            window.canvas.choose(None), window.canvas.choose(key)
            window.inspector.rebuild()
        window._check()
        if path.name.startswith("E"):
            assert window.problems.count(), path.name
        settle(window)
        window.save_all()
        assert path.read_bytes() == before


def test_long_text_has_room(window, folder):
    """Notes and labels wrap, grow, and open in a large window."""
    window.open(folder / "pd14.col.json")
    settle(window)
    notes = box(window, "notes", QPlainTextEdit)
    low = notes.height()
    assert low > 70 and notes.width() > 250 and notes.verticalScrollBar().maximum() == 0
    notes.setFocus()
    notes.setPlainText("one line\n" * 11)
    QApplication.processEvents()
    assert notes.height() > low and notes.verticalScrollBar().maximum() <= 1
    window.canvas.setFocus()
    settle(window)
    assert window.document.chip["notes"].count("one line") == 11
    dialog = box(window, "notes", QPlainTextEdit).enlarge("Notes")
    large = dialog.findChild(QPlainTextEdit, "large")
    assert large.toPlainText().count("one line") == 11 and dialog.width() >= 700
    large.setPlainText("short")
    dialog.accept()
    assert window.document.chip["notes"] == "short"


def test_layers_as_a_form(window, folder):
    window.open(folder / "pd14.col.json")
    window.inspector.open_groups |= {"layers", "layers/0", "layers/0/sublayers", "layers/0/sublayers/1"}
    window.inspector.rebuild()
    heads = [w.text() for w in window.inspector.widget().findChildren(QToolButton)]
    assert "L2/3   splits into L2 and L3" in heads and not window.inspector.widget().findChild(QPlainTextEdit, "layers")
    enter(window, "layers/0/sublayers/1/share", "5")
    assert window.document.chip["layers"][0]["sublayers"][1]["share"] == 5
    enter(window, "layers/0/sublayers/1/id", "deep")
    assert window.document.chip["layers"][0]["sublayers"][1]["id"] == "deep"
    pick(window, "layers/0/mode", "apart")
    assert window.document.view.band("deep") and window.document.check()[0] == []
    button = window.inspector.widget().findChild(QPushButton, "add layers")
    button.click()
    settle(window)
    assert window.document.chip["layers"][-1] == {"id": "layer1"} and window.document.view.band("layer1")
    tap(window, "remove layers/1")
    assert len(window.document.chip["layers"]) == 1 and window.document.check()[0] == []


def test_colours(window, folder):
    window.open(folder / "pd14.col.json")
    settle(window)
    c, theme = window.canvas, window.theme
    line = next(i.line for i in c.lines_of.values() if i.line.a == "L4.exc" and i.line.kind == "wire")
    minus = next(i.line for i in c.lines_of.values() if i.line.a == "L4.inh")
    assert c.color_of(line) == theme.color("excite") and c.color_of(minus) == theme.color("inhibit")
    window._set_colors("plain")
    assert c.color_of(line) == c.color_of(minus) == theme.color("wire")
    window._set_colors("part")
    assert c.color_of(line) == c.tints["L4.exc"] != c.color_of(minus)
    window._set_colors("layer")
    assert c.color_of(line) == c.color_of(minus) != c.tints["L5.exc"]
    c.choose("L4.exc")
    pick(window, "color", "Pink")
    assert window.document.state["colors"] == {"L4.exc": "pink"} and c.color_of(line) == c.tints["L4.exc"]
    c.choose(None), c.choose(line.key)
    pick(window, "color", "Green")
    assert c.color_of(line) != c.tints["L4.exc"]
    chip = window.document.chip
    window.save_all()
    assert read_canvas(window.document.path)["colors"] == {"L4.exc": "pink", line.id: "green"}
    assert read(window.document.path) == chip
    window.switch_theme(), c.grab()


def test_only_the_wires_of_what_is_selected(window, hand, folder):
    window.open(folder / "pd14.col.json")
    settle(window)
    c = window.canvas
    item = c.lines_of[next(k for k, v in window.document.view.lines.items() if v.a == "background.L6.inh")]
    (a, b), p = item.points[:2], c.part("L4.exc")
    spot = QPointF((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    assert c.line_at(spot)
    window.only.trigger()
    assert c.line_at(spot) is None
    before = c.grab().toImage()
    c.choose("L4.exc")
    assert c.grab().toImage() != before and p


def test_tidy_up_button(window, hand, folder):
    window.open(folder / "two-areas.col.json")
    settle(window)
    before = {k: (p.x, p.y) for k, p in window.document.view.parts.items()}
    window.document.move({"trn": (900, 700), "relay_first": (-300, 300)})
    window.actions_of["Tidy up"].trigger()
    assert {k: (p.x, p.y) for k, p in window.document.view.parts.items()} == before
    window.document.undo()
    assert window.document.view.parts["trn"].x == 900


# -- layers, boxes, tabs ---------------------------------------------------------------------------

def test_the_split_button(window, hand, folder):
    window.open(folder / "pd14.col.json")
    settle(window)
    window.canvas.grab()
    before = window.document.chip
    [(rect, layer, words)] = [b for b in window.canvas.buttons if b[1] == "L23"]
    assert words == "Split"
    QTest.mouseClick(window.canvas.viewport(), LEFT, NONE, rect.center().toPoint())
    assert window.document.view.band("L3") and window.document.check()[0] == []
    window.canvas.finish_routes()
    window.canvas.choose("L23.exc@L3")
    enter(window, "model/C", "300")
    assert window.document.find("L23.exc")[2]["sub"] == {"L3": {"model": {"name": "lif", "C": 300}}}
    window.canvas.grab()
    [(rect, _, words)] = [b for b in window.canvas.buttons if b[1] == "L23"]
    assert words == "Join"
    window.document.undo()
    QTest.mouseClick(window.canvas.viewport(), LEFT, NONE, rect.center().toPoint())
    assert window.document.chip == before
    window.split("L5", "L5a, L5b", "1:2")
    assert window.document.view.band("L5b") and window.document.check()[0] == []


def test_dividing_a_wire(window, folder):
    window.open(folder / "pd14.col.json")
    window.document.split("L23")
    key = next(k for k, line in window.document.view.lines.items() if line.kind == "wire" and "@" in k)
    assert window.canvas.can_divide(key)
    window.canvas.divide(key)
    assert not window.canvas.can_divide(key) and window.document.check()[0] == []


def test_boxes_open_copy_and_connect(window, hand, folder):
    window.open(folder / "two-areas.col.json")
    settle(window)
    c = window.canvas
    c.choose("area2")
    c.copy(), c.paste()
    assert "area22" in window.document.view.parts
    hand.drag((c.part("area22").x, c.part("area22").y - 60), (c.part("area22").x + 300, c.part("area22").y - 60))
    n = len(window.document.chip["wires"])
    hand.drag(hand.dot("area2", pin="l5_out"), (c.part("area22").x - 40, V.pin_spot(c.part("area22"), "lateral_in")[1]))
    wire = window.document.chip["wires"][n]
    assert (wire["from"], wire["to"]) == ("area2/l5_out", "area22/lateral_in") and "p" not in wire
    hand.drag(hand.dot("area22", pin="top_down_in"), (c.part("relay_first").x, c.part("relay_first").y))    # backwards
    assert window.document.chip["wires"][-1]["to"] == "area22/top_down_in"
    assert window.document.check()[0] == []
    part = c.part("area1")
    hand.double((part.x, part.y - 60))
    assert window.document.name == "pd14" and window.tabs.count() == 2
    window.open(folder / "two-areas.col.json"), window.open_box("area2")
    assert window.tabs.count() == 2


def test_editing_a_column_updates_its_boxes(window, folder):
    window.open(folder / "two-areas.col.json")
    window.open(folder / "pd14.col.json")
    window.document.rename("l5_out", "deep_out")
    window.save_all()
    window.tabs.setCurrentIndex(0)
    settle(window)
    assert "deep_out" in [p[0] for p in window.canvas.part("area1").pins]
    window._check()
    assert "l5_out" in window.problems.item(0).text()
    assert window.pages()[0].bar.isHidden() and window.pages()[1].bar.isHidden()


def test_a_box_whose_file_is_missing(window, folder):
    (folder / "pd14.col.json").unlink()
    window.open(folder / "two-areas.col.json")
    settle(window)
    assert window.canvas.part("area1").missing
    window._check()
    assert "E22" in window.problems.item(0).text()
    window.canvas.grab()


def test_pins_inside_a_column(window, hand, two):
    a, *_ = two
    c = window.canvas
    tag = c.part("sensory_in")
    hand.drag(hand.dot("sensory_in"), (c.part(a).x, c.part(a).y))
    hand.drag(hand.dot(a), (c.part("l5_out").x, c.part("l5_out").y))
    pins = {p["id"]: p for p in window.document.chip["pins"]}
    assert pins["sensory_in"]["lands"] == [{"on": a, "p": 0.1}] and pins["l5_out"]["from"] == a
    c.choose(f"sensory_in>{a}")
    enter(window, "p", "0.3")
    assert window.document.find("sensory_in")[2]["lands"][0]["p"] == 0.3 and tag


def test_a_cell_dropped_into_a_file_of_boxes(window, hand, folder):
    """Nothing else moves, and deleting it puts everything back as it was."""
    window.open(folder / "two-areas.col.json")
    settle(window)
    c = window.canvas
    parts, paths = dict(c.drawn), {k: i.points for k, i in c.lines_of.items()}
    key = hand.drop("sst", (0, next(b for b in window.document.bands_for("sst") if b.id == "L4").top + 50))
    settle(window)
    assert key == "L4.sst" and len(window.document.view.bands) == 6
    same = lambda: all((c.drawn[k].x, c.drawn[k].y) == (p.x, p.y) for k, p in parts.items()) and \
        all(c.lines_of[k].points == v for k, v in paths.items())
    assert same()
    hand.key(Qt.Key.Key_Delete)
    settle(window)
    assert same() and len(window.document.view.bands) == 1


# -- saving, checkpoints and the look ----------------------------------------------------------------

def test_saving_by_itself(window, folder):
    """Requirement 5.5."""
    window.open(folder / "pair.col.json")
    start = time.time()
    while time.time() - start < 2.5:            # keep changing it, so a restarting timer would never save
        window.canvas.document.set(("chip", "notes"), str(time.time()))
        QTest.qWait(50)
    assert float(read(folder / "pair.col.json")["notes"]) > start
    window.document.set(("chip", "notes"), "last")
    window.close_tab(0)
    assert read(folder / "pair.col.json")["notes"] == "last"


def test_changed_by_something_else(window, folder):
    """Requirement 5.6."""
    path = folder / "pair.col.json"
    window.open(path)
    window.document.set(("chip", "notes"), "mine")
    path.write_text(json.dumps(read(path) | {"notes": "theirs"}), "utf-8")
    window.save_all()
    page = window.page
    assert not page.bar.isHidden() and read(path)["notes"] == "theirs"
    page.theirs.click()
    assert window.document.chip["notes"] == "theirs" and page.bar.isHidden()
    [kept] = checkpoints.every(window.document)
    assert checkpoints.look(kept)["chip"]["notes"] == "mine"
    path.write_text(json.dumps(read(path) | {"notes": "again"}), "utf-8")
    window.look_outside()
    page.mine.click()
    assert read(path)["notes"] == "theirs" and len(checkpoints.every(window.document)) == 2


def test_checkpoint_buttons(window, folder):
    from workbench.window import Checkpoints
    window.open(folder / "pair.col.json")
    window.ask = lambda *a, **k: "Good one"
    window.make_checkpoint()
    window.document.delete(["L5.pv"])
    changed = window.document.state
    dialog = Checkpoints(window)
    old = dialog.preview()
    assert "L5.pv" in old.canvas.document.view.parts and window.document.state is changed
    old.canvas.show()
    QTest.mouseClick(old.canvas.viewport(), LEFT), QTest.keyClick(old.canvas, Qt.Key.Key_Delete)
    assert "L5.pv" in old.canvas.document.view.parts
    dialog.go_back()
    assert "L5.pv" in window.document.view.parts and len(checkpoints.every(window.document)) == 2
    window.document.undo()
    assert window.document.state is changed
    dialog = Checkpoints(window)
    dialog.list.setCurrentRow(1)
    window.ask = lambda *a, **k: "second"
    dialog.save_as()
    assert window.document.name == "second" and "L5.pv" in window.document.view.parts


def test_light_and_dark(window, app, tmp_path):
    """Requirement 8.8."""
    from PySide6.QtCore import QSettings
    from workbench.window import Window
    first = window.theme.name
    window.moon.click()
    assert window.theme.name != first
    again = Window(window.settings)
    assert again.theme.name == window.theme.name != first
    again.looker.stop()
    again.deleteLater()
    assert isinstance(window.settings, QSettings)


def test_opening_never_runs_code(window, folder, tmp_path, monkeypatch):
    """Requirement 5.4."""
    chip = read(folder / "pair.col.json")
    chip["populations"][0]["model"] = {"name": "plugin:danger", "k": 1}
    (folder / "bad.col.json").write_text(json.dumps(chip), "utf-8")
    for name in ("danger.py", "colfile.py", "workbench.py"):
        (folder / name).write_text(f"open(r'{tmp_path / 'ran'}', 'w')", "utf-8")
    monkeypatch.chdir(folder)
    window.open("bad.col.json")
    window.canvas.choose("L5.exc")
    settle(window)
    assert not (tmp_path / "ran").exists()


@pytest.mark.parametrize("seed, name", enumerate(["pair", "pd14", "two-areas", "split-layers", "learn-4-patterns", "blank"] * int(os.environ.get("MONKEYS", 2))))
def test_a_monkey_at_the_mouse(window, hand, folder, seed, name, monkeypatch):
    """Hundreds of random clicks, drags and keys. Nothing breaks, and undo still gives everything back."""
    monkeypatch.setattr("workbench.canvas.QMenu.exec", lambda *a: None)
    rnd = random.Random(seed)
    window.open(folder / f"{name}.col.json") if name != "blank" else window.make(str(folder / "blank.col.json"))
    window.ask_split = lambda layer: window.split(layer, f"{layer}a, {layer}b", "1, 2")
    settle(window)
    c, start = window.canvas, json.dumps(window.document.state)
    kinds = "pyramidal stellate pv sst vip inhibitory relay_first reticular background stimulator patterns recorder probe".split()

    def somewhere():
        parts = list(c.drawn.values())
        if parts and rnd.random() < 0.75:
            part = rnd.choice(parts)
            dots = c.dots(part)
            if dots and rnd.random() < 0.5:
                point = rnd.choice(dots)[0]
                return point.x(), point.y()
            return part.x + rnd.uniform(-20, 20), part.y + rnd.uniform(-45, 20)
        lines = [i for i in c.lines_of.values() if len(i.points) > 2]
        if lines and rnd.random() < 0.6:
            return rnd.choice(rnd.choice(lines).points[1:-1])
        point = c.scene_point(QPointF(rnd.uniform(0, 800), rnd.uniform(0, 650)))
        return point.x(), point.y()

    keys = [Qt.Key.Key_Delete, Qt.Key.Key_Escape, Qt.Key.Key_Backspace, Qt.Key.Key_F, Qt.Key.Key_0]
    for step in range(150):
        do = rnd.random()
        if do < 0.35:
            hand.drag(somewhere(), somewhere(), rnd.choice([NONE, NONE, SHIFT]), 3)
        elif do < 0.6:
            hand.click(somewhere(), rnd.choice([NONE, NONE, SHIFT]))
        elif do < 0.68:
            hand.double(somewhere())
            window.tabs.setCurrentIndex(0)
        elif do < 0.76:
            hand.drop(rnd.choice(kinds), somewhere())
        elif do < 0.82:
            hand.key(rnd.choice(keys))
        elif do < 0.87:
            hand.wheel(rnd.choice([120, -120, 240, 33]), somewhere())
        elif do < 0.9:
            window.dendrites.trigger()
        elif do < 0.93:
            c.copy(), c.paste()
        elif do < 0.96 and c.buttons:
            c.grab()
            c.split_or_join(rnd.choice(c.buttons)[1]) if c.buttons and not c.tool else None
        else:
            window.actions_of[rnd.choice(["Undo", "Undo", "Redo"])].trigger()
        if step % 10 == 0:
            settle(window), c.grab()
            assert not [str(p) for p in window.document.check()[0] if p.code in ("E03", "E07", "E08")]
            assert c.drawn.keys() == window.document.view.parts.keys() == c.items_of.keys()
            assert c.lines_of.keys() == window.document.view.lines.keys()
    c.cancel()
    window.save_all()
    assert read(window.document.path, allow_problems=True) == json.loads(json.dumps(without_probes(window.document.state)["chip"]))
    while window.document.done:
        window.document.undo()
    assert json.dumps(window.document.state) == start


def test_a_large_drawing(window, folder):
    """A thousand parts and thousands of wires open, zoom and take an edit."""
    chip = read(folder / "pd14.col.json")
    cells, wires = chip["populations"], [w for w in chip["wires"] if not w["from"].startswith("background")]
    chip |= {"devices": [], "pins": [], "populations": [], "wires": []}
    for i in range(125):
        chip["populations"] += [c | {"id": f"{c['id']}_{i}"} for c in cells]
        chip["wires"] += [w | {"id": f"{w['id']}_{i}", "from": f"{w['from']}_{i}", "to": f"{w['to']}_{i}"} for w in wires]
    (folder / "big.col.json").write_text(json.dumps(chip), "utf-8")
    start = time.time()
    window.open(folder / "big.col.json")
    QApplication.processEvents()
    opened = time.time() - start
    c = window.canvas
    start = time.time()
    c.fit(), c.grab()
    drawn = time.time() - start
    start = time.time()
    c.finish_routes()
    routed = time.time() - start
    start = time.time()
    c.place("pv", QPointF(0, 500))
    edited = time.time() - start
    print(f"\n{len(c.document.view.parts)} parts, {len(c.document.view.lines)} wires: opened in {opened:.2f} s, "
          f"drawn in {drawn:.2f} s, all routed in {routed:.1f} s, one more part in {edited:.2f} s")
    assert opened < 20 and edited < 10


def test_pictures(app, folder, tmp_path):
    """Every example draws to an image, light and dark, with something on it."""
    from workbench.document import Document
    from workbench.theme import DARK, LIGHT
    for name in ("pair", "pd14", "two-areas", "split-layers"):
        for theme in (LIGHT, DARK):
            canvas = Canvas(Document.open(folder / f"{name}.col.json"), theme)
            canvas.finish_routes()
            canvas.resize(1200, 760)
            canvas.show()
            canvas.fit()
            picture = canvas.grab().toImage()
            colors = {picture.pixel(x, y) for x in range(0, picture.width(), 3) for y in range(0, picture.height(), 3)}
            assert len(colors) > 8, (name, theme.name)
            canvas.document.watchers.clear()
            canvas.deleteLater()
    assert read_canvas(folder / "pair.col.json")["positions"] == {}

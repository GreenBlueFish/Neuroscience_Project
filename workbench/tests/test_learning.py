"""Learning in the real window, with a simulated mouse. Numbers are requirements of docs/stage-5.md."""

import os
import random
import shutil

import numpy as np
import pytest

pytest.importorskip("colengine", reason="the engine is not installed here")
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QCheckBox, QMenu, QMessageBox

from colfile import read
from workbench.cells import together
from workbench.document import Refused

from .test_running import rest, until
from .test_window import box, enter, hand, pick, settle  # noqa: F401


@pytest.fixture
def lesson(window, folder):
    window.open(folder / "learn-4-patterns.col.json")
    settle(window)
    window.canvas.choose("learns")
    settle(window)
    return window


def engine(window):
    return window.page.live.runner.net


def weights(window, wire="learns"):
    return engine(window)[wire].weight


# -- drawing it ------------------------------------------------------------------------

def test_a_network_that_learns_drawn_from_nothing(window, hand, folder):  # noqa: F811
    """Two groups, a wire, a rule and a Patterns part, all by hand."""
    window.make(str(folder / "mine.col.json"))
    settle(window)
    bands = {b.id: b for b in window.document.view.bands}
    a = hand.drop("stellate", (0, bands["L4"].top + 60))
    b = hand.drop("pyramidal", (300, bands["L23"].top + 60))
    p = hand.drop("patterns", (-200, bands["L4"].top + 60))
    settle(window)
    wire = window.canvas.join_up((a, ""), (b, "", "soma")) or next(iter(window.document.view.lines))
    wire = next(k for k, line in window.document.view.lines.items() if line.kind == "wire")
    window.document.connect(p, a)
    settle(window)
    line = next(v for v in window.document.view.lines.values() if v.kind == "play")
    assert (line.a, line.b) == (p, a) and window.document.find(p)[2]["on"] == a
    assert [q for q in window.document.check()[0]] == []
    window.document.connect(p, b)               # it has one group, so it moves to the other
    assert window.document.find(p)[2]["on"] == b and len(window.document.view.lines) == 2
    window.document.connect(p, a)
    with pytest.raises(Refused, match="cannot end there"):
        window.document.connect(p, window.document.add_device("background", -300, 0))

    window.canvas.choose(wire)
    enter(window, "weight/mean", "120") if window.document.find(wire)[2]["weight"]["dist"] else None
    pick(window, "learning", "stdp")
    rule = window.document.find(wire)[2]["learning"]
    assert rule["w_max"] == 240 and rule["spike_cost"] == 0.003 and rule["a_minus"] == 0.0105
    assert window.document.find(b)[2]["adaptive_threshold"] == {"step": 1, "tau": 5000}
    assert window.document.view.lines[wire].learning and window.runbar.learn.shown.isVisible()
    window.document.undo()                      # one step for both
    assert "learning" not in window.document.find(wire)[2] and "adaptive_threshold" not in window.document.find(b)[2]
    settle(window)
    window.runbar.refresh()
    assert not window.runbar.learn.shown.isVisible()
    window.document.redo(), settle(window)
    window.runbar.step(300), rest(window)
    assert not window.told and len(engine(window)[a].spikes[0]) > 20


def test_the_two_helpers_have_a_tick_box(lesson):
    w = lesson
    cost, threshold = (box(w, name, QCheckBox) for name in ("helper cost", "helper threshold"))
    assert cost.isChecked() and threshold.isChecked()
    cost.click(), settle(w)
    assert w.document.find("learns")[2]["learning"]["spike_cost"] == 0
    box(w, "helper threshold", QCheckBox).click(), settle(w)
    assert "adaptive_threshold" not in w.document.find("out")[2]
    box(w, "helper cost", QCheckBox).click(), box(w, "helper threshold", QCheckBox).click(), settle(w)
    assert w.document.find("learns")[2]["learning"]["spike_cost"] == 0.003
    assert w.document.find("out")[2]["adaptive_threshold"] == {"step": 1, "tau": 5000}
    w.canvas.choose(None), w.canvas.choose("out"), settle(w)
    pick(w, "adaptive_threshold", "none")
    assert w.document.find("out")[2]["adaptive_threshold"] == "none"


def test_settings_of_the_patterns_part(lesson):
    w = lesson
    w.canvas.choose("patterns"), settle(w)
    enter(w, "play/count", "3"), enter(w, "play/cells", "20")
    pick(w, "play/shared", "chance")
    play = w.document.find("patterns")[2]["play"]
    assert (play["count"], play["cells"], play["shared"]) == (3, 20, "chance")
    pick(w, "play/shared", "a number")
    assert w.document.find("patterns")[2]["play"]["shared"] == 0.5
    pick(w, "play", "in_order")
    assert w.document.find("patterns")[2]["play"] == {"kind": "in_order", "takes": 20, "mixed": False, "every": 100}
    w.runbar.step(150), rest(w)
    pick(w, "play", "together")
    w.runbar.step(150), rest(w)
    assert not w.told and w.page.live.run == 1 and w.runbar.live.time == 300     # it changed while running


# -- the switch, and changes during a run --------------------------------------------------

def test_the_learning_switch(lesson):
    w, bar = lesson, lesson.runbar
    bar.learn.click(), rest(w)
    assert bar.learn.text() == "Learning off" and not bar.learn.isChecked()
    bar.step(500), rest(w)
    before = weights(w)
    assert (before == engine(w)["learns"].first_weight.astype(np.float32)).all() or np.allclose(before, engine(w)["learns"].first_weight)
    bar.learn.click(), rest(w)
    bar.step(500), rest(w)
    assert bar.learn.text() == "Learning on" and (weights(w) != before).any()


def test_3_1_changing_the_rule_keeps_what_was_learned(lesson):
    w = lesson
    w.runbar.step(1000), rest(w)
    before = weights(w)
    enter(w, "learning/a_plus", "0.02"), rest(w)
    enter(w, "learning/fires_most", "0.9"), rest(w)
    assert (weights(w) == before).all() and w.runbar.live.time == 1000 and w.page.live.run == 1
    assert w.document.find("learns")[2]["learning"]["fires_most"] == 0.9


# -- watching weights ----------------------------------------------------------------------

def test_3_2_weights_over_time_in_the_chart(lesson, monkeypatch):
    w, menus = lesson, []

    class Menu(QMenu):
        def exec(self, *_):
            menus.append(self)
    monkeypatch.setattr("workbench.canvas.QMenu", Menu)
    from PySide6.QtGui import QContextMenuEvent
    a, b = max(zip(w.canvas.lines_of["learns"].points, w.canvas.lines_of["learns"].points[1:]),
               key=lambda p: abs(p[0][0] - p[1][0]) + abs(p[0][1] - p[1][1]))
    from PySide6.QtCore import QPointF
    pixel = w.canvas.viewportTransform().map(QPointF((a[0] + 3 * b[0]) / 4, (a[1] + 3 * b[1]) / 4)).toPoint()
    w.canvas.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Mouse, pixel, w.canvas.mapToGlobal(pixel)))
    next(x for x in menus[0].actions() if x.text() == "Watch its weights").trigger()
    rest(w)
    w.runbar.step(1500), rest(w)
    assert w.chart.rows[-1] == "learns" and "learns" in [name for name, *_ in w.chart.bands()]
    rows = w.page.live.runner.weights.rows["learns"]
    assert len(rows) == 16 and rows[-1][1] == pytest.approx(weights(w).mean())
    w.chart.span = 1500
    picture = w.chart.grab().toImage()
    top, high = next((top, high) for name, top, high in w.chart.bands() if name == "learns")
    accent = w.theme.color("accent")
    seen = [y for y in range(int(top), int(top + high)) if picture.pixelColor(400, y).rgb() == accent.rgb()]
    assert seen
    window = w.charts.open(["learns"])
    assert window.chart.rows == ["learns"] and window.windowTitle().startswith("learns")
    window.chart.grab()
    menu = w.charts.menu(w.chart, "learns")
    next(x for x in menu.actions() if x.text() == "Stop watching its weights").trigger()
    rest(w)
    assert "learns" not in w.chart.rows and not w.page.live.runner.weights.rows
    window.close()


def test_a_watched_wire_that_stops_learning_leaves_the_chart(lesson):
    w = lesson
    w.charts.watch_weights("learns"), rest(w)
    w.runbar.step(200), rest(w)
    assert "learns" in w.chart.rows
    pick(w, "learning", "none"), rest(w)
    w.runbar.step(200), rest(w)
    assert "learns" not in w.chart.rows
    w.chart.grab(), w.document.undo(), settle(w), rest(w)
    w.runbar.step(200), rest(w)
    assert "learns" in w.chart.rows and not w.told
    w.chart.grab()


def test_3_2_the_spread_and_3_8_the_line_about_firing(lesson):
    w = lesson
    view = w.inspector.learning
    assert "Press Run" in view.fires.text() and view.spread.seen is None
    w.runbar.step(1000), rest(w)
    rest(w)
    view = w.inspector.learning
    now, first, top = view.spread.seen
    assert top == 1600 and now.sum() == first.sum() == 1000 and "10 of the first 50" in view.fires.text()
    w.runbar.step(9000), rest(w), rest(w)
    view = w.inspector.learning
    assert "good for learning" in view.fires.text() and view.fires.property("verdict") == "good"
    assert f"{weights(w).mean():,.4g} pA" in view.mean.text()
    view.grab()
    enter(w, "learning/fires_least", "0.95"), rest(w), rest(w)
    assert w.inspector.learning.fires.property("verdict") == "little"
    w.canvas.choose(None), settle(w), rest(w)
    w.page.live.runner.wait()
    assert w.inspector.learning is None and w.page.live.runner.looked_at is None


def test_3_2_cell_by_cell(lesson):
    w = lesson
    w.open_cells("out")
    w.cells.choose("out", 4), w.cells.turn(True), rest(w), rest(w)
    w.cells.beside("inputs")
    who, count, weight, delay, first = w.cells.partners["inputs"]
    assert np.allclose(weight, first)
    w.runbar.set("slower", 0)
    w.runbar.toggle()
    until(w, lambda: w.cells.partners.get("inputs") and (w.cells.partners["inputs"][2] != w.cells.partners["inputs"][4]).sum() > 50)
    w.runbar.toggle(), rest(w)
    w.cells.dots.grab()
    now = weights(w)[engine(w)["learns"].pairs[:, 1] == 4]
    assert np.allclose(w.cells.partners["inputs"][4], engine(w)["learns"].first_weight[engine(w)["learns"].pairs[:, 1] == 4])
    assert len(now) == 100
    who, count, total, _, start = together(np.array([3, 1, 3]), np.array([10., 5., 30.]), np.array([1., 2., 3.]), np.array([1., 5., 2.]))
    assert start.tolist() == [5, 3] and total.tolist() == [5, 40]


# -- going back, saving and closing ------------------------------------------------------------

def test_3_3_looking_back_changes_no_weight(lesson):
    w, bar = lesson, lesson.runbar
    bar.step(3000), rest(w)
    before = weights(w)
    for moment in (2700, 100, 2999, 2200):
        bar.look_at(moment), rest(w)
        assert (weights(w) == before).all() and w.page.live.at == moment
    assert "latest weights" in bar.words.text()
    bar.look_at(50)
    assert "Run can only carry on from" in bar.words.text()
    bar.step(1), rest(w)
    assert w.page.live.time == 3001 and "from the present" in w.statusBar().currentMessage()
    before = weights(w)
    bar.look_at(2503), bar.step(1), rest(w)
    assert w.page.live.time == 2501 and np.abs(weights(w) - before).max() < 100 and not w.told
    assert np.array_equal(w.page.live.history.get("out", 0, 2500)[0], engine(w)["out"].spikes[0][engine(w)["out"].spikes[0] <= 2500])


def test_3_4_practice_never_changes_the_drawing(lesson, folder):
    w = lesson
    before = read(folder / "learn-4-patterns.col.json")
    w.runbar.step(2000), rest(w)
    w.save_all()
    assert read(folder / "learn-4-patterns.col.json") == before


def test_3_7_save_weights_and_start_from_them(lesson, folder):
    w, bar = lesson, lesson.runbar
    menu = bar.ask_start()
    assert [x.isEnabled() for x in menu.actions()] == [True, False]
    bar.step(2000), rest(w)
    learned = weights(w)
    bar.keep.click(), rest(w)
    file = folder / "learn-4-patterns.weights.npz"
    assert file.is_file() and file.name in w.statusBar().currentMessage()
    bar.start_over(), rest(w)
    bar.step(1), rest(w)
    assert not np.allclose(weights(w), learned) and w.page.live.time == 1
    menu = bar.ask_start()
    menu.actions()[1].trigger(), rest(w)
    assert w.page.live.time == 0 and np.allclose(weights(w), learned)
    bar.step(500), rest(w)
    again = weights(w)
    bar.repeat()
    until(w, lambda: w.page.live.time > 0 and not w.page.live.runner.repeating)
    bar.toggle(), rest(w)
    assert "cannot be exactly" not in w.statusBar().currentMessage()
    w.canvas.choose("out"), settle(w)
    enter(w, "cells", "12"), rest(w)
    menu = bar.ask_start()
    menu.actions()[1].trigger(), rest(w)
    assert "do not fit any more" in w.statusBar().currentMessage() and not w.told and len(again) == 1000


def test_closing_asks_about_learned_weights(lesson, folder, monkeypatch):
    w, asked, answers = lesson, [], QMessageBox.StandardButton
    reply = [answers.Cancel]
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or reply[0])
    w.runbar.step(500), rest(w)
    w.close_tab(0)
    assert len(asked) == 1 and w.tabs.count() == 1
    reply[0] = answers.Save
    w.close_tab(0)
    assert len(asked) == 2 and not w.tabs.count() and (folder / "learn-4-patterns.weights.npz").is_file()
    w.open(folder / "learn-4-patterns.col.json"), settle(w)
    w.runbar.learn.click(), w.runbar.step(500), rest(w)          # nothing was learned
    w.close_tab(0)
    assert len(asked) == 2 and not w.tabs.count()


def test_3_5_a_run_that_went_on_from_the_past_says_so(lesson):
    w, bar = lesson, lesson.runbar
    bar.step(1500), rest(w)
    bar.look_at(1200), bar.step(100), rest(w)
    bar.repeat()
    assert "cannot be exactly the same" in w.statusBar().currentMessage()
    rest(w), bar.toggle() if w.page.live.runner.playing else None, rest(w)
    assert not w.told


def test_learning_inside_a_column_drawn_as_a_box(window, folder):
    """The switch is there, and looking inside gives the same settings and the same rows."""
    import json
    chip = read(folder / "pd14.col.json")
    next(x for x in chip["wires"] if x["id"] == "L4.exc-to-L23.exc")["learning"] = {
        "rule": "stdp", "a_plus": 0.01, "a_minus": 0.01, "tau_plus": 20, "tau_minus": 20, "w_max": 400}
    (folder / "pd14.col.json").write_text(json.dumps(chip | {"n": 500}))
    outer = read(folder / "two-areas.col.json")
    for c in outer["chips"]:
        c["n"] = 500
    (folder / "two-areas.col.json").write_text(json.dumps(outer))
    window.open(folder / "two-areas.col.json"), settle(window)
    window.runbar.step(150), rest(window)
    assert window.runbar.learn.shown.isVisible()
    window.open_box("area1"), settle(window)
    window.charts.watch_weights("area1/L4.exc-to-L23.exc"), rest(window)
    window.canvas.choose("L4.exc-to-L23.exc"), settle(window), rest(window), rest(window)
    assert window.inspector.learning.wire == "area1/L4.exc-to-L23.exc" and window.inspector.learning.spread.seen
    window.runbar.step(200), rest(window)
    assert "area1/L4.exc-to-L23.exc" in window.chart.rows and "area2/L4.exc-to-L23.exc" not in window.chart.rows
    assert not window.told and window.page.home


# -- random use ---------------------------------------------------------------------------------

@pytest.mark.parametrize("seed", range(2 * int(os.environ.get("MONKEYS", 2))))
def test_a_monkey_while_it_learns(window, folder, seed, monkeypatch):
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    monkeypatch.setattr(QMenu, "popup", lambda *a: None)
    rnd = random.Random(seed)
    names = ["learn-2-together", "learn-3-order", "learn-4-patterns"]
    window.open(folder / f"{rnd.choice(names)}.col.json"), settle(window)
    bar, doc = window.runbar, window.document

    def edit(path, value):
        try:
            doc.set(path, value)
        except Refused:
            pass
    learns = next(i for i, x in enumerate(doc.chip["wires"]) if x["id"] == "learns")
    for _ in range(70):
        do = rnd.randrange(16)
        live = window.page.live
        if do < 3:
            bar.step(rnd.choice([1, 30, 400]))
        elif do == 3:
            bar.set("slower", rnd.choice([0, 1])), bar.toggle()
        elif do == 4 and live:
            bar.look_at(rnd.uniform(0, live.time))
        elif do == 5:
            bar.learn.click()
        elif do == 6:
            bar.start_over(rnd.random() < 0.5 and doc.weights_file.is_file())
        elif do == 7:
            bar.save_weights()
        elif do == 8:
            window.canvas.choose(rnd.choice([None, "learns", "out", "inputs"]))
        elif do == 9:
            window.charts.watch_weights("learns", rnd.random() < 0.7)
        elif do == 10:
            edit(("chip", "wires", learns, "learning"), rnd.choice(["none", {
                "rule": "stdp", "a_plus": 0.02, "a_minus": 0.02, "tau_plus": 10, "tau_minus": 30, "w_max": 900,
                "spike_cost": 0.001}]))
        elif do == 11:
            edit(("chip", "wires", learns, rnd.choice(["weight", "delay"])), rnd.choice([1, 5, 400]))
        elif do == 12:
            edit(("chip", "wires", learns, "short_term"), rnd.choice(["none", {
                "rule": "depress_facilitate", "U": 0.4, "tau_recover": 200, "tau_facilitate": 50}]))
        elif do == 13:
            edit(("chip", "populations", 1, "cells"), rnd.choice([1, 7, 10]))
        elif do == 14:
            (window.document.undo if rnd.random() < 0.6 else window.document.redo)()
        elif live:
            window.open_cells("out"), window.cells.choose("out", 0), window.cells.turn(rnd.random() < 0.8)
        QApplication.processEvents()
        if rnd.random() < 0.3:
            window.chart.grab(), window.inspector.grab(), window.cells.grab()
        if window.page.live and window.page.live.runner.net and rnd.random() < 0.3:
            if window.page.live.runner.playing:
                bar.toggle()
            rest(window)
            net = engine(window)
            if net:
                w = net["learns"].weight
                assert w.min() >= 0 and np.isfinite(w).all()
    if window.page.live:
        window.page.live.runner.pause(), rest(window)
    assert not window.told, window.told
    shutil.rmtree(folder / "nothing", ignore_errors=True), QPoint()

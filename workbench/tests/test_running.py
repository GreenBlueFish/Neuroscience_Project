"""Running a column in the real window. Numbers are requirements of docs/stage-4.md."""

import json
import random
import time

import numpy as np
import pytest

pytest.importorskip("colengine", reason="the engine is not installed here")
from colengine import Engine
from colfile import flatten, read, read_canvas
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDoubleSpinBox, QToolButton
from workbench import checkpoints
from workbench.activity import WATCH
from workbench.runbar import PulseSettings, RunSettings, read_speed, speed_words
from workbench.spikes import grid, ticks

from .test_window import Hand, hand, settle, tap  # noqa: F401

LEFT, NONE = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier


def small(folder, name="pd14", n=500, **more):
    path = folder / f"{name}.col.json"
    chip = read(path) | ({"n": n} if name == "pd14" else {}) | more
    path.write_text(json.dumps(chip))
    return path


def until(window, when, seconds=30):
    end = time.time() + seconds
    while not when():
        assert time.time() < end, "it never happened"
        QApplication.processEvents()
        time.sleep(0.001)


def rest(window):
    """Until every job is done and the window has shown it."""
    window.runbar.live.runner.wait()
    window.runbar.tick()
    settle(window)


@pytest.fixture
def running(window, folder):
    window.open(small(folder))
    settle(window)
    return window


def agree(window, ms=None):
    """The window has exactly the spikes that the engine gives alone."""
    live, document = window.page.live, window.document
    alone = Engine(flatten(document.path, document.chip))
    alone.run(live.time)
    total = 0
    for group, (times, cells) in alone.spikes.items():
        mine = live.history.get(group, 0, live.time)
        assert np.array_equal(mine[0], times) and np.array_equal(mine[1], cells), group
        total += len(times)
    return total


def test_1_1_the_keys_and_buttons(running, hand):
    w, bar = running, running.runbar
    assert bar.run.text() == "Run" and w.page.live is None and not bar.over.isEnabled()
    hand.key(Qt.Key.Key_Right)
    rest(w)
    assert bar.clock.text() == "0.1 ms" and w.panel_shown("spikes")
    hand.key(Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
    rest(w)
    assert bar.clock.text() == "1.1 ms"
    bar.set("slower", 5)
    hand.key(Qt.Key.Key_Space)
    until(w, lambda: w.page.live.time > 20)
    assert bar.run.text() == "Pause" and w.canvas.live and max(w.canvas.glow.values()) > 0
    hand.key(Qt.Key.Key_Space)
    rest(w)
    assert bar.run.text() == "Run" and agree(w) > 50
    hand.key(Qt.Key.Key_Home)
    rest(w)
    assert bar.clock.text() == "0.0 ms" and not w.canvas.live and not w.canvas.glow
    bar.run.click()
    until(w, lambda: w.page.live.time > 5)
    bar.run.click()
    rest(w)
    agree(w)


def test_pausing_between_two_steps_changes_the_button(running):
    w, bar = running, running.runbar
    bar.set("slower", 1e6)              # the next step is 100 seconds away
    bar.run.click()
    until(w, lambda: bar.run.text() == "Pause" and not w.page.live.runner._jobs)
    w.page.live.runner.wait(), bar.tick()
    bar.run.click()
    rest(w)
    assert bar.run.text() == "Run"


def test_space_still_moves_the_view(running, hand):
    c = running.canvas
    QTest.keyPress(c, Qt.Key.Key_Space)
    hand.drag((0, 0), (60, 40))
    QTest.keyRelease(c, Qt.Key.Key_Space)
    assert running.page.live is None


def test_keys_typed_in_a_box_do_not_run(running):
    line = running.runbar.speed
    line.setFocus(), line.selectAll()
    QTest.keyClicks(line, "p 50")
    QTest.keyClick(line, Qt.Key.Key_Home), QTest.keyClick(line, Qt.Key.Key_Right)
    assert running.page.live is None
    QTest.keyClick(line, Qt.Key.Key_Return)
    assert running.runbar.get("slower") == 50 and line.text() == "50\u00d7 slower"


def test_1_5_a_problem_is_shown_instead(running):
    running.document.set(("chip", "populations", 0, "kind"), "octopus")
    running.runbar.run.click()
    assert running.page.live is None and running.panel_shown("problems")
    assert "cannot run yet" in running.statusBar().currentMessage()


def test_1_8_speeds():
    for text, value in (("100", 100), ("1,000 times slower", 1000), ("real life", 1), ("2x faster", 0.5), ("fast", 0),
                        ("As fast as possible", 0), ("0.5", 0.5), ("", None), ("slow", None), ("0", None), ("-", None)):
        assert read_speed(text) == value, text
    for value in (0, 1, 0.5, 2, 37, 100, 1000, 123456):
        assert read_speed(speed_words(value)) == pytest.approx(value), speed_words(value)


def test_the_slider(running):
    bar = running.runbar
    seen = []
    for at in (0, 100, 200, 300, 400, 420):
        bar.slider.setValue(at)
        seen.append(bar.get("slower"))
        assert abs(bar.slider.value() - at) <= 1
    assert seen == [10000, 1000, 100, 10, 1, 0]


def test_1_9_the_longer_step(running, monkeypatch):
    monkeypatch.setattr(running, "ask", lambda *a: "2.34")
    running.runbar.ask_long()
    assert running.runbar.get("long_step") == 2.3 and running.runbar.long.text() == "Step 2.3 ms"
    running.runbar.long.click()
    rest(running)
    assert running.page.live.time == 2.3


def test_2_a_change_while_it_runs(running, hand):
    w, d = running, running.document
    w.runbar.set("slower", 5)
    w.runbar.run.click()
    until(w, lambda: w.page.live.time > 10)
    run = w.page.live.runner.run
    _, i, _ = d.find("L4.exc-to-L23.exc")
    d.set(("chip", "wires", i, "weight"), 300)
    d.move({"L4.exc": (90, w.canvas.part("L4.exc").y + 5)})
    until(w, lambda: w.page.live.runner.net and w.page.live.runner.net["L4.exc-to-L23.exc"].weight[0] == 300)
    assert w.page.live.runner.run == run and w.page.live.runner.playing
    d.undo(), d.undo()
    until(w, lambda: w.page.live.runner.net["L4.exc-to-L23.exc"].weight[0] != 300)
    d.set(("chip", "wires", i, "p"), 0.2)
    until(w, lambda: w.page.live.runner.run > run)
    until(w, lambda: "chance of connecting" in w.statusBar().currentMessage())
    until(w, lambda: w.page.live.time > 3)
    assert w.page.live.runner.playing and "chance of connecting" in w.statusBar().currentMessage()
    d.delete(["L6.inh"])
    until(w, lambda: "L6.inh" not in (w.page.live.places.parts if w.page.live.places else {"L6.inh": 0}))
    w.runbar.run.click()
    rest(w)
    agree(w)


def test_2_5_a_pulse_from_the_canvas(running, hand):
    w = running
    w.document.set(("chip", "devices"), []), w.document.set(("chip", "wires"), [])
    hand.key(Qt.Key.Key_P)
    assert "Select a group" in w.statusBar().currentMessage()
    part = w.canvas.part("L4.exc")
    hand.click((part.x, part.y))
    hand.key(Qt.Key.Key_P)
    w.runbar.step(20)
    rest(w)
    n = w.page.live.places.groups["L4.exc"]
    times, cells = w.page.live.history.get("L4.exc", 0, 99)
    assert len(times) == 4 * n and sorted(set(times)) == [0.2, 3.2, 6.2, 9.2]
    assert w.chart.marked == {"L4.exc"} and len(w.chart.rows) == 8
    w.runbar.set("pulse_group", "L5.pv"), w.runbar.set("pulse_group", "L5.exc")
    w.runbar.set("pulse_spikes", 1), w.runbar.set("pulse_share", 50)
    w.runbar.kick.click()
    w.runbar.step(1)
    rest(w)
    assert len(w.page.live.history.get("L5.exc", 0, 99)[0]) == round(w.page.live.places.groups["L5.exc"] / 2)
    assert w.canvas.glow["L5.exc"] == 1 and w.canvas.glow["L6.exc"] == 0


def test_3_5_the_glow_follows_its_settings(running):
    w, bar = running, running.runbar
    bar.set("full", 100)
    bar.step(60)
    rest(w)
    before = dict(w.canvas.glow)
    bar.set("curve", "straight")
    settle(w), bar.tick()
    after = w.canvas.glow
    key = max(before, key=lambda k: before[k] if before[k] < 1 else 0)
    assert after[key] == pytest.approx(before[key] ** 2, rel=0.3)
    bar.set("fade", 50)
    settle(w), bar.tick()
    assert w.canvas.glow[key] > after[key] and w.page.live.time == 60


def test_1_10_running_without_drawing(running):
    w, bar = running, running.runbar
    bar.set("no_drawing", True)
    bar.run.click()
    until(w, lambda: w.page.live and w.page.live.time > 200)
    assert not any(w.canvas.glow.values())
    bar.run.click()
    rest(w)
    assert any(w.canvas.glow.values()) and agree(w) > 300


def test_6_7_saving_off_drops_old_spikes(running):
    w, bar = running, running.runbar
    bar.set("save", False), bar.set("keep_spikes", 30)
    bar.step(450)
    rest(w)
    live = w.page.live
    assert live.kept_from >= 350 and len(live.runner.net._states) == 1
    assert live.history.get("L4.exc", 0, live.kept_from - 200)[0].size == 0


def test_1_12_tabs(window, folder):
    small(folder)
    one = window.open(folder / "pd14.col.json")
    window.runbar.set("slower", 10)
    window.runbar.run.click()
    until(window, lambda: one.live.time > 3)
    two = window.open(folder / "split-layers.col.json")
    one.live.runner.wait()
    was = one.live.runner.time
    assert not one.live.runner.playing and two.live is None and window.runbar.run.text() == "Run"
    window.runbar.step(1)
    rest(window)
    assert window.runbar.clock.text() == "1.0 ms" and one.live.runner.time == was
    window.tabs.setCurrentWidget(one)
    rest(window)
    assert window.runbar.clock.text() == f"{was:.1f} ms" and window.chart.live is one.live
    runner = one.live.runner
    window.close_tab(window.tabs.indexOf(one))
    runner._thread.join(5)
    assert not runner._thread.is_alive()


def test_boxes_glow_by_layer(window, folder):
    window.open(folder / "two-areas.col.json")
    window.runbar.step(120)
    rest(window)
    assert set(window.canvas.lights) == {"area1", "area2"} and list(window.canvas.lights["area1"]) == ["L23", "L4", "L5", "L6"]
    assert any(window.canvas.lights["area1"].values()) and "relay_first" in window.canvas.glow
    window.canvas.choose("area2")
    settle(window)
    assert len(window.chart.marked) == 8 and all(p.startswith("area2/") for p in window.chart.marked)
    window.canvas.choose(None)
    assert not window.chart.marked and window.chart.rows == window.page.live.places.order


# -- calm ------------------------------------------------------------------------------------

def test_7_the_calm_switch(window, folder):
    window.open(folder / "two-areas.col.json")
    bar, d = window.runbar, window.document
    settle(window), bar.refresh()
    before = d.chip
    assert bar.calm.text() == "Calm off" and not bar.calm.isChecked() and "firing too much" in bar.calm.toolTip()
    bar.step(5), rest(window)
    bar.calm.click()
    rest(window)
    assert bar.calm.text() == "Calm on" and window.canvas.calmed == {"area1", "area2"}
    assert window.page.live.time == 0
    assert all(d.calm_columns().values())
    d.set(("chip", "chips", 0, "calm"), False)
    settle(window)
    assert bar.calm.text() == "Calm on in some columns" and window.canvas.calmed == {"area2"}
    bar.calm.click()
    assert bar.calm.text() == "Calm on"
    bar.calm.click()
    settle(window)
    assert bar.calm.text() == "Calm off" and d.chip == before
    path = folder / "pd14.col.json"
    path.write_text(json.dumps(read(path) | {"calm": True}))        # the column's own file says so
    d.refresh(), bar.refresh()
    assert bar.calm.text() == "Calm on"
    bar.calm.click()
    assert bar.calm.text() == "Calm off" and d.chip["chips"][0]["calm"] is False


# -- settings ----------------------------------------------------------------------------------

def test_8_every_setting_is_kept(running, folder):
    w, bar = running, running.runbar
    other = {"slower": 7, "long_step": 5, "pulse_spikes": 2, "pulse_every": 4.5, "pulse_share": 40, "pulse_group": "L4.exc",
             "full": 10, "fade": 8, "curve": "straight", "rates": 20, "save": False, "save_every": 5, "keep": 40,
             "keep_spikes": 0, "no_drawing": True}
    assert set(other) == set(WATCH)
    steps = len(w.document.done)
    for name, value in other.items():
        bar.set(name, value)
    assert len(w.document.done) == steps                # none of it is a step to undo
    point = checkpoints.make(w.document, "x")
    w.save_all()
    assert read_canvas(w.document.path)["watch"] == other
    path = w.document.path
    w.close_tab(0)
    w.open(path)
    assert all(bar.get(name) == value for name, value in other.items())
    for name in other:
        bar.set(name, WATCH[name])
    assert w.document.state["watch"] == {}
    w.document.set(("chip", "label"), "x")
    bar.set("fade", 9)
    w.document.undo()
    assert bar.get("fade") == 9                         # undoing an edit leaves it
    checkpoints.go_back(w.document, point)
    assert all(bar.get(name) == value for name, value in other.items())
    w.document.undo()
    assert bar.get("fade") == 9


def test_8_4_use_for_new_drawings(running, folder):
    running.runbar.set("slower", 20)
    dialog = RunSettings(running.runbar)
    dialog.use_for_new()
    running.make(str(folder / "fresh.col.json"))
    assert running.runbar.get("slower") == 20
    running.open(folder / "pair.col.json")
    assert running.runbar.get("slower") == 100


def test_the_settings_windows(running):
    dialog = RunSettings(running.runbar)
    field = dialog.findChild(QDoubleSpinBox, "fade")
    field.setValue(12)
    assert running.runbar.get("fade") == 12 and "MB" in dialog.memory.text()
    dialog.findChild(QToolButton, "reset fade").click()
    assert running.runbar.get("fade") == 5 and field.value() == 5
    pulse = PulseSettings(running.runbar)
    assert pulse.fields["pulse_group"][0].count() == 9


# -- the chart ------------------------------------------------------------------------------------

def test_4_1_every_spike_is_a_dot():
    rng = np.random.default_rng(3)
    times, cells = np.sort(rng.random(4000) * 200), rng.integers(0, 100, 4000)
    counts = grid(times, cells / 100, 0, 200, 900, 50, (1, 1))
    assert counts.sum() == 4000 and counts.shape == (50, 900)
    assert grid(np.array([0.0, 200.0]), np.array([0.0, 0.999]), 0, 200, 900, 50, (2, 3)).sum() == 6 + 1
    assert ticks(0, 200, 10) == [0, 20, 40, 60, 80, 100, 120, 140, 160, 180, 200]
    assert ticks(3.2, 3.9, 8) == [3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 3.9]


def test_the_chart_zooms_follows_and_shows_rates(running):
    w, chart = running, running.chart
    w.runbar.step(300)
    rest(w)
    assert chart.range() == (100, 300)
    spot = QPointF(chart.width() / 2, 30)
    for _ in range(3):
        chart.wheelEvent(QWheelEvent(spot, spot, QPoint(), QPoint(0, 120), Qt.MouseButton.NoButton, NONE,
                                     Qt.ScrollPhase.NoScrollPhase, False))
    assert chart.range()[1] == 300 and chart.span == pytest.approx(200 * 0.85 ** 3)
    QTest.mousePress(chart, LEFT, NONE, QPoint(300, 40))
    QTest.mouseMove(chart, QPoint(400, 40)), QTest.mouseRelease(chart, LEFT, NONE, QPoint(400, 40))
    if chart.end is None:                                   # a window that is not in front may not see the move
        chart.end = 280
        chart.moved.emit()
    assert chart.range()[1] < 300 and not w.follow.isHidden()
    w.follow.click()
    assert chart.end is None and w.follow.isHidden()
    w.rates.click()
    assert chart.rates
    chart.grab()
    live = w.page.live
    size = live.places.groups["L4.exc"]
    starts, rates = chart.rate("L4.exc", 0, size, 0, 300)
    times = live.history.get("L4.exc", 0, 300)[0]
    assert starts.tolist() == list(range(0, 300, 10))
    assert rates.sum() * size / 100 == pytest.approx(len(times))
    assert rates[3] * size / 100 == pytest.approx(((times > 30) & (times <= 40)).sum())
    theirs = live.runner.net["L4.exc"].rate(10)[1]
    assert np.allclose(rates, theirs)


def test_a_recorder_picks_what_the_chart_shows(running):
    running.document.add_device("recorder", 700, 100)
    _, i, _ = running.document.find("recorder")
    if i < 0:
        i = next(j for j, d in enumerate(running.document.chip["devices"]) if d["kind"] == "recorder")
    running.document.set(("chip", "devices", i, "on"), ["L5.exc", "L4.exc"])
    running.runbar.step(1)
    rest(running)
    assert running.chart.rows == ["L4.exc", "L5.exc"]


# -- everything at once ---------------------------------------------------------------------------

@pytest.mark.parametrize("seed", range(3))
def test_random_running(window, folder, hand, seed):
    small(folder)
    window.open(folder / "pd14.col.json"), window.open(folder / "two-areas.col.json")
    rng, bar = random.Random(seed), window.runbar
    bar.set("slower", 3)

    def edit():
        d = window.document
        i = rng.randrange(len(d.chip["wires"]))
        d.set(("chip", "wires", i, "weight"), rng.choice([20, 50, 90]))

    def select():
        window.canvas.choose(rng.choice([None, *window.document.view.parts]))
    jobs = [bar.toggle, bar.toggle, lambda: bar.step(0), lambda: bar.step(2), bar.start_over, bar.pulse, edit, select,
            window.document.undo, bar.flip_calm, lambda: window.tabs.setCurrentIndex(rng.randrange(2)),
            lambda: bar.set("slower", rng.choice([0, 1, 50])), lambda: bar.set("save", rng.random() < 0.5),
            lambda: window.chart.show_rates(rng.random() < 0.5), lambda: window.chart.grab(), lambda: bar.set("fade", 3),
            lambda: window.show_panel(rng.choice(["problems", "spikes"]), rng.random() < 0.7)]
    for _ in range(150):
        rng.choice(jobs)()
        for _ in range(rng.randrange(4)):
            QApplication.processEvents()
            time.sleep(0.002)
    for page in window.pages():
        if page.live:
            page.live.runner.pause()
            page.live.runner.wait()
    assert not window.told, window.told


def test_only_the_window_frees_memory(running):
    """Qt parts must never be deleted by the thread of a run."""
    import gc
    import threading
    where, old = set(), gc.get_threshold()

    def note(phase, info):
        where.add(threading.current_thread().name)
    gc.callbacks.append(note)
    gc.set_threshold(20, 2, 2)
    try:
        assert not gc.isenabled()
        running.runbar.set("slower", 0)
        running.runbar.toggle()
        until(running, lambda: running.page.live.time > 300)
        for _ in range(3000):
            [[] for _ in range(3)]
        running._sweep()
        rest(running)
    finally:
        gc.callbacks.remove(note)
        gc.set_threshold(*old)
    assert where <= {"MainThread"}

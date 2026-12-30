"""Looking back in time, single cells, voltages, repeating and exporting, in the real window."""

import csv
import json
import os
import random

import numpy as np
import pytest

pytest.importorskip("colengine", reason="the engine is not installed here")
from colengine import Engine
from colfile import flatten, read
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit
from workbench import checkpoints
from workbench.cells import layout, together
from workbench.document import Document
from workbench.export import voltages
from workbench.runbar import ExportSettings
from workbench.spikes import FOOT

from .test_running import agree, rest, running, small, until  # noqa: F401
from .test_window import NONE, Hand, hand, settle  # noqa: F401

LEFT = Qt.MouseButton.LeftButton


def press(widget, x, y):
    QTest.mouseClick(widget, LEFT, NONE, QPoint(round(x), round(y)))


def spikes(live):
    return {g: tuple(x.copy() for x in live.history.get(g, 0, live.time)) for g in live.places.groups}


def equal(a, b):
    assert a.keys() == b.keys() and sum(len(t) for t, _ in a.values()) > 20
    assert all(np.array_equal(a[g][0], b[g][0]) and np.array_equal(a[g][1], b[g][1]) for g in a)


# -- going back ----------------------------------------------------------------------------------

def test_6_1_the_marker_shows_an_earlier_moment(running):
    w, bar = running, running.runbar
    bar.set("full", 100)
    bar.step(150), rest(w)
    live, now = w.page.live, dict(w.canvas.glow)
    drawing, before = w.document.chip, spikes(live)
    w.chart.held = None
    x = w.chart._x(80)
    QTest.mousePress(w.chart, LEFT, NONE, QPoint(round(x), w.chart.height() - FOOT // 2))
    assert live.moment == pytest.approx(80, abs=0.5) and w.chart.held == "marker"
    QTest.mouseRelease(w.chart, LEFT, NONE, QPoint(round(x), w.chart.height() - FOOT // 2))
    bar.look_at(80)
    assert w.canvas.glow != now and "80.0 of 150.0 ms" == bar.clock.text() and "Looking back" in bar.words.text()
    sizes = live.glow.sizes
    times = live.history.get("L4.exc", 0, 80)[0]
    assert live.glow.level["L4.exc"] == pytest.approx(np.exp((times - 80) / 5).sum() / sizes["L4.exc"], rel=1e-6)
    w.chart.grab()
    bar.look_at(999)
    times = live.history.get("L4.exc", 0, 150)[0]
    assert live.moment is None
    assert live.glow.level["L4.exc"] == pytest.approx(np.exp((times - 150) / 5).sum() / sizes["L4.exc"], rel=1e-6)
    equal(spikes(live), before)
    assert w.document.chip is drawing and live.runner.time == 150


def test_6_2_running_on_from_there(running):
    w, bar = running, running.runbar
    bar.step(120), rest(w)
    before = spikes(w.page.live)
    for moment in (90.3, 40, 0, 119.9):
        bar.look_at(moment)
        bar.step(120 - moment), rest(w)
        assert w.page.live.time == 120 and w.page.live.moment is None
        equal(spikes(w.page.live), before)
    assert agree(w) > 100


def test_going_back_before_a_pulse_and_changing_a_weight(running):
    w, bar, d = running, running.runbar, running.document
    w.canvas.choose("L4.exc")
    bar.step(30), bar.pulse(), bar.step(20), rest(w)
    assert len(d.state["run"]["events"]) == 1
    bar.look_at(29)
    _, i, _ = d.find("L4.exc-to-L23.exc")
    d.set(("chip", "wires", i, "weight"), 5)
    rest(w)
    assert w.page.live.moment == 29                         # an edit does not end the look back
    bar.step(20), rest(w)
    assert d.chip["wires"][i]["weight"] == 5                # and 6.3: going back leaves the drawing alone
    [event] = d.state["run"]["events"]
    assert event == {"at": 29, "change": [[["wires", i, "weight"], 5]]}
    alone = Engine(flatten(d.path, read(d.path) | {"wires": w.document.done[0][1]["chip"]["wires"]}))
    alone.run(29)
    assert alone.update(flatten(d.path, d.chip)) is None
    alone.run(20)
    equal(spikes(w.page.live), {g: pair for g, pair in alone.spikes.items()})


def test_looking_back_with_saving_off(running):
    w, bar = running, running.runbar
    bar.set("save", False), bar.set("keep_spikes", 50)
    bar.step(330), rest(w)
    live = w.page.live
    before = {g: live.history.get(g, live.kept_from, 330) for g in live.places.groups}
    bar.look_at(5)
    assert live.moment == live.kept_from > 200
    bar.step(330 - live.moment), rest(w)
    for g, (times, cells) in before.items():
        got = live.history.get(g, live.kept_from, 330)
        assert np.array_equal(got[0], times) and np.array_equal(got[1], cells)


# -- repeating -------------------------------------------------------------------------------------

def play_until(w, ms):
    w.page.live.runner.wait()
    w.runbar.set("slower", 0)
    until(w, lambda: w.page.live.runner.time >= ms or w.told)
    w.page.live.runner.pause()
    rest(w)


def test_8_repeating_a_run(running, folder):
    w, bar, d = running, running.runbar, running.document
    original = d.chip
    bar.step(10)
    w.canvas.choose("L4.exc")
    bar.pulse(), bar.step(7), rest(w)
    _, i, _ = d.find("L4.exc-to-L23.exc")
    d.set(("chip", "wires", i, "weight"), 300)
    bar.step(12), rest(w)
    w._set_cell("L5.exc", 3, "threshold", -58)
    bar.step(20), rest(w)
    mine, kept = d.chip, spikes(w.page.live)
    assert [sorted(set(e) - {"at"})[0] for e in d.state["run"]["events"]] == ["pulse", "change", "cell"]
    assert d.state["run"]["chip"] == original
    point = checkpoints.make(d, "the run")

    def check(ms=49):
        play_until(w, ms)
        assert not w.told, w.told
        live = w.page.live
        got = {g: live.history.get(g, 0, ms) for g in live.places.groups}
        equal(got, kept)

    bar.repeat()
    assert d.chip == original
    check()
    assert d.chip == mine                       # it changed along with the run
    d.undo()
    assert d.chip == mine and d.done[-1][0] != "Repeat this run"
    w.save_all()
    path = d.path                               # after reopening the file
    w.close_tab(0)
    w.open(path)
    assert w.document.state["run"]["chip"] == original
    w.runbar.repeat()
    check()
    w.runbar.start_over(), rest(w)              # a new list
    w.runbar.step(3), rest(w)
    assert w.document.state["run"]["events"] == []
    checkpoints.go_back(w.document, point)      # from a checkpoint
    rest(w)
    assert w.page.live.places is None and len(w.document.state["run"]["events"]) == 3
    w.runbar.repeat()
    check()


def test_a_damaged_or_missing_list(running):
    w = running
    w.runbar.repeat()
    assert "no run to repeat" in w.statusBar().currentMessage()
    for bad in ({"chip": 3}, {"chip": w.document.chip}, {"chip": w.document.chip, "events": [{"at": "x"}]},
                {"chip": w.document.chip, "events": [{"at": -5, "pulse": {}}]}):
        w.document.record(bad)
        w.runbar.repeat()
        assert w.told and w.told.pop()


def test_doing_something_while_it_repeats(running):
    w, bar = running, running.runbar
    w.canvas.choose("L4.exc")
    bar.step(5), bar.pulse(), bar.step(50), bar.pulse(), bar.step(5), rest(w)
    assert len(w.document.state["run"]["events"]) == 2
    bar.set("slower", 1000)
    bar.repeat()
    rest(w)
    assert bar.words.text() == "Repeating the run"
    w.canvas.choose("L5.exc"), w.canvas.choose(None), w.canvas.choose("L5.exc")
    bar.pulse(), bar.toggle(), bar.step(70), rest(w)
    assert [e["pulse"]["group"] for e in w.document.state["run"]["events"]][-1] == "L5.exc"
    assert len(w.document.state["run"]["events"]) <= 2


# -- voltages -------------------------------------------------------------------------------------

def test_4_a_probe_during_a_run(running):
    w, bar = running, running.runbar
    w.document.set(("chip", "populations", 2, "parts"), 3)
    name = w.document.chip["populations"][2]["id"]
    bar.step(20), rest(w)
    run = w.page.live.run
    w.open_cells(name)
    w.cells.choose(name, 4), rest(w)
    w.cells.probe.click()
    rest(w)
    bar.step(30), rest(w)
    live = w.page.live
    assert live.run == run and live.probed == {"probe": (name, 4)} and w.chart.rows[-1] == "probe"
    began, rows = live.runner.traces["probe"]
    assert began == 20 and rows.shape == (300, 3)
    assert np.array_equal(rows[-1], live.runner.net[name].parts_v[4])
    settle(w)
    w.chart.grab()
    assert w.document.check()[0] == [] and "probe" in w.document.view.parts
    bar.look_at(35)
    rest(w)
    assert w.cells.fields["v"].text() == f"{rows[149, 0]:.6g}" and not w.cells.fields["v"].isEnabled()
    bar.look_at(10), rest(w)
    assert w.cells.fields["v"].text() == ""             # before the probe was there
    agree_without_probe = Engine(flatten(w.document.path, w.document.chip))
    agree_without_probe.run(50)
    equal(spikes(live), agree_without_probe.spikes)


@pytest.mark.parametrize("quiet", [False, True])
def test_a_probe_that_is_taken_away_while_paused(running, quiet):
    """The charts must not go on drawing it. Nothing else tells them, because no time passed."""
    w, bar = running, running.runbar
    bar.step(10), rest(w)
    w.document.add_probe("L4.exc", 1), rest(w)
    bar.step(5), rest(w)
    other = w.charts.open()
    assert "probe" in w.chart.rows and "probe" in [name for name, *_ in other.chart.bands()]
    bar.set("no_drawing", quiet)
    w.document.undo()
    w.page.live.runner.wait()
    bar.tick()
    assert not w.page.live.probed and "probe" not in w.chart.rows + [name for name, *_ in other.chart.bands()]
    w.chart.grab(), other.chart.grab()


def type_name(chart, name, text, key=Qt.Key.Key_Return):
    """Double-click the name of a probe in a chart, and type another."""
    top, high = next((top, high) for row, top, high in chart.bands() if row == name)
    spot = QPoint(40, round(top + high / 2))
    QTest.mouseClick(chart, LEFT, NONE, spot), QTest.mouseDClick(chart, LEFT, NONE, spot)
    [box] = [b for b in chart.findChildren(QLineEdit) if not b.isHidden()]
    QTest.keyClicks(box, text), QTest.keyClick(box, key)
    QApplication.sendPostedEvents(None, 0), QApplication.processEvents()


def test_a_probe_can_have_any_name(running):
    w, bar, d = running, running.runbar, running.document
    d.add_probe("L4.exc", 1), d.add_probe("L5.exc", 2)
    w.show(), w.show_panel("spikes", True)
    bar.step(20), rest(w)
    other, run, rows = w.charts.open(["probe"]), w.page.live.run, len(w.page.live.runner.traces["probe"][1])
    type_name(w.chart, "probe", "Relay, cell 3!")
    assert w.chart.label("probe") == "Relay, cell 3!" == other.title.text() == d.view.parts["probe"].label
    type_name(other.chart, "probe", "Nothing", Qt.Key.Key_Escape)
    type_name(w.chart, "probe2", "Relay, cell 3!")
    assert "already the name" in w.statusBar().currentMessage() and w.chart.label("probe2") == "probe2"
    bar.step(5), rest(w)
    live = w.page.live
    assert live.run == run and len(live.runner.traces["probe"][1]) == rows + 50         # it went on recording
    assert set(voltages(live, 0, 25)) == {"Relay, cell 3!", "probe2"}
    d.undo()
    assert w.chart.label("probe") == "probe" == other.title.text()
    d.redo()
    w.canvas.choose("probe"), settle(w)
    box = w.inspector.findChild(QLineEdit, "id")
    assert box.text() == "Relay, cell 3!"
    box.setText("Mine"), box.editingFinished.emit()
    assert w.chart.label("probe") == "Mine" and "probe" in d.names() and not d.check()[0]
    d.delete(["probe"])
    assert not d.state["labels"]


# -- cells ----------------------------------------------------------------------------------------

def test_5_1_every_cell_has_a_dot():
    for cells in (1, 2, 7, 80, 21915):
        for wide, high in ((300, 400), (600, 100), (50, 900)):
            columns, rows, size = layout(cells, wide, high)
            assert columns * rows >= cells > columns * (rows - 1) and columns * size <= wide + 1e-6 and rows * size <= high + 1e-6
    who, count, weight, delay, _ = together(np.array([3, 1, 3]), np.array([10., 5., 30.]), np.array([1., 2., 3.]))
    assert who.tolist() == [1, 3] and count.tolist() == [1, 2] and weight.tolist() == [5, 40] and delay.tolist() == [2, 2]


def test_5_cells_before_the_first_run(running, hand):
    w = running
    part = w.canvas.part("L4.exc")
    hand.double((part.x, part.y))
    settle(w)
    assert w.panel_shown("cells") and w.cells.groups == ["L4.exc"] and w.page.live is None
    assert "mean nothing" in w.cells.note.text()
    dots = w.cells.dots
    [frame] = dots.frames()
    x, y = dots.spot(frame, 7)
    assert dots.cell_at(QPointF(x, y)) == ("L4.exc", 7)
    press(dots, x, y)
    assert w.cells.ring == ("L4.exc", 7)
    rest(w)
    assert w.page.live.time == 0 and not w.canvas.live                      # built, but not run
    for incoming in (False, True):
        if incoming:
            w.cells.into.click()
            rest(w)
        alone = Engine(flatten(w.document.path, w.document.chip))["L4.exc"].partners(7, incoming)
        want = {(e["population"], c) for e in alone for c in e["cells"].tolist()}
        got = {(e["population"], c) for e in w.cells.everywhere for c in e["cells"].tolist()}
        assert got == want and want
        assert sum(w.canvas.partners.values()) == sum(len(set(e["cells"].tolist())) for e in alone)
        assert set(w.canvas.partners) <= set(w.document.view.lines)
        who, count, weight, *_ = w.cells.partners["L4.exc"]
        mine = [e for e in alone if e["population"] == "L4.exc"]
        assert weight.sum() == pytest.approx(sum(e["weight"].sum() for e in mine)) and count.sum() == sum(len(e["cells"]) for e in mine)
    part = w.canvas.part("L4.inh")
    hand.double((part.x, part.y), Qt.KeyboardModifier.ShiftModifier)
    settle(w)
    assert w.cells.groups == ["L4.exc", "L4.inh"] and len(dots.frames()) == 2 and "L4.inh" in w.cells.partners
    x, y = dots.spot(dots.frames()[1], int(w.cells.partners["L4.inh"][0][0]))
    dots.point = QPointF(x, y)
    assert "pA" in dots.pointed() and "ms" in dots.pointed()
    dots.grab(), w.canvas.grab()


def test_the_connections_of_a_cell_that_only_reaches_into_a_box(areas):
    """A relay cell has no partners in its own group, so a group that has some opens beside it."""
    w, cells = areas, areas.cells
    w.open_cells("relay_higher")
    assert not cells.hint.isHidden() and cells.out.isHidden() and cells.probe.isHidden()
    for cell in range(50):                              # one that reaches something in both directions
        cells.choose("relay_higher", cell), rest(w)
        if cells.everywhere:
            break
    assert cells.hint.isHidden() and not cells.out.isHidden() and not cells.probe.isHidden()
    first = next(iter(cells.counts()))
    assert first.startswith("area2/") and cells.groups == ["relay_higher", first] and len(cells.partners[first][0])
    start, ends = cells.dots._ends(cells.dots.frames())
    assert start and sum(len(xs) for _, _, xs, _ in ends) == cells.counts()[first]
    assert f'href="{first}"' in cells.reach.text()
    other = list(cells.counts())[-1]
    cells.reach.linkActivated.emit(other)
    assert cells.groups == ["relay_higher", other] and other in cells.partners
    cells.into.click(), rest(w)
    assert cells.incoming and cells.into.isChecked() and not cells.out.isChecked()
    assert "area1/L5.exc" in cells.counts() and cells.partners
    cells.into.click()                                  # pressing it again changes nothing
    assert cells.incoming and cells.into.isChecked() and cells.everywhere
    cells.dots.grab()


def test_cells_flash_and_change(running):
    w, bar = running, running.runbar
    w.open_cells("L4.exc")
    w.document.set(("chip", "devices"), []), w.document.set(("chip", "wires"), [])
    bar.step(5), rest(w)
    w.page.live.runner.pulse(w.page.live.flat, "L4.exc", 1, 1, 20, w.document.chip)
    bar.step(1), rest(w)
    lit = w.cells.bright("L4.exc")
    fired = w.page.live.history.get("L4.exc", 5, 6)[1]
    assert set(np.flatnonzero(lit > 0.5)) == set(fired) and 0 < len(fired) < len(lit)
    w.cells.choose("L4.exc", 2), rest(w)
    field = w.cells.fields["threshold"]
    field.setText("-62"), field.returnPressed.emit()
    rest(w)
    assert w.page.live.runner.net["L4.exc"].threshold[2] == -62 and w.page.live.runner.net["L4.exc"].threshold[3] == -50
    assert w.document.state["run"]["events"][-1]["cell"] == {"group": "L4.exc", "cell": 2, "set": {"threshold": -62.0}}
    w.cells.closed.emit()
    assert w.panel_shown("settings") and not w.canvas.partners


def test_clicking_a_spike(running):
    w, bar = running, running.runbar
    bar.step(150), rest(w)
    live, chart = w.page.live, w.chart
    path, top, high = next(b for b in chart.bands() if b[0] == "L5.exc")
    times, cells = live.history.get("L5.exc", 60, 140)
    n = live.places.groups["L5.exc"]
    spot = QPointF(chart._x(times[5]), top + (cells[5] + 0.5) / n * high)
    found = chart.spike_at(spot)
    assert found and found[0] == "L5.exc"
    press(chart, spot.x(), spot.y())
    rest(w)
    assert w.cells.ring and w.cells.ring[0] == "L5.exc" and live.moment == pytest.approx(times[5], abs=2)
    assert live.moment in live.history.get("L5.exc", 0, 150, w.cells.ring[1], w.cells.ring[1] + 1)[0]


# -- charts in windows of their own --------------------------------------------------------------------

def test_several_spike_windows(running):
    w, bar = running, running.runbar
    w.canvas.choose("L4.exc")
    one = w.charts.open()
    w.canvas.choose("L5.exc")
    two = w.charts.open()
    w.canvas.choose(None)
    every = w.charts.open()
    bar.step(100), rest(w)
    assert one.chart.rows == ["L4.exc"] and two.chart.rows == ["L5.exc"] and len(every.chart.rows) == 8
    one.chart.span = 30
    two.rates.click()
    assert w.chart.span == 200 and not w.chart.rates and two.chart.rates
    for window in (one, two, every):
        window.chart.grab()
        assert window.chart.live is w.page.live
    one.chart.looked.emit(70.0)
    assert w.page.live.moment == 70
    one.close()
    QApplication.sendPostedEvents(None, 0), QApplication.processEvents()
    until(w, lambda: len(w.page.windows) == 2)
    bar.step(10), rest(w)
    w.close_tab(0)
    until(w, lambda: not w.tabs.count())


def pick(menu, *words):
    """Choose from a menu, by the words on it."""
    for word in words[:-1]:
        menu = next(a.menu() for a in menu.actions() if a.text() == word)
    next(a for a in menu.actions() if a.text() == words[-1]).trigger()


def test_a_window_shows_only_what_was_picked_for_it(areas):
    """New window, then look inside another box and probe a cell there: the window stays as it was."""
    w, bar = areas, areas.runbar
    home = w.page
    w.canvas.choose("area1")
    area = w.charts.open()
    w.canvas.choose(None)
    every = w.charts.open()
    kept = [list(area.chart.rows), list(every.chart.rows)]
    w.open_cells("relay_higher"), w.cells.choose("relay_higher", 3), rest(w)
    w.cells.probe.click(), bar.step(5), rest(w)
    assert [area.chart.rows, every.chart.rows] == kept and w.chart.rows == [*home.live.places.order, "probe"]
    w.canvas.choose("relay_first")
    assert w.chart.rows[-1] == "probe" and w.chart.marked == {"relay_first"}        # the bottom shows everything
    pick(w.charts.menu(w.chart, "probe"), "Open in a new window")
    alone = home.windows[-1]
    assert alone.chart.rows == ["probe"]
    pick(w.charts.menu(alone.chart, ""), "Add", "relay_higher")
    pick(w.charts.menu(alone.chart, ""), "Add", "area2", "area2/L4.exc")
    assert [name for name, *_ in alone.chart.bands()] == ["relay_higher", "area2/L4.exc", "probe"]
    pick(w.charts.menu(alone.chart, "relay_higher"), "Take out of this window")
    assert alone.chart.rows == ["probe", "area2/L4.exc"] and alone.title.text() == "probe, area2/L4.exc"
    pick(w.charts.menu(area.chart, ""), "Add", "probe")
    assert area.chart.rows == [*kept[0], "probe"] and w.chart.rows[-1] == "probe"
    for name in list(alone.chart.rows):
        w.charts.menu(alone.chart, name), pick(w.charts.menu(alone.chart, name), "Take out of this window")
    alone.chart.grab()
    assert not alone.chart.rows and alone.title.text() == "Nothing yet"


def test_a_whole_box_in_one_click(areas):
    w = areas
    chart, order = w.charts.open(["trn"]).chart, w.page.live.places.order
    area1, area2 = ([p for p in order if p.startswith(f"area{i}/")] for i in (1, 2))
    pick(w.charts.menu(chart, ""), "Add", "area1", "area1/L4.exc")
    pick(w.charts.menu(chart, ""), "Add", "area1", "All of area1")
    assert len(area1) == 8 and sorted(chart.rows) == sorted(["trn", *area1])        # nothing twice
    assert "area1" not in [a.text() for a in next(
        a.menu() for a in w.charts.menu(chart, "").actions() if a.text() == "Add").actions()]
    pick(w.charts.menu(chart, ""), "Add", "area2", "All of area2")
    pick(w.charts.menu(chart, "area1/L5.exc"), "Take out all of area1")
    assert chart.rows == ["trn", *area2]


def test_the_chart_scrolls_when_its_rows_do_not_fit(areas):
    w = areas
    w.show()
    window = w.charts.open()
    chart = window.chart
    window.resize(700, 900), settle(w)
    assert not chart.scroll.isVisible()
    window.resize(700, 150), settle(w)
    assert chart.scroll.isVisible() and all(high >= 11 for *_, high in chart.bands())
    chart.scroll.setValue(chart.scroll.maximum())
    name, top, high = chart.bands()[-1]
    assert abs(top + high - (chart.height() - FOOT)) < 1
    w.show_panel("spikes", True), settle(w)
    w.document.add_probe("trn", 1), rest(w)
    name, top, high = w.chart.bands()[-1]
    assert name == "probe" and top + high <= w.chart.height() - FOOT + 1         # it scrolled to the new one
    name, top, high = chart.bands()[-1]
    assert chart.row_at(QPointF(40, top + 2))[0] == name and not chart.row_at(QPointF(40, chart.height() - 2))[0]
    chart.grab()


def test_a_window_whose_drawing_is_behind_another(running, folder):
    w = running
    w.runbar.step(20), rest(w)
    first, other = w.page, w.charts.open(["L4.exc"])
    w.open(folder / "two-areas.col.json")
    assert w.page is not first
    pick(w.charts.menu(other.chart, ""), "Add", "L5.exc")
    assert w.page is first and other.chart.rows == ["L4.exc", "L5.exc"]
    w.tabs.setCurrentIndex(1)
    other.chart.looked.emit(10.0)
    assert w.page is first and first.live.moment == 10


def test_seeing_where_a_probe_is(areas):
    w, bar = areas, areas.runbar
    w.show(), w.show_panel("spikes", True)
    w.open_cells("relay_higher"), settle(w)
    dots = w.cells.dots
    [frame] = dots.frames()
    spot = QPoint(*(round(v) for v in dots.spot(frame, 7)))
    double = QMouseEvent(QMouseEvent.Type.MouseButtonDblClick, QPointF(spot), dots.mapToGlobal(QPointF(spot)), LEFT, LEFT, NONE)
    QTest.mouseClick(dots, LEFT, NONE, spot), QApplication.sendEvent(dots, double)     # the first click moves the dots
    rest(w)
    live = w.page.live
    assert live.probe_at == {"probe": ("relay_higher", 7)} and w.cells.ring == ("relay_higher", 7)
    dots.grab()
    QApplication.sendEvent(dots, double), rest(w)
    assert len(live.probed) == 1 and "already" in w.statusBar().currentMessage()            # no second one
    w.document.add_probe("area2/L4.exc", 30), bar.step(3), rest(w)
    w.open_cells("trn"), settle(w)
    name, top, high = w.chart.bands()[-1]
    press(w.chart, 300, top + high / 2), rest(w)
    assert name == "probe2" and w.cells.ring == ("area2/L4.exc", 30) and w.cells.groups[0] == "area2/L4.exc"
    assert live.moment is None                                                              # still at the present
    pick(w.charts.menu(w.chart, "probe"), "Show its cell"), rest(w)
    assert w.cells.ring == ("relay_higher", 7)
    w.canvas.asked_cells.emit("probe2", False), rest(w)
    assert w.cells.ring == ("area2/L4.exc", 30)
    w.chart.grab()


def test_a_probe_in_a_split_layer_and_before_a_run(window, folder):
    window.open(folder / "pd14.col.json")
    d = window.document
    d.split("L23")
    d.add_probe("L23.exc", 3), d.add_probe("L23.exc@L3", 5)
    window.show_probe("probe2")
    assert window.cells.ring == ("L23.exc@L3", 5)
    window.show_probe("probe")
    assert window.cells.ring == ("L23.exc@L2", 3)


def test_probes_last_until_the_drawing_is_closed(window, folder):
    path = folder / "pd14.col.json"
    chip = read(path)
    window.open(path)
    d = window.document
    d.add_probe("L4.exc", 1), d.label_probe("probe", "Mine"), d.save()
    assert read(path) == chip and "probe" in d.names() and not d.dirty          # it is not in the file, but still here
    assert not Document.open(path).state["labels"]
    window.close_tab(0), window.open(path)
    assert "probe" not in window.document.names()


def test_a_file_with_probes_of_its_own(window, folder):
    path = folder / "pd14.col.json"
    chip = read(path)
    chip["devices"].append({"id": "probe", "kind": "probe", "on": "L4.exc", "cell": 1})
    path.write_text(json.dumps(chip))
    before = path.read_bytes()
    window.open(path)
    d = window.document
    assert "probe" not in d.names() and not d.dirty and not d.done and path.read_bytes() == before


def test_a_probe_in_a_column_does_not_reach_its_copies(areas, folder):
    """The copy can have fewer cells than the probe wants."""
    w, home = areas, areas.page
    w.open(folder / "pd14.col.json")
    w.document.add_probe("L23.exc", w.document.network.flat()["groups"][0]["cells"] - 1)
    w.save_all(), w.look_outside()
    w.tabs.setCurrentWidget(home)
    home.document.refresh()
    assert not home.document.check()[0]


def test_deleting_a_probe_from_a_chart(running):
    w, bar = running, running.runbar
    w.document.add_probe("L4.exc", 1), w.document.add_probe("L5.exc", 2)
    bar.step(20), rest(w)
    other, run = w.charts.open(["probe", "L4.exc"]), w.page.live.run
    pick(w.charts.menu(other.chart, "probe"), "Delete this probe")
    rest(w), bar.step(5), rest(w)
    live = w.page.live
    assert live.run == run and live.time == 25 and list(live.probed) == ["probe2"]      # the run went on
    assert "probe" not in w.document.names() and "probe" not in w.chart.rows
    assert [name for name, *_ in other.chart.bands()] == ["L4.exc"]
    w.chart.grab(), other.chart.grab()
    assert "Delete this probe" not in [a.text() for a in w.charts.menu(w.chart, "L4.exc").actions()]
    w.document.undo(), rest(w)
    assert "probe" in w.chart.rows and live.run == run


def test_a_window_before_the_first_run(window, folder):
    window.open(folder / "pd14.col.json")
    window.document.add_probe("L4.exc", 1)
    window.canvas.choose("probe")
    assert window.charts.open().chart.rows == ["probe"]
    window.canvas.choose(None)
    assert len(window.charts.open().chart.rows) == 9


# -- inside a box ----------------------------------------------------------------------------------------

@pytest.fixture
def areas(window, folder):
    path = folder / "two-areas.col.json"
    chip = read(path)
    for box in chip["chips"]:
        box["n"] = 400
    path.write_text(json.dumps(chip))
    window.open(path)
    window.runbar.step(120), rest(window)
    return window


def test_3_4_looking_inside_a_box(areas, folder):
    w, bar = areas, areas.runbar
    home, before = w.page, (folder / "pd14.col.json").read_bytes()
    bar.set("slower", 50)
    bar.toggle()
    until(w, lambda: home.live.runner.playing)
    w.open_box("area1")
    inside = w.page
    assert inside.home is home and inside.prefix == "area1/" and home.live.runner.playing       # 1.12
    until(w, lambda: home.live.time > 121)
    assert w.canvas.live and set(w.canvas.glow) == set(w.document.view.parts) & {p.partition("/")[2] for p in home.live.places.order}
    w.canvas.choose("L4.exc")
    assert w.chart.marked == {"area1/L4.exc"} and w.chart.rows == home.live.places.order
    bar.toggle(), rest(w)
    bar.pulse(), bar.step(2), rest(w)
    assert home.document.state["run"]["events"][-1]["pulse"]["group"] == "area1/L4.exc"
    w.open_cells("L4.exc")
    w.cells.choose("area1/L4.exc", 1), rest(w)
    assert w.canvas.partners and set(w.canvas.partners) <= set(w.document.view.lines)
    w.cells.probe.click(), rest(w)
    [probe] = [d for d in home.document.chip["devices"] if d["kind"] == "probe"]
    assert probe["on"] == "area1/L4.exc" and home.document.check()[0] == []
    state = w.document.state
    w.canvas.delete(), w.canvas.paste(), w._add_in_middle(w.parts.item(1)), w.document.set(("chip", "name"), "x")
    assert w.document.state is state and not w.inspector.isEnabled() and not w.actions_of["Undo"].isEnabled()
    w.canvas.grab()
    w.tabs.setCurrentWidget(home)
    w.open_box("area1")
    assert w.page is inside and w.tabs.count() == 2
    w.open(folder / "pd14.col.json")                    # the file itself is another tab, and can be changed
    assert w.tabs.count() == 3 and w.page.home is None and w.inspector.isEnabled()
    w.close_tab(w.tabs.indexOf(home))
    assert w.tabs.count() == 1 and (folder / "pd14.col.json").read_bytes() == before


# -- exporting ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("some", [False, True])
def test_9_both_files_hold_the_same_spikes(running, tmp_path, some):
    w, bar = running, running.runbar
    w.document.add_probe("L5.exc", 2)
    bar.step(150), rest(w)
    w.canvas.choose("L4.exc" if some else None)
    live, before = w.page.live, spikes(w.page.live)
    out = {}
    for i, end in enumerate((".npz", ".csv")):
        dialog = ExportSettings(bar)
        dialog.kind.setCurrentIndex(i)
        dialog.which.setCurrentIndex(dialog.which.count() - 1)
        dialog.start.setValue(20), dialog.end.setValue(120)
        dialog.volts.setChecked(True)
        name = tmp_path / f"a.spikes{end}"
        dialog.write(str(name)).join(20)
        until(w, lambda: "Wrote" in w.statusBar().currentMessage())
        w.statusBar().clearMessage()
        if end == ".npz":
            data = np.load(name)
            names = data["names"].tolist()
            out[end] = [(t, names[g], c) for t, g, c in zip(data["time_ms"].tolist(), data["group"].tolist(), data["cell"].tolist())]
            assert names == (["L4.exc"] if some else live.places.order) and data["step_ms"] == 0.1
            assert data["sizes"].tolist() == [live.places.groups[n] for n in names] and not data["calm"].any()
            volts = np.load(tmp_path / "a.voltages.npz")
            assert volts["names"].tolist() == ["probe"] and volts["voltage_mV_0"].shape == (1000, 2)
            assert np.array_equal(volts["voltage_mV_0"], live.runner.traces["probe"][1][200:1200])
        else:
            with open(name, newline="") as file:
                rows = list(csv.DictReader(file))
            out[end] = [(float(r["time_ms"]), r["group"], int(r["cell"])) for r in rows]
            assert len((tmp_path / "a.voltages.csv").read_text().splitlines()) == 2001
    assert out[".npz"] == out[".csv"]
    alone = Engine(flatten(w.document.path, w.document.chip))
    alone.run(150)
    want = {(t, g, c) for g, (times, cells) in alone.spikes.items() if not some or g == "L4.exc"
            for t, c in zip(times.tolist(), cells.tolist()) if 20 < t <= 120}
    assert set(out[".npz"]) == want and len(out[".npz"]) == len(want) > 10
    equal(spikes(live), before)
    assert live.time == 150
    assert sorted(p.name for p in tmp_path.glob("a.*")) == ["a.spikes.csv", "a.spikes.npz", "a.voltages.csv", "a.voltages.npz"]


def test_9_3_it_says_what_is_gone(running):
    w, bar = running, running.runbar
    bar.export()
    assert "no spikes" in w.statusBar().currentMessage()
    bar.set("save", False), bar.set("keep_spikes", 20)
    bar.step(320), rest(w)
    dialog = ExportSettings(bar)
    assert "kept from" in dialog.words.text() and dialog.start.value() == w.page.live.kept_from
    thread = dialog.write("/no/such/folder/a.csv")
    thread.join(5)
    until(w, lambda: w.told)
    w.told.clear()


# -- everything at once ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("seed", range(2 * int(os.environ.get("MONKEYS", 2))))
def test_random_looking(areas, seed):
    w, bar, rng = areas, areas.runbar, random.Random(seed)
    home = w.page
    small(home.document.path.parent)

    def edit():
        d = home.document
        i = rng.randrange(len(d.chip["wires"]))
        d.set(("chip", "wires", i, "weight"), rng.choice([20, 50, 90]))

    def group():
        return rng.choice([k for k, p in w.document.view.parts.items() if p.group == "cell"])

    def ring():
        if w.cells.groups:
            g = rng.choice(w.cells.groups)
            w.cells.choose(g, rng.randrange(w.cells.sizes[g]))

    def menu():
        """Anything on the menu of any row of any chart."""
        chart = rng.choice([w.chart, *(x.chart for x in home.windows)])
        menu = w.charts.menu(chart, rng.choice(["", *(name for name, *_ in chart.bands())]))
        while menu and menu.actions():
            act = rng.choice(menu.actions())
            menu = act.menu()
            if not menu and act.text() != "Rename":
                act.trigger()

    def name():
        probes = [i["id"] for i in home.document.chip.get("devices", ()) if i["kind"] == "probe"]
        probes and w.charts.name_probe(rng.choice(probes), rng.choice(["One", "Two words", "", "probe"]))
    def double():
        if w.cells.groups:
            g = rng.choice(w.cells.groups)
            w.cells.asked_probe.emit(g, rng.randrange(w.cells.sizes[g]))

    def where():
        rows = [n for n, *_ in w.chart.bands() if n in home.live.probed]
        rows and w.chart.wanted.emit(rng.choice(rows))
    jobs = [menu, menu, double, where, name, bar.toggle, bar.toggle, lambda: bar.step(3), bar.start_over, bar.pulse, edit, bar.repeat,
            lambda: bar.look_at(rng.random() * (home.live.time if home.live else 1)), lambda: bar.look_at(1e9),
            lambda: w.canvas.choose(rng.choice([None, *w.document.view.parts])),
            lambda: w.open_cells(group(), rng.random() < 0.5), ring, ring, w.cells.into.click, w.cells.out.click, w.cells.probe.click,
            lambda: w.cells.counts() and w.cells.beside(rng.choice(list(w.cells.counts()))),
            lambda: w.tabs.setCurrentIndex(rng.randrange(w.tabs.count())),
            lambda: w.open_box(rng.choice(["area1", "area2"])) if w.page is home else None,
            w.charts.open, lambda: home.windows and rng.choice(home.windows).close(),
            lambda: w.cells.closed.emit(), home.document.undo, lambda: bar.set("slower", rng.choice([0, 1, 50])),
            lambda: bar.set("save", rng.random() < 0.5), lambda: w.grab(), lambda: [x.chart.grab() for x in home.windows],
            lambda: w.show_panel(rng.choice(list(w.SIZES)), rng.random() < 0.7), lambda: w.runbar.flip_calm() if rng.random() < 0.2 else None,
            lambda: home.document.rename("relay_first", "relay_first2") if rng.random() < 0.1
            and "relay_first2" not in home.document.names() and "relay_first" in home.document.names() else None]
    for _ in range(220):
        rng.choice(jobs)()
        for _ in range(rng.randrange(4)):
            QApplication.processEvents()
        assert not w.told, w.told
    w.tabs.setCurrentWidget(home)
    home.live.runner.pause()
    home.live.runner.wait()
    rest(w)
    assert not w.told and not home.live.runner.error

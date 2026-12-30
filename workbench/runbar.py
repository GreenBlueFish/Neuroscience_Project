"""The run bar and its two small windows, and what connects a drawing to its run."""

import math
import re
import threading
from pathlib import Path

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtWidgets import (QAbstractSpinBox, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton, QSizePolicy, QSlider, QSpinBox,
                               QToolBar, QToolButton, QToolTip, QVBoxLayout)

from . import export
from .activity import WATCH, Glow, History, Places, watch
from .repeat import from_file, to_file, weights_of
from .runner import Runner
from .weights import learning_wires, pieces

FRAME = 16                      # ms between pictures
SLOWEST, FAST = 4, 420          # the slider goes from 10^4 times slower to life at 400, and then to no limit
CALM = ("Calm stops a small column from firing too much, by connecting the same few cells many times. That also "
        "makes cells fire together more than they should. For results you can trust, leave it off and use a "
        "larger column.")
LEARNING = ("While this is on, wires with a learning rule change their weights. Switch it off to keep every weight where "
            "it is, for example to test what was learned.")


def speed_words(slower):
    if not slower:
        return "As fast as possible"
    if abs(slower - 1) < 0.005:
        return "Real life"
    return f"{slower:,.3g}\u00d7 slower".replace("e+0", "e") if 1 < slower < 1000 else \
        f"{slower:,.0f}\u00d7 slower" if slower > 1 else f"{1 / slower:,.3g}\u00d7 faster"


def read_speed(text):
    """How many times slower than life the user means, or None if it cannot be read."""
    text = text.lower().replace(",", "").strip()
    if "possible" in text or text in ("fast", "max"):
        return 0
    if "life" in text or text == "real":
        return 1
    number = re.search(r"\d+(\.\d+)?|\.\d+", text)
    value = float(number[0]) if number else 0
    if not 0 < value < 1e12:
        return None
    return 1 / value if "fast" in text else value


class Live:
    """The run of one drawing, as the window sees it."""

    def __init__(self, document):
        folder = self.folder = [""]                 # of the user's own neuron models. The runner may hold on to
        self.document, self.runner = document, Runner(lambda: folder[0])        # this list, but to nothing of Qt
        self.run, self.time, self.kept_from = 0, 0.0, 0.0
        self.places = self.glow = self.flat = None
        self.moment = None              # the earlier moment that is shown, or None for the present
        self.probed, self.probe_at = {}, {}
        self.watch_list = []            # the wires whose weights are watched over time
        self.version = 0                # of the runner's list, as last saved
        self.history = History()
        self.settle()

    def get(self, name):
        return watch(self.document.state["watch"], name)

    def settle(self):
        """Pass on the settings that the runner needs."""
        off = self.get("no_drawing")
        slower = 0 if off else self.get("slower")
        every = self.get("save_every")
        saving = (every, every * self.get("keep"), None) if self.get("save") and every else \
            (None, 0, self.get("keep_spikes"))
        if slower != self.runner.slower:
            self.runner.set_speed(slower)
        self.runner.set_saving(*saving)

    @property
    def at(self):
        """The moment that is shown: the present, or an earlier one."""
        return self.time if self.moment is None else self.moment

    def poll(self):
        """Take in what is new. True when there is something to draw."""
        run, now, spikes, flat, cut = self.runner.take()
        fresh, other = run != self.run, flat is not self.flat
        if other:
            self.flat = flat
            self.places = Places(flat) if flat else None
            self._find_probes()
        if fresh:
            self.run, self.moment = run, None
            self.glow = Glow(self.places) if flat else None
            self.history = History(self.places.groups if flat else ())
            self.time = self.kept_from = 0.0
        elif cut is not None:
            self.history.cut(cut)
            self.time, self.moment = cut, None
            self.relight()
        if now == self.time and not fresh and cut is None:
            return other
        if now > self.time:
            self.moment = None
        self.time, self.kept_from = now, max(self.kept_from, self.runner.kept_from)
        if self.places:
            self.history.add(now, spikes)
            self.history.drop(self.kept_from)
            if not self.get("no_drawing"):
                self.glow.add(now, spikes, self.get("fade"))
        return True

    def relight(self):
        """Work out the glow of the moment shown, after looking elsewhere or after not drawing."""
        if self.places:
            fade = self.get("fade")
            since = max(self.at - 20 * fade, 0)
            self.glow = Glow(self.places)
            self.glow.time = since
            self.glow.add(self.at, {g: self.history.get(g, since, self.at) for g in self.places.groups}, fade)
            self.glow.peak = dict(self.glow.level)

    def _find_probes(self):
        """Which cell each probe listens to: its number in the engine's group, and in the part on the canvas."""
        self.probed, self.probe_at = {}, {}
        for d in self.flat["devices"] if self.flat else ():
            if d["kind"] == "probe":
                group, low = (d["on"], 0) if d["on"] in self.places.groups else self.places.parts[d["on"]][0][:2]
                self.probed[d["path"]] = group, low + d["cell"]
                self.probe_at[d["path"]] = self.places.cell_of(d["on"], d["cell"])

    def kind_of(self, group):
        return next((self.places.kind[p] for p, [(g, _, _)] in self.places.parts.items() if g == group), "")

    @property
    def watched(self):
        """The watched wires that learn in the network as it is now."""
        learns = learning_wires(self.flat)
        return [wire for wire in self.watch_list if pieces(learns, wire)]

    def watch_weights(self, wire, on):
        self.watch_list = [w for w in self.watch_list if w != wire] + [wire] * on
        self.runner.watch_weights(self.watch_list)

    def voltage(self, ring, moment):
        """The voltages of a cell at an earlier moment, or None when no probe recorded them."""
        [(group, low, _)] = self.places.parts[ring[0]]
        for name, where in self.probed.items():
            began, rows = self.runner.traces.get(name, (0, ()))
            i = round((moment - began) / self.flat["run"]["step"]) - 1
            if where == (group, low + ring[1]) and 0 <= i < len(rows):
                return rows[i]
        return None

    def about(self, path):
        """The rate of a group over the last while, and the share that just fired."""
        if not self.places or path not in self.places.parts:
            return ""
        [(group, low, up)] = self.places.parts[path]
        start = max(self.at - 100, self.kept_from)
        if self.at <= start or up == low:
            return ""
        count = len(self.history.get(group, start, self.at, low, up)[0])
        rate = count / (up - low) / (self.at - start) * 1000
        return f"{rate:,.3g} spikes per second per cell, {self.glow.level[path]:.1%} just fired"


class RunBar(QToolBar):
    def __init__(self, window):
        super().__init__(movable=False)
        self.window_ = window
        self.setObjectName("runbar")
        self.run = self._button("Run", self.toggle, "Space")
        self.run.setObjectName("run")
        self.run.setMinimumWidth(64)
        self.one = self._button("Step", lambda: self.step(0), "Right arrow. One time step")
        self.long = self._button("Step 1 ms", lambda: self.step(self.get("long_step")), "Shift and right arrow")
        self._arrow(self.long, self.ask_long)
        self.over = self._button("Start over", self.start_over, "Home. Back to 0 ms, with the same random numbers and "
                                 "the starting weights")
        self._arrow(self.over, self.ask_start)
        self.keep = self._button("Save weights", self.save_weights, "Keep what was learned in a file beside the drawing, "
                                 "to start from it later")
        self.addSeparator()
        self.kick = self._button("Send pulse", self.pulse, "P. Makes the selected group fire")
        self._arrow(self.kick, self.pulse_settings)
        self.addSeparator()
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, FAST)
        self.slider.setFixedWidth(130)
        self.slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.slider.setToolTip("How fast the network runs, compared with real life")
        self.slider.valueChanged.connect(self._slid)
        self.addWidget(self.slider)
        self.speed = QLineEdit(objectName="speed")
        self.speed.setFixedWidth(136)
        self.speed.setToolTip("Type your own, such as 1000, 50 times slower, real life or fast")
        self.speed.editingFinished.connect(self._typed)
        self.addWidget(self.speed)
        self.addSeparator()
        self.clock = QLabel(objectName="clock")
        self.clock.setMinimumWidth(92)
        self.addWidget(self.clock)
        self.words = QLabel(objectName="note")
        self.words.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.words.setMinimumWidth(1)
        self.addWidget(self.words)
        self.learn = QToolButton(checkable=True, objectName="learn", toolTip=LEARNING)
        self.learn.clicked.connect(self.flip_learning)
        self.learn.shown = self.addWidget(self.learn)
        self.calm = QToolButton(checkable=True, objectName="calm")
        self.calm.setToolTip(CALM)
        self.calm.clicked.connect(self.flip_calm)
        self.addWidget(self.calm)
        self.why = QToolButton(text="?", toolTip=CALM, objectName="why")
        self.why.clicked.connect(lambda: QToolTip.showText(self.why.mapToGlobal(QPoint(0, 26)), CALM, self.why))
        self.addWidget(self.why)
        self.timer = QTimer(self, interval=FRAME, timeout=self.tick)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._seen = None

    def _button(self, words, action, hint):
        button = QToolButton(text=words, toolTip=hint)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.clicked.connect(lambda: action())
        button.shown = self.addWidget(button)
        return button

    def _arrow(self, button, action):
        arrow = QToolButton(text="\u25be", toolTip="Change this", objectName="arrow")
        arrow.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        arrow.clicked.connect(lambda: action())
        arrow.shown = self.addWidget(arrow)
        button.arrow = arrow

    # -- the drawing that is open ----------------------------------------------------------

    @property
    def page(self):
        return self.window_.page

    @property
    def home(self):
        """The page whose drawing runs. Looking inside a box is another view of it."""
        return self.page and (self.page.home or self.page)

    @property
    def live(self):
        return self.home.live if self.page else None

    def get(self, name):
        return watch(self.home.document.state["watch"], name) if self.page else WATCH[name]

    def network(self):
        """The drawing as the engine wants it, or None after showing what is wrong."""
        document = self.home.document
        problems, _ = document.check()
        if problems:
            self.window_.show_panel("problems", True)
            self.window_.say(f"This cannot run yet. {problems[0].message} {problems[0].fix}".strip())
            return None
        flat = document.network.flat()
        if not flat["groups"]:
            self.window_.say("There are no cells to run yet. Drag some onto the canvas.")
            return None
        if not self.home.live:
            self.home.live = Live(document)
        self.home.live.folder[0] = self.window_.settings.value("models") or ""
        return flat

    def ready(self):
        """(network, drawing) to go on with, after going back if an earlier moment is shown."""
        flat = self.network() if self.page else None
        if not flat:
            return None
        self.sync(self.home)
        flat, chip, live = self.home.document.network.flat(), self.home.document.chip, self.live
        if live.moment is not None:
            live.runner.back(live.moment, flat, chip)
        return flat, chip

    def look_at(self, moment):
        """Show an earlier moment, or the present again. Changes nothing until the network runs on."""
        live = self.live
        if not live or not live.places:
            return
        if live.runner.playing:
            live.runner.pause()
        h = live.flat["run"]["step"]
        moment = round(round(max(moment, live.kept_from) / h) * h, 9)
        live.moment = None if moment >= live.time else moment
        live.relight()
        self.show(), self.refresh()
        self.timer.start()

    def ask(self, name):
        """A key was pressed on the canvas."""
        {"run": self.toggle, "step": lambda: self.step(0), "long": lambda: self.step(self.get("long_step")),
         "start": self.start_over, "pulse": self.pulse}[name]()

    def toggle(self):
        if not self.page:
            return
        runner = self.live and self.live.runner
        if runner and (runner.playing or runner.building):
            return runner.pause()
        ready = self.ready()
        if ready:
            self.live.runner.play(*ready)
            self._going()

    def step(self, ms):
        ready = self.ready()
        if ready:
            self.live.runner.step(ready[0], ms, ready[1])
            self._going()

    def start_over(self, saved=False):
        """Back to 0 ms, with the starting weights or with the saved ones."""
        flat = self.network() if self.live or saved else None
        if flat:
            self.live.moment = None
            file = self.home.document.weights_file if saved else None
            self.live.runner.start_over(flat, self.home.document.chip, file and str(file))
            self._going()

    # -- learning ------------------------------------------------------------------------------

    def ask_start(self):
        """Which weights to start over with."""
        menu, file = QMenu(self), self.home.document.weights_file
        menu.aboutToHide.connect(menu.deleteLater)
        menu.addAction("Start over with the starting weights", self.start_over)
        saved = menu.addAction(f"Start over with the saved weights, {file.name}", lambda: self.start_over(True))
        saved.setEnabled(file.is_file())
        menu.popup(self.over.mapToGlobal(QPoint(0, self.over.height())))
        return menu

    def flip_learning(self, on):
        if self.page and self.network():
            self.live.runner.set_learning(on)
            self.window_.say("Learning is on." if on else "Learning is off, so every weight stays where it is.")
            self.timer.start()

    def save_weights(self):
        if self.live and self.live.runner.net:
            self.live.runner.save_weights(str(self.home.document.weights_file))
            self.timer.start()

    def keep_weights(self, page):
        """Before a drawing closes: what to do with learned weights that were not saved. False is to stay."""
        runner = page.live.runner if page.live else None
        if not runner or not runner.unsaved:
            return True
        runner.pause()
        answers = QMessageBox.StandardButton
        answer = QMessageBox.question(self.window_, "Learned weights", f"{page.document.name} has learned weights that are not "
                                      "saved. Do you want to save them?", answers.Save | answers.Discard | answers.Cancel)
        if answer == answers.Save:
            runner.save_weights(str(page.document.weights_file))
            runner.wait()
            if runner.error:
                self.window_.tell("Learned weights", f"They could not be saved: {runner.error}")
                runner.error = ""
                return False
        return answer in (answers.Save, answers.Discard)

    def repeat(self):
        """Do the latest run again: the same drawing, and the same pulses and changes at the same times."""
        if not self.page:
            return
        page = self.home
        if page.live:
            page.live.runner.pause()
            self.sync(page)
        run = page.document.state["run"]
        if not run:
            return self.window_.say("There is no run to repeat yet. Press Run first.")
        try:
            first, chip, events, same = from_file(run, page.document.path)
        except ValueError as error:
            return self.window_.tell("Repeat this run", str(error))
        saved, why = weights_of(run, page.document.path)
        self.following = True
        try:
            with page.document.step("Repeat this run"):
                page.document.set(("chip",), chip)
        finally:
            self.following = False
        if self.network():
            page.live.moment = None
            page.live.runner.repeat(first, chip, events, weights=saved and str(saved))
            self._going()
            many = f"{len(events)} pulse{'' if len(events) == 1 else 's'} and changes" if events else "nothing done along the way"
            self.window_.say(f"Repeating the run, but it cannot be exactly the same, because {why}." if why else
                             f"Repeating the run, with {many}." if same else
                             "Repeating the run, but a column it uses has changed since, so the spikes may differ.")

    following = False           # the drawing is changing along with a run that is repeated
    recording = False           # the list of a run is being saved

    def sync(self, page):
        """Save what was done in a run, and let the drawing follow one that is repeated."""
        live = page.live
        if not live or live.version == live.runner.version:
            return
        live.version, log = live.runner.list_events()
        if not log or log.chip is None:
            return
        self.recording = True
        try:
            page.document.record(to_file(log))
        finally:
            self.recording = False
        last = next((e for e in reversed(log.events) if e.kind == "change"), None)
        if last and last.repeated and last.chip != page.document.chip:
            self.following = True
            try:
                page.document.follow(last.chip)
            finally:
                self.following = False

    def pulse(self):
        if not self.page:
            return
        pinned = self.get("pulse_group")
        canvas, view = self.page.canvas, self.page.document.view
        groups = [pinned] if pinned else sorted(self.page.prefix + k for k in canvas.selection if k in view.parts and view.parts[k].group == "cell")
        if not groups:
            return self.window_.say("Select a group of cells first, or pin one with the arrow beside Send pulse.")
        ready = self.ready()
        if not ready:
            return
        flat, chip = ready
        known = {p["path"] for p in flat["populations"]} | {g["path"] for g in flat["groups"]}
        if any(g not in known for g in groups):
            return self.window_.say(f'There is no group "{next(g for g in groups if g not in known)}" to send a pulse to.')
        for group in groups:
            self.live.runner.pulse(flat, group, self.get("pulse_spikes"), self.get("pulse_every"),
                                   self.get("pulse_share"), chip)
        if not self.live.runner.playing:
            self.window_.say("The pulse is ready. It starts when you press Run or Step.")
        self._going()

    def _going(self):
        self.timer.start()
        self.window_.show_spikes()

    def changed(self, page, before=None):
        """The drawing changed, so its run follows."""
        live, document = page.live, page.document
        if self.following or self.recording:
            return
        if live and before is not None and before["run"] is not document.state["run"]:
            live.runner.forget()                # the whole drawing was replaced, such as by a checkpoint
            live.moment = None
        elif live and (before is None or before["chip"] is not document.chip):
            runner = live.runner
            if runner.net or runner.building:
                problems, _ = document.check()
                flat = None if problems else document.network.flat()
                if flat and flat["groups"]:
                    runner.change(flat, document.chip)
                else:
                    runner.pause()
        if live and before is not None and before["watch"] is not document.state["watch"]:
            old, new = before["watch"], document.state["watch"]
            live.settle()
            if watch(old, "fade") != watch(new, "fade") or watch(old, "no_drawing") != watch(new, "no_drawing"):
                live.relight()
            self._seen = None
        if page is self.home:
            self.timer.start()
            self.refresh()

    def left(self, page):
        """Another drawing is in front now."""
        if page.live and (page.live.runner.playing or page.live.runner.building):
            page.live.runner.pause()
        self.sync(page)

    def close_run(self, page):
        if page.live:
            page.live.runner.close()
            page.live = None

    # -- keeping the picture up to date -------------------------------------------------------

    def tick(self):
        live = self.live
        if not live:
            self.timer.stop()
            return self.refresh()
        runner = live.runner
        busy = runner.playing or runner.building or runner.rewinding
        new = live.poll()
        self.sync(self.home)
        quiet = live.get("no_drawing")
        if quiet and not busy and self._seen != (live.run, live.time):
            live.relight()                      # it paused, so show this moment
            new = True
        if (new or self._seen is None) and not (quiet and busy):
            self.show()
        elif live.flat is not self._drawn:      # not drawing, but the charts must not keep what is gone
            self.window_.charts.refresh()
        self._drawn = live.flat
        if new or busy or self._busy or self._seen is None:
            self.refresh()
        self._busy = busy
        self._seen = None if quiet and busy else (live.run, live.time)
        if not (quiet and busy):
            self.window_.cells_tick()
        self._show_learning(runner)
        self._speak(runner)
        if not busy and not new and not runner._jobs:
            self._still += 1
            if self._still > 60:                # nothing has happened for a second
                self.timer.stop()
        else:
            self._still = 0

    _busy = False               # it was running at the last look, so the buttons say so
    _still = 0
    _drawn = None               # the network that the charts were last given

    def _show_learning(self, runner):
        """Keep the settings of a selected learning wire up to date."""
        view = self.window_.inspector.learning
        wanted = view.wire if view else None
        if runner.looked_at != wanted:
            runner.look_at_wire(wanted)
        if view:
            view.show_run(runner)

    def _speak(self, runner):
        if runner.said:
            self.window_.say(runner.said)
            runner.said = ""
        if runner.notice:
            reason, runner.notice = runner.notice, ""
            more = "" if runner.playing or runner.building else " Press Run to build it again."
            self.window_.say(f"The run started over, because you changed {reason}.{more}")
        if runner.error:
            error, runner.error = runner.error, ""
            self.window_.tell("Run", error)

    def show(self):
        """Put the brightness of this moment on the canvas, and the spikes in the chart."""
        live, canvas = self.live, self.page.canvas
        canvas.live = bool(live and live.places and (live.time or live.runner.playing))
        canvas.glow, canvas.lights = {}, {}
        prefix = self.page.prefix
        if canvas.live:
            for key, lit in live.glow.brightness(live.get("full"), live.get("curve")).items():
                name = key[0] if isinstance(key, tuple) else key
                name = name[len(prefix):] if name.startswith(prefix) else "/"
                if "/" not in name:                     # it is on this canvas, and not deeper inside a box
                    if isinstance(key, tuple):
                        canvas.lights.setdefault(name, {})[key[1]] = lit
                    else:
                        canvas.glow[name] = lit
        canvas.viewport().update()
        self.window_.charts.refresh()

    def refresh(self):
        """The words and buttons on the bar."""
        page, live = self.page, self.live
        for widget in (self.run, self.one, self.long, self.long.arrow, self.kick, self.kick.arrow, self.slider,
                       self.speed, self.calm):
            widget.setEnabled(bool(page))
        self.over.setEnabled(bool(live))
        learns = bool(page) and self.home.document.learns()
        for widget in (self.over.arrow, self.keep, self.learn):
            widget.shown.setVisible(learns)
        on = not live or live.runner.learning
        self.learn.setChecked(on)
        self.learn.setText("Learning on" if on else "Learning off")
        self.keep.setEnabled(bool(live and live.runner.net))
        runner = live.runner if live else None
        self.run.setText("Cancel" if runner and runner.building else "Pause" if runner and runner.playing else "Run")
        self.long.setText(f"Step {self.get('long_step'):g} ms")
        self.clock.setText("0.0 ms" if not live else f"{live.at:,.1f} ms" if live.moment is None else
                           f"{live.at:,.1f} of {live.time:,.1f} ms")
        slower = self.get("slower")
        if not self.speed.hasFocus():
            self.speed.setText(speed_words(slower))
        self.slider.blockSignals(True)
        self.slider.setValue(FAST if not slower else min(max(round(400 * (1 - math.log10(slower) / SLOWEST)), 0), 400))
        self.slider.blockSignals(False)
        words = ""
        if runner and runner.building:
            words = f"Building, {runner.progress[0]:,} of {runner.progress[1]:,} connections"
        elif runner and runner.rewinding:
            words = "Going back"
        elif live and live.moment is not None:
            words = "Looking back. Run carries on from here"
            if runner.learned:
                words = f"Looking back. The weights stay the latest. Run can only carry on from {runner.earliest:,.0f} ms or later" \
                    if live.moment and live.moment < runner.earliest else \
                    "Looking back. Run carries on from here, with the latest weights"
        elif runner and runner.repeating:
            words = "Repeating the run"
        elif runner and runner.playing and runner.speed and (not runner.slower or runner.speed > 1.15 * runner.slower):
            words = f"Really {speed_words(runner.speed).lower()}"
        self.words.setText(words)
        if page:
            document = self.home.document
            calm = document.calm_columns() if document.network.nodes else {}
            some, every = any(calm.values()), bool(calm) and all(calm.values())
            self.calm.setText("Calm on" if every else "Calm on in some columns" if some else "Calm off")
            self.calm.setChecked(some)
            boxes = {path[len(page.prefix):].partition("/")[0] for path, on in calm.items()
                     if on and path.startswith(page.prefix) and len(path) > len(page.prefix)}
            if boxes != page.canvas.calmed:
                page.canvas.calmed = boxes
                page.canvas.viewport().update()
        else:
            self.calm.setText("Calm off")
            self.calm.setChecked(False)

    # -- settings ----------------------------------------------------------------------------------

    def set(self, name, value):
        if self.page:
            self.home.document.watch(name, None if value == WATCH[name] and type(value) is type(WATCH[name]) else value)
            self.refresh()

    def _slid(self, at):
        self.set("slower", 0 if at > 410 else float(f"{10 ** (SLOWEST * (1 - min(at, 400) / 400)):.3g}"))

    def _typed(self):
        value = read_speed(self.speed.text())
        if value is None:
            self.window_.say("Type how many times slower than life it should run, such as 100.")
        elif speed_words(self.get("slower")) != self.speed.text():
            self.set("slower", value)
        self.speed.setText(speed_words(self.get("slower")))
        self.page and self.page.canvas.setFocus()

    def ask_long(self):
        text = self.window_.ask("Longer step", "How many ms should the longer step take?", f"{self.get('long_step'):g}")
        try:
            value = float(text.replace("ms", "")) if text else 0
        except ValueError:
            value = 0
        if value > 0 and math.isfinite(value):
            run = self.home.document.chip.get("run")
            h = run.get("step", 0.1) if isinstance(run, dict) else 0.1
            self.set("long_step", round(max(1, round(value / h)) * h, 9))
        elif text:
            self.window_.say("Type a number of ms, such as 5.")

    def flip_calm(self):
        """Every column in the drawing at once. Its run starts over by itself."""
        document = self.home.document
        on = not all(document.calm_columns().values() or [False])
        document.set_calm(on)
        if on and not any(node.full_n for node in document.network.nodes):
            self.window_.say("Calm has no effect yet. Give the column its Full size in the settings.")
        self.refresh()

    def pulse_settings(self):
        PulseSettings(self).exec()

    def run_settings(self):
        if self.page:
            RunSettings(self).exec()

    def export(self):
        live = self.live
        if not live or not live.places or not live.time:
            return self.window_.say("There are no spikes to export yet. Press Run first.")
        if live.runner.playing:
            live.runner.pause()
            live.runner.wait()
        live.poll()
        self.show()
        ExportSettings(self).exec()


class Settings(QDialog):
    """A window of settings that work as soon as they are changed."""

    def __init__(self, bar, title):
        super().__init__(bar.window_, windowTitle=title)
        self.bar = bar
        self.form = QFormLayout()
        self.form.setVerticalSpacing(8)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(18, 16, 18, 14)
        self.box.addLayout(self.form)
        self.fields = {}

    def number(self, name, words, unit, low, hint="", whole=False, high=1e9):
        field = QSpinBox() if whole else QDoubleSpinBox(decimals=3)
        field.setRange(low, int(min(high, 2**31 - 1)) if whole else high)
        field.setSuffix(unit)
        field.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        field.setKeyboardTracking(False)
        if not whole:
            field.textFromValue = lambda v: f"{v:g}"
        field.valueChanged.connect(lambda v: self.bar.set(name, v))
        self._add(name, words, field, hint, lambda v: field.setValue(v))

    def tick(self, name, words, hint=""):
        field = QCheckBox()
        field.clicked.connect(lambda on: self.bar.set(name, on))
        self._add(name, words, field, hint, field.setChecked)

    def choice(self, name, words, options, hint=""):
        field = QComboBox()
        for value, text in options.items():
            field.addItem(text, value)
        field.activated.connect(lambda _: self.bar.set(name, field.currentData()))
        self._add(name, words, field, hint, lambda v: field.setCurrentIndex(max(field.findData(v), 0)))

    def _add(self, name, words, field, hint, put):
        field.setObjectName(name)
        back = QToolButton(text="\u21ba", toolTip="Back to its starting value", objectName=f"reset {name}")
        back.clicked.connect(lambda: (self.bar.set(name, WATCH[name]), self.fill()))
        row = QHBoxLayout()
        row.addWidget(field, 1), row.addWidget(back)
        label = QLabel(words, toolTip=hint)
        field.setToolTip(hint)
        self.form.addRow(label, row)
        self.fields[name] = field, put

    def fill(self):
        for name, (field, put) in self.fields.items():
            field.blockSignals(True)
            put(self.bar.get(name))
            field.blockSignals(False)


class PulseSettings(Settings):
    def __init__(self, bar):
        super().__init__(bar, "Pulse")
        self.number("pulse_spikes", "Spikes per cell", "", 1, whole=True)
        self.number("pulse_every", "Time between them", " ms", 0)
        self.number("pulse_share", "Share of the cells that take part", " %", 0, high=100)
        flat = bar.home.document.network
        groups = sorted(p.path for node in flat.nodes for p in node.populations.values())
        pinned = bar.get("pulse_group")
        self.choice("pulse_group", "Which group", {"": "The selected one"} | {g: g for g in dict.fromkeys(
            [*groups, *([pinned] if pinned else [])])})
        self.fill()


class RunSettings(Settings):
    def __init__(self, bar):
        super().__init__(bar, "Run settings")
        self.number("full", "Fully bright at", " % of cells", 0.001, "The share of cells that must fire", high=100)
        self.number("fade", "Fade", " ms", 0.001, "How long a spike keeps a group lit, in network time")
        self.choice("curve", "Brightness curve", {"root": "Square root", "straight": "Straight"},
                    "Square root keeps quiet groups visible. Straight shows true proportions")
        self.number("rates", "Rates averaged over", " ms", 0.001, "For the firing rate lines")
        self.tick("save", "Save the network", "Turn it off for long runs, such as machine learning")
        self.number("save_every", "Save every", " ms", 0.001, "Shorter makes going back quicker")
        self.number("keep", "Keep the last", " saves", 0, "How many are kept before the oldest is dropped", whole=True)
        self.number("keep_spikes", "Spikes to keep with saving off", " ms", 0, "Older spikes are dropped. It can be 0")
        self.tick("no_drawing", "Run without drawing", "Shows only the time, and runs as fast as possible")
        self.memory = QLabel(objectName="note")
        self.form.addRow(self.memory)
        new = QPushButton("Use for new drawings", toolTip="Every drawing you make from now on starts with these")
        new.clicked.connect(self.use_for_new)
        self.box.addWidget(new, 0, Qt.AlignmentFlag.AlignLeft)
        self.fill()

    def fill(self):
        super().fill()
        self.count()

    def count(self):
        bar = self.bar
        network = bar.home.document.network
        size = 0
        for node in network.nodes:
            for p in node.populations.values():
                parts = p.settings.get("parts")
                size += (p.cells or 0) * (23 + 8 * (parts - 1 if isinstance(parts, int) else 0))
        size *= bar.get("keep") if bar.get("save") else 1
        self.memory.setText(f"The saves take about {size / 1e6:,.3g} MB of memory for this drawing.")

    def use_for_new(self):
        self.bar.window_.settings.setValue("watch", dict(self.bar.home.document.state["watch"]))
        self.bar.window_.say("New drawings will start with these settings.")


class ExportSettings(QDialog):
    """What to write, and where."""

    def __init__(self, bar):
        super().__init__(bar.window_, windowTitle="Export spikes")
        self.bar, self.live = bar, bar.live
        self.chosen = self._chosen()
        self.kind = QComboBox(objectName="kind")
        self.kind.addItem("NumPy, small and quick to read in Python", ".npz")
        self.kind.addItem("A table, for Excel, MATLAB and others", ".csv")
        self.which = QComboBox(objectName="which")
        self.which.addItem("All of them", False)
        if self.chosen:
            self.which.addItem(f"Only what is selected ({len(self.chosen)})", True)
        self.start, self.end = (QDoubleSpinBox(decimals=3, objectName=n, suffix=" ms") for n in ("start", "end"))
        for field, value in ((self.start, self.live.kept_from), (self.end, self.live.time)):
            field.setRange(0, self.live.time)
            field.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
            field.textFromValue = lambda v: f"{v:g}"
            field.setValue(value)
        self.volts = QCheckBox("In a second file", objectName="volts")
        self.volts.setEnabled(bool(self.live.probed))
        self.words = QLabel(objectName="note", wordWrap=True)
        form = QFormLayout()
        form.setVerticalSpacing(8)
        for words, field in (("Kind of file", self.kind), ("Groups", self.which), ("From", self.start), ("Until", self.end),
                             ("Voltages from probes", self.volts)):
            form.addRow(words, field)
        self.go = QPushButton("Export", default=True)
        self.go.clicked.connect(self.export)
        box = QVBoxLayout(self)
        box.setContentsMargins(18, 16, 18, 14)
        box.addLayout(form), box.addWidget(self.words), box.addWidget(self.go, 0, Qt.AlignmentFlag.AlignRight)
        self.start.valueChanged.connect(self._say), self.end.valueChanged.connect(self._say)
        self.which.activated.connect(self._say)
        self._say()

    def _chosen(self):
        page, under = self.bar.page, self.live.places.under
        names = [page.prefix + k for k in page.canvas.selection if k in page.document.view.parts]
        some = {p for name in names for p in under(name)}
        return [p for p in self.live.places.order if p in some]

    def parts(self):
        return self.chosen if self.which.currentData() else self.live.places.order

    def _say(self, _=None):
        count = 0
        for p in self.parts():
            [(group, low, high)] = self.live.places.parts[p]
            count += len(self.live.history.get(group, self.start.value(), self.end.value(), low, high)[0])
        words = f"{count:,} spikes."
        if self.live.kept_from:
            words += f" Spikes are kept from {self.live.kept_from:,.1f} ms on, because saving is off."
        self.words.setText(words)

    def export(self, _=None):
        path = self.bar.home.document.path
        path = path.with_name(f"{self.bar.home.document.name}.spikes{self.kind.currentData()}")
        name, _ = QFileDialog.getSaveFileName(self, "Export spikes", str(path), f"*{self.kind.currentData()}")
        if name:
            self.write(name if name.endswith(self.kind.currentData()) else name + self.kind.currentData())

    def write(self, name):
        """Copy what is needed, then write it beside the window."""
        start, end, window = self.start.value(), self.end.value(), self.bar.window_
        spikes = export.gather(self.live, self.parts(), start, end)
        volts = export.voltages(self.live, start, end) if self.volts.isChecked() else None
        done = []

        def work():
            try:
                export.write_spikes(spikes, name)
                if volts is not None:
                    export.write_voltages(volts, export.second_name(name))
                done.append("")
            except OSError as error:
                done.append(str(error))
        thread = threading.Thread(target=work, name="export")
        thread.start()
        self.accept()
        timer = QTimer(window, interval=30)

        def look():
            if not thread.is_alive():
                timer.stop()
                timer.deleteLater()
                more = f" and {export.second_name(name).name}" if volts is not None else ""
                window.tell("Export spikes", done[0]) if done[0] else \
                    window.say(f"Wrote {len(spikes['time_ms']):,} spikes to {Path(name).name}{more}.")
        window.say("Writing the spikes.")
        timer.timeout.connect(look)
        timer.start()
        return thread

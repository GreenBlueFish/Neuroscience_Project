"""The settings of whatever is selected, built from the format tables in colfile.

A field added to those tables shows up here by itself. Only its unit and a nicer
label come from the two small tables below.
"""

import copy
import json
import math
from pathlib import Path

from colfile import fields as F
from colfile.network import merge
from colfile.sizes import synapse_count
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QToolButton,
                               QVBoxLayout, QWidget)

from . import view as V
from .document import GONE, Refused, get
from .theme import PAINTS

UNITS = {
    "C": "pF", "tau_m": "ms", "E_leak": "mV", "threshold": "mV", "reset": "mV", "refractory": "ms",
    "k": "pA/mV\u00b2", "v_rest": "mV", "v_threshold": "mV", "a": "1/ms", "b": "nS", "c": "mV", "d": "pA",
    "v_peak": "mV", "start_voltage": "mV", "length": "\u00b5m", "diameter": "\u00b5m",
    "membrane_resistance": "\u03a9\u00b7cm\u00b2", "inner_resistance": "\u03a9\u00b7cm",
    "membrane_capacitance": "\u00b5F/cm\u00b2", "rest": "mV", "coupling": "nS", "weight": "pA", "delay": "ms",
    "tau": "ms", "tau_recover": "ms", "tau_facilitate": "ms", "tau_plus": "ms", "tau_minus": "ms",
    "w_max": "pA", "rate": "Hz", "start": "ms", "step": "ms", "size": "pA",
}
LABELS = {
    "id": "Name", "cells": "Cells", "share": "Share of n", "n": "Cells, n", "full_n": "Full size", "calm": "Calm small columns",
    "parts": "Parts per cell",
    "solver": "Method", "start_voltage": "Start voltage", "site": "Lands on", "p": "Chance, p",
    "from": "From", "to": "To", "self": "To itself", "sub": "Per sublayer", "p_scale": "Scale p by",
    "short_term": "Short-term", "on": "Watches", "what": "Records", "cell": "Cell number", "use": "Made from",
    "lands": "Lands on", "dir": "Direction", "run": "Running", "ext": "Extra",
}
START = {       # what a rule starts with when it is chosen
    "depress_facilitate": {"U": 0.5, "tau_recover": 800, "tau_facilitate": 0},
    "stdp": {"a_plus": 0.01, "a_minus": 0.012, "tau_plus": 20, "tau_minus": 20, "w_max": 200},
}
KEPT = ("id", "kind", "layer", "from", "to", "share", "use", "on", "at")       # an item is nothing without these
TICK = (Path(__file__).parent / "tick.svg").as_posix()
ONLY_LIF = ("exact", "exponential_euler")
NOT_BUILT = ("dormand_prince",)
YOURS = "Your own"
LONG = {"notes": 5, "label": 1}         # text that can run on, and the lines it shows when empty
LATER = ("sources", "readouts", "tasks", "ext")
NEW_ITEM = {"on": "", "at": ""}         # what a new entry of a list starts with, besides its name
ON_CANVAS = ("populations", "devices", "chips", "wires", "pins", "format")


def label_of(name):
    return LABELS.get(name, name.replace("_", " ").capitalize() if len(name) > 2 else name)


class Said:
    """Collects what the format tables say about one value."""
    references = None

    def __init__(self):
        self.words = []

    def __call__(self, code, path, message, fix=""):
        self.words.append(message)


def complaint(field, value):
    said = Said()
    field.check(value, "", said, True)
    return said.words[0] if said.words else ""


def tidy_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return json.dumps(value) if not isinstance(value, str) else value
    return f"{value:.10g}"


def parse(text):
    """A number from what was typed, or None."""
    text = text.strip().replace("\u2212", "-")
    try:
        return int(text)
    except ValueError:
        pass
    try:
        value = float(text)
        return value if math.isfinite(value) else None
    except ValueError:
        return None


def effective(document, path):
    """The settings in force at a place in the file, with every default filled in."""
    chip = document.chip
    item = get(document.state, path)
    own = item if isinstance(item, dict) else {}
    usual = chip.get("defaults") if isinstance(chip.get("defaults"), dict) else {}
    part = {k: v if isinstance(v, dict) else {} for k, v in usual.items()}
    kind = path[1] if len(path) > 1 else ""
    if kind == "populations" or path[1:3] == ("defaults", "population"):
        out = merge(F.POPULATION_DEFAULTS, {"dendrite": part.get("dendrite", {})})
        if kind == "populations":
            whole = get(document.state, path[:3])
            out = merge(merge(out, part.get("population", {})), {k: v for k, v in whole.items() if k != "sub"})
            if len(path) > 3:
                out = merge(out, {k: v for k, v in own.items() if k != "share"})
                out.pop("share", None), out.pop("cells", None)
                layer = V.layers_of(chip).get(whole.get("layer"))
                sub = next((s for s in V.sublayers_of(layer) if s["id"] == path[4]), {})
                out["share"] = V.part_share(whole, sub)
        else:
            out = merge(out, own)
        model = out.get("model") if isinstance(out.get("model"), dict) else {}
        name = model.get("name")
        built_in = F.MODEL_DEFAULTS.get(name, {}) if isinstance(name, str) else {}
        out["model"] = built_in | model
        rest = out["model"].get(F.RESTING.get(name) if isinstance(name, str) else None)
        if rest is not None:
            out.setdefault("start_voltage", rest)
            out["dendrite"] = {"rest": rest} | (out["dendrite"] if isinstance(out.get("dendrite"), dict) else {})
        if kind == "populations":
            out.setdefault("parts", 2 if out.get("kind") == "pyramidal" else 1)
        return out
    if kind == "wires" or path[1:3] == ("defaults", "wire"):
        out = merge(F.WIRE_DEFAULTS, part.get("wire", {}) if kind == "wires" else {})
        return merge(out, own)
    if path[1:3] == ("defaults", "dendrite"):
        return merge(F.POPULATION_DEFAULTS["dendrite"], own)
    if len(path) == 1:
        run = own.get("run") if isinstance(own.get("run"), dict) else {}
        built_in = {k: effective(document, ("chip", "defaults", k)) for k in ("population", "wire", "dendrite")}
        return own | {"run": F.RUN_DEFAULTS | run, "defaults": built_in}
    if kind == "pins" and "lands" in path:
        return {"site": "soma"} | own
    return own


class Bind:
    """One setting of one or more items at once."""

    def __init__(self, inspector, bases, path, field, tags=()):
        self.inspector, self.document = inspector, inspector.document
        self.bases, self.path, self.field, self.tags = bases, path, field, tags

    def below(self, name, field, tags=()):
        return Bind(self.inspector, self.bases, (*self.path, name), field, (*self.tags, *tags))

    def own(self):
        return [get(self.document.state, (*b, *self.path), GONE) for b in self.bases]

    def shown(self):
        return [get(self.inspector.effective(b), self.path) for b in self.bases]

    @property
    def mixed(self):
        first, *rest = self.shown()
        return any(v != first for v in rest)

    @property
    def value(self):
        return None if self.mixed else self.shown()[0]

    @property
    def is_own(self):
        return any(v is not GONE for v in self.own())

    def set(self, value):
        """Write it for every selected item. A model or rule keeps its name beside its settings."""
        d = self.document
        with d.step("Setting"):
            for base, shown in zip(self.bases, [self.inspector.effective(b) for b in self.bases]):
                if value is not GONE:
                    for depth, tag in self.tags:
                        at = (*base, *self.path[:depth])
                        if depth < len(self.path) and get(d.state, (*at, tag), GONE) is GONE:
                            d.set((*at, tag), get(shown, (*self.path[:depth], tag)))
                d.set((*base, *self.path), value if value is GONE else copy.deepcopy(value))
                for depth in range(len(self.path) - 1, 0, -1):          # leave no empty shells
                    at = (*base, *self.path[:depth])
                    if value is GONE and get(d.state, at) == {}:
                        d.set(at, GONE)


class Entry(QLineEdit):
    """A box for one number or text. It turns red when the value is not allowed."""

    def __init__(self, bind, number=False, unit=""):
        super().__init__()
        self.bind, self.number = bind, number
        self.setObjectName("/".join(map(str, bind.path)))
        value = bind.value
        self.before = "" if value is None else tidy_number(value)
        self.setText(self.before)
        if bind.mixed:
            self.setPlaceholderText("mixed")
        self.setProperty("faded", not bind.is_own)
        self.mark(complaint(bind.field, value) if value is not None and bind.field else "")
        self.editingFinished.connect(self.done)
        self.unit = QLabel(unit, self, objectName="note")
        self.unit.adjustSize()
        self.setTextMargins(0, 0, self.unit.width() + 4 if unit else 0, 0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.unit.move(self.width() - self.unit.width() - 7, (self.height() - self.unit.height()) // 2)

    def mark(self, words):
        self.setProperty("bad", bool(words))
        self.setToolTip(words)
        self.style().unpolish(self), self.style().polish(self)
        if self.isVisible():
            self.bind.inspector.said.emit(words)

    def done(self):
        text = self.text().strip()
        if text == self.before:
            return
        if not text:
            self.before = text
            return self.bind.set(GONE)
        value = parse(text) if self.number else text
        if value is None:
            return self.mark(f'"{text}" is not a number. The old value is still in use.')
        self.before = text
        self.bind.set(value)


class Choice(QComboBox):
    def __init__(self, bind, options, value, pick):
        super().__init__()
        self.setObjectName("/".join(map(str, bind.path)))
        self.addItems(options)
        if value not in options:
            self.insertItem(0, "mixed" if bind.mixed else "" if value is None else str(value))
            self.setCurrentIndex(0)
        else:
            self.setCurrentText(value)
        self.setProperty("faded", not bind.is_own)
        self.activated.connect(lambda _: pick(self.currentText()) if self.currentText() != value else None)

    def wheelEvent(self, event):
        event.ignore()          # scrolling the panel must not change a setting


class Page(QPlainTextEdit):
    """A box for text that runs on. It grows with what is in it, and opens large in a window."""

    def __init__(self, bind, least=1, most=16):
        super().__init__()
        self.bind, self.least, self.most = bind, least, most
        self.setObjectName("/".join(map(str, bind.path)))
        self.setTabChangesFocus(True)
        self.setProperty("faded", not bind.is_own)
        value = bind.value
        self.before = "" if value is None else self.write(value)
        self.setPlainText(self.before)
        self.setPlaceholderText("mixed" if bind.mixed else "nothing yet")
        self.setProperty("bad", bool(value is not None and complaint(bind.field, value)))
        self.document().documentLayout().documentSizeChanged.connect(lambda _: self.fit())
        self.fit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()              # a different width breaks the lines in other places

    def fit(self):
        lines = max(self.least, min(self.most, int(self.document().size().height())))
        self.setFixedHeight(self.fontMetrics().lineSpacing() * lines + 16)

    def write(self, value):
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)

    def read(self, text):
        return text

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.done()

    def done(self):
        text = self.toPlainText().strip()
        if text == self.before.strip():
            return True
        try:
            value = self.read(text) if text else GONE
        except ValueError as error:
            self.setProperty("bad", True)
            self.style().unpolish(self), self.style().polish(self)
            self.bind.inspector.said.emit(f"This is not valid yet: {error}. The old value is still in use.")
            return False
        self.before = text
        self.bind.set(value)
        return True

    def enlarge(self, title):
        """The same text in a window of its own, as large as you like."""
        dialog = QDialog(self.window(), windowTitle=title)
        dialog.resize(720, 520)
        big = QPlainTextEdit(self.toPlainText(), objectName="large")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept), buttons.rejected.connect(dialog.reject)
        box = QVBoxLayout(dialog)
        box.addWidget(big, 1), box.addWidget(buttons)

        def keep():
            self.setPlainText(big.toPlainText())
            self.done()
        dialog.accepted.connect(keep)
        return dialog


class Json(Page):
    """For settings that can hold anything at all: edited as text."""

    def write(self, value):
        return json.dumps(value, ensure_ascii=False, indent=2)

    def read(self, text):
        return json.loads(text)


class Inspector(QScrollArea):
    said = Signal(str)
    open_column = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.canvas = self.document = None
        self.open_groups = {"model", "run", "lands", "on"}
        self.later = QTimer(self, singleShot=True, interval=0, timeout=self.rebuild)
        self._known = {}

    def look_at(self, canvas):
        self.canvas = canvas
        self.document = canvas.document if canvas else None
        self.rebuild()

    def refresh(self):
        self._known = {}
        self.later.start()

    def effective(self, base):
        if base not in self._known:
            self._known[base] = effective(self.document, base)
        return self._known[base]

    # -- building --------------------------------------------------------------------

    def rebuild(self):
        focus = self.focusWidget()
        held = focus.objectName() if focus and focus.hasFocus() else ""
        scroll = self.verticalScrollBar().value()
        self._known = {}
        page = QWidget()
        page.setObjectName("page")
        self.rows = QVBoxLayout(page)
        self.rows.setContentsMargins(14, 12, 12, 14)
        self.rows.setSpacing(5)
        if self.document:
            self._fill()
        self.rows.addStretch(1)
        old = self.takeWidget()
        self.setWidget(page)
        if old:
            old.deleteLater()
        self.verticalScrollBar().setValue(scroll)
        if held:
            again = page.findChild(QWidget, held)
            if again:
                again.setFocus()
                if isinstance(again, QLineEdit):
                    again.selectAll()
                elif isinstance(again, QPlainTextEdit):
                    again.moveCursor(again.textCursor().MoveOperation.End)

    def _title(self, name, words=""):
        title = QLabel(name)
        title.setObjectName("title")
        title.setWordWrap(True)
        self._wide(title)
        if words:
            self._note(words)

    def _note(self, words):
        note = QLabel(words)
        note.setObjectName("note")
        note.setWordWrap(True)
        self._wide(note)
        return note

    def _wide(self, widget, indent=0):
        if indent:
            row = QHBoxLayout()
            row.addSpacing(indent * 12)
            row.addWidget(widget, 1)
            self.rows.addLayout(row)
        else:
            self.rows.addWidget(widget)

    def _reset(self, bind):
        """The button that goes back to the default, when there is something to take back."""
        if bind is None or not bind.is_own or bind.path[-1] in KEPT or bind.path == ("name",) \
                or bind.path[0] == "layers":
            return None
        reset = QToolButton(text="\u21ba", toolTip="Go back to the default")
        reset.setObjectName("reset " + "/".join(map(str, bind.path)))
        reset.clicked.connect(lambda: bind.set(GONE))
        return reset

    def _line(self, name, widget, bind=None, indent=0, extra=None):
        """A name, a box, and up to two small buttons. The box takes all the room there is."""
        row = QHBoxLayout()
        row.setSpacing(6)
        label = QLabel(name)
        label.setIndent(indent * 12)
        label.setFixedWidth(104)
        label.setWordWrap(True)
        if bind is not None:
            label.setProperty("faded", not bind.is_own)
        widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        widget.setMinimumWidth(60)
        row.addWidget(label), row.addWidget(widget, 1)
        tools = [t for t in (extra, None if isinstance(extra, QLabel) else self._reset(bind)) if t]
        for tool in tools:
            if isinstance(tool, QToolButton):
                tool.setAutoRaise(True)
                tool.setFixedWidth(22)
            row.addWidget(tool)
        row.addSpacing(28 * (2 - len(tools)) if len(tools) < 2 else 0)
        self.rows.addLayout(row)

    def _long(self, name, box, bind, indent=0):
        """A name with a box under it, as wide as the panel, that opens in a window."""
        row = QHBoxLayout()
        label = QLabel(name)
        label.setIndent(indent * 12)
        label.setProperty("faded", not bind.is_own)
        large = QToolButton(text="\u2922", toolTip="Open in a larger window")
        large.setObjectName("large " + "/".join(map(str, bind.path)))
        large.setAutoRaise(True)
        large.clicked.connect(lambda: box.enlarge(name).open())
        row.addWidget(label, 1)
        for tool in (large, self._reset(bind)):
            if tool:
                tool.setAutoRaise(True)
                tool.setFixedWidth(22)
                row.addWidget(tool)
        self.rows.addLayout(row)
        self._wide(box, indent)

    def _fill(self):
        view, keys = self.document.view, sorted(self.canvas.selection)
        parts = [k for k in keys if k in view.parts]
        lines = [k for k in keys if k in view.lines]
        if parts:                       # with both selected, the parts come first
            groups = {}
            for k in parts:
                groups.setdefault((view.parts[k].group, "@" in k), []).append(k)
            group = max(groups.values(), key=len)
            self._parts(group, len(keys))
            wires = [k for k in lines if view.lines[k].kind == "wire"]
            return self._color(wires, "Wire colour") if wires else None
        if lines:
            groups = {}
            for k in lines:
                groups.setdefault(view.lines[k].kind, []).append(k)
            return self._lines(max(groups.values(), key=len))
        self._column()

    def _parts(self, keys, among):
        d, view = self.document, self.document.view
        first = view.parts[keys[0]]
        bases = [d.at(k) for k in keys]
        if len(keys) > 1:
            self._title(f"{len(keys)} selected", "A change here goes to all of them." +
                        (f" {among - len(keys)} of another kind are left alone." if among > len(keys) else ""))
        if first.group == "cell":
            table = F._sub_population if "@" in first.key else F.POPULATION
            if len(keys) == 1:
                where = view.band(first.band)
                self._title(first.id, f"{label_of(first.kind)}, in {where.label if where else first.band}")
                self._name(first.id)
                self._cell_count(first)
            self._fields(bases, table, skip=("id", "sub", *(() if "@" in first.key else ("cells", "share"))))
            if len(keys) == 1:
                self._shares(first)
            self._color(keys)
        elif first.group == "device":
            kinds = {view.parts[k].kind for k in keys}
            if len(keys) == 1:
                self._title(first.label, label_of(first.kind))
                self._probe_name(first) if first.kind == "probe" else self._name(first.id)
            if len(kinds) == 1 and first.kind in F.DEVICE.kinds:
                self._fields(bases, F.DEVICE.kinds[first.kind], skip=("id", "kind"))
            self._color(keys)
        elif first.group == "chip":
            if len(keys) == 1:
                self._title(first.id, f"A copy of {first.detail}")
                self._name(first.id)
            self._fields(bases, F.CHIP_REF, skip=("id", "overrides", "array"))
            if len(keys) == 1:
                self._note(self._calm_words(first.id))
                self._pins_used(first)
                button = QPushButton("Open this column")
                button.clicked.connect(lambda: self.open_column.emit(first.id))
                self._wide(button)
            self._note("Differences between copies are kept as they are. Editing them comes in stage 5.")
            self._fields(bases, F.CHIP_REF, only=("array", "overrides"))
            self._color(keys)
        else:
            if len(keys) == 1:
                self._title(first.label, "An input of this column" if first.kind == "in" else "An output of this column")
                self._name(first.id)
            if len({view.parts[k].kind for k in keys}) == 1:
                self._fields(bases, F.PIN.kinds.get(first.kind, F.PIN.any_kind), skip=("id", "dir"))

    def _lines(self, keys):
        d, view = self.document, self.document.view
        lines = [view.lines[k] for k in keys]
        first = lines[0]
        ids = list(dict.fromkeys((line.id, line.index) for line in lines))
        bases = list(dict.fromkeys(d.at(k) for k in keys))
        if len(ids) > 1:
            self._title(f"{len(ids)} wires selected", "A change here goes to all of them.")
        if first.kind == "wire":
            item = d.find(first.id)[2]
            if len(ids) == 1:
                self._title(first.id, f"{item.get('from')} to {item.get('to')}")
                self._name(first.id)
                self._synapses(first)
            skip = {"id", "chips"}
            to_pin = [bool(view.lines[k].b_pin) for k in keys]
            device = [view.parts[view.lines[k].a].group == "device" for k in keys]
            if all(to_pin):
                skip |= {"p", "site"}
            else:
                skip |= {"p_scale"}
            if all(device):
                skip |= {"cells", "p", "count", "self"}
            else:
                rules = {self.effective(b).get("cells") for b in bases}
                skip |= {"count"} if not rules & {"fixed_in", "fixed_out"} else set()
                skip |= {"p"} if not rules & {"random", "random_multi"} else set()
            shown = {name for b in bases for name in (get(d.state, b) or {})}
            self._fields(bases, F.WIRE, skip=skip - (shown - {"id"}))
            self._color(keys)
            if len(keys) == 1 and self.canvas.can_divide(keys[0]):
                self._button("Divide wire", lambda: self.canvas.divide(keys[0]))
        elif first.kind == "land":
            if len(ids) == 1:
                self._title(f"{first.id} to {first.b}", "Where this input lands")
            self._fields(bases, F.PIN.kinds["in"].fields["lands"].item)
        elif first.kind == "record":
            self._title(f"{first.id} watches {first.a}", "This changes nothing in the network.")
        else:
            self._title(f"{first.a} to {first.id}", "The cells behind this output.")
        if any(d.state["bends"].get(k) for k in keys):
            self._button("Route again", lambda: self._route_again(keys))

    def _button(self, words, action):
        button = QPushButton(words)
        button.clicked.connect(action)
        self._wide(button)

    def _route_again(self, keys):
        with self.document.step("Route again"):
            for k in keys:
                self.document.bend(k, None)

    def _column(self):
        d = self.document
        self._title(d.name, "The whole column. Select a part or a wire to see its settings.")
        base = ("chip",)
        self._fields([base], F.CHIP, skip=(*ON_CANVAS, *LATER))
        used = any(k in d.chip for k in LATER)
        if self._fold("later", "For later stages", not used):
            self._fields([base], F.CHIP, only=LATER)

    def _color(self, keys, words="Colour"):
        """The colour of parts or wires on the canvas. It says nothing about the network."""
        d, view = self.document, self.document.view
        names = {(view.parts.get(k) or view.lines[k]).id for k in keys}
        now = {d.state["colors"].get(n) for n in names}
        value = "mixed" if len(now) > 1 else (now.pop() or "none").capitalize()
        box = QComboBox(objectName=words.lower().replace("colour", "color"))
        box.addItems([*(["mixed"] if value == "mixed" else []), "None", *(n.capitalize() for n in PAINTS)])
        box.setCurrentText(value)
        box.activated.connect(lambda _: box.currentText() == "mixed" or d.paint(
            keys, None if box.currentText() == "None" else box.currentText().lower()))
        self._line(words, box)

    # -- one item's own rows -------------------------------------------------------------

    def _name(self, name):
        box = QLineEdit(name)
        box.setObjectName("id")

        def done():
            new = box.text().strip()
            if new == name or not new:
                return box.setText(name)
            key_of = {k for k in self.canvas.selection}
            try:
                self.document.rename(name, new)
            except Refused as error:
                box.setProperty("bad", True)
                box.style().unpolish(box), box.style().polish(box)
                return self.said.emit(str(error))
            view = self.document.view
            self.canvas.selection = {k for k in {*view.parts, *view.lines}
                                     if (view.parts.get(k) or view.lines.get(k)).id == new
                                     and (k.partition("@")[2] in {o.partition("@")[2] for o in key_of})}
            self.canvas.chosen.emit()
            self.said.emit("Renamed. Random draws are tied to names, so this one gets new random values.")
        box.editingFinished.connect(done)
        self._line("Name", box)

    def _probe_name(self, part):
        box = QLineEdit(part.label)
        box.setObjectName("id")
        box.setToolTip(f"Any words you like. In Python this probe is {part.id}")

        def done():
            try:
                self.document.label_probe(part.id, box.text())
            except Refused as error:
                self.said.emit(str(error))
        box.editingFinished.connect(done)
        self._line("Name", box)

    def _cell_count(self, part):
        """Cells or share, never both, with a switch between them."""
        bind = Bind(self, [self.document.at(part.id)], (), None)
        item = self.effective(self.document.at(part.id))
        name = "share" if "share" in item and "cells" not in item else "cells"
        other = "cells" if name == "share" else "share"
        box = bind.below(name, F.POPULATION.fields[name])
        swap = QToolButton(text="\u21c4", toolTip="Use a share of the column's n" if name == "cells"
                           else "Use a fixed number of cells")
        swap.setObjectName("swap")
        swap.setAutoRaise(True)
        count = self._cells_of(part.id)

        def change():
            with self.document.step("Setting"):
                box.set(GONE)
                bind.below(other, F.POPULATION.fields[other]).set(1 if other == "share" else count or 100)
        swap.clicked.connect(change)
        self._line(label_of(name), Entry(box, True), box, extra=swap)
        here = self._cells_of(part.key)
        if here is not None and (name == "share" or part.key != part.id):
            words = f"{here:,} cells" + (f" of {count:,}" if part.key != part.id and count is not None else "")
            self._note(words)

    def _cells_of(self, key):
        """How many cells a population or a sublayer of it has, if that is known yet."""
        name, _, part = key.partition("@")
        nodes = self.document.network.nodes
        population = nodes[0].populations.get(name) if nodes else None
        if not population:
            return None
        if part:
            return next((p.cells for p in population.parts if p.name == part), None)
        return population.cells

    def _calm_words(self, box):
        """What calm does to a box now, wherever that was decided."""
        node = next((n for n in self.document.network.nodes if n.path == box), None)
        if node is None:
            return "Calm needs the column's file."
        full = f"Its full size is {node.full_n:,} cells." if isinstance(node.full_n, int) else "It has no full size, so calm has no effect."
        return f"This column is {'calmed' if node.calm is True else 'not calmed'} now. {full}"

    def _times_of(self, name):
        """How many times over a group connects, in a calmed column."""
        nodes = self.document.network.nodes
        population = nodes[0].populations.get(name) if nodes else None
        return population.times if population else 1

    def _shares(self, part):
        """How a population is shared between the parts of a split layer."""
        _, i, item = self.document.find(part.id)
        layer = V.layers_of(self.document.chip).get(item.get("layer"))
        if not V.is_apart(layer):
            return
        self._note(f"How {part.id} is shared out")
        base = ("chip", "populations", i)
        for sub in V.sublayers_of(layer):
            bind = Bind(self, [(*base, "sub", sub["id"])], ("share",), F._sub_population.fields["share"])
            self._line(f"In {sub['id']}", Entry(bind, True), bind, indent=1)

    def _pins_used(self, part):
        self._note("Wires on each pin")
        lines = self.document.view.lines.values()
        for pin, label, way, _ in part.pins:
            count = sum((line.a, line.a_pin) == (part.key, pin) or (line.b, line.b_pin) == (part.key, pin)
                        for line in lines)
            number = QLabel(str(count) if count else "none")
            number.setAlignment(Qt.AlignmentFlag.AlignRight)
            number.setProperty("faded", not count)
            self._line(label, number, indent=1)

    def _synapses(self, line):
        """About how many synapses a wire makes."""
        a, b = self.document.view.parts[line.a], self.document.view.parts[line.b]
        item = self.effective(self.document.at(line.key))
        if a.group != "cell" or b.group != "cell":
            return
        n, m = self._cells_of(a.id), self._cells_of(b.id)
        rule, p, count = item.get("cells"), item.get("p"), item.get("count")
        if n is None or m is None:
            return
        times = self._times_of(a.id)
        about = {"random": lambda: n * m * min(1, p * times), "random_multi": lambda: synapse_count(p, n, m, times),
                 "fixed_in": lambda: count * m, "fixed_out": lambda: count * n,
                 "one_to_one": lambda: n, "all": lambda: n * m}.get(rule)
        try:
            count = about()
            self._note(f"About {round(count):,} synapses, from {n:,} cells to {m:,}. "
                       f"Each cell gets about {count / m:,.3g}")
            if times > 1 and rule == "random" and p * times > 1:
                self._note(f"Calm would need {n * p * times:,.0f} for each cell, but this rule connects a pair only once.")
        except (TypeError, ValueError, ZeroDivisionError):
            pass

    # -- from the format tables to boxes ---------------------------------------------------

    def _fields(self, bases, table, skip=(), only=None):
        root = Bind(self, bases, (), table)
        for name, field in table.fields.items():
            if name not in skip and (only is None or name in only):
                self._field(root.below(name, field), field, name, 0)

    def _field(self, bind, field, name, indent):
        label = "Rule" if name == "cells" and isinstance(field, F.Choice) else label_of(name)
        if isinstance(field, F.Partial):
            field = field.inner
        if name == "solver":
            return self._solver(bind, label, indent)
        if isinstance(field, F.Choice):
            box = Choice(bind, list(field.options), bind.value, bind.set)
            return self._line(label, box, bind, indent=indent)
        if isinstance(field, F.Flag):
            box = QCheckBox()
            box.setObjectName("/".join(map(str, bind.path)))
            value = bind.value
            if name == "calm" and not bind.is_own:          # what is around a box decides for it
                nodes = {n.path: n.calm for n in self.document.network.nodes}
                value = any(nodes.get(get(self.document.state, (*b, "id"))) is True for b in bind.bases)
            box.setChecked(bool(value))
            box.clicked.connect(bind.set)
            return self._line(label, box, bind, indent=indent)
        if isinstance(field, F.Number):
            return self._number(bind, field, name, label, indent)
        if isinstance(field, F.Tagged):
            return self._tagged(bind, field, label, indent)
        if isinstance(field, F.Or):
            return self._either(bind, field, name, label, indent)
        if isinstance(field, F.Object):
            return self._group(bind, field, label, indent)
        if name in LONG:
            return self._long(label, Page(bind, LONG[name]), bind, indent)
        if isinstance(field, F.Text):
            return self._line(label, Entry(bind), bind, indent=indent)
        if isinstance(field, F.List) and isinstance(_inside(field.item), F.Object):
            return self._list(bind, _inside(field.item), name, label, indent)
        if isinstance(field, F.List) and isinstance(field.item, F.Text):
            return self._line(label, Words(bind), bind, indent=indent)
        if isinstance(field, F.Map) and isinstance(field.item, F.Text):
            return self._notes_by_name(bind, field, label, indent)
        self._long(label, Json(bind), bind, indent)

    def _unit(self, bind, name):
        if name == "length" and bind.path[0] in ("length", "run"):
            return "ms"             # of a stimulator or a run, not of a dendrite
        if name == "size" and "spikes" in {self.effective(b).get("pattern") for b in bind.bases}:
            return "Hz"
        return UNITS.get(name, "")

    def _number(self, bind, field, name, label, indent):
        values, unit = bind.shown(), self._unit(bind, name)
        if not field.spread:
            return self._line(label, Entry(bind, True, unit), bind, indent)
        spread = all(F.is_spread(v) for v in values)
        toggle = QToolButton(text="\u00b1", checkable=True, checked=spread,
                             toolTip="One number, or a mean with a variance")
        toggle.setObjectName("spread " + "/".join(map(str, bind.path)))
        toggle.setAutoRaise(True)

        def change(on):
            if on:
                mean = V.number(bind.value, 0)
                bind.set({"dist": "gaussian", "mean": mean, "variance": round((abs(mean) * 0.1) ** 2, 6) or 1})
            else:
                bind.set(V.number(get(values[0], ("mean",)), 0))
        toggle.clicked.connect(change)
        if not spread:
            return self._line(label, Entry(bind, True, unit), bind, indent, toggle)
        title = QLabel("gaussian")
        title.setObjectName("note")
        self._line(label, title, bind, indent, toggle)

        def edit(key):
            """A change inside a spread writes the whole spread, so a default is copied first."""
            inner = bind.below(key, F.SPREAD.fields[key])

            def write(value, plain=inner.set):
                with self.document.step("Setting"):
                    if not bind.is_own:
                        bind.set(bind.shown()[0])
                    plain(value)
            inner.set = write
            return inner
        for key in ("mean", "variance"):
            inner = edit(key)
            words = unit
            if key == "variance":
                variance = get(values[0], ("variance",))
                words = "" if bind.mixed or V.number(variance, -1) < 0 else f"sd {math.sqrt(variance):.4g}"
            self._line(key.capitalize(), Entry(inner, True, words), inner, indent + 1, extra=QLabel())
        for key, words in (("min", "Lowest"), ("max", "Highest"), ("source", "Source")):
            inner = edit(key)
            box = Entry(inner, key != "source", unit if key != "source" else "")
            box.setPlaceholderText("none")
            self._line(words, box, inner, indent + 1, extra=QLabel())
        if any(isinstance(get(v, ("data",)), dict) for v in values):
            def back():
                with self.document.step("Reset to data"):
                    for base in bind.bases:
                        at = (*base, *bind.path)
                        now = get(self.document.state, at) or get(self.effective(base), bind.path)
                        if isinstance(now.get("data"), dict):
                            self.document.set(at, now | {k: now["data"].get(k) for k in ("mean", "variance")})
            self._button("Reset to data", back)

    def _solver(self, bind, label, indent):
        models = {get(self.effective(b), ("model", "name")) for b in bind.bases}
        options = [o for o in bind.field.options if o not in NOT_BUILT and
                   (o not in ONLY_LIF or models == {"lif"})]
        self._line(label, Choice(bind, options, bind.value, bind.set), bind, indent=indent)

    def _tagged(self, bind, field, label, indent):
        """A model, a rule or a shape: first which one, then its settings."""
        tag, value = field.tag, bind.value
        names = [get(v, (tag,)) for v in bind.shown()]
        name = names[0] if len(set(map(str, names))) == 1 else None
        mine = isinstance(name, str) and name.startswith("plugin:")
        options = [*field.kinds, *([YOURS] if field.plugins else [])]

        def pick(new):
            if new == YOURS:
                bind.set({tag: "plugin:my_model"})
            else:
                old = value.get("tau") if isinstance(value, dict) and tag == "shape" else None
                bind.set({tag: new} | START.get(new, {}) | ({"tau": old} if old is not None else {}))
        box = Choice(bind, options, YOURS if mine else name, pick)
        self._line(label, box, bind, indent=indent)
        inner = Bind(self, bind.bases, bind.path, field, (*bind.tags, (len(bind.path), tag)))
        if mine:
            return self._own_model(inner, tag, name, indent)
        if name in field.kinds:
            for key, kind in field.kinds[name].fields.items():
                if key != tag:
                    self._field(inner.below(key, kind), kind, key, indent + 1)

    def _own_model(self, bind, tag, name, indent):
        """A model you wrote: its name, and as many settings as it needs."""
        box = QLineEdit(name.removeprefix("plugin:"))
        box.setObjectName("plugin name")
        box.editingFinished.connect(lambda: box.text().strip() and bind.below(tag, F.TEXT).set(
            "plugin:" + box.text().strip()))
        self._line("Its name", box, indent=indent + 1)
        names = dict.fromkeys(k for v in bind.shown() if isinstance(v, dict) for k in v if k != tag)
        for key in names:
            self._number(bind.below(key, F.VALUE), F.VALUE, "", key, indent + 1)
        new = QLineEdit(placeholderText="add a setting")
        new.setObjectName("add setting")

        def add():
            key = new.text().strip()
            if key and key not in names and key != tag:
                bind.below(key, F.VALUE).set(0)
        new.editingFinished.connect(add)
        self._line("", new, indent=indent + 1)

    def _either(self, bind, field, name, label, indent):
        """One fixed word, or something with settings of its own."""
        value, other = bind.value, field.other
        if isinstance(other, F.Tagged):
            options = [field.word, *other.kinds, *([YOURS] if other.plugins else [])]
            now = field.word if value == field.word else get(value, (other.tag,))
            mine = isinstance(now, str) and now.startswith("plugin:")

            def pick(new):
                bind.set(new if new == field.word else {other.tag: "plugin:my_rule"} if new == YOURS
                         else {other.tag: new} | START.get(new, {}))
            self._line(label, Choice(bind, options, YOURS if mine else now, pick), bind, indent=indent)
            inner = Bind(self, bind.bases, bind.path, other, (*bind.tags, (len(bind.path), other.tag)))
            if mine:
                self._own_model(inner, other.tag, now, indent)
            elif now in other.kinds:
                for key, kind in other.kinds[now].fields.items():
                    if key != other.tag:
                        self._field(inner.below(key, kind), kind, key, indent + 1)
        elif isinstance(other, F.Object):           # where a wire lands
            keys = list(other.fields)
            now = field.word if value == field.word else next((k for k in keys if get(value, (k,)) is not None), None)
            starts = {"layer": "L1", "distance": 1}

            def pick(new):
                bind.set(new if new == field.word else {new: starts.get(new, 0)})
            self._line(label, Choice(bind, [field.word, *keys], now, pick), bind, indent=indent)
            if now in keys:
                self._field(bind.below(now, other.fields[now]), other.fields[now], now, indent + 1)
        else:
            now = field.word if value == field.word else "a number" if value is not None else None

            def pick(new):
                bind.set(field.word if new == field.word else 1)
            self._line(label, Choice(bind, [field.word, "a number"], now, pick), bind, indent=indent)
            if now == "a number":
                self._field(bind, other, "", indent + 1)

    def _fold(self, name, label, faded, indent=0, tool=None):
        """A heading that folds what is under it away. Returns whether it is open."""
        opened = name in self.open_groups
        head = QToolButton(text=label, checkable=True, checked=opened)
        head.setObjectName("group " + name)
        head.setArrowType(Qt.ArrowType.DownArrow if opened else Qt.ArrowType.RightArrow)
        head.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        head.setAutoRaise(True)
        head.setProperty("faded", faded)

        def fold(on):
            (self.open_groups.add if on else self.open_groups.discard)(name)
            self.refresh()
        head.clicked.connect(fold)
        row = QHBoxLayout()
        row.addSpacing(indent * 12)
        row.addWidget(head)
        row.addStretch(1)
        if tool:
            row.addWidget(tool)
        self.rows.addLayout(row)
        return opened

    def _group(self, bind, field, label, indent):
        """Settings inside a setting, folded away until they are wanted."""
        if field is F.SPREAD:
            return self._long(label, Json(bind), bind, indent)
        if self._fold("/".join(map(str, bind.path)), label, not bind.is_own, indent):
            for key, kind in field.fields.items():
                self._field(bind.below(key, kind), kind, key, indent + 1)

    def _list(self, bind, item, name, label, indent):
        """A list as a form: one entry under another, each with its own settings."""
        path = "/".join(map(str, bind.path))
        values = bind.value if isinstance(bind.value, list) else []
        if not self._fold(path, f"{label}  ({len(values)})" if values else label, not bind.is_own, indent):
            return
        if bind.mixed:
            return self._note("These differ between what you selected.")
        if name == "layers":
            self._note("Only layers with a name or a split of their own are listed.")
        for i, value in enumerate(values):
            value = value if isinstance(value, dict) else {}
            entry = bind.below(i, item)
            title = _title_of(value)
            gone = QToolButton(text="\u00d7", toolTip="Remove", objectName=f"remove {path}/{i}")
            gone.setAutoRaise(True)
            gone.clicked.connect(lambda _=False, b=entry: b.set(GONE))
            if self._fold(f"{path}/{i}", title, False, indent + 1, gone):
                for key, kind in item.fields.items():
                    if name in ("layers", "sublayers") and key == "id":
                        self._layer_name(value.get("id"), indent + 2, f"{path}/{i}/id")
                    else:
                        self._field(entry.below(key, kind), kind, key, indent + 2)

        def add():
            new = {}
            if "id" in item.fields:
                taken = {v.get("id") for v in values if isinstance(v, dict)}
                stem = {"layers": "layer", "sublayers": "part"}.get(name, "item")
                new["id"] = next(f"{stem}{n}" for n in range(1, len(values) + 2) if f"{stem}{n}" not in taken)
            new |= {k: v for k, v in NEW_ITEM.items() if k in item.fields}
            new |= {"share": 1} if "share" in item.need else {}
            new |= {"set": {}} if "set" in item.fields else {}
            self.open_groups.add(f"{path}/{len(values)}")
            bind.set([*values, new])
        button = QPushButton(f"Add {'an' if name[:1] in 'aeiou' else 'a'} {name.removesuffix('s').replace('_', ' ')}"
                             if name in ("layers", "sublayers", "overrides") else "Add one")
        button.setObjectName(f"add {path}")
        button.clicked.connect(add)
        self._wide(button, indent + 1)

    def _layer_name(self, name, indent, path):
        """The name of a layer, which everything in it follows."""
        box = QLineEdit(str(name))
        box.setObjectName(path)

        def done():
            new = box.text().strip()
            if new and new != name:
                try:
                    self.document.rename_layer(name, new)
                except Refused as error:
                    box.setProperty("bad", True)
                    box.style().unpolish(box), box.style().polish(box)
                    self.said.emit(str(error))
        box.editingFinished.connect(done)
        self._line("Name", box, indent=indent)

    def _notes_by_name(self, bind, field, label, indent):
        """Texts that each have a name, such as references."""
        path = "/".join(map(str, bind.path))
        values = bind.value if isinstance(bind.value, dict) else {}
        if not self._fold(path, f"{label}  ({len(values)})" if values else label, not bind.is_own, indent):
            return
        for key in values:
            entry = bind.below(key, field.item)
            self._long(key, Page(entry), entry, indent + 1)
        new = QLineEdit(placeholderText="name of a new one")
        new.setObjectName(f"add {path}")
        new.editingFinished.connect(lambda: new.text().strip() and new.text().strip() not in values
                                    and bind.below(new.text().strip(), field.item).set("write it here"))
        self._line("", new, indent=indent + 1)


class Words(Entry):
    """A list of names in one box, with commas between them."""

    def __init__(self, bind):
        super().__init__(bind)
        value = bind.value
        self.before = ", ".join(map(str, value)) if isinstance(value, list) else ""
        self.setText(self.before)

    def done(self):
        text = self.text().strip()
        if text != self.before:
            self.before = text
            self.bind.set([w.strip() for w in text.split(",") if w.strip()])


def _inside(field):
    return field.inner if isinstance(field, F.Partial) else field


def _title_of(value):
    """What to call one entry of a list, such as L2/3, or L2 to L4."""
    if "from" in value or "to" in value:
        return f"{value.get('from', 'any')} to {value.get('to', 'any')}"
    title = str(value.get("label") or value.get("id") or value.get("on") or value.get("at") or "new")
    inside = [str(s.get("label") or s.get("id")) for s in value.get("sublayers", []) if isinstance(s, dict)] \
        if isinstance(value.get("sublayers"), list) else []
    return title + (f"   splits into {' and '.join(inside)}" if inside else "")


def style(theme):
    """The look of the panel and the window around it."""
    t = theme
    return f"""
    QWidget {{ font-size: 12px; }}
    #page, QScrollArea {{ background: {t.panel}; }}
    #title {{ font-size: 14px; font-weight: 600; color: {t.ink}; }}
    #note {{ color: {t.faded}; }}
    QLabel[faded="true"], QToolButton[faded="true"] {{ color: {t.faded}; }}
    QLineEdit, QPlainTextEdit {{ background: {t.canvas}; color: {t.ink}; border: 1px solid {t.rule};
        border-radius: 4px; padding: 2px 5px; min-height: 18px; selection-background-color: {t.accent}; }}
    QLineEdit[faded="true"], QPlainTextEdit[faded="true"], QComboBox[faded="true"] {{ color: {t.faded}; }}
    QCheckBox::indicator {{ width: 13px; height: 13px; border: 1px solid {t.faded}; border-radius: 3px;
        background: {t.canvas}; }}
    QCheckBox::indicator:checked {{ background: {t.accent}; border-color: {t.accent}; image: url({TICK}); }}
    QLineEdit:focus, QPlainTextEdit:focus {{ border-color: {t.accent}; }}
    QLineEdit[bad="true"], QPlainTextEdit[bad="true"] {{ border: 1px solid {t.bad}; color: {t.bad}; }}
    """


__all__ = ["Inspector", "effective", "style"]

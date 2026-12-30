"""Turns the format tables in colfile into rows of boxes."""

import math

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QToolButton

from colfile import fields as F

from . import view as V
from .boxes import Bind, Choice, Entry, Json, Page, Words, label_of
from .document import GONE, Refused, get
from .learning_view import ADAPTIVE, SPIKE_COST

UNITS = {
    "C": "pF", "tau_m": "ms", "E_leak": "mV", "threshold": "mV", "reset": "mV", "refractory": "ms",
    "k": "pA/mV\u00b2", "v_rest": "mV", "v_threshold": "mV", "a": "1/ms", "b": "nS", "c": "mV", "d": "pA",
    "v_peak": "mV", "start_voltage": "mV", "length": "\u00b5m", "diameter": "\u00b5m",
    "membrane_resistance": "\u03a9\u00b7cm\u00b2", "inner_resistance": "\u03a9\u00b7cm",
    "membrane_capacitance": "\u00b5F/cm\u00b2", "rest": "mV", "coupling": "nS", "weight": "pA", "delay": "ms",
    "tau": "ms", "tau_recover": "ms", "tau_facilitate": "ms", "tau_plus": "ms", "tau_minus": "ms",
    "w_max": "pA", "rate": "Hz", "start": "ms", "step": "ms", "size": "pA", "every": "ms", "takes": "ms",
}
START = {       # what a rule starts with when it is chosen
    "depress_facilitate": {"U": 0.5, "tau_recover": 800, "tau_facilitate": 0},
    "stdp": {"a_plus": 0.01, "a_minus": 0.0105, "tau_plus": 20, "tau_minus": 20, "w_max": 200, "spike_cost": SPIKE_COST},
    "together": {"cells": 10, "reliable": 0.7, "every": 67},
    "in_order": {"takes": 20, "mixed": False, "every": 100},
    "patterns": {"count": 2, "cells": 10, "shared": 0.5, "missing": 0.2, "wrong": 0.03, "spread": 10, "every": 100},
}
SWITCHED_ON = {"adaptive_threshold": ADAPTIVE}          # settings that are off, or a few numbers
A_NUMBER = {"shared": 0.5}              # what a setting starts with when it becomes a number
ONLY_LIF = ("exact", "exponential_euler")
NOT_BUILT = ("dormand_prince",)
YOURS = "Your own"
LONG = {"notes": 5, "label": 1}         # text that can run on, and the lines it shows when empty
NEW_ITEM = {"on": "", "at": ""}         # what a new entry of a list starts with, besides its name


class FieldsForm:
    """The part of the settings panel that knows every kind of field."""

    def _fields(self, bases, table, skip=(), only=None):
        root = Bind(self, bases, (), table)
        for name, field in table.fields.items():
            if name not in skip and (only is None or name in only):
                self._field(root.below(name, field), field, name, 0)

    def _field(self, bind, field, name, indent):
        label = "Rule" if name == "cells" and isinstance(field, F.Choice) else label_of(name)
        if name == "on" and {self.effective(b).get("kind") for b in bind.bases} == {"patterns"}:
            label = "Makes fire"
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
        if name == "step" and bind.path[0] == "adaptive_threshold":
            return "mV"
        if name == "spread" and bind.path[0] == "play":
            return "ms"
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
                if name == "learning" and new in START:
                    return self._start_learning(bind, new)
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
        elif name in SWITCHED_ON:
            on = None if bind.mixed else isinstance(value, dict)
            words = {True: "on", False: field.word}
            self._line(label, Choice(bind, [field.word, "on"], words.get(on), lambda new: bind.set(
                SWITCHED_ON[name] if new == "on" else field.word)), bind, indent=indent)
            for key, kind in other.fields.items() if on else ():
                self._field(bind.below(key, kind), kind, key, indent + 1)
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
                bind.set(field.word if new == field.word else A_NUMBER.get(name, 1))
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

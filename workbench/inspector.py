"""The settings of whatever is selected, built from the format tables in colfile.

A field added to those tables shows up here by itself. Only its unit and a nicer
label come from two small tables, in fields_form.py and boxes.py.
"""

from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from colfile import fields as F
from colfile.network import merge
from colfile.sizes import synapse_count

from . import view as V
from .boxes import Bind, Entry, complaint, label_of
from .document import GONE, Refused, get
from .fields_form import START, FieldsForm
from .learning_view import ADAPTIVE, SPIKE_COST, LearningView
from .theme import PAINTS

KEPT = ("id", "kind", "layer", "from", "to", "share", "use", "on", "at")       # an item is nothing without these
TICK = (Path(__file__).parent / "tick.svg").as_posix()
LATER = ("sources", "readouts", "tasks", "ext")
ON_CANVAS = ("populations", "devices", "chips", "wires", "pins", "format")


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
        out.setdefault("adaptive_threshold", "none")
        if kind == "populations":
            out.setdefault("parts", 2 if out.get("kind") == "pyramidal" else 1)
        return out
    if kind == "wires" or path[1:3] == ("defaults", "wire"):
        out = merge(merge(F.WIRE_DEFAULTS, part.get("wire", {}) if kind == "wires" else {}), own)
        rule = out["learning"]
        if isinstance(rule, dict) and rule.get("rule") == "stdp":
            out["learning"] = {"spike_cost": 0, **F.FIRES} | rule
        return out
    if path[1:3] == ("defaults", "dendrite"):
        return merge(F.POPULATION_DEFAULTS["dendrite"], own)
    if len(path) == 1:
        run = own.get("run") if isinstance(own.get("run"), dict) else {}
        built_in = {k: effective(document, ("chip", "defaults", k)) for k in ("population", "wire", "dendrite")}
        return own | {"run": F.RUN_DEFAULTS | run, "defaults": built_in}
    if kind == "pins" and "lands" in path:
        return {"site": "soma"} | own
    return own


class Inspector(FieldsForm, QScrollArea):
    said = Signal(str)
    open_column = Signal(str)
    rebuilt = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.canvas = self.document = self.learning = None
        self.prefix = ""                # the box that is looked into, with a slash
        self.open_groups = {"model", "run", "lands", "on"}
        self.later = QTimer(self, singleShot=True, interval=0, timeout=self.rebuild)
        self._known = {}

    def look_at(self, canvas, prefix=""):
        self.canvas, self.prefix = canvas, prefix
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
        self.learning = None            # the view of a learning wire, when one is selected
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
        self.rebuilt.emit()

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
            if len(bases) == 1 and not all(device):
                self._learning(first, bases[0])
            self._color(keys)
            if len(keys) == 1 and self.canvas.can_divide(keys[0]):
                self._button("Divide wire", lambda: self.canvas.divide(keys[0]))
        elif first.kind == "land":
            if len(ids) == 1:
                self._title(f"{first.id} to {first.b}", "Where this input lands")
            self._fields(bases, F.PIN.kinds["in"].fields["lands"].item)
        elif first.kind == "play":
            self._title(f"{first.id} plays to {first.b}", "It makes these cells fire, as Send pulse does.")
        elif first.kind == "record":
            self._title(f"{first.id} watches {first.a}", "This changes nothing in the network.")
        else:
            self._title(f"{first.a} to {first.id}", "The cells behind this output.")
        if any(d.state["bends"].get(k) for k in keys):
            self._button("Route again", lambda: self._route_again(keys))

    def _learning(self, line, base):
        """What a wire that learns looks like now, and its two helpers."""
        rule = self.effective(base).get("learning")
        if not isinstance(rule, dict):
            return
        helpers, target = [], self._target_of(base)
        if rule.get("rule") == "stdp":
            cost = Bind(self, [base], ("learning", "spike_cost"), F.Number(low=0), ((1, "rule"),))
            helpers.append(("helper cost", "A cost for each spike of a cell", bool(V.number(rule.get("spike_cost"))),
                            lambda on: cost.set(SPIKE_COST if on else 0)))
        if target:
            adapts = Bind(self, [target], ("adaptive_threshold",), None)
            name = get(self.document.state, target)["id"]
            helpers.append(("helper threshold", f"Adaptive threshold for {name}",
                            isinstance(self.effective(target).get("adaptive_threshold"), dict),
                            lambda on: adapts.set(ADAPTIVE if on else GONE)))
        good = not complaint(F.WIRE.fields["learning"], rule)
        self.learning = LearningView(self.canvas.theme, self.prefix + line.id, rule if good else {}, helpers)
        self._wide(self.learning)

    def _target_of(self, base):
        """Where the group is that a wire goes to, when it is in this drawing."""
        to = (get(self.document.state, base) or {}).get("to")
        kind, i, _ = self.document.find(to.partition("@")[0]) if isinstance(to, str) else (None, 0, None)
        return ("chip", kind, i) if kind == "populations" else None

    def _start_learning(self, bind, rule):
        """Give wires a rule, with a largest weight that suits each, and both helpers on."""
        with self.document.step("Learning"):
            for base in bind.bases:
                wire = self.effective(base)
                weight = wire.get("weight")
                mean = V.number(weight.get("mean") if isinstance(weight, dict) else weight)
                Bind(self, [base], bind.path, bind.field).set(
                    {"rule": rule} | START[rule] | ({"w_max": float(f"{2 * mean:.4g}")} if mean > 0 else {}))
                target = self._target_of(base)
                known = target and get(self.effective(target), ("model", "name")) in F.MODEL_DEFAULTS
                if known and self.effective(target).get("adaptive_threshold") == "none":
                    self.document.set((*target, "adaptive_threshold"), dict(ADAPTIVE))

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


def style(theme):
    """The look of the panel and the window around it."""
    t = theme
    return f"""
    QWidget {{ font-size: 12px; }}
    #page, QScrollArea {{ background: {t.panel}; }}
    #title {{ font-size: 14px; font-weight: 600; color: {t.ink}; }}
    #note, #fires {{ color: {t.faded}; }}
    #fires[verdict="good"] {{ color: {t.excite}; }}
    #fires[verdict="little"], #fires[verdict="much"] {{ color: {t.inhibit}; }}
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

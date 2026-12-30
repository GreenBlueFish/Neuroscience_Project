"""The boxes of the settings panel: numbers, choices and text, each tied to one setting."""

import copy
import json
import math

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QVBoxLayout,
)

from .document import GONE, get

LABELS = {
    "id": "Name", "cells": "Cells", "share": "Share of n", "n": "Cells, n", "full_n": "Full size", "calm": "Calm small columns",
    "parts": "Parts per cell",
    "solver": "Method", "start_voltage": "Start voltage", "site": "Lands on", "p": "Chance, p",
    "from": "From", "to": "To", "self": "To itself", "sub": "Per sublayer", "p_scale": "Scale p by",
    "short_term": "Short-term", "on": "Watches", "what": "Records", "cell": "Cell number", "use": "Made from",
    "play": "Plays", "count": "How many", "every": "One round every", "reliable": "Reliably", "shared": "Cells shared",
    "missing": "Missing spikes", "wrong": "Wrong spikes", "spread": "Spread over", "takes": "Takes", "seed": "Seed",
    "spike_cost": "Cost per spike", "fires_least": "Least firing", "fires_most": "Most firing",
    "a_plus": "Grows by", "a_minus": "Shrinks by", "tau_plus": "Fades, growing", "tau_minus": "Fades, shrinking",
    "w_max": "Largest weight", "lands": "Lands on", "dir": "Direction", "run": "Running", "ext": "Extra",
}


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

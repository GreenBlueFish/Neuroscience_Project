"""The window: parts, tabs, settings, problems, automatic saving and checkpoints."""

import gc
import os
from pathlib import Path

from PySide6.QtCore import QPoint, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QGuiApplication, QIcon, QKeySequence, QPainter, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import checkpoints
from .cell_tab import CellTab
from .cells import CellsPanel
from .charts import Charts
from .checkpoint_list import Checkpoints
from .document import Refused
from .files import Files
from .inspector import Inspector, style
from .pages import PartsList
from .runbar import RunBar
from .theme import DARK, LIGHT

SAVE_AFTER = 800        # milliseconds from the first change to the file
LOOK_EVERY = 1000       # milliseconds between looks at the files on the disk


class Window(CellTab, Files, QMainWindow):
    def __init__(self, settings=None):
        super().__init__()
        self.settings = settings or QSettings("ColumnWorkbench", "ColumnWorkbench")
        self.setWindowTitle("Column workbench")
        self.resize(1280, 840)

        self.tabs = QTabWidget(movable=True, documentMode=True)
        self.tabs.currentChanged.connect(self._tab_changed)
        self.parts = PartsList()
        self.parts.itemDoubleClicked.connect(self._add_in_middle)
        self.inspector = Inspector()
        self.inspector.setMinimumWidth(280)
        self.inspector.said.connect(self.say)
        self.inspector.open_column.connect(self.open_box)
        self.inspector.rebuilt.connect(lambda: self.runbar.timer.start())       # it may show a wire that learns
        self.problems = QListWidget(objectName="problems")
        self.problems.setFrameShape(QFrame.Shape.NoFrame)
        self.problems.setWordWrap(True)
        self.problems.itemClicked.connect(self._go_to_problem)
        self.problem_title = QToolButton(objectName="tab", checkable=True)
        self.problem_title.clicked.connect(lambda: self.show_panel("problems", True))
        self.spike_title = QToolButton(objectName="tab", checkable=True, text="Spikes")
        self.spike_title.clicked.connect(lambda: self.show_panel("spikes", True))
        self.runbar = RunBar(self)
        self.charts = Charts(self, LIGHT)
        self.chart = self.charts.main
        self.follow = QToolButton(objectName="tab", text="Follow the present")
        self.follow.clicked.connect(lambda: self.chart.follow())
        self.rates = QToolButton(objectName="tab", text="Show rates", checkable=True,
                                 toolTip="Spikes per second for each group, instead of dots")
        self.rates.clicked.connect(self.chart.show_rates)
        self.chart.moved.connect(self._show_tabs)
        self.apart = QToolButton(objectName="tab", text="New window", toolTip="Open what is selected in a window of its "
                                 "own, or everything if nothing is. Right-click there to add more or take some out")
        self.apart.clicked.connect(lambda: self.charts.open())
        self.cells = CellsPanel(LIGHT)
        self.cells.closed.connect(self._close_cells)
        self.cells.asked.connect(self._ask_partners)
        self.cells.asked_probe.connect(self._add_probe)
        self.cells.asked_set.connect(self._set_cell)
        self.setting_title = QToolButton(objectName="tab", text="Settings", checkable=True)
        self.setting_title.clicked.connect(lambda: self.show_panel("settings", True))
        self.cell_title = QToolButton(objectName="tab", text="Cells", checkable=True)
        self.cell_title.clicked.connect(lambda: self.show_panel("cells", True))
        for button in (self.problem_title, self.spike_title, self.follow, self.rates, self.apart, self.setting_title,
                       self.cell_title):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        below = QWidget()
        column = QVBoxLayout(below)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        head = QHBoxLayout()
        head.setContentsMargins(8, 3, 8, 2)
        head.addWidget(self.spike_title), head.addWidget(self.problem_title)
        head.addStretch(1)
        head.addWidget(self.follow), head.addWidget(self.rates), head.addWidget(self.apart)
        top = QWidget(objectName="below")
        top.setLayout(head)
        self.lower = QStackedWidget()
        self.lower.addWidget(self.problems), self.lower.addWidget(self.chart)
        column.addWidget(top), column.addWidget(self.lower, 1)
        self.middle = QStackedWidget()
        self.middle.addWidget(self._start_page()), self.middle.addWidget(self.tabs)
        self.below = below
        side = QWidget()
        side.setMinimumWidth(280)
        head = QHBoxLayout()
        head.setContentsMargins(8, 3, 8, 2)
        head.addWidget(self.setting_title), head.addWidget(self.cell_title), head.addStretch(1)
        top = QWidget(objectName="below")
        top.setLayout(head)
        self.side = QStackedWidget()
        self.side.addWidget(self.inspector), self.side.addWidget(self.cells)
        column = QVBoxLayout(side)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(top), column.addWidget(self.side, 1)
        across = QSplitter(Qt.Orientation.Horizontal)
        for widget in (self.parts, self.middle, side):
            across.addWidget(widget)
        across.setStretchFactor(1, 1)
        across.setSizes([158, 772, 350])
        down = QSplitter(Qt.Orientation.Vertical)
        down.addWidget(across), down.addWidget(below)
        down.setStretchFactor(0, 1)
        down.setSizes([740, 96])
        for splitter in (across, down):
            splitter.setHandleWidth(1)
            splitter.setChildrenCollapsible(False)
        below.setMinimumHeight(0)
        self.problems.setMinimumHeight(0)
        down.setCollapsible(1, True)            # drag it all the way down to put it away
        across.setCollapsible(0, True), across.setCollapsible(2, True)
        across.splitterMoved.connect(self._panels_dragged), down.splitterMoved.connect(self._panels_dragged)
        self.across, self.down = across, down
        self.setCentralWidget(down)
        self._toolbar()
        self.addToolBarBreak()
        self.addToolBar(self.runbar)
        for name in self.SIZES:
            self.show_panel(name, self.settings.value(f"panel/{name}") != "off" and
                            not (name in ("spikes", "cells") and self.settings.value(f"panel/{name}") != "on"))
        self.statusBar()            # there from the start, so nothing jumps when it speaks

        self.saver = QTimer(self, singleShot=True, interval=SAVE_AFTER, timeout=self.save_all)
        self.checker = QTimer(self, singleShot=True, interval=150, timeout=self._check)
        self.looker = QTimer(self, interval=LOOK_EVERY, timeout=self.look_outside)
        self.looker.start()
        gc.disable()                # see _sweep
        self.sweeper = QTimer(self, interval=500, timeout=self._sweep)
        self.sweeper.start()

        name = self.settings.value("theme")
        if name not in ("light", "dark"):       # the first time only, copy the computer
            dark = QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
            name = "dark" if dark else "light"
        self.set_theme(DARK if name == "dark" else LIGHT)
        self._tab_changed()

    # -- the frame around everything -----------------------------------------------------

    def _start_page(self):
        page = QWidget(objectName="start")
        box = QVBoxLayout(page)
        box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.setSpacing(10)
        title = QLabel("Column workbench", objectName="start_title")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(title)
        for words, action in (("New column", self.new), ("Open a column", self.ask_open)):
            button = QPushButton(words)
            button.setFixedWidth(220)
            button.clicked.connect(action)
            box.addWidget(button, 0, Qt.AlignmentFlag.AlignCenter)
        self.recent = QVBoxLayout()
        self.recent.setSpacing(2)
        box.addLayout(self.recent)
        return page

    def _show_recent(self):
        while self.recent.count():
            self.recent.takeAt(0).widget().deleteLater()
        for path in self._recent():
            link = QToolButton(text=Path(path).name.removesuffix(".col.json"), toolTip=path)
            link.setAutoRaise(True)
            link.clicked.connect(lambda _=False, p=path: self.open(p))
            self.recent.addWidget(link, 0, Qt.AlignmentFlag.AlignCenter)

    def _recent(self):
        found = self.settings.value("recent") or []
        return [p for p in ([found] if isinstance(found, str) else found) if os.path.isfile(p)]

    def _toolbar(self):
        bar = QToolBar(movable=False)
        bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.addToolBar(bar)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.actions_of = {}

        def add(name, action, keys=None, show=True, needs=True, check=False):
            act = QAction(name, self)
            act.setCheckable(check)
            act.triggered.connect(action)
            if keys:
                act.setShortcuts([QKeySequence(k) for k in ([keys] if isinstance(keys, str) else keys)])
                act.setToolTip(f"{name}  ({act.shortcut().toString()})")
            self.addAction(act)
            if show:
                bar.addAction(act)
            self.actions_of[name] = act
            act.needs = needs
            return act

        add("New", self.new, "Ctrl+N", needs=False)
        add("Open", self.ask_open, "Ctrl+O", needs=False)
        add("Checkpoints", self.show_checkpoints)
        bar.addSeparator()
        add("Undo", lambda: self.document and self.document.undo(), "Ctrl+Z")
        add("Redo", lambda: self.document and self.document.redo(), ("Ctrl+Y", "Ctrl+Shift+Z"))
        bar.addSeparator()
        add("Fit to window", lambda: self.canvas and self.canvas.fit())
        add("Tidy up", self._tidy).setToolTip("Lay everything out again. Undo brings your own layout back")
        wires = QMenu(self)
        self.color_acts = {}
        for value, words in (("effect", "Colour by what they do"), ("layer", "Colour by layer"),
                             ("part", "Colour by the part they come from"), ("plain", "No colours")):
            act = wires.addAction(words, lambda v=value: self._set_colors(v))
            act.setCheckable(True)
            self.color_acts[value] = act
        wires.addSeparator()
        self.only = wires.addAction("Show only wires of what is selected", lambda: self._set_only(self.only.isChecked()))
        self.only.setCheckable(True)
        self.wires = QToolButton(text="Wires", popupMode=QToolButton.ToolButtonPopupMode.InstantPopup)
        self.wires.setMenu(wires)
        bar.addWidget(self.wires)
        self.dendrites = add("Show dendrites", self._dendrites, check=True)
        panels = QMenu(self)
        self.panel_acts = {}
        for name, words, keys in (("parts", "Parts", "Ctrl+1"), ("settings", "Settings", "Ctrl+2"),
                                  ("problems", "Problems", "Ctrl+3"), ("spikes", "Spikes", "Ctrl+4"),
                                  ("cells", "Cells", "Ctrl+5")):
            act = panels.addAction(words, lambda n=name: self.show_panel(n, self.panel_acts[n].isChecked()))
            act.setCheckable(True)
            act.setShortcut(QKeySequence(keys))
            self.addAction(act)
            self.panel_acts[name] = act
        panels.addSeparator()
        self.alone = panels.addAction("Only the drawing", self.only_drawing)
        self.alone.setShortcut(QKeySequence("F11"))
        self.addAction(self.alone)
        panels_button = QToolButton(text="Panels", popupMode=QToolButton.ToolButtonPopupMode.InstantPopup)
        panels_button.setMenu(panels)
        bar.addWidget(panels_button)
        add("Make a checkpoint", self.make_checkpoint, "Ctrl+S", show=False)
        add("Copy", lambda: self.canvas and self.canvas.copy(), "Ctrl+C", show=False)
        add("Cut", self._cut, "Ctrl+X", show=False)
        add("Paste", lambda: self.canvas and self.canvas.paste(), "Ctrl+V", show=False)
        add("Select all", lambda: self.canvas and self.canvas.choose_all(), "Ctrl+A", show=False)
        add("Close tab", lambda: self.close_tab(self.tabs.currentIndex()), "Ctrl+W", show=False)

        gap = QWidget()
        gap.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        bar.addWidget(gap)
        self.saved = QLabel(objectName="note")
        bar.addWidget(self.saved)
        menu = QMenu(self)
        wheel = menu.addMenu("Scrolling")
        self.wheel_of = {}
        for value, words in (("auto", "Work out if it is a wheel or a trackpad"),
                             ("zoom", "Always zooms"), ("move", "Always moves the view")):
            act = wheel.addAction(words, lambda v=value: self._set_wheel(v))
            act.setCheckable(True)
            self.wheel_of[value] = act
        menu.addAction("Repeat this run", self.runbar.repeat)
        menu.addAction("Export spikes", self.runbar.export)
        menu.addAction("Run settings", self.runbar.run_settings)
        menu.addAction("Models folder", self.ask_models)
        menu.addSeparator()
        for name in ("Make a checkpoint", "Select all", "Close tab"):
            menu.addAction(self.actions_of[name])
        more = QToolButton(text="More", popupMode=QToolButton.ToolButtonPopupMode.InstantPopup)
        more.setMenu(menu)
        bar.addWidget(more)
        self.moon = QToolButton(toolTip="Light or dark")
        self.moon.setAutoRaise(True)
        self.moon.setIconSize(QSize(18, 18))
        self.moon.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.moon.clicked.connect(self.switch_theme)
        bar.addWidget(self.moon)
        self._set_wheel(self.settings.value("wheel") or "auto")
        self._set_colors(self.settings.value("colors") or "effect")

    # -- panels that can be put away -----------------------------------------------------------

    SIZES = {"parts": 158, "settings": 350, "problems": 96, "spikes": 250, "cells": 420}
    SHARE = {"problems": "spikes", "spikes": "problems", "settings": "cells", "cells": "settings"}   # one place each

    def _place_of(self, name):
        return (self.down, 1) if name in ("problems", "spikes") else (self.across, 0 if name == "parts" else 2)

    def _stack_of(self, name):
        """The pages that share a place, and which of them this one is."""
        return (self.lower if name in ("problems", "spikes") else self.side), int(name in ("spikes", "cells"))

    def panel_shown(self, name):
        splitter, i = self._place_of(name)
        if splitter.widget(i).isHidden():
            return False
        stack, at = self._stack_of(name)
        return name not in self.SHARE or stack.currentIndex() == at

    def show_panel(self, name, on):
        """Put a panel away, or bring it back at the size it had."""
        splitter, i = self._place_of(name)
        sizes = splitter.sizes()
        if name in self.SHARE and not on and not self.panel_shown(name):
            self.panel_acts[name].setChecked(False)         # the other one is there
            return self.settings.setValue(f"panel/{name}", "off")
        if name in self.SHARE and on and not self.panel_shown(name):
            other = self.SHARE[name]
            if self.panel_shown(other):
                if sizes[i] > 20:
                    self.settings.setValue(f"size/{other}", sizes[i])
                self.settings.setValue(f"panel/{other}", "off")
                self.panel_acts[other].setChecked(False)
                size = int(self.settings.value(f"size/{name}") or self.SIZES[name])
                large = 1 if splitter is self.across else 0
                sizes[large], sizes[i] = max(sizes[large] + sizes[i] - size, 100), size
                splitter.setSizes(sizes)
            stack, at = self._stack_of(name)
            stack.setCurrentIndex(at)
            self._show_tabs()
        if on != self.panel_shown(name) or on and splitter.widget(i).isHidden():
            if not on and sizes[i] > 20:
                self.settings.setValue(f"size/{name}", sizes[i])
            splitter.widget(i).setVisible(on)
        if on and splitter.sizes()[i] < 20:
            sizes, large = splitter.sizes(), 1 if splitter is self.across else 0
            size = int(self.settings.value(f"size/{name}") or self.SIZES[name])
            sizes[large] = max(sizes[large] - size, 100)
            sizes[i] = size
            splitter.setSizes(sizes)
        self.settings.setValue(f"panel/{name}", "on" if on else "off")
        self.panel_acts[name].setChecked(on)

    def _panels_dragged(self, *_):
        """Dragging a panel until it closes is the same as putting it away."""
        for name in self.SIZES:
            splitter, i = self._place_of(name)
            if self.panel_shown(name) and splitter.sizes()[i] == 0:
                self.show_panel(name, False)

    def only_drawing(self):
        """Put every panel away, or bring back the ones that were there."""
        shown = [n for n in self.SIZES if self.panel_shown(n)]
        if shown:
            self.settings.setValue("panels", shown)
        back = self.settings.value("panels") or ["parts", "settings", "problems"]
        for name in self.SIZES:
            self.show_panel(name, not shown and name in ([back] if isinstance(back, str) else back))

    def _show_tabs(self):
        spikes = self.lower.currentIndex() == 1
        self.spike_title.setChecked(spikes), self.problem_title.setChecked(not spikes)
        self.setting_title.setChecked(self.side.currentIndex() == 0)
        self.cell_title.setChecked(self.side.currentIndex() == 1)
        self.rates.setVisible(spikes), self.apart.setVisible(spikes)
        self.follow.setVisible(spikes and self.chart.end is not None)

    def show_spikes(self):
        """A run began. Bring the chart up, unless the user put that whole place away."""
        if self.panel_shown("problems"):
            self.show_panel("spikes", True)
        self.charts.refresh()

    # -- how it looks ------------------------------------------------------------------------------

    def ask_models(self):
        folder = QFileDialog.getExistingDirectory(self, "The folder with your own neuron models and learning rules. Their code is run",
                                                  self.settings.value("models") or self._folder())
        if folder:
            self.settings.setValue("models", folder)
            self.say(f"Neuron models and learning rules now come from {folder}.")

    def _tidy(self):
        if self.document:
            self.document.tidy()
            self.canvas.fit()

    def _set_colors(self, value):
        value = value if value in self.color_acts else "effect"
        self.settings.setValue("colors", value)
        for name, act in self.color_acts.items():
            act.setChecked(name == value)
        for page in self.pages():
            page.canvas.color_by(value)

    def _set_only(self, on):
        for page in self.pages():
            page.canvas.only = on
            page.canvas.scene().update()

    def _set_wheel(self, value):
        value = value if value in self.wheel_of else "auto"
        self.settings.setValue("wheel", value)
        for name, act in self.wheel_of.items():
            act.setChecked(name == value)
        for page in self.pages():
            page.canvas.wheel = value

    def set_theme(self, theme):
        self.theme = theme
        app = QGuiApplication.instance()
        app.setPalette(theme.palette())
        t = theme
        self.setStyleSheet(style(theme) + f"""
        QMainWindow, #start {{ background: {t.window}; }}
        #start_title {{ font-size: 20px; font-weight: 600; margin-bottom: 8px; }}
        QToolBar {{ background: {t.window}; border: none; border-bottom: 1px solid {t.rule}; padding: 3px 8px; spacing: 2px; }}
        QToolBar QToolButton {{ padding: 4px 8px; border-radius: 4px; border: none; color: {t.ink}; }}
        QToolBar QToolButton:hover, QToolBar QToolButton:checked {{ background: {t.rule}; }}
        QToolBar QToolButton:disabled {{ color: {t.faded}; }}
        QToolBar QToolButton::menu-indicator {{ image: none; }}
        QSplitter::handle {{ background: {t.rule}; }}
        QListWidget {{ background: {t.panel}; color: {t.ink}; }}
        #below {{ background: {t.panel}; }}
        #tab {{ border: none; border-radius: 4px; padding: 3px 8px; color: {t.faded}; font-weight: 600; }}
        #tab:hover {{ color: {t.ink}; }}
        #tab:checked {{ color: {t.ink}; background: {t.rule}; }}
        #run {{ font-weight: 600; }}
        #arrow {{ padding: 4px 3px; color: {t.faded}; }}
        #clock {{ color: {t.ink}; font-weight: 600; padding-left: 6px; }}
        #calm, #learn {{ color: {t.faded}; }}
        QToolBar #calm:checked, QToolBar #learn:checked {{ background: {t.accent}; color: #ffffff; }}
        #why {{ color: {t.faded}; }}
        #problems::item {{ padding: 2px 9px; }}
        #inside {{ background: {t.panel}; border-bottom: 2px solid {t.accent}; }}
        #bar {{ background: {t.panel}; border-bottom: 2px solid {t.bad}; }}
        QTabWidget::pane {{ border: none; }}
        QTabBar {{ background: {t.window}; }}
        QTabBar::tab {{ background: {t.window}; color: {t.faded}; padding: 6px 6px 6px 12px; border: none;
            border-right: 1px solid {t.rule}; }}
        QTabBar::tab:selected {{ background: {t.canvas}; color: {t.ink}; }}
        #close {{ border: none; color: {t.faded}; font-size: 15px; padding: 0 4px; }}
        #close:hover {{ color: {t.bad}; }}
        #parts::item:selected, #parts::item:hover {{ background: {t.band}; color: {t.ink}; }}
        QPushButton {{ background: {t.window}; color: {t.ink}; border: 1px solid {t.rule}; border-radius: 5px;
            padding: 5px 12px; }}
        QPushButton:hover {{ border-color: {t.accent}; }}
        """)
        self.moon.setIcon(_half_circle(theme))
        for thing in (self.cells, *self.charts.all()):
            thing.theme = theme
            thing.update()
        self.parts.fill(theme)
        for page in self.pages():
            page.canvas.theme = theme
            page.canvas.color_by(page.canvas.colors)
            page.canvas.scene().update()
            page.canvas.viewport().update()
        self.inspector.rebuild()

    def switch_theme(self):
        theme = LIGHT if self.theme is DARK else DARK
        self.settings.setValue("theme", theme.name)
        self.set_theme(theme)

    def say(self, words):
        self.statusBar().showMessage(words, 9000)

    def ask(self, title, words, text=""):
        """One line of text from the user, or None."""
        answer, ok = QInputDialog.getText(self, title, words, QLineEdit.EchoMode.Normal, text)
        return answer if ok else None

    def tell(self, title, words):
        QMessageBox.warning(self, title, words)

    @staticmethod
    def _sweep():
        """Free unused memory from here, the thread of the window.

        Python would do it in whatever thread happens to be busy. When that is the thread of a run, it
        could delete parts of the window there, which Qt does not survive.
        """
        for generation, most in enumerate((2000, 10, 10)):
            if gc.get_count()[generation] <= most:
                break
            gc.collect(generation)

    # -- problems -------------------------------------------------------------------------------

    def _check(self):
        self.problems.clear()
        if not self.document:
            return self.problem_title.setText("")
        found, notes = self.document.check()
        self.runbar.refresh()
        self.problem_title.setText(f"Problems: {len(found) or 'none'}")
        self.panel_acts["problems"].setText(f"Problems ({len(found)})" if found else "Problems")
        here = os.path.normcase(os.path.abspath(self.document.path))
        for problem in found:
            other = os.path.normcase(os.path.abspath(problem.file)) != here
            where = f"{Path(problem.file).name}  {problem.path}" if other else problem.path
            item = QListWidgetItem(f"{problem.code}   {where}   {problem.message} {problem.fix}".rstrip())
            item.setData(Qt.ItemDataRole.UserRole, (problem.file if other else "", problem.path))
            item.setForeground(self.theme.color("bad"))
            self.problems.addItem(item)
        for note in notes:
            item = QListWidgetItem(f"Note   {note}")
            item.setForeground(self.theme.color("faded"))
            self.problems.addItem(item)

    def _go_to_problem(self, item):
        data = item.data(Qt.ItemDataRole.UserRole)
        if not data:
            return
        file, path = data
        if file and not self.open(file):
            return
        self.go_to(path)

    def go_to(self, path):
        """Select what a problem is about, such as wires/w7/p, and bring it into view."""
        canvas, view = self.canvas, self.document.view
        kind, _, rest = path.partition("/")
        name = rest.partition("/")[0]
        items = self.document.chip.get(kind)
        if name.isdigit() and isinstance(items, list) and int(name) < len(items) and isinstance(items[int(name)], dict):
            name = str(items[int(name)].get("id", name))
        keys = {k for k, p in view.parts.items() if p.id == name} | \
            ({k for k, line in view.lines.items() if line.id == name} if kind == "wires" else set())
        canvas.selection = keys
        canvas.scene().update()
        canvas.chosen.emit()
        if keys:
            canvas.ready = True
            key = sorted(keys)[0]
            canvas.finish_routes()
            spot = (view.parts[key].x, view.parts[key].y) if key in view.parts else \
                canvas.lines_of[key].points[len(canvas.lines_of[key].points) // 2]
            canvas._put(QPoint(int(spot[0]), int(spot[1])), QPoint(canvas.viewport().rect().center()).toPointF())
        else:
            self.say("This one is not on the canvas. It is in the settings of the whole column.")

    # -- buttons ------------------------------------------------------------------------------------

    def _add_in_middle(self, item):
        kind = item.data(Qt.ItemDataRole.UserRole)
        if kind and self.canvas:
            self.canvas.place(kind, self.canvas.scene_point(self.canvas.viewport().rect().center()))

    def _dendrites(self, on):
        if self.canvas:
            self.canvas.show_dendrites(on)

    def _cut(self):
        if self.canvas:
            self.canvas.copy(), self.canvas.delete()

    def ask_split(self, layer):
        """Names and a ratio for a layer that has never been split."""
        dialog = QDialog(self, windowTitle=f"Split {layer}")
        form = QFormLayout(dialog)
        names = QLineEdit(f"{layer}a, {layer}b")
        ratio = QLineEdit("1, 1")
        form.addRow(QLabel("Give the new layers names from top to bottom, and how the cells are shared out."))
        form.addRow("Names", names), form.addRow("Ratio", ratio)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept), buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.split(layer, names.text(), ratio.text())

    def split(self, layer, names, ratio):
        names = [n.strip() for n in names.split(",") if n.strip()]
        try:
            shares = [float(r) for r in ratio.replace(":", ",").split(",")]
            shares = [int(s) if s == int(s) else s for s in shares]
            if len(shares) != len(names) or min(shares) < 0 or not sum(shares):
                raise ValueError
        except (ValueError, OverflowError):
            return self.say("Give one number for each name, such as 1, 2.")
        try:
            self.document.split(layer, list(zip(names, shares)))
        except Refused as error:
            self.say(str(error))

    # -- checkpoints -----------------------------------------------------------------------------------

    def make_checkpoint(self):
        if self.document:
            name = self.ask("Checkpoint", "Name this checkpoint, or leave it empty to use the date and time.")
            if name is not None:
                self.keep_checkpoint(name)

    def keep_checkpoint(self, name=""):
        self.runbar.sync(self.page)
        self._save(self.page)
        try:
            point = checkpoints.make(self.document, name)
        except OSError as error:
            return self.tell("Checkpoint", str(error))
        self.say(f'Checkpoint "{point.name}" made.')

    def show_checkpoints(self):
        if self.document:
            Checkpoints(self).exec()


def _half_circle(theme):
    picture = QPixmap(36, 36)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = painter.pen()
    pen.setColor(theme.color("ink"))
    pen.setWidthF(2.5)
    painter.setPen(pen)
    painter.drawEllipse(5, 5, 26, 26)
    painter.setBrush(theme.color("ink"))
    painter.drawPie(5, 5, 26, 26, -90 * 16, 180 * 16)
    painter.end()
    return QIcon(picture)

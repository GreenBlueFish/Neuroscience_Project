"""The window: parts, tabs, settings, problems, automatic saving and checkpoints."""

import gc
import os
from pathlib import Path

from colfile import ChipError
from PySide6.QtCore import QByteArray, QMimeData, QPoint, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QDrag, QGuiApplication, QIcon, QKeySequence, QPainter, QPixmap
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu,
                               QMessageBox, QPushButton, QSizePolicy, QSplitter, QStackedWidget, QTabWidget,
                               QToolBar, QToolButton, QVBoxLayout, QWidget)

from . import checkpoints, symbols
from . import view as V
from .canvas import PART_DATA, Canvas
from .document import Document, Refused
from .cells import CellsPanel
from .inspector import Inspector, style
from .runbar import RunBar
from .spikes import SpikeChart, SpikeWindow
from .theme import DARK, LIGHT

FILES = "Columns (*.col.json);;All files (*)"
PARTS = (("Parts", (("pyramidal", "Pyramidal"), ("stellate", "Spiny stellate"), ("pv", "PV basket"),
                    ("sst", "SST"), ("vip", "VIP"), ("inhibitory", "Any inhibitory"))),
         ("Thalamus", (("relay_first", "First-order relay"), ("relay_higher", "Higher relay"),
                       ("reticular", "Reticular"))),
         ("Devices", (("background", "Background"), ("stimulator", "Stimulator"),
                      ("recorder", "Recorder"), ("probe", "Voltage probe"))))
SAVE_AFTER = 800        # milliseconds from the first change to the file
LOOK_EVERY = 1000       # milliseconds between looks at the files on the disk


class PartsList(QListWidget):
    def __init__(self):
        super().__init__(objectName="parts")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setDragEnabled(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setIconSize(QSize(26, 26))
        self.setFixedWidth(158)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    def fill(self, theme):
        self.clear()
        for title, parts in PARTS:
            head = QListWidgetItem(title)
            head.setFlags(Qt.ItemFlag.NoItemFlags)
            font = head.font()
            font.setBold(True)
            head.setFont(font)
            head.setSizeHint(QSize(100, 28))
            self.addItem(head)
            for kind, name in parts:
                item = QListWidgetItem(symbols.icon(kind, theme), name)
                item.setData(Qt.ItemDataRole.UserRole, kind)
                item.setToolTip("Drag onto the canvas")
                self.addItem(item)

    def startDrag(self, actions):
        item = self.currentItem()
        kind = item and item.data(Qt.ItemDataRole.UserRole)
        if kind:
            data = QMimeData()
            data.setData(PART_DATA, QByteArray(kind.encode()))
            drag = QDrag(self)
            drag.setMimeData(data)
            empty = QPixmap(1, 1)               # the canvas draws the part itself, at its real size
            empty.fill(Qt.GlobalColor.transparent)
            drag.setPixmap(empty)
            drag.exec(Qt.DropAction.CopyAction)


class Page(QWidget):
    """One tab: a canvas, with a bar above it for when the file was changed by something else."""

    def __init__(self, document, theme):
        super().__init__()
        self.document, self.canvas = document, Canvas(document, theme)
        self.trouble = ""               # why the file cannot be saved, if it cannot
        self.boxes = None
        self.live = None                # its run, once there is one
        self.home, self.prefix = None, ""       # inside a box during a run: the page of the run, and the box
        self.windows = []               # spike charts in windows of their own
        self.bar = QFrame(objectName="bar")
        row = QHBoxLayout(self.bar)
        row.setContentsMargins(12, 6, 12, 6)
        self.words = QLabel()
        self.words.setWordWrap(True)
        self.theirs = QPushButton("Load the changed file")
        self.mine = QPushButton("Keep this version")
        self.file = QPushButton("Open its own file")
        self.file.hide()
        row.addWidget(self.words, 1)
        row.addWidget(self.theirs), row.addWidget(self.mine), row.addWidget(self.file)
        self.bar.hide()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        box.addWidget(self.bar), box.addWidget(self.canvas, 1)

    def warn(self, words, choose=True):
        self.words.setText(words)
        self.theirs.setVisible(choose), self.mine.setVisible(choose)
        self.bar.setVisible(bool(words))


class Window(QMainWindow):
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
        self.problems = QListWidget(objectName="problems")
        self.problems.setFrameShape(QFrame.Shape.NoFrame)
        self.problems.setWordWrap(True)
        self.problems.itemClicked.connect(self._go_to_problem)
        self.problem_title = QToolButton(objectName="tab", checkable=True)
        self.problem_title.clicked.connect(lambda: self.show_panel("problems", True))
        self.spike_title = QToolButton(objectName="tab", checkable=True, text="Spikes")
        self.spike_title.clicked.connect(lambda: self.show_panel("spikes", True))
        self.chart = SpikeChart(LIGHT)
        self.follow = QToolButton(objectName="tab", text="Follow the present")
        self.follow.clicked.connect(lambda: self.chart.follow())
        self.rates = QToolButton(objectName="tab", text="Show rates", checkable=True,
                                 toolTip="Spikes per second for each group, instead of dots")
        self.rates.clicked.connect(self._show_rates)
        self.chart.moved.connect(self._show_tabs)
        self.apart = QToolButton(objectName="tab", text="New window", toolTip="Open the groups shown here in a window "
                                 "of their own. Open as many as you like, to see several at once")
        self.apart.clicked.connect(self.open_spikes)
        self.cells = CellsPanel(LIGHT)
        self.cells.closed.connect(self._close_cells)
        self.cells.asked.connect(self._ask_partners)
        self.cells.asked_probe.connect(self._add_probe)
        self.cells.asked_set.connect(self._set_cell)
        self.setting_title = QToolButton(objectName="tab", text="Settings", checkable=True)
        self.setting_title.clicked.connect(lambda: self.show_panel("settings", True))
        self.cell_title = QToolButton(objectName="tab", text="Cells", checkable=True)
        self.cell_title.clicked.connect(lambda: self.show_panel("cells", True))
        self.runbar = RunBar(self)
        self._listen(self.chart)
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
        self.show_chart()

    def _show_rates(self, on):
        self.chart.rates = on
        self.chart.update()

    def _listen(self, chart):
        chart.looked.connect(self.runbar.look_at)
        chart.picked.connect(self._pick_spike)

    def show_chart(self):
        """The groups that are selected, or all of them, or those a recorder points at."""
        page = self.page
        names = [page.prefix + k for k in page.canvas.selection if k in page.document.view.parts] if page else []
        self._fill(self.chart, page, names)
        if self.panel_shown("spikes"):
            self.chart.update()
        for window in (page.home or page).windows if page else ():
            self._fill(window.chart, page.home or page, window.names)
            window.chart.update()

    def _fill(self, chart, page, names):
        home = page and (page.home or page)
        live = home.live if home else None
        chart.live = live if live and live.places else None
        if not chart.live:
            return
        under, order = live.places.under, live.places.order
        watched = [name for item in V.items(home.document.chip, "devices") if item.get("kind") == "recorder"
                   for name in (item.get("on") if isinstance(item.get("on"), list) else [item.get("on")])]
        probes = [name for name in names if name in live.probed]
        chosen = {path for name in names for path in under(name)}
        some = chosen or not probes and {path for name in watched if isinstance(name, str) for path in under(name)}
        chart.shown = [p for p in order if p in some] if some else [] if probes else order
        chart.probes = [name for name, (group, cell) in live.probed.items() if not names or name in probes or any(
            g == group and low <= cell < high for p in chosen for g, low, high in live.places.parts[p])]
        chart.tints = {page.prefix + key: color for key, color in page.canvas.tints.items()}
        chart.window_ms = live.get("rates")

    def open_spikes(self, _=None):
        """What the chart shows now, in a window of its own that keeps it."""
        page = self.page
        if not page:
            return None
        home = page.home or page
        names = sorted(page.prefix + k for k in page.canvas.selection if k in page.document.view.parts)
        window = SpikeWindow(self, home, names, self.theme)
        window.chart.span, window.chart.rates = self.chart.span, self.chart.rates
        window.rates.setChecked(self.chart.rates)
        self._listen(window.chart)
        home.windows.append(window)
        window.destroyed.connect(lambda: window in home.windows and home.windows.remove(window))
        window.move(self.pos() + QPoint(60, 60) + QPoint(36, 36) * (len(home.windows) % 8))
        self._fill(window.chart, home, names)
        window.show()
        return window

    # -- single cells ----------------------------------------------------------------------------

    def open_cells(self, name, beside=False):
        """Show the cells of a group. This works before the first run too."""
        page = self.page
        if not page:
            return
        self._look_at_cells()
        self.cells.open(page.prefix + name, beside)
        if self.cells.groups:
            self.show_panel("cells", True)
        else:
            self.say("This group cannot be shown yet. Look at the problems first.")

    def _look_at_cells(self):
        home = self.page and (self.page.home or self.page)
        flat = None
        if home and not (home.live and home.live.places) and not home.document.check()[0]:
            flat = home.document.network.flat()
        self.cells.look_at(home and home.live, flat)

    def _close_cells(self):
        self.cells.clear()
        self.show_panel("settings", True)

    def _ask_partners(self):
        """The network is built for this if it has to be, but it does not run."""
        self._show_partners()
        ring, live = self.cells.ring, self.runbar.live
        if not ring:
            return live and live.runner.watch_cell()
        flat = self.runbar.network()
        if flat:
            runner = self.runbar.live.runner
            runner.watch_cell(*ring)
            runner.partners(flat, *ring, self.cells.incoming, self.runbar.home.document.chip)
            self._asked = None
            self.runbar.timer.start()

    _asked = _shown_cells = _cells_of = None

    def cells_tick(self):
        """Keep the cells and their connections up to date with the run."""
        live = self.runbar.live
        if not self.cells.groups or not live:
            return
        key = id(live), id(live.places)
        if key != self._shown_cells:
            self._shown_cells = key
            self._look_at_cells()
        ring, runner = self.cells.ring, live.runner
        if ring:
            now = live.run, live.version
            if runner.found and runner.found[0] == (*ring, self.cells.incoming):
                if self.cells.everywhere is not runner.found[1]:
                    self.cells.found(runner.found[1])
                    self._show_partners()
                    self._asked = now
            if self._asked not in (None, now) and runner.net:       # something changed, so ask again
                self._asked = None
                runner.partners(live.flat, *ring, self.cells.incoming, self.runbar.home.document.chip)
        if self.panel_shown("cells"):
            self.cells.refresh(runner.cell_now)

    def _show_partners(self):
        """Light up the wires the ringed cell uses, with the number of cells it reaches through each."""
        for page in self.pages():
            page.canvas.partners = {}
            if (page.home or page) is not self.runbar.home:
                continue
            lines, cells = page.document.view.lines, {}
            for wire in self.cells.everywhere:
                name = wire["wire"]
                if not name.startswith(page.prefix) or "/" in name[len(page.prefix):]:
                    continue
                name = name[len(page.prefix):]
                base = name.partition("@")[0].partition(":")[0]
                keys = [name] if name in lines else [k for k, line in lines.items() if line.id == base]
                for key in keys:
                    cells.setdefault(key, set()).update((wire["population"], c) for c in wire["cells"].tolist())
            page.canvas.partners = {key: len(who) for key, who in cells.items()}
            page.canvas.viewport().update()

    def _add_probe(self, group, cell):
        home = self.runbar.home
        name = home.document.add_probe(group, cell)
        self.say(f"{name} records cell {cell} of {group} from now on. Its voltage is under the spike chart.")

    def _set_cell(self, group, cell, name, value):
        live = self.runbar.live
        if live and live.runner.net:
            live.runner.set_cell(group, cell, {name: value})
            self.runbar.timer.start()
            self.say(f"Only cell {cell} of {group} changed, and only in this run. The drawing is as it was.")

    def _pick_spike(self, group, cell, moment):
        """A spike was clicked, so show that cell at that moment."""
        self.runbar.look_at(moment)
        self._look_at_cells()
        self.cells.open(group)
        self.show_panel("cells", True)
        if self.cells.ring != (group, cell):
            self.cells.choose(group, cell)
        self.cells.dots.show_cell(group, cell)
        self.runbar._seen = None

    def ask_models(self):
        folder = QFileDialog.getExistingDirectory(self, "The folder with your own neuron models. Their code is run",
                                                  self.settings.value("models") or self._folder())
        if folder:
            self.settings.setValue("models", folder)
            self.say(f"Neuron models now come from {folder}.")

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
        #calm {{ color: {t.faded}; }}
        QToolBar #calm:checked {{ background: {t.accent}; color: #ffffff; }}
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
        for thing in (self.chart, self.cells, *(w.chart for p in self.pages() for w in p.windows)):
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

    # -- tabs and files --------------------------------------------------------------------

    def pages(self):
        return [self.tabs.widget(i) for i in range(self.tabs.count())]

    @property
    def page(self):
        return self.tabs.currentWidget()

    @property
    def canvas(self):
        return self.page.canvas if self.page else None

    @property
    def document(self):
        return self.page.document if self.page else None

    def new(self):
        name, _ = QFileDialog.getSaveFileName(self, "Name the new column and choose its folder",
                                              os.path.join(self._folder(), "my-column.col.json"), FILES)
        if name:
            self.make(name)

    def make(self, name):
        path = Path(name)
        path = path.with_name(path.name.removesuffix(".json").removesuffix(".col") + ".col.json")
        try:
            path.unlink(missing_ok=True) if self._may_replace(path) else None
            document = Document.new(path)
            for name, value in (self.settings.value("watch") or {}).items():
                document.watch(name, value)
            self._add(document)
        except OSError as error:
            self.tell("New column", str(error))

    def _may_replace(self, path):
        """Never quietly replace a column. The file window may already have asked about it."""
        if not path.exists():
            return False
        answer = QMessageBox.question(self, "New column", f"{path.name} already exists. Replace it with an empty column?")
        return answer == QMessageBox.StandardButton.Yes

    def _folder(self):
        if self.document:
            return str(self.document.path.parent)
        recent = self._recent()
        return os.path.dirname(recent[0]) if recent else str(Path.home())

    def ask_open(self):
        names, _ = QFileDialog.getOpenFileNames(self, "Open", self._folder(), FILES)
        for name in names:
            self.open(name)

    def open(self, path):
        """Open a file, or go to its tab if it is already open. Never runs any code."""
        path = Path(os.path.abspath(path))
        for page in self.pages():
            if not page.home and _same(page.document.path, path):
                self.tabs.setCurrentWidget(page)
                return page
        try:
            return self._add(Document.open(path))
        except ChipError as error:
            self.tell(f"{path.name} cannot be opened", f"{error}\n\nThe file was left as it is.")
        except OSError as error:
            self.tell("Open", str(error))
        return None

    def _add(self, document, home=None, prefix=""):
        page = Page(document, self.theme)
        canvas = page.canvas
        page.home, page.prefix = home, prefix
        canvas.frozen = canvas.looking = home is not None
        canvas.about = lambda part: (home or page).live.about(prefix + part.key) if (home or page).live else ""
        canvas.wheel = self.settings.value("wheel") or "auto"
        canvas.only = self.only.isChecked()
        canvas.color_by(self.settings.value("colors") or "effect")
        canvas.chosen.connect(self.inspector.refresh)
        canvas.chosen.connect(self.show_chart)
        canvas.asked_run.connect(self.runbar.ask)
        canvas.said.connect(self.say)
        canvas.opened.connect(self.open_box)
        canvas.asked_cells.connect(self.open_cells)
        canvas.asked_split.connect(self.ask_split)
        document.watchers.append(lambda before, p=page: self._changed(p, before))
        page.theirs.clicked.connect(lambda: self.take_theirs(page))
        page.mine.clicked.connect(lambda: self.keep_mine(page))
        self.tabs.addTab(page, document.name)
        close = QToolButton(text="\u00d7", toolTip="Close", objectName="close")
        close.clicked.connect(lambda: self.close_tab(self.tabs.indexOf(page)))
        self.tabs.tabBar().setTabButton(self.tabs.indexOf(page), self.tabs.tabBar().ButtonPosition.RightSide, close)
        self.tabs.setCurrentWidget(page)
        self.tabs.setTabToolTip(self.tabs.indexOf(page), str(document.path))
        if home:
            return page
        path = str(document.path)
        self.settings.setValue("recent", [path, *[p for p in self._recent() if p != path]][:8])
        return page

    def open_box(self, name):
        """Open the file a box is a copy of. During a run, look inside this very copy instead."""
        page = self.page
        item = page.document.find(name)[2]
        use = item and item.get("use")
        if not isinstance(use, str):
            return
        path = os.path.join(page.document.path.parent, *use.split("/"))
        if not os.path.isfile(path):
            return self.say(f'There is no file "{use}".')
        live = self.runbar.live
        if not (live and live.places and (live.time or live.runner.playing)):
            return self.open(path)
        self.look_inside(page.home or page, f"{page.prefix}{name}/", path)

    def look_inside(self, home, prefix, path):
        """Another view of a run: one copy of a column, which cannot be edited here."""
        for page in self.pages():
            if page.home is home and page.prefix == prefix:
                return self.tabs.setCurrentWidget(page)
        try:
            document = Document.open(path)
        except (ChipError, OSError) as error:
            return self.tell("Look inside", str(error))
        document.locked = True
        name = prefix.rstrip("/")
        page = self._add(document, home, prefix)
        self.tabs.setTabText(self.tabs.indexOf(page), f"{name}, running")
        page.bar.setObjectName("inside")
        page.bar.style().unpolish(page.bar), page.bar.style().polish(page.bar)
        page.warn(f"This is {name}, one copy in {home.document.name}. You can watch it, open its cells, send pulses "
                  "and add probes. Changing it happens in its own file.", choose=False)
        page.file.show()
        page.file.clicked.connect(lambda: self.open(path))

    def close_tab(self, i):
        page = self.tabs.widget(i)
        if not page:
            return
        self.runbar.sync(page)
        if self._save(page, closing=True):
            for other in [p for p in self.pages() if p.home is page]:
                self.tabs.removeTab(self.tabs.indexOf(other))
                other.deleteLater()
            for window in list(page.windows):
                window.close()
            self.runbar.close_run(page)
            self.tabs.removeTab(i if self.tabs.widget(i) is page else self.tabs.indexOf(page))
            page.deleteLater()

    def closeEvent(self, event):
        for page in self.pages():
            self.runbar.sync(page)
            if not self._save(page, closing=True):
                self.tabs.setCurrentWidget(page)
                return event.ignore()
        for page in self.pages():
            self.runbar.close_run(page)
        event.accept()

    EDITS = ("Undo", "Redo", "Tidy up", "Cut", "Paste", "Checkpoints", "Make a checkpoint")

    def _tab_changed(self, _=None):
        self.middle.setCurrentIndex(1 if self.tabs.count() else 0)
        if not self.tabs.count():
            self._show_recent()
        inside = bool(self.page and self.page.home)
        for name, act in self.actions_of.items():
            act.setEnabled(not act.needs or bool(self.page) and not (inside and name in self.EDITS))
        self.inspector.setEnabled(not inside)
        self.dendrites.setChecked(bool(self.canvas) and self.canvas.dendrites)
        self.inspector.look_at(self.canvas)
        for page in self.pages():
            if not page.home and page is not self.runbar.home:
                self.runbar.left(page)
        if self.cells.groups and self._cells_of is not self.runbar.home:
            self.cells.clear()
        self._cells_of = self.runbar.home
        self.chart.follow()
        self.runbar._seen = None
        self.runbar.timer.start()
        self.show_chart()
        self._check()
        self._show_saved()

    # -- keeping up with changes -------------------------------------------------------------

    def _changed(self, page, before):
        if not self.saver.isActive():           # counted from the first change, so it is never late
            self.saver.start()
        self.runbar.changed(page, before)
        if page is self.page:
            self.inspector.refresh()
            self.checker.start()
            self._show_saved()

    def save_all(self):
        for page in self.pages():
            self._save(page)

    def _save(self, page, closing=False):
        """Write a page's file. False when it has to wait for an answer."""
        document, was = page.document, page.document.dirty
        try:
            done = document.save()
        except OSError as error:
            page.trouble = str(error)
            page.warn(f"This column cannot be saved: {error}. It will be tried again.", choose=False)
            self.saver.start()
            self._show_saved()
            if closing:
                answer = QMessageBox.question(self, "Close", f"{document.name} could not be saved, so its last "
                                              "changes would be lost. Close it anyway?")
                return answer == QMessageBox.StandardButton.Yes
            return False
        if page.trouble:
            page.trouble = ""
            page.warn("")
        if not done:
            self._ask_which(page)
        elif was:
            self._others_changed(page)
        self._show_saved()
        return done

    def _others_changed(self, page):
        """Boxes in other tabs may be copies of this column."""
        for other in self.pages():
            if other is not page and not other.home and V.items(other.document.chip, "chips"):
                other.document.refresh()
                other.canvas.sync()
                self.runbar.changed(other)
        self.checker.start()

    def _ask_which(self, page):
        page.warn(f"{page.document.path.name} was changed by something else, so automatic saving is paused. "
                  "Which version do you want? The other one becomes a checkpoint.")

    def look_outside(self):
        """Notice files that something else changed."""
        for page in self.pages():
            if page.home:
                if page.document.changed_outside():     # the copy that runs has changed too
                    try:
                        page.document.take_theirs()
                    except (ChipError, OSError):
                        pass
                continue
            if page.bar.isHidden() and page.document.changed_outside():
                self._ask_which(page)
            now = self._box_files(page.document)
            if page.boxes is not None and now != page.boxes:
                page.document.refresh()
                page.canvas.sync()
                self.runbar.changed(page)
                self.checker.start()
            page.boxes = now

    @staticmethod
    def _box_files(document):
        out = []
        for item in V.items(document.chip, "chips"):
            use = item.get("use")
            if isinstance(use, str):
                try:
                    out.append((use, os.stat(os.path.join(document.path.parent, *use.split("/"))).st_mtime_ns))
                except OSError:
                    out.append((use, None))
        return out

    def take_theirs(self, page):
        mine = page.document.state
        try:
            page.document.take_theirs()
        except (ChipError, OSError) as error:
            return self.tell("The changed file cannot be opened", str(error))
        checkpoints.make(page.document, "This version, before loading the changed file", mine)
        page.warn("")

    def keep_mine(self, page):
        try:
            theirs = Document.open(page.document.path).state
            checkpoints.make(page.document, "The changed file, before keeping this version", theirs)
        except (ChipError, OSError):
            self.say("The changed file could not be read, so it was not kept as a checkpoint.")
        page.document.keep_mine()
        page.warn("")
        self._show_saved()

    def _show_saved(self):
        page = self.page
        words = "" if not page else "only for looking" if page.home else "not saved" if page.trouble or not page.bar.isHidden() else \
            "saving" if page.document.dirty else "saved"
        self.saved.setText(f"{page.document.name}, {words}  " if page else "")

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


class Checkpoints(QDialog):
    """The list of checkpoints of the open column, newest first."""

    def __init__(self, window):
        super().__init__(window, windowTitle=f"Checkpoints of {window.document.name}")
        self.window_, self.document = window, window.document
        self.resize(460, 420)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(self.look)
        box = QVBoxLayout(self)
        hint = QLabel("Ctrl+S makes one. Going back first keeps what you have now as another.", objectName="note")
        hint.setWordWrap(True)
        box.addWidget(hint), box.addWidget(self.list, 1)
        self.buttons = []
        for row in ((("Look at it", self.look), ("Go back to it", self.go_back), ("Save as a new column", self.save_as)),
                    (("Rename", self.rename), ("Delete", self.delete))):
            line = QHBoxLayout()
            for words, action in row:
                button = QPushButton(words)
                button.clicked.connect(action)
                button.setAutoDefault(False)
                line.addWidget(button)
                self.buttons.append(button)
            if len(row) == 2:
                line.addStretch(1)
            box.addLayout(line)
        self.fill()

    def fill(self):
        self.points = checkpoints.every(self.document)
        self.list.clear()
        for point in self.points:
            named = point.name != point.when
            self.list.addItem(f"{point.name}\n{point.when}" if named else point.name)
        self.list.setCurrentRow(0)
        for button in self.buttons:
            button.setEnabled(bool(self.points))

    @property
    def point(self):
        row = self.list.currentRow()
        return self.points[row] if 0 <= row < len(self.points) else None

    def look(self, _=None):
        if not self.point:
            return
        dialog = self.preview()
        dialog.exec()

    def preview(self):
        """An old version on a canvas that cannot be changed."""
        state = checkpoints.look(self.point)
        dialog = QDialog(self, windowTitle=self.point.name)
        dialog.resize(900, 640)
        copy = Document(self.document.path, state["chip"], {k: v for k, v in state.items() if k != "chip"})
        dialog.canvas = Canvas(copy, self.window_.theme)
        dialog.canvas.frozen = True
        dialog.canvas.wheel = self.window_.canvas.wheel
        dialog.canvas.setAcceptDrops(False)
        box = QVBoxLayout(dialog)
        box.setContentsMargins(0, 0, 0, 0)
        box.addWidget(dialog.canvas)
        return dialog

    def go_back(self, _=None):
        if not self.point:
            return
        name = self.point.name
        kept = checkpoints.go_back(self.document, self.point)
        self.window_.say(f'Back at "{name}".' if kept else f'"{name}" is the same as what you have now.')
        self.accept()

    def save_as(self, _=None):
        name = self.window_.ask("Save as a new column", "Name of the new column. It goes in the same folder.",
                                f"{self.document.name}-2") if self.point else None
        if name and name.strip():
            try:
                path = checkpoints.save_as(self.document, self.point, name.strip())
            except OSError as error:
                return self.window_.tell("Save as a new column", str(error))
            self.window_.open(path)
            self.accept()

    def rename(self, _=None):
        name = self.window_.ask("Rename", "New name", self.point.name) if self.point else None
        if name:
            checkpoints.rename(self.point, name)
            self.fill()

    def delete(self, _=None):
        if self.point and QMessageBox.question(self, "Delete", f'Delete "{self.point.name}"? This cannot be undone.') \
                == QMessageBox.StandardButton.Yes:
            checkpoints.delete(self.point)
            self.fill()


def _same(a, b):
    try:
        return os.path.samefile(a, b)
    except OSError:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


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

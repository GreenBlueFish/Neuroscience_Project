"""Which charts there are and what each one shows. How a chart looks is in spikes.py.

The chart at the bottom shows everything. A chart in a window of its own shows only what was
picked for it, and nothing is ever added to it by itself.
"""

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QToolButton, QVBoxLayout, QWidget

from . import view as V
from .activity import Places
from .document import Refused
from .spikes import SpikeChart


class SpikeWindow(QWidget):
    """A chart in a window of its own."""

    def __init__(self, parent, chart):
        super().__init__(parent, Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.chart = chart
        chart.empty = "Right-click to add a group or a probe"
        self.title = QLabel(objectName="title")
        self.follow = QToolButton(text="Follow the present", objectName="tab")
        self.follow.clicked.connect(lambda: chart.follow())
        self.rates = QToolButton(text="Show rates", objectName="tab", checkable=True)
        self.rates.clicked.connect(chart.show_rates)
        chart.moved.connect(lambda: self.follow.setVisible(chart.end is not None))
        self.follow.hide()
        row = QHBoxLayout()
        row.setContentsMargins(12, 6, 8, 4)
        row.addWidget(self.title, 1), row.addWidget(self.follow), row.addWidget(self.rates)
        head = QWidget(objectName="below")
        head.setLayout(row)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        box.addWidget(head), box.addWidget(chart, 1)
        self.resize(760, 320)

    def retitle(self, where):
        names = [self.chart.label(name) for name in self.chart.rows]
        words = ", ".join(names[:3]) + (f" and {len(names) - 3} more" if names[3:] else "") or "Nothing yet"
        self.title.setText(words)
        self.setWindowTitle(f"{words}, in {where}")


class Charts:
    """The chart at the bottom of the window, and those in windows of their own."""

    def __init__(self, window, theme):
        self.window_ = window
        self.main = self._new(theme)

    def _new(self, theme):
        chart = SpikeChart(theme)
        for signal in (chart.looked, chart.picked, chart.named, chart.wanted):
            signal.connect(lambda *_: self.bring_up(chart))         # this one is connected first, so it goes first
        chart.looked.connect(self.window_.runbar.look_at)
        chart.picked.connect(self.window_.pick_spike)
        chart.named.connect(self.name_probe)
        chart.wanted.connect(self.window_.show_probe)
        chart.asked.connect(lambda name, spot: self.menu(chart, name).popup(spot))
        return chart

    def bring_up(self, chart):
        """A chart was used, so put its drawing in front. Its window can still be open behind another one."""
        for page in self.window_.pages():
            if page is not self.home and any(w.chart is chart for w in page.windows):
                self.window_.tabs.setCurrentWidget(page)

    @property
    def home(self):
        return self.window_.runbar.home

    def all(self):
        return [self.main, *(w.chart for page in self.window_.pages() for w in page.windows)]

    def there_is(self):
        """(where the cells are, the names of the probes and of watched wires), from the run or else the drawing."""
        live, document = self.home.live, self.home.document
        if live and live.places:
            return live.places, [*live.probed, *live.watched]
        flat = {"groups": [], "populations": [], "devices": []} if document.check()[0] else document.network.flat()
        return Places(flat), [d["path"] for d in flat["devices"] if d["kind"] == "probe"]

    def selected(self):
        """The groups and probes that are selected on the canvas, with every group of a selected box."""
        page = self.window_.page
        places, probes = self.there_is()
        names = [page.prefix + key for key in page.canvas.selection]
        return [p for name in names for p in places.under(name)] + [name for name in names if name in probes]

    def refresh(self):
        """Give every chart of the drawing in front what it needs, and draw it again."""
        page, home = self.window_.page, self.home
        live = home.live if page and home.live and home.live.places else None
        self.main.live, before = live, self.main.rows
        if live:
            recorded = {p for item in V.items(home.document.chip, "devices") if item.get("kind") == "recorder"
                        for name in (item.get("on") if isinstance(item.get("on"), list) else [item.get("on")])
                        if isinstance(name, str) for p in live.places.under(name)}
            self.main.rows = [p for p in live.places.order if not recorded or p in recorded] + [*live.probed, *live.watched]
            self.main.marked = set(self.selected())
        for window in home.windows if page else ():
            window.chart.live = live
        for chart in [self.main, *(w.chart for w in home.windows)] if page else [self.main]:
            if live:
                chart.tints = {p.prefix + key: color for p in (home, page) for key, color in p.canvas.tints.items()}
                chart.labels = home.document.state["labels"]
                chart.window_ms = live.get("rates")
            chart.fit(), chart.update()
        if live and before and self.main.rows[:len(before)] == before != self.main.rows:
            self.main.scroll.setValue(self.main.scroll.maximum())       # a probe was added, so show it
        for window in home.windows if page else ():
            window.retitle(home.document.name)

    def open(self, names=None):
        """A window with these groups and probes, or else what is selected, or else everything."""
        if not self.window_.page:
            return None
        if names is None:
            places, probes = self.there_is()
            names = self.selected() or places.order + probes
        home, chart = self.home, self._new(self.main.theme)
        chart.rows, chart.span = list(names), self.main.span
        window = SpikeWindow(self.window_, chart)
        if self.main.rates:
            window.rates.click()
        home.windows.append(window)
        window.destroyed.connect(lambda: window in home.windows and home.windows.remove(window))
        window.move(self.window_.pos() + QPoint(60, 60) + QPoint(36, 36) * (len(home.windows) % 8))
        self.refresh()
        window.show()
        return window

    def menu(self, chart, name):
        """What a right click on a row can do. `name` is "" away from one."""
        self.bring_up(chart)
        menu = QMenu(chart)
        menu.aboutToHide.connect(menu.deleteLater)
        apart = chart is not self.main
        if name:
            menu.addAction("Open in a new window", lambda: self.open([name]))
            if name in self.home.live.probed:
                menu.addAction("Show its cell", lambda: self.window_.show_probe(name))
                menu.addAction("Rename", lambda: chart.edit_name(name))
            if apart:
                menu.addAction("Take out of this window", lambda: self.change(chart, [r for r in chart.rows if r != name]))
                whole = name.rpartition("/")[0]
                if whole:
                    menu.addAction(f"Take out all of {whole}", lambda: self.change(
                        chart, [r for r in chart.rows if not r.startswith(whole + "/")]))
            if name in self.home.live.watched:
                menu.addAction("Stop watching its weights", lambda: self.watch_weights(name, False))
            if name in self.home.live.probed and name in self.home.document.names():
                menu.addAction("Delete this probe", lambda: self.home.document.delete([name]))
        if apart:
            places, probes = self.there_is()
            more = menu.addMenu("Add")
            inside = {}                                     # a box -> a menu with what is in it
            for new in [n for n in probes + places.order if n not in chart.rows]:
                box = new.rpartition("/")[0]
                if box and box not in inside:
                    inside[box] = more.addMenu(box)
                    rest = [p for p in places.under(box) if p not in chart.rows]
                    inside[box].addAction(f"All of {box}", lambda n=rest: self.change(chart, chart.rows + n))
                    inside[box].addSeparator()
                inside.get(box, more).addAction(chart.label(new), lambda n=new: self.change(chart, [*chart.rows, n]))
            more.setEnabled(not more.isEmpty())
        return menu

    def change(self, chart, rows):
        chart.rows = rows
        self.refresh()

    def watch_weights(self, wire, on=True):
        """Show the weights of a learning wire over time, or no longer."""
        if not self.window_.runbar.network():
            return
        self.home.live.watch_weights(wire, on)
        self.window_.show_spikes()
        self.window_.runbar._seen = None
        self.window_.runbar.timer.start()
        self.window_.say(f"The weights of {wire} are in the chart at the bottom." if on else f"The weights of {wire} are no longer watched.")
        self.refresh()

    def name_probe(self, name, text):
        try:
            self.home.document.label_probe(name, text)
        except Refused as error:
            self.window_.say(str(error))
        self.refresh()

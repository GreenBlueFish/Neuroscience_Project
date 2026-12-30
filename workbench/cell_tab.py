"""The part of the window that looks at single cells and adds probes."""

from time import perf_counter

from .activity import Places


class CellTab:
    def open_cells(self, name, beside=False):
        """Show the cells of a group. This works before the first run too."""
        page = self.page
        if not page:
            return
        if name in page.document.view.parts and page.document.view.parts[name].kind == "probe":
            return self.show_probe(page.prefix + name)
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
    _again_at = 0.0             # when to look at the weights of the ringed cell again, while they change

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
            learned = runner.learned and runner.learning and runner.playing and perf_counter() > self._again_at
            if (self._asked not in (None, now) or learned and self._asked) and runner.net:      # ask again after a change
                self._again_at = perf_counter() + 0.5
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
        """A probe on this cell, unless it has one. Either way the cell stays ringed."""
        document = self.runbar.home.document
        old = next((name for name, at in self._probes().items() if at == (group, cell)), None)
        name = old or document.add_probe(group, cell)
        words = "already records" if old else "records"
        self.say(f"{document.state['labels'].get(name, name)} {words} cell {cell} of {group}. "
                 "Its voltage is in the chart at the bottom.")
        if self.cells.ring != (group, cell):
            self.cells.choose(group, cell)

    def _probes(self):
        """{probe: (group, cell)} as the drawing is now, also before the first run."""
        document = self.runbar.home.document
        flat = None if document.check()[0] else document.network.flat()
        if not flat:
            return {}
        places = Places(flat)
        return {d["path"]: places.cell_of(d["on"], d["cell"]) for d in flat["devices"] if d["kind"] == "probe"}

    def show_probe(self, name):
        """Show the cell a probe listens to, in Cells."""
        found = self._probes().get(name)
        if not found:
            return self.say("This probe does not listen to a cell yet. Look at the problems first.")
        self._look_at_cells()
        self.show_panel("cells", True)
        self.cells.show_cell(*found)

    def _set_cell(self, group, cell, name, value):
        live = self.runbar.live
        if live and live.runner.net:
            live.runner.set_cell(group, cell, {name: value})
            self.runbar.timer.start()
            self.say(f"Only cell {cell} of {group} changed, and only in this run. The drawing is as it was.")

    def pick_spike(self, group, cell, moment):
        """A spike was clicked, so show that cell at that moment."""
        self.runbar.look_at(moment)
        self._look_at_cells()
        self.show_panel("cells", True)
        self.cells.show_cell(group, cell)
        self.runbar._seen = None

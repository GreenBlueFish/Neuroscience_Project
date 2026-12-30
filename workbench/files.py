"""The part of the window that opens, saves and closes drawings."""

import os
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QMessageBox, QToolButton

from colfile import ChipError

from . import checkpoints, view as V
from .document import Document
from .pages import Page

FILES = "Columns (*.col.json);;All files (*)"


class Files:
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
            document = Document.open(path)
            document.forget_probes()                # you add the ones you want each time
            return self._add(document)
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
        canvas.chosen.connect(self.charts.refresh)
        canvas.asked_run.connect(self.runbar.ask)
        canvas.said.connect(self.say)
        canvas.opened.connect(self.open_box)
        canvas.asked_cells.connect(self.open_cells)
        canvas.asked_split.connect(self.ask_split)
        canvas.asked_weights.connect(lambda wire: self.charts.watch_weights(page.prefix + wire))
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
        if self.runbar.keep_weights(page) and self._save(page, closing=True):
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
            if not self.runbar.keep_weights(page) or not self._save(page, closing=True):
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
        self.inspector.look_at(self.canvas, self.page.prefix if self.page else "")
        for page in self.pages():
            if not page.home and page is not self.runbar.home:
                self.runbar.left(page)
        if self.cells.groups and self._cells_of is not self.runbar.home:
            self.cells.clear()
        self._cells_of = self.runbar.home
        self.chart.follow()
        self.runbar._seen = None
        self.runbar.timer.start()
        self.charts.refresh()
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
        if before and before["labels"] is not page.document.state["labels"]:
            self.charts.refresh()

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


def _same(a, b):
    try:
        return os.path.samefile(a, b)
    except OSError:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))

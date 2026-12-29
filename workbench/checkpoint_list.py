"""The window with the list of checkpoints."""


from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QListWidget, QMessageBox, QPushButton, QVBoxLayout

from . import checkpoints
from .canvas import Canvas
from .document import Document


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

"""The list of parts, and one tab with a drawing in it."""


from PySide6.QtCore import QByteArray, QMimeData, QSize, Qt
from PySide6.QtGui import QDrag, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import symbols
from .canvas import PART_DATA, Canvas

PARTS = (("Parts", (("pyramidal", "Pyramidal"), ("stellate", "Spiny stellate"), ("pv", "PV basket"),
                    ("sst", "SST"), ("vip", "VIP"), ("inhibitory", "Any inhibitory"))),
         ("Thalamus", (("relay_first", "First-order relay"), ("relay_higher", "Higher relay"),
                       ("reticular", "Reticular"))),
         ("Devices", (("background", "Background"), ("stimulator", "Stimulator"), ("patterns", "Patterns"),
                      ("recorder", "Recorder"), ("probe", "Voltage probe"))))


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

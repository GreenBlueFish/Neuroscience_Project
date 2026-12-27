# workbench

The window where you draw cortical columns. Stage 3 draws and edits. Running a column and
watching it comes in stage 4. `docs/stage-3.md` says what everything should do and why.

## Install and start

In the project folder, on Windows:

```
.venv\Scripts\python -m pip install -e ".[app]"
.venv\Scripts\python -m workbench examples\two-areas.col.json
```

On Linux, use `.venv/bin/python`. Leave the file out to start with an empty window. The engine
is not needed for drawing.

## A first drawing

1. Press **New**, and give the column a name and a folder.
2. Drag a pyramidal cell and a PV basket cell onto L5.
3. Point at the pyramidal cell. Drag from one of the small dots to the other cell.
4. The new wire is selected, so its settings are on the right. Change its chance, p.
5. Press Ctrl+S to make a checkpoint, then change anything you like. **Checkpoints** takes you back.

## The mouse and the keys

| To do this | Do this |
| --- | --- |
| Zoom | Turn the wheel, or pinch |
| Move the view | Hold the middle button and drag, slide two fingers, or hold the space bar and drag |
| Go back to the default size, or show everything | 0, or F |
| Draw a wire that finds its own way | Drag from a dot or a pin |
| Draw a wire by hand | Click a dot or a pin, click for each bend, then click the target. The last corner follows the mouse until the next click |
| Take back a bend, or stop | Backspace, or Escape |
| Draw at any angle | Hold Shift |
| Change a path | Drag a stretch or a bend. Double-click adds or removes a bend |
| Hand a path back to the app | Right-click it, **Route again** |
| Pick another wire on a shared path | Click the same spot again |
| Straighten the whole drawing | **Tidy up**. Ctrl+Z takes it back |
| Colour a part or a wire | Right-click it, **Colour**, or use Colour in the settings |
| Choose how wires are coloured, or show fewer | **Wires**, at the top |
| Read or write a long note | The ⤢ button above the box opens it in a large window |
| Select what is completely inside a box | Drag it from left to right |
| Select everything a box touches | Drag it from right to left |
| Start a box on top of a wire or a cell | Hold Ctrl and drag |
| Add one more to the selection | Hold Ctrl or Shift and click |
| Put a panel away, or bring it back | **Panels**, or Ctrl+1, Ctrl+2 and Ctrl+3. The problems box can also be dragged down |
| See only the drawing | F11 |
| Move a part without it clicking into line | Hold Shift |
| Delete, undo, redo | Delete, Ctrl+Z, Ctrl+Y |
| Copy, cut, paste, select all | Ctrl+C, Ctrl+X, Ctrl+V, Ctrl+A |
| Make a checkpoint | Ctrl+S |
| Open the column behind a box | Double-click it |

Wires that leave the same part share a path, with a dot where they branch. Blue wires excite and
red ones inhibit, unless you choose otherwise under **Wires**. Wires that arrive get evenly spaced
spots on the outline of the cell. Selecting anything fades the rest. With wires in the selection,
only those stay lit, so a box around two cells shows just the wires between them.

Everything is saved by itself, about a second after each change. If scrolling zooms when it
should move, or the other way round, choose under **More**, **Scrolling**.

## The code

| File | What it does |
| --- | --- |
| `document.py` | The open file: every edit, undo, names, layers and saving. No window code |
| `view.py` | Works out what is on the canvas and where. No window code |
| `route.py` | Finds a path for a wire. No window code |
| `ends.py` | Shares out the spots where wires meet a part. No window code |
| `checkpoints.py` | Keeps, lists and brings back checkpoints. No window code |
| `canvas.py` | Draws, and handles the mouse |
| `symbols.py`, `theme.py` | One small drawing per kind of part, and the colours |
| `inspector.py` | The settings, built from the tables in `colfile/fields.py` |
| `window.py` | Tabs, buttons, problems and automatic saving |

A setting added to `colfile/fields.py` appears in the settings panel by itself. A new kind of
part needs a shape in `symbols.py` and a line in `PARTS` in `window.py`.

## Tests

```
python -m pip install -e ".[dev,app]" numpy
python -m pytest workbench/tests
```

They drive the real window with a simulated mouse, with no screen needed. Set `MONKEYS` to a
larger number for a longer run of random clicking.

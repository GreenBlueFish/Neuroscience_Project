# workbench

The window where you draw cortical columns, run them, let them learn and watch them. `docs/stage-3.md`,
`docs/stage-4.md` and `docs/stage-5.md` say what everything should do and why.

## Install and start

In the project folder, on Windows:

```
.venv\Scripts\python -m pip install -e ".[app]"
.venv\Scripts\python -m workbench examples\two-areas.col.json
```

On Linux, use `.venv/bin/python`. Leave the file out to start with an empty window. Drawing
works without the engine. Running needs version 0.3.0 of it or newer, and `engine/README.md` says how
to install that.

## A first drawing

1. Press **New**, and give the column a name and a folder.
2. Drag a pyramidal cell and a PV basket cell onto L5.
3. Point at the pyramidal cell. Drag from one of the small dots to the other cell.
4. The new wire is selected, so its settings are on the right. Change its chance, p.
5. Press Ctrl+S to make a checkpoint, then change anything you like. **Checkpoints** takes you back.

## A first run

1. Open `examples/two-areas.col.json` and press **Calm off**, so that it says **Calm on**.
2. Press **Run**, or tap the space bar. Each layer lights up as its cells fire, and every spike is a
   dot in the chart below. It starts 100 times slower than real life.
3. Select `relay_first` and press **Send pulse**. Watch it reach L4, then L2/3 and L5. Some pulses
   die out, as they do in the real network.
4. Change the weight of a wire while it runs. Most values are used at once. The others start the run
   over, and the bar at the bottom says why.

## A first network that learns

1. Open `examples/learn-4-patterns.col.json`. Two patterns arrive in a random order, and ten cells listen.
2. Select the long wire from `inputs` to `out`. Under its settings are the learning rule as a curve, how
   its weights are spread out, and whether the cells fire often enough to learn.
3. Right-click that wire and choose **Watch its weights**. Then press **Run**, and drag the speed all the
   way to the right. At first all ten cells answer every pattern. After about 100,000 ms each answers one.
4. Switch **Learning on** off. Now nothing changes any more, and you can test what was learned.
5. **Save weights** keeps them in a file beside the drawing. The arrow beside **Start over** starts from them.

To let a wire of your own learn, select it and set **Learning** to stdp. It needs input with a pattern
in it, so drag in the **Patterns** part and connect it to a group. The other three `learn-` examples show
one connection, inputs that fire together, and inputs that fire in order.

Only the latest weights are kept. Looking back in time shows earlier spikes, but the weights stay as
they are now, and a run can carry on from the last second only.

## Looking closer

- **Back in time:** drag along the times under the spike chart. Press Run to carry on from there, with
  the values the drawing has now.
- **Single cells:** double-click a group. Shift and double-click puts a second one beside it. Click a
  dot to see lines to the cells it connects to. Thicker is stronger, and on a wire that learns, blue has
  grown and red has shrunk since the start. **Gets input from** shows the other direction. Click a
  group's name under the dots to see the lines to that group. Or click a spike to go straight to its
  cell and moment.
- **Voltages:** double-click a cell to put a probe on it. The square around a dot shows where a probe
  is, and clicking the probe in the chart takes you there. Double-click its name in the chart to call it
  anything you like, or right-click its row to delete it. Probes last until you close the drawing.
- **Charts in their own windows:** the chart at the bottom always shows everything. **New window** above
  it opens what is selected in a window of its own, or everything if nothing is. Or right-click one row
  to open just that. A window shows only what you picked for it. Right-click in it to add a probe or a
  group, or a whole column at once, or to take them out.
- **Inside a column:** double-click a box during a run.
- **More, Repeat this run:** does the last run again with every pulse and change at the same time.
- **More, Export spikes:** writes a NumPy file or a table for programs of your own.

- **Your own models and rules:** **More**, **Models folder** is where the app finds neuron models and
  learning rules that you wrote in Python. `engine/README.md` shows how to write one.

**More**, **Run settings** holds everything you rarely need, such as how fast a light fades and how
often the network is saved.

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
| Put a panel away, or bring it back | **Panels**, or Ctrl+1 to Ctrl+5. The problems box can also be dragged down |
| See only the drawing | F11 |
| Move a part without it clicking into line | Hold Shift |
| Delete, undo, redo | Delete, Ctrl+Z, Ctrl+Y |
| Copy, cut, paste, select all | Ctrl+C, Ctrl+X, Ctrl+V, Ctrl+A |
| Make a checkpoint | Ctrl+S |
| Open the column behind a box | Double-click it |
| Run or pause | Tap the space bar |
| One step, or a longer one | Right arrow, or Shift and right arrow |
| Start over, or send a pulse | Home, or P |
| Zoom the spike chart in time, or move it | Turn the wheel over it, or drag it. Double-click follows the present again |
| See the cells of a group | Double-click it. With Shift, beside the one that is open |

Wires that leave the same part share a path, with a dot where they branch. Blue wires excite and
red ones inhibit, unless you choose otherwise under **Wires**. Wires that arrive get evenly spaced
spots on the outline of the cell. Selecting anything fades the rest. With wires in the selection,
only those stay lit, so a box around two cells shows just the wires between them.

Everything is saved by itself, about a second after each change. If scrolling zooms when it
should move, or the other way round, choose under **More**, **Scrolling**.

## The code

To read it, start with `document.py`, because everything else shows or changes what it holds. Then
follow a run: `runner.py` makes the spikes, `Live` in `runbar.py` collects them, `charts.py` decides
where they are shown and `spikes.py` draws them. Leave `routing.py`, `tools.py` and `route.py` for
last. They are the hardest, and nothing else depends on how they work inside.

| File | What it does |
| --- | --- |
| `document.py` | The open file: every edit, undo, names, layers and saving. No window code |
| `view.py` | Works out what is on the canvas and where. No window code |
| `route.py` | Finds a path for a wire. No window code |
| `ends.py` | Shares out the spots where wires meet a part. No window code |
| `checkpoints.py` | Keeps, lists and brings back checkpoints. No window code |
| `weights.py` | What is known about wires that learn, and how often their cells fire. No window code |
| `learning_view.py` | The curve, the spread and the advice in the settings of a learning wire |
| `runner.py` | Runs the engine on a thread of its own, so the window never waits. No window code |
| `activity.py` | From spikes to brightness, and the settings for watching. No window code |
| `repeat.py`, `export.py` | The list of what was done in a run, and spikes to a file. No window code |
| `runbar.py`, `cells.py` | The run bar with its settings, and single cells |
| `charts.py`, `spikes.py` | Which charts there are and what each shows, and how one is drawn |
| `canvas.py` | The canvas: what is selected, looking around, and what each click starts |
| `items.py`, `painting.py` | How a part and a wire look, and what is drawn around them |
| `routing.py`, `geometry.py` | Which path each wire takes on the canvas, and the sums behind it |
| `tools.py` | What the mouse is doing between a press and a release |
| `symbols.py`, `theme.py` | One small drawing per kind of part, and the colours |
| `inspector.py` | The settings of whatever is selected |
| `fields_form.py`, `boxes.py` | Turns the tables in `colfile/fields.py` into rows, and the boxes in them |
| `window.py`, `pages.py` | The window with its buttons, panels and problems, and one tab of it |
| `files.py`, `checkpoint_list.py`, `cell_tab.py` | Opening and saving, the list of checkpoints, and looking at cells |

A setting added to `colfile/fields.py` appears in the settings panel by itself. A new kind of
part needs a shape in `symbols.py` and a line in `PARTS` in `pages.py`.

## Tests

```
python -m pip install -e ".[dev,app]" numpy
python -m pytest workbench/tests
```

They drive the real window with a simulated mouse, with no screen needed. Set `MONKEYS` to a
larger number for a longer run of random clicking.

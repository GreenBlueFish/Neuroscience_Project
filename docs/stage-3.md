# Column workbench: stage 3 spec, the canvas

Dec 26, 2026 · @Rowan

Stage 3 builds the desktop window where you draw a column, set its values, save it and open it again. It was built on Dec 27, 2026, and every test passes on Windows and Linux. See Results.

## What you decided

Every choice in this spec is settled.

| Topic | Decision |
| --- | --- |
| Wires | Drag for an automatic path, click to draw it by hand, and change any path afterwards |
| Zooming and moving | Smooth zoom with the wheel or a pinch, and moving with the middle button or two fingers |
| Size | Opens with all six layers fitting the window, with endless room when you zoom out |
| Saving | Automatic, with named checkpoints on Ctrl+S |
| Splitting L2/3 | In stage 3 |
| Light or dark | A button in the top right, separate from the computer’s setting |

## Scope

Stage 3 is for drawing and editing. Watching a network run comes in stage 4.

| In stage 3 | Not in stage 3 |
| --- | --- |
| Every cell type and device, placed by dragging | Run, pause, step and live spikes, stage 4 |
| Wires with every setting the file has, routed by the app or by you | Learning and short-term change while running, stage 7 |
| Layers as bands, with a thalamus strip | Your own layer order for dendrites |
| Splitting and joining a layer |  |
| Dendrites with any number of parts | Branching dendrites |
| Neuron models you wrote, by name and settings | Writing model code inside the app |
| Showing chips in a file, wiring their pins and opening them | Making chips, the chip library and overrides, stage 5 |
| Automatic saving, named checkpoints, undo, copy and paste | Drawing from Python code and back, stage 5 |
| Windows and Linux | Arrays of chips, stage 6 |

The app keeps anything it cannot edit yet exactly as it was in the file.

**Done means:** you can draw `pair` from an empty window, close it, reopen it, and the engine gives the same spikes as with the original file when both get the same push. All four example files open and save again with no setting changed.

## The screen

*Diagram: The layers are the canvas, with parts on the left and settings on the right (The main window, with an example column)*

New · Open · Checkpoints · Undo · Redo · Fit to window · Show dendrites · my-column, saved\
Parts · Pyramidal · Spiny stellate · PV basket · SST · VIP · Any inhibitory · Thalamus · First-order relay · Higher relay · Reticular · Devices · Background · Stimulator · Recorder · Voltage probe\
L1 · L2/3 · Split · L4 · L5 · L6 · Thalamus\
L23.exc · L4.exc · L5.exc · L5.pv · relay\_first · senses\
L5.exc · Pyramidal, in L5 · Cells · 80 · Model · izhikevich · Parts per cell · 2 · Method · auto · Start voltage, mV · Mean · -60 · Variance · 25 · Range · none · Faded values come from · the file or built-in set\
Problems: 1 · E16 wires/w7 The rule random needs p. Click to go to the wire.

- **Bands:** a cell dropped in the L5 band belongs to L5. The usual bands all show as soon as a file has any layers or cells in a layer, even if most are empty.
- **Thalamus strip:** holds everything whose layer is `thalamus`. A cell with any other layer name gets a band of its own.
- **Devices:** can sit anywhere, because they have no layer.
- **Problems:** the same checks and codes as `colfile check`, updated as you draw. Clicking one selects the part and the setting. Notes sit below the problems, for things that are allowed but worth knowing, such as a paused wire.
- **Light or dark:** the half-filled circle in the top right switches the window at any time. The app remembers your choice, whatever the computer is set to. The very first time it opens, it copies the computer.

### Default size and room to grow

A new column opens at the default size. All six layers and the thalamus strip fit the window from top to bottom, with symbols and names large enough to read. L2/3 is one band until you split it.

The window is only a view onto a much larger canvas:

- **Zoom out for more room.** The layers carry on to the left and right without end, so you can build one group of cells, then another beside it in the same layers, and wire them together.
- **Use the space around the layers.** Whole columns shown as chips, and devices, can sit above, below or beside them.
- **Nothing gets squeezed.** Adding parts never shrinks the ones already there. A crowded layer gets taller and pushes the layers below it down, along with their parts and wires. It shrinks back when the extra parts go.
- **It stays readable far out.** When names become too small to read, they hide, while shapes and wires stay visible. Pointing at a part shows its name.
- **Get back quickly.** Pressing 0 returns to the default size where the mouse is, and F shows everything you have drawn.

### Moving around

| To do this | Mouse | Trackpad |
| --- | --- | --- |
| Zoom | Turn the wheel | Pinch |
| Move in any direction | Hold the middle button and drag | Slide two fingers |
| Move without a middle button | Hold the space bar and drag | Hold the space bar and drag |
| Back to the default size | Press 0 | Press 0 |
| See everything | Press F | Press F |

Zooming is smooth, with no fixed steps, and it stays centred on the pointer. Text and lines stay sharp at every size.

Moving and zooming also work while you are drawing a wire, so you can reach a column that is off the screen. If you drag to the edge of the window, the view follows.

Windows does not always say whether scrolling came from a wheel or a trackpad. The app works it out from how the scrolling arrives, and a setting lets you choose if it guesses wrong.

## Parts and wires

One symbol is a whole population, and one wire is every synapse between two populations. Shape says what a part is. Colour repeats it, unless you pick your own.

| Part | Symbol |
| --- | --- |
| Pyramidal | Triangle with a stem, which is the dendrite |
| Spiny stellate | Star |
| PV basket | Ring around a dot |
| SST, VIP, any inhibitory | Rounded box with its name |
| First-order relay | Circle |
| Higher relay | Circle inside a circle |
| Reticular | Flat oval |
| Devices | Square corners, each with its own mark |
| Chip | Large box with named pins |

### Placing a part

Drag it from the list onto a band. It gets the next free name, such as `L5.exc` and then `L5.exc2`.

These starting values are placeholders to get you going, and are marked `estimate` where the file allows it:

| New item | Starting values |
| --- | --- |
| Cells that excite | 100 cells, `izhikevich`, 2 parts for pyramidal and 1 for the rest |
| Cells that inhibit | 25 cells, `izhikevich`, 1 part |
| Wire from cells that excite | `random`, p 0.1, weight 87.8 ± 8.8 pA, delay 1.5 ± 0.75 ms |
| Wire from cells that inhibit | `random`, p 0.1, weight 351.2 ± 35.1 pA, delay 0.8 ± 0.4 ms |
| Wire from a background or stimulator | Reaches every cell, so it has no p. For spikes, weight 87.8 ± 8.8 pA and delay 1.5 ± 0.75 ms. For a steady current or a pulse, weight 1, because the weight multiplies its size, and a delay of one time step |
| Background | 1,000 inputs at 8 Hz each |
| Stimulator | Steady current of 450 pA, from 5 ms, for 100 ms |
| Recorder | Records spikes, from nothing until you connect it |
| Voltage probe | Watches the first cell of one population. It shows as a problem until you connect it |

The weights and delays between cells are the ones already in `pd14`. If the chip has its own defaults, a new item uses those instead. There is no upper limit on the number of cells or parts.

### Drawing a wire

Pointing at a part shows small dots around its edge. Wires start from a dot, or from a pin on a column. Pressing the part itself selects it or moves it, so the two never get mixed up.

There are two ways, and you never have to switch modes. Dragging lets the app choose the path, and clicking lets you choose it. Both work between cells, devices and the pins of whole columns.

**Automatic, by dragging:**

1. Press on a dot or a pin and drag to where the wire should go. The path draws itself as you move.
2. Let go on the target. The finished wire goes around other parts, uses as few bends as it can, and has rounded corners.

**By hand, by clicking:**

1. Click a dot or a pin. A straight line follows the mouse.
2. Click to make a bend, and again for each one after that.
3. Until the next click, the last corner slides along with the mouse, so you can line it up.
4. Click the target to finish. Backspace takes back the last bend, and Escape cancels.

Lines made by hand snap to level or upright. Holding Shift allows any angle.

In both ways, ending on the body lands on the soma, and ending on the stem lands on the dendrite. Ending on a column’s input pin uses the landing places set inside that column. The wire gets its starting values and is selected, ready to edit.

Backgrounds and stimulators can only start a wire. Recorders and probes have no wires in the file, so a line drawn to one simply adds that part to what it records. It is drawn dashed to show that it changes nothing in the network.

### Changing a wire

- **Slide a stretch:** drag any straight piece sideways, and its neighbours stretch to follow.
- **Move a bend:** drag the corner.
- **Add or remove a bend:** double-click the line to add one, or double-click a bend to remove it.
- **Start over:** **Route again** hands the wire back to the app.

The app never undoes your work on a wire. Once you change a path, it is yours, and moving a part only stretches the ends of the wire. Wires you have not touched find a new path when a part they connect to moves, or when something is put in their way. Other wires stay where they are.

Wires that leave the same part share a path, with a dot where they branch. Clicking a shared stretch again picks the next wire on it. Other wires that run side by side keep a small gap.

Wires that arrive at a cell get evenly spaced spots on its outline, in the order they come from. A single wire lands in the middle. A part you move clicks into line with a part it is wired to, unless you hold Shift.

### Selecting

- **Box to the right:** selects what is completely inside, wires included.
- **Box to the left:** selects everything it touches.
- **Crowded places:** hold Ctrl to start a box on top of a wire or a cell.
- **Highlighting:** whatever is not selected fades. A box around two cells leaves only the wires between them lit.

### Panels

The parts list, the settings and the problems box can each be put away under **Panels**. F11 leaves only the drawing. The app remembers what you put away.

### Colours and tidying

- **Wires menu:** colours wires by effect, by layer, by the part they leave, or not at all. By effect is the usual one, with blue for excite and red for inhibit.
- **Your own colours:** right-click a part or a wire and choose **Colour**. A coloured part passes its colour to its dendrites and the wires that leave it. Colours are saved in the layout file, so they never change the network.
- **Show only wires of what is selected:** hides the rest until you turn it off.
- **Tidy up:** puts every part back in a neat place and finds every path again, including the ones you drew. One undo brings your version back.

### What the ends mean

An arrow means it excites, and a dot means it inhibits. The app takes this from the kind of cell the wire starts at, so the two can never disagree. A square on the wire means it has a learning rule.

The design report also drew separate driver and modulator arrows. The file has no such setting, because the effect comes from the weight and where the wire lands. Stage 3 therefore draws both as the same arrow.

### Moving, renaming and copying

- **Moving inside a band** changes only the picture.
- **Moving to another band** changes the layer, so it changes the network. The name stays the same. If a wire can no longer reach where it landed, the Problems list says so. Moving between L2 and L3 while they are split only changes which one its cells are in. Moving out of a split layer drops its separate L2 and L3 settings, and undo brings them back.
- **Renaming** updates every wire, pin, recorder and probe in the file that uses the name. Random draws are tied to names, so a renamed part gets new random values. The app says so when you rename. Other files that use this column are not changed, so renaming a pin can break their wires. The Problems list shows this when you open them.
- **Copying** gives each copy a new name and brings the wires that run between the copied parts. It works on column boxes too, which is how you get more copies of a column in stage 3.
- **Deleting** a part also deletes its wires, and takes it off every pin, recorder and probe that used it. One undo brings everything back.

## Columns as chips

A file that joins columns opens in the same window. Each column is one box, and you wire the boxes together by their pins.

*Diagram: Each column is a box with named pins, wired to other columns and the thalamus (The two-areas example, with area1 selected)*

Thalamus\
New · Open · Checkpoints · Undo · Redo · Fit to window · Show dendrites · two-areas, saved\
two-areas · pd14\
Parts · Pyramidal · Spiny stellate · PV basket · SST · VIP · Any inhibitory · Thalamus · First-order relay · Higher relay · Reticular · Devices · Background · Stimulator · Recorder · Voltage probe\
area1 · pd14 · Top-down in · Lateral in · Sensory in · L2/3 out · L5 out · L6 out\
area2 · pd14 · Top-down in · Lateral in · Sensory in · L2/3 out · L5 out · L6 out\
senses\
relay\_first\
trn\
relay\_higher\
area1 · A copy of pd14 · Cells, n · 500 · Wires on each pin · Top-down in · none · Lateral in · none · Sensory in · 1 · L2/3 out · 1 · L5 out · 1 · L6 out · 2 · Open this column\
Problems: none · Pins with no wires are fine.

- **The box** shows the name of this copy on the left and the column it was made from on the right.
- **Pins** sit on the edges, with inputs on the left and outputs on the right. A filled pin has a wire, and a hollow one is free.
- **Wiring** works as it does between cells: drag for an automatic path, or click to draw it yourself.
- **The thalamus** sits between the columns here, so both can share it.
- **Layers** do not show, because this file has no cells of its own in a layer. Start dragging a cell in, and the bands appear below the thalamus so you can drop it on one. Nothing already there moves.
- **Opening a column:** double-click its box, or press **Open this column**. Its layers open in a new tab.

Changing a column changes every copy of it. In stage 3, the number of cells is the one thing you can set separately for each copy. The file can already hold other differences, as in split-layers, and the app keeps them. Editing them comes in stage 5.

### Pins inside a column

When you open a column itself, its pins show as small tags beside the layers, with inputs on the left and outputs on the right. Draw a line from an input tag to every population it should reach, and from one population to each output tag. A line from an input tag can set where it lands and its own connection chance. Weight and delay belong to the wire outside.

Stage 3 opens files like this one and lets you move, name, wire, copy and delete the boxes. Copying a box gives another copy of the same column, as many times as you like. Turning your own column into a box, and bringing in a different column from a list, is stage 5.

If a box’s file cannot be found, the box still shows with its name, and the Problems list says what is missing. A box that stands for a whole array of columns shows how many it holds, and is edited in stage 6.

## Split layers and dendrites

A layer band has a **Split** button. Pressing it turns L2/3 into an L2 band and an L3 band, and **Join** turns them back.

- **Splitting copies everything.** L2 and L3 each show the same cells, settings and wires as L2/3 had.
- **Splitting alone changes nothing.** The cells are shared out by the ratio you set, and the network stays identical until you edit something.
- **Then edit one side.** Select the cells in L3 and change their model, and L2 keeps the old one.
- **Wires start whole.** One wire to both parts is drawn as one line that forks. **Divide wire** gives each part its own settings, which draws its connections again. A one-to-one wire cannot be divided, so the choice is not offered there.
- **Joining keeps your work.** L2/3 returns as it was, and the L2 and L3 edits wait in the file for the next split. Wires drawn to only one of them turn grey and are paused, and the notes name them.

Any layer can split this way, into two or more sublayers. L2/3 already has its two. For other layers, the first split asks for the names and the ratio, such as L5a and L5b.

While a layer is split, a cell dropped on one sublayer goes only there. When the layer is joined, it becomes part of the whole layer.

Each side can have its own model, settings and wires, but not its own kind of cell, such as turning pyramidal cells in L3 into stellate ones. The file does not allow that, since one population has one kind. To get it, add a new population to L3 and set the share of the old one there to 0.

**Show dendrites** draws each stem at full height, up to L1, with one mark for each part. This works for L2/3 to L6. In the thalamus, or a layer you named yourself, a stem stays inside its own band. Dropping a wire on the stem in the L1 band makes it land on the part of the dendrite in L1. With short stems, it lands on the tip. A cell with one part has no stem, and pyramidal cells always have at least two.

## Inspector

The inspector shows every setting of whatever is selected, with its unit. It is built from the format tables in `colfile`, so a setting added there later shows up here without new code.

- **Where a value comes from:** full-strength text means you set it on this item. Faded text means it comes from the file’s defaults or the built-in ones. **Reset** removes your value and goes back to the faded one.
- **Spreads:** any setting that allows it can switch between one number and a mean, variance and range. The standard deviation is shown beside the variance. Gaussian is the only choice for now.
- **Reset to data:** brings back the published mean and variance, when the file has them.
- **Several parts at once:** selecting more than one shows the settings they share. Different values show as “mixed”, and typing sets them all.
- **Wrong values:** the box turns red and says what is allowed. The value stays, so you can fix it.
- **Counts:** a wire shows about how many synapses it makes, and a population shows its cells. These are for information and never warn about size.
- **Nothing selected:** shows the whole chip, with its `n`, defaults, time step, seed, notes and references.
- **Cells or share:** a population has either a fixed number of cells or a share of the column’s n, and you can switch between them. Only shares grow and shrink when you change n.
- Long text: notes and labels fill the panel and grow as you type. A button above each one opens it in a large window.
- Lists: layers, sublayers and references are forms you fold open, with buttons to add and remove. Only layers with a name or split of their own are listed.

### Your own neuron models

The model box lists `lif`, `izhikevich` and **Your own**. For your own, you type its name and add as many settings as it needs, each a number or a spread. The app saves them as `plugin:name` and does not check them, since only your code knows what they mean.

The method box works the same way: it lists the methods in the file format, so a new one appears once it is added there. `dormand_prince` is in the format but not in the engine, so it is left out of the list. The exact and exponential Euler methods only work with lif, so they are only offered for it.

## Files, undo and mistakes

### Saving and checkpoints

The file is always up to date, and Ctrl+S marks a point you can come back to.

- **Automatic saving:** each change is written to the file about a second after you make it, and again when you close the window. You are never asked whether to save.
- **Checkpoint:** Ctrl+S keeps a full copy of the column as it is now, including where everything sits. A small box lets you type a name. If you leave it empty, the date and time are the name.
- **Going back:** the Checkpoints list shows every one, newest first. You can look at one without changing anything, go back to it, or save it as a new column. A new column goes in the same folder, so any columns it uses are still found.
- **Nothing is lost by going back:** the app first makes a checkpoint of what you have now, so you can always return to it.
- **Tidying up:** you can rename or delete a checkpoint at any time. The app never deletes one itself, and there is no limit on how many you keep.

Checkpoints sit in a folder beside the file, called `name.checkpoints`. If you move the column to another computer, move that folder, the layout file and any columns it uses with it. Moving the whole project folder does all of this.

A checkpoint covers the file you have open. If that file uses other columns as chips, those have their own files and their own checkpoints.

### Everything else

- **Two files:** settings go in `name.col.json` and positions in `name.layout.json`. Moving a box never looks like a change to the science.
- **No positions saved:** the app lays the parts out by layer. This is what happens the first time you open `pd14`.
- **New column:** the app first asks for a name and a folder, because it saves from the first change. The column starts with the usual layers and six empty pins.
- **Undo:** goes back through everything since you opened the file, including past a checkpoint. One drag or one typed value is one step. Undo is forgotten when you close the file, and checkpoints are not.
- **Unfinished work saves:** a column with problems is saved and reopens like any other. Only running it needs a clean list.
- **Broken files:** a file with wrong values opens with its problems listed. If the text itself is broken, the app says which line and leaves the file alone. It also leaves alone a file made for a newer format.
- **Changed outside the app:** if something else changes the open file, automatic saving pauses and the app asks which version to keep. The other one becomes a checkpoint.
- **Crashes:** at most the last second or so of work is lost. The old file stays whole until the new one is completely written.
- **Safety:** opening a file never runs any code, even when it names a model you wrote.

Chips inside a file show as boxes with their pins. Double-clicking one opens its own file in a new tab. You can edit it there, and every copy follows, including the boxes in tabs that are already open. A file is only ever open in one tab, so the app never clashes with itself.

## How it is built

*Diagram: Every edit goes through one document, and everything else redraws from it (How the app is put together)*

Canvas · Bands, symbols and wires · Drag, connect, select\
Inspector · Built from the format tables · Edits any setting\
Problems list · Shows what the checker found · Click to go there\
Document · The open chip, its positions, the undo list and the checkpoints · The only place that changes anything, and it works with no window open\
edits, redraws\
open, check, save\
colfile, from stage 1 · Knows the format, finds problems, reads and saves files\
name.col.json · The network\
name.layout.json · Where things sit on the canvas

| Choice | Decision | Reason |
| --- | --- | --- |
| Window library | PySide6, the official Python version of Qt | One code base for Windows and Linux. [Version 6.12.1](https://pypi.org/pypi/PySide6) supports Python 3.10 to 3.15, so it covers your 3.14 |
| Drawing | Qt’s graphics scene | It handles zooming, dragging and selecting by itself |
| Language | Python only | The heavy work is in the engine, and stage 3 has none |
| Package | `workbench/`, installed beside `colfile` | `colfile` stays free of any window code |
| Edits | One function that sets a value at a place in the file | Undo, redraw and checking then work for every setting, including new ones |
| Wire paths | The layout file gets a list of bends for each wire you shaped by hand | It holds only one point per item today, so this is a small addition to stage 1. Older layout files still open. It also keeps the height of any layer taller than usual. When a layer grows, everything below it moves down in the same step |
| Engine | Not needed to draw | You can draw before installing it |

PySide6 takes about 245 MB on disk. It has its own license, LGPL, and installs as a separate package.

### Large drawings

I timed the two parts most likely to be slow, on one cloud computer with a rough test drawing:

| Drawing | Redraw, zoomed right out | Full check |
| --- | --- | --- |
| `pd14` | Not timed | 1 ms |
| About 1,000 parts and 8,000 to 10,000 wires | 0.03 s | 0.18 s |
| 5,000 parts and 50,000 wires | 0.3 s | Not timed |

These times are from before the app was built. Results has the real ones. The number of cells makes no difference to drawing, since one symbol is a whole population. Checking runs just after you stop typing or dragging, so it never holds up the mouse.

I also timed a rough version of the automatic wire path, on the same computer:

| Parts on the canvas | Typical wire | Slowest of 60 |
| --- | --- | --- |
| 8 | 0.1 ms | Under 1 ms |
| 100 | 0.6 ms | 7 ms |
| 1,000 | 12 ms | 126 ms |

That is quick enough to follow the mouse. The rough version does not yet keep wires apart, which will add some time. In a very large file, the wires you can see get their paths first and the rest follow in the background.

### Files

```text
workbench/
  __main__.py    starts the app, so "python -m workbench file" works
  document.py    the open chip, edits, undo, names, automatic saving
  checkpoints.py keeps, lists and brings back checkpoints
  canvas.py      bands, parts, wires, mouse
  ends.py        where wires meet a part
  symbols.py     one small drawing function per kind of part
  layout.py      places parts that have no position
  route.py       finds a path for a wire
  inspector.py   builds the boxes from the format tables
  window.py      menus, tabs, problems and notes, opening files
  tests/
```

## Requirements

### 1. Drawing

- 1.1 WHEN a part is dropped on a band, the app SHALL add it to that layer with a free name and the starting values above.
- 1.2 WHEN a wire is dropped on a part, the app SHALL add it with the landing place under the mouse.
- 1.3 The app SHALL allow a wire from a part to itself.
- 1.4 WHEN a part moves inside its band, the network file SHALL stay the same.
- 1.5 WHEN a part moves to another band, only its `layer` SHALL change, except that leaving a split layer also removes settings made for its sublayers.
- 1.6 The app SHALL have no limit on parts, wires, layers or cells, and no warning about size.

### 2. Editing

- 2.1 The inspector SHALL show every field the format has for the selected item.
- 2.2 WHEN a field is added to the format tables, it SHALL appear in the inspector with no other change.
- 2.3 WHEN a part is renamed, every use of its name in the file SHALL change with it, in one undo step.
- 2.4 A value from the defaults SHALL look different from one set on the item, and SHALL not be written into the item.
- 2.5 A model named `plugin:` SHALL accept any settings.
- 2.6 WHEN a part is deleted, nothing in the file SHALL still name it, and one undo SHALL bring all of it back.
- 2.7 WHEN a column box is copied, the copy SHALL use the same column file under a new name.

### 3. Split layers

- 3.1 WHEN a layer that already lists its sublayers is split and joined with no other edit, the file SHALL be identical to before. For any other layer, only the new sublayer names and ratio SHALL be added.
- 3.2 WHEN a part of a split layer is edited, only that part SHALL change.
- 3.3 WHEN a layer is joined, edits to its parts SHALL be kept.
- 3.4 WHEN a cell is dropped on one sublayer, all of its cells SHALL be in that sublayer while the layer is split.

### 4. Undo

- 4.1 Every edit SHALL be undoable, with no limit on how many.
- 4.2 Undoing everything SHALL give back the chip and positions as they were opened.

### 5. Files

- 5.1 Opening and saving a file SHALL change no setting, including ones the app cannot edit yet.
- 5.2 A chip with problems SHALL open and save.
- 5.3 WHEN the text of a file is broken, the app SHALL name the line and leave the file alone.
- 5.4 Opening a file SHALL never run code.
- 5.5 Every change SHALL be in the file within 2 seconds, and before the window closes.
- 5.6 WHEN something else changes the open file, the app SHALL stop saving to it until you choose which version to keep.
- 5.7 WHEN Ctrl+S is pressed, the app SHALL keep a checkpoint of the chip, its positions and its wire paths, with a name you can give it.
- 5.8 WHEN you go back to a checkpoint, the app SHALL first keep the current state as a checkpoint.
- 5.9 The app SHALL never delete a checkpoint by itself.
- 5.10 Opening a file without changing it SHALL not write to it.

### 6. Problems

- 6.1 The Problems list SHALL match `colfile check` exactly.
- 6.2 WHEN a problem is clicked, the app SHALL select the item it is about.
- 6.3 The notes SHALL match the notes in colfile show.

### 7. Wire paths

- 7.1 WHEN a wire is dragged from one part or pin to another, the app SHALL draw its path live and keep it when the mouse is let go.
- 7.2 An automatic path SHALL not cross a part when there is a way around.
- 7.3 WHEN a dot or pin is clicked, each further click on empty canvas SHALL add a bend, and a click on a target SHALL finish the wire.
- 7.4 Every stretch and bend of a finished wire SHALL be movable, whichever way it was drawn.
- 7.5 The app SHALL never reroute a wire shaped by hand unless **Route again** is chosen.
- 7.6 WHEN a file is reopened, wires shaped by hand SHALL have the same path as before.
- 7.7 Changing a path SHALL not change the network file.
- 7.8 Pressing on a part away from its dots SHALL select or move it, and never start a wire.
- 7.9 WHEN a layer grows, the parts and hand-shaped wires in the layers below SHALL move with their layers.

### 8. Moving around

- 8.1 Zooming SHALL be smooth and keep the point under the mouse in place.
- 8.2 The view SHALL move by holding the middle button, by sliding two fingers on a trackpad, and by holding the space bar and dragging.
- 8.3 Zooming and moving SHALL work while a wire is being drawn.
- 8.4 The canvas SHALL have no edges to run into.
- 8.5 WHEN a new column opens, every layer and the thalamus strip SHALL fit the height of the window, with readable names.
- 8.6 Adding parts SHALL never change the size of other parts or the zoom.
- 8.7 Parts SHALL be placeable and wires drawable at any zoom.
- 8.8 One click SHALL switch between light and dark, and the choice SHALL stay after a restart even if the computer uses the other one.

## Tests

All of these run on Windows and Linux on GitHub, with no screen attached.

| Test | Passes when |
| --- | --- |
| Draw `pair` | Simulated mouse and keyboard build it with the same names and settings, and the flattened network is the same as the original. pair has no input and never fires alone, so both then get the same steady current, and every spike must match |
| Open and save | All four example files keep every setting |
| Saving and checkpoints | The app is stopped without warning after random edits, and the file still opens with all but the last moment of work. Going back to a checkpoint gives exactly what was there, and going forward again does too |
| Random edits | Thousands of random edits, then undoing all of them, give back the original |
| Split and join | The file is identical afterwards for L2/3. For other layers, only the new names and ratio are added |
| Every field | Each field in the format tables has a box, and setting it changes only that field |
| Broken examples | Each file in `examples/broken/` opens or is refused with the right code |
| Rename | After renaming, copying or deleting, no name in the file is left pointing at nothing |
| Wire paths | Thousands of automatic wires on random drawings cross no part when a way around exists, and hand-shaped wires survive saving and moving parts |
| Zoom | The point under the mouse stays put, including while a wire is being drawn |
| Pictures | `pair`, `pd14`, `two-areas` and `split-layers` are drawn to images, and I look at each one |

You then try it by hand on your laptop, since tests cannot tell whether it feels right.

## Results

137 tests cover the app, and all of them pass on Windows and Linux with Python 3.11 and 3.14. They drive the real window with a simulated mouse and keyboard, with no screen. Rowan first tried it by hand on Dec 27. That led to the shared paths, colours, Tidy up, larger text boxes, and layers that shrink back.

| Check | Result |
| --- | --- |
| Draw `pair` with the mouse | The flattened network is the same as the original apart from the source label on the weight, and every spike matches |
| Random edits | 2,000 edits across the four examples, all undone and redone |
| Automatic wires | 3,000 on random drawings, none through a part |
| Stopped without warning while saving | 6 times, and the file always opened |
| Random clicking and dragging | Hundreds of sessions of 150 actions each |

The random tests found bugs that the planned ones missed, such as pasting a split cell into a file whose layer is not split. Those are fixed.

One large drawing, with 1,001 parts and 6,875 wires, on one cloud computer:

| Step | Time |
| --- | --- |
| Open | 0.3 s |
| Draw everything | 0.1 s |
| Add one more part | 0.2 s |
| Find a tidy path for every wire, in the background | 15 s |

Until its path is found, a wire shows as a straight line, and the window keeps working.

**Added while building:** selecting a part lights up its wires and fades the rest, because `pd14` is hard to follow without it.

## Tasks

1. The document: open, edit, undo, rename and save, with no window. *Requirements 2.3, 4 and 5*
2. Symbols, bands, automatic layout, and smooth zooming and moving, so all four examples can be looked at. Requirement 8
3. Selecting, moving and placing parts. *Requirement 1*
4. Drawing wires both ways, changing their paths, and choosing where they land. Requirement 7
5. The inspector and the Problems list. *Requirements 2 and 6*
6. Splitting and joining layers, and **Show dendrites**. *Requirement 3*
7. Copy and paste, tabs for chips, wiring their pins, and the pin tags inside a column.
8. The Checkpoints list, files changed by something else, and the install steps.
9. All tests on both systems, then the pictures.

You can look at an early version after task 2 and start drawing after task 5.

## Sources

- [PySide6 on PyPI](https://pypi.org/pypi/PySide6): version, Python versions, systems and license
- [Stage 1 spec](https://claude.ai/artifact/R6nsW69pckbAdyVhhmo1bF), [stage 2 spec](https://claude.ai/artifact/NVxJp3RLdeeXLN5HJ219Zv) and the [design report](https://claude.ai/artifact/A3BS19TmJuvAMttVFThhvk)

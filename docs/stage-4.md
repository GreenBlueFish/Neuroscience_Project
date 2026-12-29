# Column workbench: stage 4, the live view

Dec 27, 2026 · @Rowan

Stage 4 makes the columns you draw run. You press Run, watch the groups light up, and open any group to see its single cells spike.

## What you decided

| Topic | Decision |
| --- | --- |
| Lighting up | A group glows by the share of its cells that just fired |
| Seeing single cells | Open a group and see one dot per cell, with one cell’s connections at a time |
| 3D view | No |
| Changing something during a run | Values change right away. Anything that needs a new network starts the run over |
| Speed | You choose it compared with real life. It starts 100 times slower |
| Going back | Drag back to any moment of the run, and carry on from there |
| Pulse | 4 quick spikes at first, and every part of it can be changed |
| Calm small columns | Off at first, with a short note on what it does and a clear sign of whether it is on |
| Settings you rarely need | In a Run settings window, out of sight until you look for it |
| Saving | Every setting is saved with the drawing and in its checkpoints |
| Dots for cells | In a grid |
| Exporting | Spikes can be saved to a file, for analysis tools of your own |

Small columns fire far too much on their own, which is why the calm switch exists. See Small columns.

## Scope

Stage 4 is for watching a network run. The engine from stage 2 does the simulating, and this stage connects it to the canvas from stage 3.

| In stage 4 | Not in stage 4 |
| --- | --- |
| Run, pause, step, speed and start over | Long runs without the window, a later update |
| Groups that glow, and columns as boxes that glow by layer | Wires that light up as spikes travel |
| A chart of spikes, and firing rates | Reports and comparing two runs, stage 7 |
| Exporting spikes and voltages to a file | Analyzing them inside the app |
| Voltage traces from probes | Reading or writing Python on the screen, stage 5 |
| Single cells and the connections of one cell | Real positions for cells, and wiring that depends on distance |
| Sending a pulse into any group | Pictures or other data as input, stage 5 onwards |
| First-order and higher thalamus, as drawn | Learning while running, stage 7 |
| A switch that calms small columns | Switching a part off with one click, a later stage |

**Done means:** with the calm switch on, you send a pulse into the thalamus of `two-areas` and see it reach L4 first, then L2/3 and L5. This is checked over 20 pulses, because a single pulse sometimes dies out.

## The screen

*Diagram: A pulse has reached L4 and is starting to light up L2/3 (The window while a column runs, with made-up activity)*

The canvas stays where it is, and three things join it:

- **Run bar:** a second row under the toolbar.
- **Spikes:** a chart under the drawing. It shares its place with the problems list, as two tabs.
- **Cells:** a panel beside the canvas that shows the group you opened. It shares its place with the settings.

Spikes and Cells join the **Panels** menu, so F11 leaves only the drawing and the buttons at the top.

## Running

| Button | What it does | Key |
| --- | --- | --- |
| Run or Pause | Plays at the chosen speed, or stops between two steps | Space, tapped |
| Step | One time step, usually 0.1 ms | Right arrow |
| Step 1 ms | As many steps as fit in 1 ms, or in any time you choose | Shift and right arrow |
| Start over | Back to 0 ms, with the same random numbers | Home |
| Send pulse | Makes the selected group fire | P |

Holding Space and dragging still moves the canvas, as in stage 3. None of these keys do anything while you are typing in a box.

- **Speed:** compared with real life, starting at 100 times slower. At that speed, 10 ms of the network take one second. Drag the slider, or click the number and type your own, such as 1,000 times slower or real life. The far end is **As fast as possible**, which can be faster than life for a small network.
- **Your own step:** the small arrow beside Step 1 ms lets you type another time. The button then says so, such as Step 5 ms. It cannot be shorter than one time step.
- **Building first:** the engine picks every connection before the first step. That takes 0.1 s for 5,000 cells and about 50 s for full-size pd14. The window keeps working meanwhile, and you can cancel. If the network cannot fit in memory, Run says how much it needs.
- **Same seed, same run:** starting over gives exactly the same spikes, until you change something.
- **Problems:** a drawing with problems does not run. The first problem is shown instead.
- **Your own neuron models:** choose your folder once under More → Models folder. Each model is a Python class, written as the engine’s README shows. If a column needs a model that is not there, Run says which one.
- **Several tabs:** each drawing has one run, which covers every column in it. Looking inside one of its columns is another view of the same run, so nothing pauses and all the columns keep going together. Only switching to a different drawing pauses the one you leave. Closing a drawing ends its run.

### Changing things during a run

| Change | What happens |
| --- | --- |
| Neuron settings, dendrite settings, weights and delays between cells, background rate and weight, stimulator size and weight | Used from the next step on |
| Everything else that changes the spikes: number of cells, chance of connecting, synapse shape, where a wire lands, neuron model, parts per cell, method, start voltage, seed, step size, stimulator timing, delays from a device, the calm switch, and adding or removing anything except a probe or a recorder | The run starts over |
| Names, colours, positions, wire paths, notes, probes, recorders, speed, and everything in Run settings | Nothing, the run goes on |

- **Settings with a spread:** each cell keeps its own place in the spread. A cell that was a little above the old mean ends up a little above the new one.
- **Starting over by itself:** if building took under a second, the run restarts right away. Otherwise it pauses, and the new network is built when you next press Run.
- **Undo:** works as always, and the undone value goes to the running network too.

### Sending a pulse

Select a group and press **Send pulse**. The small arrow beside the button opens its settings:

| Setting | Starts at |
| --- | --- |
| Spikes per cell | 4 |
| Time between them | 3 ms |
| Share of the cells that take part | 100% |
| Which group | The selected one, or one you pin so you need not select it each time |

A chosen cell fires even when other cells are holding it back, unless it is still resting after its last spike. These settings are saved with the drawing. For input that repeats in every run, add a stimulator.

### Run settings

**More → Run settings** opens a window with everything you rarely need. Nothing on the main screen changes when you never open it.

| Setting | Starts at | What it does |
| --- | --- | --- |
| Fully bright at | 20% of cells | The share of cells that must fire for full brightness |
| Fade | 5 ms | How long a spike keeps a group lit, in network time |
| Brightness curve | Square root | Square root keeps quiet groups visible. Straight shows true proportions |
| Rates averaged over | 10 ms | For the firing rate lines |
| Save the network | On | Turn it off for long runs, such as machine learning |
| Save every | 10 ms | Shorter makes going back quicker, but the same number of saves then covers less time |
| Keep the last | 100 saves | How many are kept before the oldest is dropped |
| Spikes to keep with saving off | Last 1,000 ms | Older spikes are dropped, so a long run does not fill the memory. It can be 0. The app then still holds the few ms it needs for the glow |
| Run without drawing | Off | Skips the glow, dots and charts, and runs as fast as possible. The run bar still shows the time. Pausing draws the current moment |

Each has a button to go back to its starting value. The window also shows how much memory the saves will take at the current size, as a fact and not a warning.

All of these belong to the open file, and so do the speed, the step time and the pulse. **Use for new drawings** copies them to every drawing you make from then on. Existing files keep their own.

### What is saved where

| What | Saved in |
| --- | --- |
| Anything that changes the spikes: calm switch, full size, seed, time step, and every setting of cells and wires | The network file, `name.col.json` |
| How you watch it: speed, step time, pulse, and everything in Run settings | The layout file, `name.layout.json` |
| Both of these | Every checkpoint |
| The run list: the drawing as the run began, then the pulses you sent and the changes you made, with their times | The layout file for the latest run, and every checkpoint |

So opening a file, or going back to a checkpoint, brings back all its settings. The app itself remembers which panels are open, as in stage 3. The spikes of a run are not saved in these files, because they can be made again. To keep them, export them.

### Repeating a run

The app keeps a list of every pulse you send and every value you change while a network runs, with the time of each. **More → Repeat this run** starts over from the drawing as it was when that run began, and does the same things at the same times. You get exactly the same spikes, as long as the engine is the same version.

- **From a checkpoint:** go back to it, then choose Repeat this run.
- **After going back in time:** whatever came after that moment leaves the list too, as it is no longer part of the run. If the drawing’s values have changed since that moment, the list gets those changes at that moment.
- **Your drawing:** repeating sets it back to the start of the run. One undo brings your version back.
- **Start over is different:** it uses the drawing as it is now, with no pulses and no changes along the way.
- **While it repeats:** the drawing changes along with it, as it did the first time. If you send a pulse or change something yourself, the rest of the list is dropped and the run carries on from there as a new one.
- **A new list:** begins every time a run starts over. Make a checkpoint first if you want to keep the old one.

### Exporting spikes

**More → Export spikes** writes the spikes of the current run to a file, for a program of your own to read. The run pauses while it writes.

| Choice | Starts at |
| --- | --- |
| Kind of file | NumPy, `name.spikes.npz`, or a table, `name.spikes.csv` |
| Groups | All of them, or only the selected ones |
| Time | Everything that is kept, or a part you type |
| Voltages from probes | Off. When on, they go in a second file |

- **NumPy:** small and quick to read in Python. Its arrays are time\_ms, group and cell, with one entry per spike, then names and sizes of the groups, step\_ms, seed, and calm for each group.
- **Table:** one line per spike with `time_ms`, `group` and `cell`, for Excel, MATLAB or anything else. One second of full-size pd14 is about 255,000 spikes, or 5 MB.
- **Names:** the same as on the canvas. A group inside a box has the box in front, such as `area1/L4.exc`. Cells count from 0.
- **With saving off:** only the last part of the run is there to export. The window says from which moment, so raise the amount to keep before a run you want to export whole.

Reading the NumPy file:

```python
import numpy as np

data = np.load("my-column.spikes.npz")
l4 = data["group"] == list(data["names"]).index("L4.exc")
print(data["time_ms"][l4], data["cell"][l4])
```

## Small columns

A small copy of a large column goes wild unless something makes up for the missing cells. Each cell in full-size pd14 gets thousands of inputs. Shrink the column and it gets far fewer, so the balance between excitation and inhibition is lost while the background stays just as strong.

I ran pd14 at 2,000 cells for half a second, once with each setting, and left out the first 100 ms. The full-size figures are from stage 2. Rates are spikes per second per cell:

| Group | Full size, 77,169 cells | 2,000 cells, calm switch off | 2,000 cells, calm switch on |
| --- | --- | --- | --- |
| L23.exc | 1.1 | 35 | 7.7 |
| L4.exc | 4.5 | 78 | 4.7 |
| L5.exc | 7.6 | 87 | 18.5 |
| L6.exc | 1.1 | 104 | 1.5 |

Without the switch every group would glow all the time and a pulse would be invisible.

### The switch

**Calm small columns** is a switch in the run bar. When it is on, each cell gets as many inputs as it would in the full-size column, by connecting to the same cells more than once.

- **Full size:** the settings of a column hold the number of cells to copy, such as 77,169 for pd14. Without that number the switch does nothing.
- **One or all:** the switch in the run bar covers every column in the drawing. Each column also has its own in its settings.
- **Flipping it:** the run starts over with the same seed, so you can compare calm and wild directly.
- **Always visible:** the run bar says **Calm on** in colour or **Calm off** in grey, and never hides it. A column drawn as a box shows the same sign when it is calmed. If only some columns are calmed, the run bar says so. Nothing pops up.

### The note

A small **?** beside the switch, and pointing at the switch itself, show this note:

> ℹ️ Calm stops a small column from firing too much, by connecting the same few cells many times. That also makes cells fire together more than they should. For results you can trust, leave it off and use a larger column.

### What it gets wrong

A calmed column is good for watching pulses and trying ideas. It is not a faithful small copy, so use a larger column for any result you want to trust.

- **Too few different cells:** each cell in full-size pd14 has about 3,900 inputs. With 2,000 cells, that means about 2 connections per pair on average, and more for some pairs.
- **Firing together:** one cell’s spikes then count several times over, so the column fires in bursts together more than it should.
- **One connection per pair would not fix this:** a cell could get at most about 2,000 inputs, and making each one stronger gives a few cells the same large say.

A few double connections are normal. The published pd14 column allows them too, but at full size they are rare.

### Details

- **How close it gets:** much closer than without it, but still off. At 2,000 cells L4 and L6 come close, while L2/3 fires about 7 times too much and L5 about 2.5 times. More cells help: at 8,000, L23.exc is at 2.4 and L5.exc at 7.7.
- **What it costs:** more connections. Building 2,000 cells takes about 1 s instead of almost nothing, and the connections take about 120 MB.
- **On or off:** it is off everywhere until you turn it on, including in `two-areas`, whose columns grow from 500 to 2,000 cells. Its first-order thalamus grows from 50 to 902 cells, the number in the published model, because 50 cannot wake L4. `two-areas` and `pd14` get their full size filled in, so the switch works right away. At full size it changes nothing.
- **What it multiplies:** connections from the cells of a calmed column, including those to other columns and the thalamus. Background, stimulators and connections from the thalamus keep their own numbers.
- **Other wiring rules:** pd14 uses random\_multi, which can connect a pair as often as needed. The rule random allows one connection per pair, so it stops when every cell connects to every other, and the settings show how many inputs each cell really gets. The remaining rules stay as they are.

## Groups that light up

The brighter a group, the larger the share of its cells that just fired. A share works for any size, while a light that is only on or off would never go dark in a group of 21,915 cells.

- **Fading:** a spike counts fully when it happens and fades over about 5 ms of network time. At the starting speed, that is half a second for you.
- **Brightness:** quiet groups stay visible, because brightness follows the square root of the share. By default a group is fully bright when 20% of its cells have just fired.
- **Your own scale:** the 20%, the 5 ms and the curve can all be changed in Run settings.
- **At high speed:** every spike since the last picture counts, so a short burst is never skipped.
- **Pointing at a group:** shows its firing rate and the share that just fired.
- **Selecting during a run:** does not fade the other groups, as it does while you draw, so everything can still be seen glowing.

| Share that just fired | Brightness | Typical of |
| --- | --- | --- |
| 0.5% | 16% | A quiet L2/3 |
| 2% | 32% | L4 at its usual rate |
| 10% | 71% | A pulse arriving |
| 20% or more | 100% | A strong burst |

**Columns shown as boxes** get a small light for each layer, so you can follow a pulse from one column to the next. Double-click a box during a run to look inside that copy. There you can watch, open Cells, send a pulse and add a probe. The probe goes into the drawing that holds the box. Changing the column itself still happens in its own file.

## Spikes and voltages

### The spike chart

Every spike is a dot. Time runs from left to right, and each group has its own band, in the order of the layers. Columns drawn as boxes follow one another.

- **What it shows:** everything, whatever is selected: every group, or only those a recorder points at, and every probe. The names of what you select on the canvas turn blue.
- **Which cells:** each band has a row for every cell. When a group has more cells than the band has pixels, several cells share a row and a darker dot means more spikes.
- **Rates:** a switch turns the dots into a line of spikes per second for each group, averaged over 10 ms. You can change the 10 ms.
- **Many rows:** a row never gets too thin to read. When they do not fit, the chart scrolls, with its bar or with the wheel over the names.
- **Zooming:** the wheel zooms in time, just as on the canvas. The chart follows the present until you move it yourself.
- **Clicking a spike:** opens that group in Cells, at that moment, with the cell ringed.
- **Windows of their own:** **New window** opens what is selected, or everything if nothing is. Right-click a row to open just that one. A window shows only what was picked for it, and a new probe never appears there by itself. Right-click in it to add a group, a probe or a whole column, or to take them out. Each has its own zoom, and all follow the same run.

### Voltages

A probe on the canvas adds a voltage line under the spike chart, with one line for each part of the cell. The soma is the thickest.

- **Without a probe:** ring a cell in Cells and choose **Add a probe here**. Adding a probe does not start the run over, because it only listens. Its line begins at that moment.
- **Names:** double-click the name of a probe in a chart, or use Name in the settings, to call it anything you like. The name is part of the drawing and not of the network, so the recording goes on. Python still uses the name in the column file.
- **Quicker:** double-click a cell in Cells to put a probe on it.
- **Where it is:** the cell is named under the name of the probe, and has a square around it in Cells. Click a probe in the chart, or double-click it on the canvas, to go to its cell.
- **How long:** probes last until you close the drawing. They are not saved in the column file, so a drawing opens without them and other drawings that use the column never see them. A checkpoint keeps them.
- **Deleting:** right-click the row of a probe in any chart and choose **Delete this probe**. The run goes on, and Ctrl+Z brings the probe back, recording from then on.
- **Spikes in the line:** the engine records the voltage just after a spike, which is the reset value. A short upright mark is drawn at each spike so you can see it.
- **Recorders:** a recorder on the canvas picks which groups the chart at the bottom shows.

## Single cells

Select a group and open **Cells**, or double-click the group. You see one dot for each cell, and a dot flashes when its cell fires. This works before the first Run too, so you can check what you built.

- **Where the dots sit:** in a grid, in the order of their numbers, row by row. The file says nothing about where a cell is inside its layer, so their places mean nothing. The panel says so in one line.
- **Large groups:** the dots get smaller as there are more of them. Zoom in with the wheel to see single cells again.
- **Two groups at once:** Shift and double-click a second group to put it beside the first.

### One cell’s connections

Click a dot to ring that cell. Lines run to the cells it connects to, and a switch shows the cells that connect to it instead.

- **Inside the open groups:** a line to each partner.
- **Everywhere else:** the wires on the canvas light up, with the number of partners in each group.
- **Strength:** a thicker line is a stronger connection. Pointing at one shows its weight and delay.
- **Double connections:** two cells can be connected more than once. That is one line, with the number on it.
- **The cell itself:** its settings, voltage and last spikes are listed under the dots. You can change this one cell while it runs. That change is not part of the drawing, and the app says so, but the run list has it, so repeating the run includes it. While you look back in time, the voltage shows only if a probe recorded it.

All the connections of a whole group are never drawn together. In full-size pd14 there are about 300 million, which would be a solid block of colour.

## Going back in time

Drag the marker under the spike chart to any moment whose spikes are kept. With saving on, that is the whole run. The groups and the dots show what they did then.

- **Looking:** changes nothing. Let go and drag to the end to return to the present.
- **Carrying on from there:** press Run or Step while you are back in time. The network returns to that moment, and what came after it is replaced.
- **Your drawing stays as it is:** going back in time never undoes an edit. The network carries on with the values you have now, so you can go back to just before a pulse, change a weight, and see what differs.
- **Pulses:** one sent after that moment is gone, so you can send it again or not.

### What it costs

The engine saves the whole network every 10 ms and keeps the last 100 saves, which is one second. Older moments still work, but the engine has to replay from the start to carry on from one. You can change both numbers in Run settings, or turn saving off.

| Kept for one second of network time | 2,000 cells | Full-size pd14 |
| --- | --- | --- |
| Saved states, with one-part cells | about 5 MB | about 180 MB |
| Spikes | about 1 MB | about 2 MB |

Cells with dendrites need more, as each part has a voltage of its own. With saving on, spikes and probe voltages are kept for the whole run.

**With saving off,** the run keeps only its starting state and does not stop to make saves. Only the last 1,000 ms of spikes and probe voltages are kept, or as much as you choose in Run settings. You can drag back and look within that part. Carrying on from an earlier moment replays from the start, so it takes as long as the run took.

## How it is built

*Diagram: The runner keeps the engine busy, so the window never waits (How a run reaches the screen)*

Run bar · Run, pause, step, speed, · pulse, and the time marker\
Canvas, Spikes and Cells · Draw what the runner hands · them, up to 60 times a second\
Document, from stage 3 · The drawing and every edit, · with undo\
Runner · Works beside the window. Builds the · network, keeps the speed, and passes · changes on between two steps\
Engine, from stage 2 · Every step, spike and saved state. · Knows nothing about the window\
what to do\
new spikes\
the time\
changes\
steps to take\
spikes and voltages

In words:

1. The run bar tells the runner what to do, and the document tells it what changed.
2. The runner works beside the window. It asks the engine for steps and passes changes on between two steps.
3. The engine hands back spikes and voltages.
4. The runner passes those on to the canvas, Spikes and Cells, which draw them.

| Choice | Decision | Reason |
| --- | --- | --- |
| Where the engine runs | On its own thread, beside the window | A slow network makes the run slow, never the window |
| What the glow and dots draw from | The list of spikes | Any moment can be drawn again from them |
| Drawing the dots | As one picture, not as thousands of shapes | I timed 21,915 dots: 2.5 ms as one picture, against 70 ms as shapes |
| Installing the engine | Only needed to run | You can still draw without it, and Run explains what to install |
| Neuron models written in Python | Read from one folder you choose, never from the folder of a file you open | Opening someone else’s column must never run their code. These models can also make the window stutter, because Python runs one thing at a time |

### Additions to earlier stages

- **Engine:** the spikes since a given step, the connections of one cell in either direction, probes added during a run, new values for a setting with a spread, running with saving off, dropping old spikes, making chosen cells fire at once, and building that leaves the window free and can be cancelled. This becomes engine 0.2.0, with a new download.
- **File format:** the layout file gets the settings for watching and the run list, and a column or a box gets two new fields, its full size and **Calm small columns**. Older files still open and run as before.
- **Going faster later:** the runner only asks the engine for steps. The long-run update can use the same engine without a window.

### New files

```text
workbench/
  runner.py      the thread, speed, changes and going back
  activity.py    from spikes to brightness, with no window code
  spikes.py      the chart, rates and voltages
  cells.py       one dot per cell, and its connections
  export.py      spikes and voltages to a file
```

## Requirements

### 1. Running

- 1.1 WHEN the user presses Run, the app SHALL build the network if needed and play it at the chosen speed.
- 1.2 The app SHALL give exactly the spikes that the engine gives without a window, at any speed.
- 1.3 WHEN the user pauses, the network SHALL stop between two steps.
- 1.4 WHILE a network is being built or run, the window SHALL keep answering, and building SHALL be possible to cancel.
- 1.5 IF the drawing has a problem, THEN the app SHALL NOT run it and SHALL show the first problem.
- 1.6 IF a computer cannot keep up with the chosen speed, THEN the app SHALL run slower and show the real speed.
- 1.7 The app SHALL NOT limit or warn about the size of a network.
- 1.8 The user SHALL be able to set any speed compared with real life, by slider or by typing.
- 1.9 The user SHALL be able to set the time of the longer step to any whole number of time steps.
- 1.10 WHILE Run without drawing is on, the app SHALL draw only the time, and the spikes SHALL be the same as with drawing.
- 1.11 The app SHALL load neuron models only from the folder the user chose. IF a model is missing, THEN it SHALL NOT run and SHALL name the model.
- 1.12 WHEN the user switches to a different drawing, the run they leave SHALL pause and be kept. WHEN they look inside a column of the same drawing, the run SHALL go on.

### 2. Changes during a run

- 2.1 WHEN a value from the first row of the change table changes, the network SHALL use it from the next step on.
- 2.2 WHEN a setting with a spread changes, each cell SHALL get the value it would have had in a fresh run with that setting.
- 2.3 WHEN anything from the second row changes, the run SHALL start over at 0 ms.
- 2.4 WHEN only something from the third row changes, the run SHALL go on.
- 2.5 WHEN a pulse is sent, the chosen share of the group’s cells SHALL fire the chosen number of times, except where a cell is still resting after a spike.

### 3. Groups that light up

- 3.1 The brightness of a group SHALL follow the share of its cells that just fired, by the rule in this spec.
- 3.2 WHILE drawing is on, every spike SHALL count in at least one picture.
- 3.3 A column shown as a box SHALL show each of its layers.
- 3.4 WHEN the user opens a box during a run, the app SHALL show that copy and SHALL NOT let it be edited there.
- 3.5 WHEN the brightness, fade or curve is changed, the canvas SHALL follow at once, without starting over.

### 4. Spikes and voltages

- 4.1 The chart SHALL show every spike of the groups it covers.
- 4.2 The chart at the bottom SHALL show every group and every probe, whatever is selected. A chart in a window of its own SHALL show only what was picked for it, also WHEN a probe is added.
- 4.2a WHEN a probe is given another name, its recording SHALL go on.
- 4.3 WHEN a probe is added during a run, the run SHALL go on unchanged.
- 4.4 A probe SHALL show the voltage of every part of its cell.

### 5. Single cells

- 5.1 Cells SHALL show one dot for each cell of a group of any size.
- 5.2 WHEN a cell is ringed, the app SHALL show all of its connections in the chosen direction, with weight and delay.
- 5.3 Cells SHALL work before the first run.
- 5.4 The app SHALL say that the places of the dots have no meaning.

### 6. Going back in time

- 6.1 WHEN the marker is dragged, the groups and dots SHALL show the spikes of that moment.
- 6.2 WHEN the user runs from an earlier moment, and no value was changed and no pulse was sent since then, the spikes SHALL be the same as before.
- 6.3 Going back SHALL NOT change the drawing.
- 6.4 WHEN the user runs from an earlier moment, the network SHALL use the values the drawing has now.
- 6.5 The user SHALL be able to change how often the network is saved and how many saves are kept, and to turn saving off.
- 6.6 Changing how saves are made SHALL NOT change any spike.
- 6.7 WHILE saving is off, the app SHALL keep only the spikes of the last part of the run, as long as the user chose.

### 7. Small columns

- 7.1 WHERE **Calm small columns** is on and a full size is given, each cell SHALL get on average as many inputs from that column as at its full size.
- 7.2 WHERE it is off, a file SHALL give exactly the same spikes as before stage 4.
- 7.3 IF a wiring rule cannot give that many inputs, THEN the settings SHALL show how many each cell gets.
- 7.4 WHEN the switch is flipped, the run SHALL start over with the same seed.
- 7.5 The run bar SHALL always show whether the switch is on or off, and a calmed box SHALL show it too.
- 7.6 The switch SHALL be off in a new column and in every example.
- 7.7 Pointing at the switch SHALL show the note in this spec.

### 8. Saving settings and repeating runs

- 8.1 The app SHALL save every setting in this spec in the file named in “What is saved where”.
- 8.2 WHEN a file is opened or a checkpoint is brought back, every one of its settings SHALL come back.
- 8.3 A file without these settings SHALL open with the starting values.
- 8.4 Settings SHALL belong to the file they were set in. WHEN the user chooses Use for new drawings, new files SHALL start with them.
- 8.5 The app SHALL record every pulse and every change of a value during a run, with its time.
- 8.6 WHEN a run is repeated, also after reopening the file or from a checkpoint, the spikes SHALL be exactly the same.

### 9. Exporting spikes

- 9.1 WHEN the user exports, the file SHALL hold every kept spike of the chosen groups and time, and no others.
- 9.2 Both kinds of file SHALL hold the same spikes.
- 9.3 IF spikes from the chosen time were dropped, THEN the app SHALL say from which moment they are kept before it writes.
- 9.4 Exporting SHALL NOT change the run.

## Tests

All of these run on Windows and Linux on GitHub, with no screen attached.

| Test | Passes when |
| --- | --- |
| Same spikes | All four example files give the same spikes in the app as in the engine alone, at three speeds and with pauses in between. pd14 runs at 2,000 cells here, since full size is too heavy for GitHub, and pair gets a steady push, since it has no input of its own |
| Changes | Changing each allowed value during a run gives the same spikes as making the same change in the engine by hand |
| Starting over | Each change that should start the run over does, and no other change does |
| Going back | Random jumps back and forth, then running again, give the same spikes as one straight run |
| Glow | Known spikes give the brightness worked out by hand, and no spike is missed at high speed |
| One cell’s connections | They match the engine’s full list, in both directions |
| Small columns | At 2,000 cells, the average number of inputs per cell is within 1% of full size with the switch on. With it off, older files give the same spikes as before |
| Repeating a run | Runs with random pulses, changes and jumps back in time give the same spikes when repeated, also after closing and reopening the file |
| Saving settings | Every setting is changed, saved, reopened and brought back from a checkpoint with the same value |
| Saving the network | Runs with saving often, rarely and off, and with and without drawing, give the same spikes, and going back works in all of them |
| Exporting | Both kinds of file, read back, match the engine’s own spikes exactly, for all groups, for some, and with old spikes dropped |
| A pulse through the layers | Averaged over 20 pulses, sent once its own stimulator is done, into the thalamus of `two-areas`, L4 fires first, then L2/3 and L5, each clearly above its usual rate |
| Window keeps answering | It redraws at least 20 times a second while pd14 with 20,000 cells is built and run. I check full size separately, because it needs 6.2 GB of memory |
| Random clicking | Random clicks, edits, runs and jumps in time never cause an error |
| Pictures | A run of each example, at the same sizes, is drawn to images, and I look at each one |

**Why the pulse test averages.** I sent pulses into a 2,000-cell pd14 with a small thalamus, from 16 different starts. I call a pulse through when at least 30% of the cells in each of L4, L2/3 and L5 fire. One spike per thalamus cell got through in 4 of 16. Four quick spikes got through in 10 of 16. When it did, half of L4’s spikes had come by 3.6 ms after the pulse started, L2/3’s by 4.6 ms and L5’s by 5.7 ms. In two-areas itself, with 902 thalamus cells, four quick spikes got through in 12 of 20. With its present 50 thalamus cells, none of 12 did.

So you will sometimes send a pulse and see it die out. That is how this network behaves, not a fault in the app. The likely reason is that a pulse landing just after a burst finds the inhibition still strong.

`two-areas` also has a stimulator of its own, which drives the thalamus from 100 to 150 ms. At the starting speed, you will see the thalamus light up 10 seconds into the run without sending anything.

## Tasks

1. The engine additions, then the switch **Calm small columns**, and check both against stage 2’s tests. *Requirement 7*
2. The runner: build, run, pause, step, speed, start over, saving settings and your models folder, with no window. *Requirements 1 and 8*
3. Changes during a run, pulses, and repeating a run. *Requirements 2 and 8*
4. The run bar, the Run settings window, the calm sign, its note, and the glow, for groups and for boxes. *Requirements 3 and 7*
5. The spike chart, rates, voltages and exporting. *Requirements 4 and 9*
6. Going back in time. *Requirement 6*
7. Cells and the connections of one cell. *Requirement 5*
8. Watching inside a box, and the new versions of `pd14` and `two-areas`.
9. All tests on both systems, then the pictures.

You can watch groups glow after task 4 and open single cells after task 7.

**What you will need to do:** publish engine 0.2.0 and install it, about 3 minutes. The commands are the same as last time with the new version number, and I give them to you ready to paste. You need this before you can run anything, so I will ask as soon as the engine is ready. I put everything else on your laptop.

## Your answers

Every question is settled, as of Dec 27, and all of it is worked into the spec above. Building starts when you say so.

| Question | Your answer |
| --- | --- |
| Calm switch at the start | Off |
| Reminders about it | None, only a sign that is always visible |
| A pulse | 4 quick spikes, and you can change it |
| Starting speed | 100 times slower than life |
| Spikes with saving off | Keep only the last part of the run |
| Skipping the drawing for machine learning | Yes, as a setting in Run settings and not a button |
| Remembering pulses and changes | Yes, with Repeat this run |
| Where settings belong | To each file, with a button to use them for new drawings |
| Exporting spikes | Yes, for analysis tools of your own |

## Sources

- [Potjans and Diesmann 2014](https://pmc.ncbi.nlm.nih.gov/articles/PMC3920768): the pd14 column. The full-size rates come from the engine’s run in the [stage 2 spec](https://claude.ai/artifact/NVxJp3RLdeeXLN5HJ219Zv)
- [Stage 3 spec](https://claude.ai/artifact/SAcFEKcGpM3KCNm375EQgs) and the [design report](https://claude.ai/artifact/A3BS19TmJuvAMttVFThhvk)
- The small-column, pulse and drawing figures are my own runs on Dec 27, 2026

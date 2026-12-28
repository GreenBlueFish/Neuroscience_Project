# Column workbench: stage 4, the live view

Dec 27, 2026 · @Rowan

Stage 4 makes the columns you draw run. You press Run, watch the groups light up, and open any group to see its single cells spike.

## What you decided

| Topic | Decision |
| --- | --- |
| Lighting up | A group glows by the share of its cells that just fired |
| Seeing single cells | Open a group and see one dot per cell, with one cell’s connections at a time |
| 3D view | No |
| Changing something during a run | Values change right away. Adding or removing parts starts the run over |
| Speed | Slow motion at first, with a slider up to full speed |
| Going back | Drag back to any moment of the run, and carry on from there |

One thing in this spec is new to you: small columns fire far too much, so there is a switch that calms them. See Small columns.

## Scope

Stage 4 is for watching a network run. The engine from stage 2 does the simulating, and this stage connects it to the canvas from stage 3.

| In stage 4 | Not in stage 4 |
| --- | --- |
| Run, pause, step, speed and start over | Long runs without the window, a later update |
| Groups that glow, and columns as boxes that glow by layer | Wires that light up as spikes travel |
| A chart of spikes, and firing rates | Reports and comparing two runs, stage 7 |
| Voltage traces from probes | Reading or writing Python on the screen, stage 5 |
| Single cells and the connections of one cell | Real positions for cells, and wiring that depends on distance |
| Sending a pulse into any group | Pictures or other data as input, stage 5 onwards |
| First-order and higher thalamus, as drawn | Learning while running, stage 7 |
| A switch that calms small columns | Switching a part off with one click, stage 7 |

**Done means:** you send a pulse into the thalamus of `two-areas` and see it reach L4 first, then L2/3 and L5. This is checked over 20 pulses, because a single pulse sometimes dies out.

## The screen

*Diagram: A pulse has reached L4 and is starting to light up L2/3 (The window while a column runs, with made-up activity)*

The canvas stays where it is, and three things join it:

- **Run bar:** a second row under the toolbar.
- **Spikes:** a chart under the drawing. It shares its place with the problems list, as two tabs.
- **Cells:** a panel beside the canvas that shows the group you opened. It shares its place with the settings.

Spikes and Cells join the **Panels** menu, so F11 still leaves only the drawing.

## Running

| Button | What it does | Key |
| --- | --- | --- |
| Run or Pause | Plays at the chosen speed, or stops between two steps | Space, tapped |
| Step | One time step, usually 0.1 ms | Right arrow |
| Step 1 ms | As many steps as fit in 1 ms | Shift and right arrow |
| Start over | Back to 0 ms, with the same random numbers | Home |
| Send pulse | Makes the selected group fire | P |

Holding Space and dragging still moves the canvas, as in stage 3.

- **Speed:** the slider says how many ms of the network pass in each real second. It starts at 10, which is 100 times slower than life. At the far end it runs as fast as your computer can.
- **Building first:** the engine picks every connection before the first step. That takes 0.1 s for 5,000 cells and about 50 s for full-size pd14. The window keeps working meanwhile, and you can cancel.
- **Same seed, same run:** starting over gives exactly the same spikes, until you change something.
- **Problems:** a drawing with problems does not run. The first problem is shown instead.

### Changing things during a run

| Change | What happens |
| --- | --- |
| Neuron settings, dendrite settings, weights, delays, background rate, stimulator size | Used from the next step on |
| Number of cells, chance of connecting, neuron model, seed, step size, the calm switch, adding or removing anything except a probe or a recorder | The run starts over |
| Names, colours, positions, wire paths, notes, probes, recorders | Nothing, the run goes on |

- **Settings with a spread:** each cell keeps its own place in the spread. A cell that was a little above the old mean ends up a little above the new one.
- **Starting over by itself:** if building took under a second, the run restarts right away. Otherwise it pauses, and the new network is built when you next press Run.
- **Undo:** works as always, and the undone value goes to the running network too.

### Sending a pulse

Select a group and press **Send pulse**. Every cell in it fires 4 times, 3 ms apart. The small arrow beside the button changes the number of times, the gap and the share of cells.

A pulse is not saved in the file. For input that repeats in every run, add a stimulator.

## Small columns

A small copy of a large column goes wild unless something makes up for the missing cells. Each cell in full-size pd14 gets thousands of inputs. Shrink the column and it gets far fewer, so the balance between excitation and inhibition is lost while the background stays just as strong.

I ran pd14 at 2,000 cells for half a second to see how much this matters. Rates are spikes per second per cell:

| Group | Full size, 77,169 cells | 2,000 cells today | 2,000 cells, calm switch on |
| --- | --- | --- | --- |
| L23.exc | 1.1 | 35 | 7.7 |
| L4.exc | 4.5 | 78 | 4.7 |
| L5.exc | 7.6 | 87 | 18.5 |
| L6.exc | 1.1 | 104 | 1.5 |

With today’s version every group would glow all the time and a pulse would be invisible.

### The switch

**Calm small columns** is a switch in the run bar. When it is on, each cell gets as many inputs as it would in the full-size column, by connecting to the same cells more than once.

- **Full size:** the settings of a column hold the number of cells to copy, such as 77,169 for pd14. Without that number the switch does nothing.
- **One or all:** the switch in the run bar covers every column in the drawing. Each column also has its own in its settings.
- **Flipping it:** the run starts over with the same seed, so you can compare calm and wild directly.
- **Always visible:** while it is on, the run bar says **Calm**, so you never mistake a calmed column for a faithful one.

### What it gets wrong

A calmed column is good for watching pulses and trying ideas. It is not a faithful small copy, so use a larger column for any result you want to trust.

- **Too few different cells:** each cell in full-size pd14 has about 3,900 inputs. With 2,000 cells, that means about 2 connections per pair on average, and more for some pairs.
- **Firing together:** one cell’s spikes then count several times over, so the column fires in bursts together more than it should.
- **One connection per pair would not fix this:** a cell could get at most about 2,000 inputs, and making each one stronger gives a few cells the same large say.

A few double connections are normal. The published pd14 column allows them too, but at full size they are rare.

### Details

- **How close it gets:** close to the real rates but not equal, and closer with more cells. At 8,000 cells, L23.exc is at 2.4.
- **What it costs:** more connections. Building 2,000 cells takes about 1 s instead of almost nothing.
- **On or off:** a new column has it off. `two-areas` starts with it on, and its columns grow from 500 to 2,000 cells. `pd14` gets its full size filled in, so the switch works as soon as you shrink it. At full size it changes nothing.
- **Other wiring rules:** a rule that allows each pair only one connection cannot exceed every cell connecting to every other. The settings then show how many inputs each cell really gets.

## Groups that light up

The brighter a group, the larger the share of its cells that just fired. A share works for any size, while a light that is only on or off would never go dark in a group of 21,915 cells.

- **Fading:** a spike counts fully when it happens and fades over about 5 ms of network time. At the starting speed, that is half a second for you.
- **Brightness:** quiet groups stay visible, because brightness follows the square root of the share. By default a group is fully bright when 20% of its cells have just fired.
- **Your own scale:** a slider in the Spikes panel changes that 20%, and another changes the 5 ms.
- **At high speed:** every spike since the last picture counts, so a short burst is never skipped.
- **Pointing at a group:** shows its firing rate and the share that just fired.

| Share that just fired | Brightness | Typical of |
| --- | --- | --- |
| 0.5% | 16% | A quiet L2/3 |
| 2% | 32% | L4 at its usual rate |
| 10% | 71% | A pulse arriving |
| 20% or more | 100% | A strong burst |

**Columns shown as boxes** get a small light for each layer, so you can follow a pulse from one column to the next. Double-click a box during a run to look inside that copy. You can watch it there, but changing the column still happens in its own file.

## Spikes and voltages

### The spike chart

Every spike is a dot. Time runs from left to right, and each group has its own band, in the order of the layers.

- **Selecting:** click a group on the canvas and only that group shows. Select nothing and all of them show.
- **Which cells:** each band has a row for every cell. When a group has more cells than the band has pixels, several cells share a row and a darker dot means more spikes.
- **Rates:** a switch turns the dots into a line of spikes per second for each group, averaged over 10 ms. You can change the 10 ms.
- **Zooming:** the wheel zooms in time, just as on the canvas. The chart follows the present until you move it yourself.
- **Clicking a spike:** opens that group in Cells, at that moment, with the cell ringed.

### Voltages

A probe on the canvas adds a voltage line under the spike chart, with one line for each part of the cell. The soma is the thickest.

- **Without a probe:** ring a cell in Cells and choose **Add a probe here**. Adding a probe does not start the run over, because it only listens. Its line begins at that moment.
- **Spikes in the line:** the engine records the voltage just after a spike, which is the reset value. A short upright mark is drawn at each spike so you can see it.
- **Recorders:** a recorder on the canvas picks which groups the chart shows when nothing is selected.

## Single cells

Select a group and open **Cells**, or double-click the group. You see one dot for each cell, and a dot flashes when its cell fires. This works before the first Run too, so you can check what you built.

- **Where the dots sit:** spread out evenly, in the order of their numbers. The file says nothing about where a cell is inside its layer, so their places mean nothing. The panel says so in one line.
- **Large groups:** the dots get smaller as there are more of them. Zoom in with the wheel to see single cells again.
- **Two groups at once:** Shift and double-click a second group to put it beside the first.

### One cell’s connections

Click a dot to ring that cell. Lines run to the cells it connects to, and a switch shows the cells that connect to it instead.

- **Inside the open groups:** a line to each partner.
- **Everywhere else:** the wires on the canvas light up, with the number of partners in each group.
- **Strength:** a thicker line is a stronger connection. Pointing at one shows its weight and delay.
- **Double connections:** two cells can be connected more than once. That is one line, with the number on it.
- **The cell itself:** its settings, voltage and last spikes are listed under the dots. You can change this one cell while it runs. That change is not saved in the file, and the app says so.

All the connections of a whole group are never drawn together. In full-size pd14 there are about 300 million, which would be a solid block of colour.

## Going back in time

Drag the marker under the spike chart to any moment since 0 ms. The groups and the dots show what they did then.

- **Looking:** changes nothing. Let go and drag to the end to return to the present.
- **Carrying on from there:** press Run or Step while you are back in time. The network returns to that moment, and what came after it is replaced.
- **Your drawing stays as it is:** going back in time never undoes an edit. The network carries on with the values you have now, so you can go back to just before a pulse, change a weight, and see what differs.
- **Pulses:** one sent after that moment is gone, so you can send it again or not.

### What it costs

The engine saves the whole network every 10 ms and keeps the last 1,000 ms of those. Older moments still work, but the engine has to replay from the start to carry on from one. Both numbers are settings.

| Kept for one second of network time | 2,000 cells | Full-size pd14 |
| --- | --- | --- |
| Saved states, with one-part cells | about 5 MB | about 180 MB |
| Spikes | about 1 MB | about 2 MB |

Cells with dendrites need more, as each part has a voltage of its own. Spikes are kept for the whole run.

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

| Choice | Decision | Reason |
| --- | --- | --- |
| Where the engine runs | On its own thread, beside the window | A slow network makes the run slow, never the window |
| What the glow and dots draw from | The list of spikes, which is always complete | The past looks exactly like it did live |
| Drawing the dots | As one picture, not as thousands of shapes | I timed 21,915 dots: 2.5 ms as one picture, against 70 ms as shapes |
| Installing the engine | Only needed to run | You can still draw without it, and Run explains what to install |
| Neuron models written in Python | Work, but can make the window stutter | Python runs one thing at a time |

### Additions to earlier stages

- **Engine:** the spikes since a given step, the connections of one cell in either direction, probes added during a run, new values for a setting with a spread, and building that leaves the window free and can be cancelled. This becomes engine 0.2.0, with a new download.
- **File format:** two new fields on a column, its full size and **Calm small columns**. Older files still open and run as before.
- **Going faster later:** the runner only asks the engine for steps. The long-run update can use the same engine without a window.

### New files

```text
workbench/
  runner.py      the thread, speed, changes and going back
  activity.py    from spikes to brightness, with no window code
  spikes.py      the chart, rates and voltages
  cells.py       one dot per cell, and its connections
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

### 2. Changes during a run

- 2.1 WHEN a value from the first row of the change table changes, the network SHALL use it from the next step on.
- 2.2 WHEN a setting with a spread changes, each cell SHALL get the value it would have had in a fresh run with that setting.
- 2.3 WHEN anything from the second row changes, the run SHALL start over at 0 ms.
- 2.4 WHEN only something from the third row changes, the run SHALL go on.
- 2.5 WHEN a pulse is sent, the chosen share of the group’s cells SHALL fire the chosen number of times, except where a cell is still resting after a spike.

### 3. Groups that light up

- 3.1 The brightness of a group SHALL follow the share of its cells that just fired, by the rule in this spec.
- 3.2 Every spike SHALL count in at least one picture.
- 3.3 A column shown as a box SHALL show each of its layers.
- 3.4 WHEN the user opens a box during a run, the app SHALL show that copy and SHALL NOT let it be edited there.

### 4. Spikes and voltages

- 4.1 The chart SHALL show every spike of the groups it covers.
- 4.2 WHEN a group is selected, the chart SHALL show only that group.
- 4.3 WHEN a probe is added during a run, the run SHALL go on unchanged.
- 4.4 A probe SHALL show the voltage of every part of its cell.

### 5. Single cells

- 5.1 Cells SHALL show one dot for each cell of a group of any size.
- 5.2 WHEN a cell is ringed, the app SHALL show all of its connections in the chosen direction, with weight and delay.
- 5.3 Cells SHALL work before the first run.
- 5.4 The app SHALL say that the places of the dots have no meaning.

### 6. Going back in time

- 6.1 WHEN the marker is dragged, the groups and dots SHALL show what they showed at that moment.
- 6.2 WHEN the user runs from an earlier moment without changing anything, the spikes SHALL be the same as before.
- 6.3 Going back SHALL NOT change the drawing.
- 6.4 WHEN the user runs from an earlier moment, the network SHALL use the values the drawing has now.

### 7. Small columns

- 7.1 WHERE **Calm small columns** is on and a full size is given, each cell SHALL get on average as many inputs as in a column of that size.
- 7.2 WHERE it is off, a file SHALL give exactly the same spikes as before stage 4.
- 7.3 IF a wiring rule cannot give that many inputs, THEN the settings SHALL show how many each cell gets.
- 7.4 WHEN the switch is flipped, the run SHALL start over with the same seed.
- 7.5 WHILE any column in the drawing is calmed, the run bar SHALL say so.

## Tests

All of these run on Windows and Linux on GitHub, with no screen attached.

| Test | Passes when |
| --- | --- |
| Same spikes | All four example files give the same spikes in the app as in the engine alone, at three speeds and with pauses in between |
| Changes | Changing each allowed value during a run gives the same spikes as making the same change in the engine by hand |
| Starting over | Each change that should start the run over does, and no other change does |
| Going back | Random jumps back and forth, then running again, give the same spikes as one straight run |
| Glow | Known spikes give the brightness worked out by hand, and no spike is missed at high speed |
| One cell’s connections | They match the engine’s full list, in both directions |
| Small columns | At 2,000 cells, the average number of inputs per cell is within 1% of full size with the switch on. With it off, older files give the same spikes as before |
| A pulse through the layers | Averaged over 20 pulses into the thalamus of `two-areas`, L4 fires first, then L2/3 and L5, each clearly above its usual rate |
| Window keeps answering | It redraws at least 20 times a second while pd14 with 20,000 cells is built and run. I check full size separately, because it needs 6.2 GB of memory |
| Random clicking | Random clicks, edits, runs and jumps in time never cause an error |
| Pictures | A run of each example is drawn to images, and I look at each one |

**Why the pulse test averages.** I sent pulses into a 2,000-cell pd14 with a small thalamus, from 16 different starts. One spike per thalamus cell got through to L4, L2/3 and L5 in 4 of 16. Four quick spikes got through in 10 of 16. When it does get through, L4 fires about 3.6 ms after the pulse starts, L2/3 at 4.6 ms and L5 at 5.7 ms.

So you will sometimes send a pulse and see it die out. That is how this network behaves: a pulse that lands just after a burst finds the inhibition still strong.

## Tasks

1. The engine additions, then the switch **Calm small columns**, and check both against stage 2’s tests. *Requirement 7*
2. The runner: build, run, pause, step, speed and start over, with no window. *Requirement 1*
3. Changes during a run, and pulses. *Requirement 2*
4. The run bar and the glow, for groups and for boxes. *Requirement 3*
5. The spike chart, rates and voltages. *Requirement 4*
6. Going back in time. *Requirement 6*
7. Cells and the connections of one cell. *Requirement 5*
8. Watching inside a box, and the new versions of `pd14` and `two-areas`.
9. All tests on both systems, then the pictures.

You can watch groups glow after task 4 and open single cells after task 7.

**What you will need to do:** publish engine 0.2.0 and install it, about 3 minutes, the same two commands as last time. Everything else reaches your laptop by itself.

## Your call

Everything has a suggested answer, so building can start with “yes to all”.

- [ ] Should **Calm small columns** start switched on in `two-areas`? I suggest yes, or a pulse cannot be seen. You can flip it at any time.
- [ ] Should a pulse be 4 quick spikes by default? I suggest yes, because one spike usually dies out.
- [ ] Should the starting speed be 100 times slower than life? I suggest yes. You can move the slider at any time.

## Sources

- [Potjans and Diesmann 2014](https://pmc.ncbi.nlm.nih.gov/articles/PMC3920768): the pd14 column. The full-size rates come from the engine’s run in the [stage 2 spec](https://claude.ai/artifact/NVxJp3RLdeeXLN5HJ219Zv)
- [Stage 3 spec](https://claude.ai/artifact/SAcFEKcGpM3KCNm375EQgs) and the [design report](https://claude.ai/artifact/A3BS19TmJuvAMttVFThhvk)
- The small-column, pulse and drawing figures are my own runs on Dec 27, 2026

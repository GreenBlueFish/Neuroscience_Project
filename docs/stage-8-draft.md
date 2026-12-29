# Column workbench: stage 5, reusable columns and Python

**A first draft for stage 8.** It was written as stage 5, before learning was moved forward. Its stage numbers are the old ones.

Dec 28, 2026 · @Rowan

Stage 5 turns a column you drew into a box you can use again and change one copy at a time. It also scores a column on a first task, and lets you edit the same drawing from Python.

## Your choices

The spec below is written as if you said yes to every suggestion. Change any of them.

| Question | My suggestion | Why |
| --- | --- | --- |
| How should Python work with the drawing? | One Code panel that shows the drawing as Python, plus scripts of your own that you run on it | The design report planned two files that are merged each time you save. This is simpler to use and to build |
| What should the score read at first? | The cells of L4, with a setting to read any other group | Today L4 tells two patterns apart and L2/3 does not. See The first task |
| How do you change one copy only? | A switch above the opened column: every copy, or only this one | You edit on the same canvas with the same settings, so there is nothing new to learn |
| What should I build first? | Reusing columns, then the first task, then Python | Each part is useful on its own, and you can try it before the next one starts |

**Already decided:** columns can hold other columns, the drawing and the code stay in sync both ways, the first task is telling two patterns apart, nothing has a size limit, and the code should become simpler to read.

## Scope

| In stage 5 | Not in stage 5 |
| --- | --- |
| Turning part of a drawing, or a whole column, into a box | Grids of columns wired by one rule, stage 6 |
| A list of your columns to drag from, and swapping one for another | A shared online library |
| Changing one copy and leaving the others alone | Adding or removing parts in one copy only. Save it as a new column instead |
| Two or more patterns as input, and a score | Pictures such as MNIST, a later update |
| Your own input written in Python | Learning, stage 7. The column itself does not get better with practice yet |
| Editing the drawing as Python, and running your own scripts on it | Writing the C++ engine from inside the app |

**Done means** you can do all of this in one sitting:

1. Draw a column, make it a box and place it twice.
2. Weaken the inhibition in one copy, and see that the other stays as it was.
3. Change a weight in Python and see it on the canvas.
4. Send a column two patterns and get a score of at least 80% from its L4 cells, where guessing gives 50%.

## Reusing a column

*Diagram: A switch decides whether a change goes to every copy or only this one (The window with one copy of pd14 open)*

Here `area2` is open and the switch says **Only area2**, so the weaker inhibition leaves `area1` alone.

### The Columns list

The parts list gets a second section, **Columns**. It shows every column in the folder of the open drawing, and you drag one onto the canvas to place a copy.

- **From another folder:** **Add a column** copies the file, and any columns inside it, into your folder. A project then stays one folder that you can move or send.
- **A column cannot hold itself,** also not through another column. Those are greyed out, with the reason when you point at them.

### Making a box from part of a drawing

1. Select the parts, right-click and choose **Make a box**.
2. Give the new column a name.
3. The parts move into a new file, and one box takes their place.

Every wire that crossed the edge gets a pin, so nothing is left unconnected. Wires into the same group share a pin when they also land in the same place with the same chance. The file keeps those two values in the pin and the weight and delay outside, as it does now.

Both sides keep their number of cells. The new column gets its own n, and the drawing’s n goes down by as much. A calmed drawing gives the same calm to the new column.

**One thing changes.** Random connections are drawn from the names of the parts, and those names change. The number of cells and the averages stay the same, but single cells connect to different partners. The app says so when you do it, and Ctrl+Z brings the old drawing back.

**Unpack** does the opposite: it puts the parts of a box back into the drawing.

### Pins

**Add the six standard pins** puts Sensory in, Lateral in, Top-down in, L2/3 out, L5 out and L6 out on a column in one click. Each is joined to the usual group when the column has it, and waits for you when it does not. You can add, rename and remove pins as before.

### Swapping a column

Right-click a box and choose **Swap for another column**. Wires stay on every pin that both columns have. If some wires would lose their pin, the app lists them first and asks.

## Changing one copy

Double-click a box to open it. A switch above the canvas says where your changes go:

- **Every copy of pd14** changes the column’s own file, so every copy follows. This is how it works today.
- **Only area2** changes this copy. The difference is saved in the drawing that holds the box, and the column’s file is not touched.

The switch starts on **Every copy** each time you open a box, so you never change one copy without choosing to.

| What you see | What it means |
| --- | --- |
| A dot beside a setting, and a thicker wire or outline | This copy differs here |
| The column’s own value under it | What the other copies use |
| **Back to pd14’s** | Removes that one difference |
| A small number on the box | How many differences this copy has |

**What can differ:** every setting of a group, wire or device, how a layer is split, and the size of a box inside the box. **What cannot:** adding, removing or renaming parts. For that, press **Save as a new column**, which makes a file of its own and points this box at it. The new file remembers which column it came from.

During a run, changes to one copy follow the same rules as any other change: most values are used at once, and the rest start the run over.

Boxes inside boxes work the same way. If two levels change the same setting, the outer one wins, as the file format already says.

## The first task

*Diagram: The readout guesses which pattern the column saw (One trial, with the starting settings)*

Patterns · A or B, by chance · each its own cells\
Thalamus relay · half its cells fire · 4 quick spikes\
Column · answers for 50 ms · then rests 100 ms\
Readout · counts L4 spikes · says A or B\
the right answer, to score the guess

This is the smallest job a column can do with input: which of two patterns did it just see?

### The parts

Two new parts join the devices, and you place and connect them like a probe.

- **Patterns** points at a group and makes some of its cells fire. You set how many patterns there are, how many cells each uses, how much they overlap, how many spikes go missing, and the spikes themselves.
- **Readout** points at one or more groups and turns their spikes into an answer.

A **Task** tab beside Spikes holds the number of trials, the score and a row for every trial.

### How it scores

1. **Practice trials** come first, 100 of them. The readout stores the average number of spikes of each cell for each pattern.
2. **Test trials** follow, another 100. For each one the readout picks the pattern whose average is most alike.
3. The score is the share of test trials it got right. With two patterns, guessing gives 50%.

Only the readout learns. The column stays exactly as you drew it, so the score tells you how well the column keeps the two patterns apart.

Click a wrong trial and the run goes back to that moment, with everything from stage 4 to look at it. Change the column, press **Run the task** again, and the old scores stay in the list to compare with.

### What I measured

I ran this in the engine before writing it down, on one pd14 column with 2,000 cells and calm on, fed by the 902 relay cells of `two-areas`. Each score is from 100 test trials, so it can be off by about 5 to 10 points.

| Input | L4, three starts | L2/3, three starts |
| --- | --- | --- |
| Two different patterns | 94%, 90%, 97% | 54%, 59%, 52% |
| Half of the cells shared | 92%, 85%, 92% | 43%, 57%, 45% |
| 80% shared | 68%, 68%, 72% | 66%, 46%, 52% |
| 90% shared | 62%, 59%, 53% | 45%, 48%, 52% |
| Different, but 30% of the spiking cells left out | 87%, 90%, 88% | 45%, 35%, 47% |
| Different, but 60% left out | 69%, 77%, 78% | 45%, 49%, 60% |
| The same pattern twice, as a check | 56%, 48%, 50% | 47%, 58%, 46% |

Two things follow from this:

- **The score starts at L4.** The design report planned to read L2/3, but there the answer is close to a guess. The likely reason is that the wiring is random, so each L2/3 cell mixes input from many L4 cells and the difference averages out.
- **You can change that by hand.** With a tenth of the relay’s connections, each ten times stronger, L4 got every trial right and L2/3 got 71%, 74% and 79%. This makes a good first experiment, and learning in stage 7 is meant to find such wiring by itself.

`examples/first-task.col.json` holds this setup, ready to run. The 200 trials are 30 seconds in the life of the network and took about 45 seconds to work out here, without drawing.

### Your own input

An input is a small Python class in the folder you already choose for your own neuron models. It appears in the settings of Patterns.

```python
class Bars(Source):
    names = ["flat", "steep"]

    def cells(self, name, n, rng):
        """Which of the n cells fire in this trial."""
        ...
```

Pictures, sound and CSV files can be added this way later, without a change to the columns.

## Python

The drawing and the code are two views of the same file, so neither can fall behind.

### The Code panel

A third tab beside Settings and Cells shows the open drawing as Python, one line for each part and wire. It follows the canvas as you draw, and selecting a part scrolls to its line.

```python
col = Column("my-column", n=2000)

col.cells("L4.exc", kind="stellate", layer="L4", share=80)
col.cells("L4.pv", kind="pv", layer="L4", share=20)
col.wire("L4.pv-to-L4.exc", "L4.pv", "L4.exc",
         p=0.135, weight=spread(351.2, sd=35.1, min=0), delay=0.8)

col.box("area2", use="pd14.col.json", n=2000)
```

You can type in it too. **Apply**, or Ctrl+Enter, puts your version on the canvas as one step that Ctrl+Z takes back. If a line is wrong, the drawing stays as it was and the line is marked.

Every name after the first ones, such as `p` and `delay`, is the name used in the column file. There is no second set of words to learn, and a setting added to the format later works here by itself.

- **Renaming in code** counts as taking one part away and adding another, so the new part gets a fresh place on the canvas. Rename in Settings to keep its place.
- **With one copy open,** the panel shows that copy with its differences, for reading only.

### Your own scripts

The panel writes one line per part, so a loop typed there turns into plain lines once you apply it. Keep loops in a file of your own, and choose **Run a script**:

```python
# stronger-pv.py
for wire in col.wires:
    if wire.source.endswith(".pv"):
        wire.weight *= 1.2
```

`col` is the drawing that is open. The changes land on the canvas as one step to undo. Running the script twice applies it twice. Multiplying a value that has a spread scales its mean and its standard deviation together.

The same `Column` works outside the app. This compares three sizes without a window:

```python
for n in (1000, 2000, 4000):
    col = Column.open("my-column.col.json")
    col.n = n
    net = col.engine()
    net.run(500)
    print(n, net["L4.exc"].rate(100)[1].mean())
```

### Safety

- **Opening a column never runs code.** The Code panel is written by the app from the file, and nothing in it runs until you press Apply.
- **A script runs only when you choose it.** The app does not look for scripts beside a file.
- **A script runs beside the window,** as a program of its own. One that never ends does not freeze the app, and **Stop** ends it.
- A script can do anything a program on your computer can. Run one from someone else only if you trust them, and read it first.

## How it is built

### Tidying first

You want to read the code, and three files have grown too long for that. Before anything new is added, they are split by what they do. Nothing in the app changes, and all present tests must pass without being edited, apart from where they import from.

| File now | Lines | Becomes |
| --- | --- | --- |
| `canvas.py` | 1,735 | The canvas, the drawing of parts and wires, and the mouse tools |
| `window.py` | 1,197 | The window, the open tabs with their files, and the Checkpoints window |
| `inspector.py` | 1,087 | The settings of each kind of part, and the boxes you type in |

`workbench/README.md` already says in which order to read the files. It is kept up to date with the split.

### New files

```text
colfile/
  build.py       Column: a drawing in Python, and the Python for a drawing
workbench/
  boxes.py       making, unpacking and swapping a box, the list of columns. No window code
  task.py        patterns, trials, the readout and the score. No window code
  code.py        the Code panel, and running a script beside the window
  taskpanel.py   the Task panel
```

### Choices

| Choice | Decision | Reason |
| --- | --- | --- |
| How the Code panel stays in sync | It is written again from the file after every change, and Apply builds a file from it | One direction at a time, so there is nothing to merge |
| Where one copy’s differences live | In `overrides`, which the format has had since stage 1 | The engine and `two-areas` need no change |
| How patterns reach the cells | They make cells fire, just as Send pulse does | Every part is already in engine 0.2.0 |
| Running a script | In a program of its own, which hands back the finished column | It can be stopped, and cannot freeze or crash the window |

### Additions to the file format

- **`sources`, `readouts` and `tasks`** have been reserved since stage 1 and get their settings now.
- **`made_from`** names the column that a new one was saved from.

Older files open and run as before. **You will have nothing to install.**

## Requirements

### 1. Boxes

- 1.1 WHEN the user makes a box from selected parts, the new column and the box SHALL together have the same groups, sizes, wires and settings as before.
- 1.2 Every wire that crossed the edge SHALL still reach the same groups, through pins.
- 1.3 Probes and recorders that stay outside SHALL go on watching the same cells.
- 1.4 WHEN a box is unpacked, its parts SHALL come back with the settings of that copy, including its differences.
- 1.5 IF a file of the chosen name exists, THEN the app SHALL ask before anything is written.
- 1.6 WHEN a column is swapped, wires SHALL stay on the pins that both columns have, and the app SHALL list the wires that would be lost before it does anything.
- 1.7 A column SHALL NOT be placed inside itself, directly or through another one.
- 1.8 Each of these SHALL be one step to undo.

### 2. One copy

- 2.1 WHILE the switch says Only this copy, no change SHALL be written to the column’s own file or reach another copy.
- 2.2 The settings SHALL show which values differ, and the column’s own value.
- 2.3 WHEN a difference is taken away, the copy SHALL follow the column again.
- 2.4 WHILE the switch says Only this copy, adding, removing and renaming SHALL be off, with a pointer to Save as a new column.
- 2.5 WHEN a copy is saved as a new column, its network SHALL stay the same, spike for spike.

### 3. The first task

- 3.1 The same file and seed SHALL always give the same score.
- 3.2 The readout SHALL NOT use test trials for practice.
- 3.3 WHEN a trial is clicked, the app SHALL show the network at the start of that trial. IF those spikes were dropped, THEN it SHALL say so.
- 3.4 The user SHALL be able to choose the number of patterns and trials, the groups that are read and every time, with no upper limit.
- 3.5 The score SHALL be shown beside what guessing would give.
- 3.6 Patterns and readouts SHALL NOT change any random draw of the network.

### 4. Python

- 4.1 The Python for a drawing, when applied, SHALL give the same file back.
- 4.2 Every setting in the format SHALL be possible to write in Python under the same name.
- 4.3 WHEN the drawing changes, the Code panel SHALL show it. IF the user is in the middle of typing there, THEN the app SHALL keep the typed text and offer to load the new version.
- 4.4 IF the code has a mistake, THEN the drawing SHALL stay as it was, and the panel SHALL mark the line.
- 4.5 Opening, drawing or saving SHALL NOT run any code from a file.
- 4.6 A script SHALL be possible to stop, and SHALL NOT freeze the window.
- 4.7 Parts without a place, such as those a script adds, SHALL be laid out by layer, and parts that have a place SHALL keep it.

### 5. The code itself

- 5.1 The split of the long files SHALL change nothing that the app does.
- 5.2 Everything but the panels SHALL work and be tested without a window.

## Tests

All of these run on Windows and Linux on GitHub.

| Test | Passes when |
| --- | --- |
| Tidying | Every present test passes, with only its imports changed |
| Make and unpack | Random selections in all example files are boxed and unpacked, and the same groups, sizes and wires come back |
| Swap | Random swaps lose only the wires that were listed |
| One copy | Random changes to one copy leave the other copy’s settings and the column’s file untouched |
| Python there and back | Every example, and thousands of randomly edited drawings, come back from Python unchanged |
| Broken code | A set of wrong scripts, including one that never ends, leaves the drawing as it was |
| Score | Known spike counts give the score worked out by hand. The example scores at least 80% at L4 from three starts, and with two identical patterns no better than guessing |
| Repeat | The same task twice gives the same score, trial by trial |
| Random clicking | The present random sessions also box, unpack, swap, change one copy and apply code, with no error |
| Pictures | The new panels are drawn to images, and I look at each one |

## Tasks

1. Split the three long files. *Requirement 5*
2. Make, unpack and swap boxes, and the Columns list. *Requirement 1*
3. The switch for one copy, its marks, and Save as a new column. *Requirement 2*
4. Patterns, readout, trials and the score, then the Task tab and `first-task`. *Requirement 3*
5. Inputs written in Python.
6. `Column`, and the Python for a drawing. *Requirement 4*
7. The Code panel and running scripts. *Requirement 4*
8. All tests on both systems, then the pictures.

You can try reusing columns after task 3, the first task after task 4, and Python after task 7. I put each on your laptop as it is ready.

**What you need to do:** answer the four questions at the top, or say to use the suggestions.

## Sources

- [Design report](https://claude.ai/artifact/A3BS19TmJuvAMttVFThhvk): the first plan for columns inside columns, the first task and the two Python files
- [Stage 1 spec](https://claude.ai/artifact/R6nsW69pckbAdyVhhmo1bF), [stage 3 spec](https://claude.ai/artifact/SAcFEKcGpM3KCNm375EQgs) and [stage 4 spec](https://claude.ai/artifact/C91pLTbnCcQoqWENhWfQ4o)
- The scores are my own runs in engine 0.2.0 on Dec 28, 2026

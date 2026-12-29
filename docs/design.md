# Column workbench: design report

Dec 23, 2026 · @Rowan

The column workbench is a desktop app for building cortical columns the way Logisim builds circuits. You place cell populations into layers, wire them, save the column as a chip, and connect many chips by rule. A C++ engine runs the model, and the drawing and the code are two views of one file.

It is a tool for learning by building: play with designs, make large networks and see what they do. It does not try to model one specific cortical column. Nothing is capped, whether cells, columns, layers or wires.

## Design choices

| Topic | Choice | Reason |
| --- | --- | --- |
| App type | Desktop, on Windows and Linux | Needs a compiled engine and local scripts |
| Engine | New C++ core, floating point | Full control of stepping, solvers and learning rules |
| Scripting | Python on top of C++ | Python builds the model, C++ runs every time step |
| One symbol | A population of cells | Stays readable whatever n is |
| One arrow | A projection between two populations | Holds probability, weight, delay, synapse and learning rule |
| Loops | Allowed everywhere | Columns are recurrent, including within a layer |
| Layers | Can split into sublayers and join again | Run L2/3 as one layer, or L2 and L3 separately |
| Reuse | Columns save as chips with pins | Build once, place as many as needed |
| Many chips | Arrays with connection rules | One rule replaces hundreds of hand-drawn wires |
| Limits | None set by the app | Networks can grow as large as the machine allows |
| Source of truth | One plain model file | Canvas, code, engine and reports all read it |
| Reference | Brian2 and NEST | Used to check results, not to run the app |

The first version is one chip, one first-order thalamus, stepping, and save and load. Everything else builds on that.

## Main screen

The layers are the canvas itself. A population dropped into the L5 band belongs to L5, and the thalamus sits in its own strip below.

*Diagram: The canvas is a slice of cortex, with the matching code beside the spikes (Main screen: parts, canvas, inspector, spikes and code)*

+ Run · Pause · Step 0.1 ms · Step 1 ms · Send pulse · Slow motion 100x
+ Parts
  + Pyramidal
  + PV basket
  + SST
  + VIP
  + Relay
  + Reticular
  + Stimulator
  + My chips
  + pd14
  + three-inh
+ L1 · L2/3 · L4 · L5 · L6
  + Thalamus
+ L5 pyramidal
  + Model
  + Izhikevich
  + Solver
  + RK2 (automatic)
  + Cells
  + n
  + Dendrite
  + Reaches L1
  + Edited in
  + edits.py, line 3
+ Spikes · sample data
  + L2/3
  + L4
  + L5
  + L6
+ edits.py · col = load("pd14") · col.L5.exc.model = "izhikevich" · col.L5.exc.cells = n · col.wire("L6.exc", "relay", kind="modulator")
+ Thalamus → Thalamus

- **Parts:** drag a cell type, thalamus part, device or saved chip onto the canvas.
- **Canvas:** draw wires between parts. The wire end shows its effect, explained under Wires.
- **Inspector:** shows every setting of whatever is selected, including which file last changed it.
- **Spikes:** a small live view that can be hidden. Clicking a part filters it to that population.
- **Code:** the lines that describe the current drawing.

### Ways to look at a running model

| View | What it shows | Good for |
| --- | --- | --- |
| Activity glow | Each part brightens with its firing rate | Following a pulse through the layers |
| Cells | The individual cells inside one population | Seeing who fires and in what order |
| Voltage | One cell’s membrane trace | Checking a neuron model |
| Wiring matrix | Every connection as a from-and-to grid | Reading a dense circuit |
| Lesion | A part or wire switched off with one click | Testing what a connection does |

## Parts and symbols

Shape says what a part is, and colour only repeats whether it excites or inhibits. Square corners mark devices, which are lab equipment and not cells.

*Diagram: Every part has its own shape, so it reads without colour (Parts: excitatory cells, inhibitory cells, thalamus and devices)*

+ Pyramidal · Excites, stem is dendrite
+ Spiny stellate · Excites, L4 input cell
+ Background · Random incoming spikes
+ PV basket · Inhibits near the soma
+ SST · Inhibits the dendrites
+ VIP · Mostly inhibits SST
+ First-order relay · Driven from below cortex
+ Higher-order relay · Driven by cortex L5
+ Reticular (TRN) · Inhibits the relays
+ Stimulator · Pulse, current or pattern
+ Spike recorder · Raster and firing rate
+ Voltage probe · One cell, over time

The shapes carry a hint. PV is a ring around a dot, because basket cells wrap the cell body. The higher-order relay is a relay inside a relay, because cortex drives it.

### How the three inhibitory types should connect

PV, SST and VIP differ mainly in who they inhibit. This table follows [measurements in L2/3 and L5 of mouse visual cortex](https://pmc.ncbi.nlm.nih.gov/articles/PMC3729586) and can be the starting preset.

| From | To pyramidal | To PV | To SST | To VIP |
| --- | --- | --- | --- | --- |
| PV | Strong | Strong | Very weak | Very weak |
| SST | Strong | Strong | None | Strong |
| VIP | Very weak | Weak | Strong | Weak |

This gives the well-known disinhibition loop: VIP fires, SST goes quiet, and pyramidal cells are released. Lesioning one wire in that chain is a good first experiment.

The table is not settled. A [2026 study](https://link.springer.com/10.1038/s42003-026-10418-2) reports frequent PV to SST connections, so presets should be easy to change and always name their source.

## Dendrites

Every pyramidal cell has a dendrite as standard, not as a setting. By default the cell is modelled in two parts: a soma, and an apical dendrite that reaches up toward L1. Each part has its own voltage.

*Diagram: A pyramidal cell has two voltages, one in the dendrite and one in the soma (An L5 pyramidal cell with its dendrite, and the two-part model behind it)*

+ L1
  + L2/3
  + L4
  + L5
  + Top-down input
  + SST
  + PV basket
  + Local input
+ Dendrite voltage · Adds up input arriving far from the body
+ Soma voltage · Decides when the cell spikes
+ Spikes out
+ L1 → L1: Top-down input
+ L1 → L1: Local input
+ Dendrite voltage → Soma voltage
+ Soma voltage → Dendrite voltage: coupling strength
+ Soma voltage → Spikes out

Where an input lands now changes what it does:

- **On the soma:** PV cells and most local input act here, so they directly affect whether the cell fires.
- **On the dendrite:** top-down input and SST cells act here, so they change how much the top-down signal counts.

A [study of L5 pyramidal cells](https://pmc.ncbi.nlm.nih.gov/articles/PMC4131408) concluded that a simple two-part model can predict spike times when soma and dendrite are stimulated together. That supports starting with two parts and not a full branching tree.

### The model

Any soma model works, such as LIF or Izhikevich. The dendrite is a leaky voltage of its own, and a current flows between the two parts:

```latex
\begin{aligned}
C_d \frac{dV_d}{dt} &= -g_d (V_d - E_d) + g_c (V_s - V_d) + I_d \\
I_{\text{to soma}} &= g_c (V_d - V_s)
\end{aligned}
```

Here V\_d and V\_s are the dendrite and soma voltages, g\_c is the coupling strength, and I\_d is the input landing on the dendrite.

The first build uses this passive dendrite. A later stage adds an active one: strong dendrite input arriving together with a soma spike triggers a longer dendritic spike and a burst. That lets a cell signal that top-down and local input agree.

### Cable effects: the number of parts

**Parts** sets how many pieces a pyramidal cell is split into. The default is two, one soma and one dendrite part. Anything higher splits the dendrite into a chain, with no maximum.

*Diagram: More parts let a signal fade step by step on its way to the soma (The same input reaching the soma through one dendrite part and through eight)*

+ Darker means a stronger signal. Shading is illustrative.
+ 2 parts · the default · input at the tip
+ 9 parts · as an example · same input at the tip
+ soma · distance along the dendrite · tip

With two parts, all dendrite input counts the same wherever it lands. With a chain, input from farther away arrives weaker, later and more spread out in time. This is the [cable effect](https://neuronaldynamics.epfl.ch/online/Ch3.S2.html), and the chain approaches the true cable as parts are added.

For a steady signal in a long, even dendrite, the fade follows one number, the length constant λ:

```latex
V(x) = V_0 \, e^{-x/\lambda}, \qquad \lambda = \sqrt{\frac{d}{4} \cdot \frac{R_m}{R_i}}
```

Here x is the distance from the input, d is the dendrite’s diameter, R\_m is the membrane resistance and R\_i is the resistance inside the dendrite. Thick dendrites carry signals farther. Short synaptic pulses fade more than this steady formula says.

| Setting | Default | What it does |
| --- | --- | --- |
| Parts | 2 | Pieces per cell, counting the soma |
| Length and diameter | From data, or a labelled estimate | Set how far signals travel |
| Membrane and inner resistance | From data, or a labelled estimate | Set how quickly signals fade |
| Coupling | Worked out from the settings above | Can be typed in by hand instead |

Like other starting values, these can have a mean, variance and range. Parts is a plain whole number.

Three rules make the setting safe to change:

1. **The dendrite stays the same size.** More parts divide the same length and area, so the cell does not grow.
2. **Wires aim at a place, not a part number.** A wire targets a layer or a distance along the dendrite, so it lands in the right spot for any number of parts.
3. **The solver changes when needed.** Short parts are tightly coupled and can make a simple solver unstable. Chains use an implicit solver, which stays stable at the normal step.

Cost grows with the number of parts, because each one is another voltage to update. Ten parts means roughly ten times the voltage work per pyramidal cell, while the work of delivering spikes stays about the same.

The number of parts is set per population, so a few cells can have long chains while the rest keep two. To check it, compare a many-part cell with the formula above and with the same cell in Brian2.

### Which cells get one

| Cell | Parts | Reason |
| --- | --- | --- |
| Pyramidal, any layer | Soma and apical dendrite | The dendrite collects input from other layers |
| Spiny stellate | One part | No long apical dendrite |
| PV, SST and VIP | One part | Kept simple, since their main role here is where they land |
| Thalamus cells | One part | Kept simple at first |

The file stores the number of parts for every population, so other cells can get dendrites later without changing the format.

### On the canvas

The short stem on a pyramidal symbol is its dendrite. Drop a wire on the stem to target the dendrite, or on the triangle to target the soma. **Show dendrites** draws the stems at full height through the layers. A voltage probe on a pyramidal cell shows the voltage of every part together.

## Layers that split

L2/3 can act as one layer or open into separate L2 and L3 layers, with one switch. You can run a model on L2/3, split it to try different L2 and L3 cells, and join it again without losing either version.

*Diagram: One switch turns L2/3 into two layers and back again (The same column with L2/3 together and apart)*

+ Together
+ L1 · L4 · wire from L4
  + L2/3 · one population
+ split · join
+ Apart
+ L1 · L4 · same wire, reaching both
  + L2 · L3 · L2 cells · L3 cells

### Why it is worth having

Many models treat L2 and L3 as one layer, including the published column used for pd14. How different they really are depends on the species:

- **Primates:** the cells [clearly vary with depth](https://pmc.ncbi.nlm.nih.gov/articles/PMC8494638) in size, shape, density and where they send output.
- **Mouse visual cortex:** many properties [change gradually with depth](https://www.biorxiv.org/content/10.1101/2021.10.13.464276v1.full), so a sharp line between L2 and L3 is partly a modelling choice.

### What happens when you split

1. **Cells are shared out.** You set the ratio of L2 to L3. The total stays the same.
2. **Wires keep working.** A wire to L2/3 still reaches all of its cells, so each sublayer gets its part by cell count.
3. **Nothing changes yet.** The network is identical until you edit something, so any new behaviour comes from your edit and not from splitting.
4. **Then you edit.** Give L3 larger cells, or L2 its own inhibition. To treat the sublayers differently on one wire, choose **Divide wire** and set each part.

Dividing a wire draws its connections again. The network then stays the same on average, but not spike for spike.

### Going back

Joining the layer brings back the L2/3 version. The settings for L2 and L3 stay in the file and return the next time you split. Wires drawn to only one sublayer are paused while it is joined, and the app lists them.

### Where it works

- Any layer can split, such as L5 into L5a and L5b, and into any number of sublayers.
- Each placed chip has its own switch, so one layout can hold a column with L2/3 together beside one with it apart.
- An output pin can come from only one sublayer, such as L3 alone.

## Wires

One wire is a projection: every synapse from one population to another. It is not one axon, so a single arrow may stand for any number of synapses.

*Diagram: The end of a wire shows what it does (Wire styles)*

+ Excitatory, driver · Carries the message and can trigger spikes
+ Excitatory, modulator · Adjusts how strongly the target responds
+ Inhibitory · Makes the target less likely to fire
+ Learning is on · A square on any wire opens its learning rule
+ Rule between chips · Stands for many wires made by one rule

Wires can go forward, backward, or from a population to itself. Clicking one opens these settings:

| Setting | Meaning | Example |
| --- | --- | --- |
| Rule | How cell pairs are picked | Random, fixed inputs per cell, one-to-one |
| Probability | Chance that any two cells connect | 10% |
| Weight | Synapse strength and its spread | 87.8 ± 8.8 pA |
| Delay | Travel time and its spread | 1.5 ± 0.75 ms |
| Synapse | Shape of the response | Exponential, alpha, conductance |
| Short-term change | Fades or grows during a burst | Depressing, facilitating |
| Learning | Long-term rule | None, STDP |
| Target site | Where it lands on the cell | Soma, dendrite in L1 |

The example weight and delay are the excitatory values from the [Potjans and Diesmann model](https://pmc.ncbi.nlm.nih.gov/articles/PMC3920768). Its inhibitory synapses are 4 times stronger, with a 0.8 ms delay.

### The same wiring as a matrix

A real column is too dense to read as arrows. The matrix view shows the same circuit as a grid, and typing in a square changes the wire.

*Chart: L5 inhibition is the densest wiring in the published column (Wiring matrix view, filled with the Potjans and Diesmann column)*

+ Connection probability in %. Read from a column down to a row.
+ L2/3 exc · 10.1 · 16.9 · 4.4 · 8.2 · 3.2 · 0 · 0.8 · 0 · 0
+ L2/3 inh · 13.5 · 13.7 · 3.2 · 5.2 · 7.5 · 0 · 0.4 · 0 · 0
+ L4 exc · 0.8 · 0.6 · 5.0 · 13.5 · 0.7 · 0.0 · 4.5 · 0 · 9.8
+ L4 inh · 6.9 · 0.3 · 7.9 · 16.0 · 0.3 · 0 · 10.6 · 0 · 6.2
+ L5 exc · 10.0 · 6.2 · 5.1 · 0.6 · 8.3 · 37.3 · 2.0 · 0 · 0
+ L5 inh · 5.5 · 2.7 · 2.6 · 0.2 · 6.0 · 31.6 · 0.9 · 0 · 0
+ L6 exc · 1.6 · 0.7 · 2.1 · 1.7 · 5.7 · 2.0 · 4.0 · 22.5 · 5.1
+ L6 inh · 3.6 · 0.1 · 0.3 · 0.1 · 2.8 · 0.8 · 6.6 · 14.4 · 2.0
+ L2/3 exc · L2/3 inh · L4 exc · L4 inh · L5 exc · L5 inh · L6 exc · L6 inh · Thalamus

The grid shows things that arrows hide. L6 reaches L4 inhibitory cells more often than L4 excitatory cells, 10.6% against 4.5%. So the L6 loop back to L4 is not simply an “on” signal.

These 72 numbers, with the published population sizes, make an example chip called pd14. It is something to learn from and test the engine with, not a design to copy.

## Starting values

Every number starts at a value from real published data, and every number can be changed. The inspector shows the published value beside yours, so you can always see how far a design has moved from the data.

### One value or a spread

Real cells and synapses are not identical, so any value can be a fixed number or a Gaussian spread. You set four things:

| Field | Meaning | Example: excitatory weight |
| --- | --- | --- |
| Mean | The centre of the spread | 87.8 pA |
| Variance | How much values differ, with the standard deviation shown beside it | 77.4 pA² (standard deviation 8.8 pA) |
| Range | The lowest and highest values allowed | Above 0 pA |
| Source | The paper it came from, or “set by me” | Potjans and Diesmann |

Typing either the variance or the standard deviation fills in the other. A small curve shows the spread as you type.

A value drawn outside the range is drawn again. This matters for delays: 1.5 ms with a standard deviation of 0.75 ms would sometimes come out below zero. A tight range also shifts the real average, so the app shows the mean you asked for and the mean you got.

### What can be set

- **Cells:** threshold, reset, time constants, refractory period, model parameters and starting voltage
- **Dendrites:** leak, coupling strength and starting voltage
- **Wires:** probability, weight, delay, short-term change and learning rate
- **Devices:** background rate, pulse size and timing

Probability is one number per wire, so it has no spread by default. Each cell or synapse draws its own value from the run’s seed, so the same seed gives the same network.

Settings pass down from network to chip to population. A value set lower down wins, and **Reset to data** brings back the published one.

### Where data is missing

Some values have no good measurement, and sources disagree or come from different animals. Those start from a labelled estimate, never a silent guess. Dendrite coupling is likely to be one of them.

### Other distributions, later

The file stores the distribution by name, with Gaussian as the only choice at first:

```json
"weight": {"dist": "gaussian", "mean": 87.8, "variance": 77.4,
           "min": 0, "source": "Potjans and Diesmann 2014"}
```

Log-normal should come next, since it never goes below zero and suits a few strong synapses among many weak ones. Uniform and custom Python functions can follow without changing the format.

## Thalamus

The two kinds of thalamus differ in what drives them. A [first-order relay is driven from below the cortex](https://pmc.ncbi.nlm.nih.gov/articles/PMC6131091), such as from the eye. A higher-order relay is driven by L5 of a cortical column and passes the message to another column. Papers say “higher order” more often than “second order”, so the app uses that name.

*Diagram: First-order thalamus brings the senses in, higher-order thalamus links two columns (Two columns, two kinds of relay and the reticular nucleus)*

+ Column A, lower area
+ L1 · L2/3 · L4 · L5 · L6 \[1\]
+ L1 · L2/3 · L4 · L5 · L6 \[2\]
+ First-order relay
+ ◎ Higher-order relay
+ Reticular (TRN)
+ Senses
+ L6 modulates
+ Senses → First-order relay
+ First-order relay → L1 · L2/3 \[1\]: drives L4
+ L1 · L2/3 \[1\] → Higher-order relay: L5 drives
+ L1 · L2/3 \[1\] → L1 · L2/3 \[2\]: direct route
+ L1 · L2/3 \[2\] → Reticular (TRN): L6 also excites TRN
+ L1 · L2/3 \[1\] — First-order relay: L6 modulates
+ First-order relay — Higher-order relay, Reticular (TRN): inhibits both relays
+ Higher-order relay → L1 · L2/3 \[2\]: Column B, higher area

That gives two routes from column A to column B: a direct one through cortex and one through the higher-order relay. Cutting each in turn would be a natural experiment.

### Three thalamus parts

| Part | Driver input | Modulator input | Inhibited by | Sends to |
| --- | --- | --- | --- | --- |
| First-order relay | Senses or a stimulator | L6 of its own column | TRN | L4, and L6 more weakly |
| Higher-order relay | L5 of a lower column | L6 | TRN | L1 and L5 of the target column |
| Reticular (TRN) | L6 and relay branches | None by default | Other TRN cells, optional | Both relay types |

Higher-order targets vary by area. The L1 and L5 default follows [one mouse pathway](https://pmc.ncbi.nlm.nih.gov/articles/PMC6093433), from POm to barrel cortex, so it stays editable.

### Driver and modulator presets

Choosing “driver” or “modulator” fills in the wire settings from the [published differences](https://pmc.ncbi.nlm.nih.gov/articles/PMC6131091).

| Property | Driver, such as L5 | Modulator, such as L6 |
| --- | --- | --- |
| Effect of one spike | Large | Small |
| During a burst | Fades | Grows |
| Share of synapses on relay cells | About 2% | About 40 to 50% |
| Lands on | Near the cell body | Far out on dendrites |

The share row matters: the wire with the fewest synapses carries the main message. Wire thickness on the canvas should therefore show total effect, not synapse count.

### A point where papers disagree

The 2018 review above says L5 axons pass the TRN without connecting. A [2022 mouse study](https://par.nsf.gov/servlets/purl/10422537) found sparse L5 input at the TRN edges, which connect to higher-order thalamus. The app should offer that wire but leave it off by default.

## Chips

Select a finished column and choose **Save as chip**. It becomes one part with named pins, and double-clicking opens it, as in Logisim.

*Diagram: A chip hides the column and shows only its pins (The same column closed as a chip and opened)*

+ pd14 · n cells
+ Sensory in
+ Lateral in
+ Top-down in
+ L2/3 out
+ L5 out
+ L6 out
+ open
+ L1
  + L2/3
  + L4
  + L5
  + L6
  + Top-down in reaches dendrites here
  + Lateral in lands here
  + L2/3 out goes to the next column
  + Sensory in lands here, and on L6
  + L5 out drives higher-order thalamus
  + L6 out modulates the thalamus

### Standard pins

Every column chip starts with the same six pins. Two chips that share them can be swapped without rewiring, which makes it easy to compare designs.

| Pin | Direction | Normally connects to |
| --- | --- | --- |
| Sensory in | In | First-order relay, or L2/3 out of a lower column |
| Lateral in | In | L2/3 out of neighbouring columns |
| Top-down in | In | Higher columns, or a higher-order relay |
| L2/3 out | Out | Neighbours, and the next column up |
| L5 out | Out | Higher-order relay |
| L6 out | Out | Thalamus and TRN |

Extra pins can be added. A pin is only a name for a population inside the chip, so it adds no cells and no delay.

### Originals, copies and versions

- **Linked copies:** every placed chip follows its original. Changing the original updates all of them.
- **Overrides:** one copy can differ, such as column 7 having weaker inhibition. The inspector lists what was overridden.
- **Variants:** “Save as new chip” keeps a record of its parent, so a family of designs can be compared.
- **Random wiring:** each copy gets its own wiring from its own seed. Identical copies would behave alike and look falsely synchronised.

### Chips inside chips

A chip can hold other chips, to any depth. Columns can form an area, and areas can form a larger network.

*Diagram: A chip can hold other chips and show only its outer pins (Inside a "visual area" chip that holds three columns and a relay)*

+ My network · visual area · click a name to go back up
+ visual area
  + column 1
  + column 2
  + column 3
  + higher-order relay (highlighted)
+ visual area → column 1: Sensory in
+ column 1 → column 2
+ column 2 → column 3
+ column 3 → visual area: L2/3 out
+ column 1 → higher-order relay
+ higher-order relay → column 3

**Making one**

1. Select some chips, wires and thalamus parts, then choose **Group into chip**.
2. Wires that crossed the edge of the selection become outer pins, already connected.
3. Rename the pins, or drag any inner pin to the edge to add another.

**Moving around**

- Double-click a chip to go in. The path bar shows where you are, and clicking a name goes back up.
- Hold a key while hovering to peek inside without leaving the level you are on.
- Activity shows at every level. A closed chip glows with the average rate of everything inside it.
- Probes stay attached to their cell and keep recording when the chip is closed.

**Rules that keep it safe**

- A chip cannot contain itself, directly or through another chip. The app blocks it and shows the loop.
- Editing an inner chip asks whether to change every copy or only this one.
- Arrays work at every level, so a chip can hold a grid of columns, and a grid can be made of those chips.

In code, a path names anything at any depth, such as `net["visual area/column 2/L5.exc"].cells = n`. The engine flattens all levels into one network before running, so nesting does not change the result or slow the steps.

### Chips to ship with the app

| Chip | Contents | Purpose |
| --- | --- | --- |
| pd14 | Four layers, one excitatory and one inhibitory population each | Has published numbers to check against |
| three-inh | The same layers with PV, SST and VIP | Exploring disinhibition |
| blank | Empty layers and the six pins | Starting a new design |

The three-inh chip can start from rough values or published ones. A [2021 paper](https://arxiv.org/pdf/2110.02883) describes a related model with three inhibitory types, and it is the place to start.

## Arrays of chips

Place a chip as an array, choose any number of rows and columns, then describe the wiring as a rule. Nobody draws the links by hand.

*Diagram: One rule connects 100 chips with 1,004 links (A 10 by 10 array: one selected chip and the neighbours its rule reaches)*

+ Connection rule: neighbours
  + From pin
  + To pin
  + Pattern
  + Strength
  + Delay
  + Edges
  + Connect to self
  + Preview
  + L2/3 out
  + Lateral in
  + Within 2 chips
  + Fades with distance
  + Grows with distance
  + Stop at the edge, or wrap around
  + No
  + 12 targets for the selected chip

The 10 by 10 grid is only an example, and the same rule works at any size. Hovering over any chip previews its targets before the network is built. Several rules can be stacked on one array, such as short-range excitation plus a wider, weaker one.

### Rules to offer

| Rule | Connects | Typical use |
| --- | --- | --- |
| One to one | Chip n to chip n of another array | One thalamus relay per column |
| Neighbours | Chips within a distance | Lateral connections in a sheet |
| Fading probability | Nearby chips often, far ones rarely | Realistic local wiring |
| Ring or chain | Each chip to the next | Sequences and travelling waves |
| Many to one | Blocks of chips to one higher chip | Building a hierarchy |
| Random | Any pair, with a set chance | Baseline to compare against |
| Everyone | All pairs | Fully connected groups |
| Table | Pairs listed in a spreadsheet file | Measured or custom wiring |
| Python function | Whatever the function returns | Anything else |

NEST takes a [similar approach for cells](https://nest-simulator.readthedocs.io/en/v3.8/tutorials/pynest_tutorial/part_4_spatially_structured_networks.html), with distance-based probability and shaped masks. Here the same idea applies to whole columns.

### Grid or code

Both, because they write the same rule into the same file. Use the panel for a regular pattern and Python for a parameter sweep or an unusual one.

```python
sheet = array("pd14", rows=10, cols=10)
sheet.connect("L2/3 out", "Lateral in",
              within(2), weight=fade(0.5), delay=1.5)
sheet.each(first_order_relay(), "Sensory in")
```

These names are a proposed interface, not an existing library.

### No caps

You choose the number of cells, columns, layers, wires and chips, and the app never refuses a size or warns about one. Only the memory and speed of the machine set a limit. A slow run is yours to accept.

The build has to respect this from the start:

- **Counting:** the engine uses 64-bit numbers for cells, wires and spikes, so large networks do not overflow a counter.
- **Drawing:** a huge array is drawn as a zoomable activity map, and single chips appear as you zoom in. The drawing never limits the network.
- **Recording:** you choose what to record, and long recordings go to disk instead of memory.

Chip size works like this:

- **One setting:** changing n resizes every population and keeps the layer proportions. Any population can also be set by hand.
- **Per chip:** columns in the same array can use different values of n.
- **On a server:** arrives with the long-run update. The engine runs the model file without the window, and the results open in the app afterwards.

Changing n also changes how many inputs each cell gets. A chip can keep its connection probabilities fixed or keep its inputs per cell fixed, and the inspector shows which one is in use.

## Drawing and code in sync

The drawing never talks to the code directly. Both read and write one model file, so neither can fall behind the other.

*Diagram: The canvas and the code both edit one model file (How drawing, code, engine and reports share one file)*

+ Canvas · Drag parts, draw wires · and change values
+ Model file (highlighted) · Parts, wires, rules, seed · The only source of truth
+ Python script · Loops, sweeps and · edits written by hand
+ C++ engine · Runs and steps the model
+ Report · Drawing, settings, results, model
+ Canvas → Model file: save
+ Model file → Canvas: redraw
+ Python script → Model file: build
+ Model file → Python script: outline
+ Model file → C++ engine
+ Model file → Report
+ C++ engine → Report: results

### From drawing to code

Saving on the canvas updates the model file and regenerates `outline.py`, a readable Python version of the drawing. Handwritten changes go in a second file, `edits.py`, which runs after it. Regenerating the outline therefore never destroys your work.

```python
# outline.py, written by the app
col = column("my-column")
col.L4.add("exc", kind="stellate", cells=n)
col.L4.add("pv", kind="pv", cells=n)
col.wire("L4.exc", "L4.pv", p=0.079, weight=87.8, delay=1.5)

# edits.py, written by you
for layer in col.layers:
    layer.pv.cells = round(layer.pv.cells * 1.2)
```

### From code to drawing

Running a script builds the same model file, and the canvas draws it. New parts are laid out by layer automatically. Positions live in a separate layout file, so moving a box never looks like a change to the science.

### When both change the same thing

Drawing from arbitrary Python has one limit: a loop that makes 50 wires cannot be edited wire by wire without breaking the loop. Three rules handle this:

1. Parts made by a script show a small code mark on the canvas.
2. Changing one on the canvas adds a line to `edits.py` in a section the app manages.
3. If a handwritten line sets the same value, the handwritten line wins and the app points to it.

### The files

| File | Holds | Written by |
| --- | --- | --- |
| `my-column.col.json` | Parts, wires, pins, learning rules, solver, seed | App or script |
| `my-column.layout.json` | Positions and colours | App |
| `outline.py` | Python version of the drawing | App |
| `edits.py` | Changes and sweeps | You, plus one app section |
| `plugins/` | Custom neurons and learning rules | You |

A short piece of the model file could look like this, where n stands for whatever count you choose for that population:

```json
{
  "format": 1,
  "populations": [
    {"id": "L5.exc", "kind": "pyramidal", "parts": 2, "cells": "n", "model": "izhikevich"},
    {"id": "L5.pv", "kind": "pv", "cells": "n", "model": "izhikevich"}
  ],
  "wires": [
    {"from": "L5.pv", "to": "L5.exc", "p": 0.373, "weight": -351.2,
     "delay": 0.8, "site": "soma", "learning": "none"}
  ],
  "pins": {"L5 out": "L5.exc"},
  "seed": 42
}
```

Plain text files work well with Git, so two people can see exactly what the other changed. Synapse could later generate these files and open its best columns here.

## Simulation engine

The engine uses a fixed time step, 0.1 ms by default, and delivers spikes through delay queues. This suits stepping: every press of Step advances the whole network by a known amount.

### What happens in one step

1. Read the spikes due to arrive now from each delay queue.
2. Add them to the synaptic currents of the target cells.
3. Advance every cell with its population’s solver.
4. Detect threshold crossings, reset those cells and start their refractory period.
5. Put the new spikes into the delay queues of their outgoing wires.
6. Update weights on wires that have a learning rule.
7. Hand recorder data to the interface.

The interface can pause between any two steps, then read or change any value. A change made while paused is logged, so the run can be repeated.

### Step-through first, long runs later

The first versions are built for watching. Step moves one time step, and Run plays the steps at a speed you choose, with every part visible as it changes.

A later update adds long runs, where the engine works at full speed without drawing and you open the recording afterwards. To make that possible, the step above lives entirely in the engine and never depends on the window. Watching calls it once per click, and a long run would call it in a loop. Both give the same spikes.

### Neuron models and their default solvers

Choosing a model picks a solver, and an Advanced setting overrides it. Brian2 works in a similar way: it [tries exact integration first](https://brian2.readthedocs.io/en/2.2/user/numerical_integration.html), then falls back to numerical methods. The steps below are starting points to confirm in testing.

| Model | Default solver | Step | Notes |
| --- | --- | --- | --- |
| LIF, current synapses | Exact | 0.1 ms | Linear, also with a passive dendrite, so no approximation is needed between spikes |
| LIF, conductance synapses | Exponential Euler | 0.1 ms | No longer linear with constant terms |
| Izhikevich | RK2 | 0.1 ms | Good default for varied firing patterns |
| AdEx | RK4 | 0.05 ms | The spike upstroke is steep |
| Hodgkin-Huxley | Exponential Euler | 0.01 ms | Later addition |

Dormand-Prince is a poor default for networks. It adapts its step around sharp changes, and in a large network some cell is nearly always spiking. It fits best as an option for studying one cell or checking another solver.

The model applies to the whole network at first. The file stores it per population, so mixed networks can come later without a format change.

### Learning rules

Learning rules live on wires, since they change synapses. Start with none, short-term depression and facilitation, and pair-based STDP. Oja and BCM come next. Reward-modulated and e-prop style rules need an extra signal, so the file reserves a field for a third factor.

Short-term plasticity belongs in the first set because the thalamus needs it. Driver and modulator synapses behave in opposite ways over a burst of spikes.

### Your own C++ and Python

- **C++ plug-in:** write a neuron or learning rule in one small file. The app compiles it, loads it and adds it to the parts list.
- **Python plug-in:** the same interface, working on a whole population at once. It is slower, but good for testing an idea before moving it to C++.
- **Bindings:** pybind11 connects the two languages. [nanobind](https://nanobind.readthedocs.io/en/latest/why.html), by the same author, is a leaner alternative, but Python never runs inside the time loop, so its speed gain matters little here.

### Interface toolkit

PySide6 (Qt for Python) is the suggested toolkit. It has a scene system suited to node editors, runs Python scripts in the same process, and keeps everything above the engine in one language.

### Windows and Linux

The app runs on both from the first version, with one codebase. Windows is where designs start, and Linux is where large projects run.

|  | Windows | Linux |
| --- | --- | --- |
| Main use | Drawing, stepping, smaller networks | Large networks and long runs |
| Window | Full app | Full app, or engine only on a server |
| Tuned for | Smooth stepping and drawing | Many processor cores and large memory |
| Size limits | None set by the app | None set by the app |

Moving a project is copying its folder. The model file, scripts and plug-in source are the same on both, so a chip drawn on Windows opens on Linux unchanged.

Four rules keep that true:

1. **One build setup:** CMake builds the engine with Visual Studio’s compiler on Windows and GCC or Clang on Linux.
2. **Share source, not compiled files:** a C++ plug-in is compiled on each machine the first time it is used. Windows needs Visual Studio Build Tools installed for this, while Python plug-ins need no compiler.
3. **Test both every time:** GitHub runs the engine tests on Windows and Linux for every change, so neither falls behind.
4. **Speed work stays inside the engine:** Linux tuning, such as using many cores, never changes the model file or the results it is meant to give.

The two systems may round the last digits differently, so a long run can drift apart in exact spike times. Compare firing rates across systems, and exact spikes only on the same machine.

## What a chip does: working with real data

Chips are there to do something with real data. The first job is small: tell two input patterns apart. The same setup then grows to pictures, sound or anything else, without rebuilding the network.

### Three parts around any network

| Part | Job | First version | Later |
| --- | --- | --- | --- |
| Source | Turns data into spikes | Two fixed patterns | MNIST, sound, sensor streams, CSV files |
| Network | Chips and arrays | One chip | Any size |
| Readout | Turns spikes into an answer | Which pattern was it? | Digit, sound, next step in a sequence |

Each part only knows its pins. A new dataset replaces the source and leaves the chips alone, and a new chip design can be tested on the same data.

### The first task

1. Two patterns of input spikes, A and B, go into **Sensory in**, one at a time.
2. The readout counts spikes from **L2/3 out** and guesses which pattern it saw.
3. The app shows the score, and you step through any wrong answer to see why.
4. Add noise, or make A and B more alike, until it fails. Then change the chip and try again.

### In the interface

- A **Data** panel lists the sources. Dropping in a file makes a new source and shows a preview of the spikes it will send.
- A **Task** panel joins a source, a network and a readout, and keeps the scores of past runs.
- Training and test data stay separate, so a score reflects patterns the network has not learned from.
- Making things bigger is one field: cells in a chip, or rows and columns in an array. The source spreads itself over the new size.

### In code

A new source is one small Python class. Once saved in `plugins/`, it appears in the Data panel like the built-in ones.

```python
class MySensor(Source):
    channels = 64

    def items(self):              # each example and its label
        yield from read_my_file()

    def spikes(self, item):       # one example into spikes
        return rate_code(item, channels=self.channels)

task = Task(source=MySensor(), network=sheet, readout=SpikeCount("L2/3 out"))
task.train()
print(task.test())
```

Changing the size of the network does not touch this code, and changing the source does not touch the network.

### Connecting to other systems

| Connection | How it plugs in |
| --- | --- |
| New dataset | A source plug-in |
| Live input, such as a microphone or camera | A source that keeps producing items |
| New way to read results | A readout plug-in |
| New neuron or learning rule | A C++ or Python plug-in |
| Brian2 or NEST | Export of the model file |
| Other tools, such as Synapse | They read and write the same model file |

These names are a proposed interface. The model file reserves a place for sources and readouts from stage 1, so adding them later breaks nothing.

## Picture input: a later update

Pictures such as MNIST digits enter through the first-order thalamus. The picture is cut into patches, each patch becomes spikes in one group of relay cells, and each group drives L4 of one column.

*Diagram: Each column sees one small patch of the picture (Picture input: patches, relays, columns and a readout)*

+ Picture · cut into patches
+ First-order relays · one group per patch
+ Columns · neighbours connected
+ Readout · which digit?
+ spikes · to L4 · spikes
+ spikes \[1\] → spikes \[1\]
+ spikes \[2\] → Readout

With 4 by 4 pixel patches, a 28 by 28 MNIST digit needs a 7 by 7 sheet of columns. That is one array and one one-to-one rule. Lateral wires let neighbouring columns combine their patches.

### Ways to turn pixels into spikes

| Method | How it works | Good for |
| --- | --- | --- |
| Rate | Brighter pixels spike more often | The simplest start |
| Contrast | “On” cells spike for light spots, “off” cells for dark spots | Closest to what the eye sends |
| Timing | Brighter pixels spike earlier | Fast answers from few spikes |
| Change | Spikes only where the picture changes | Video and moving shapes |

Suggested: start with rate, because it is easy to check, then add contrast. Each method is a setting on a new Picture part, and that part plugs into the relays like any stimulator.

### Getting it to learn

A [2015 study](https://pmc.ncbi.nlm.nih.gov/articles/PMC4522567) reached 95% on MNIST with spiking cells and no labels during learning. It used STDP, lateral inhibition and a firing threshold that adapts. It is a simpler network than a column, so it makes a good first target and not a promise of what columns will score.

The adaptive threshold matters because it stops a few cells from winning every time. It should join the learning rules when this update is built.

The readout is the last step. After learning, show labelled pictures, note which digit each cell responds to most, and let the cells vote on new ones.

### An order to try things in

1. A bar at two angles, into one column. You can step through this and see everything.
2. A few simple shapes, into a small sheet.
3. A handful of MNIST digits, still stepping through.
4. Full MNIST, once long runs exist. Learning needs many thousands of pictures, so stepping by hand will not get there.

The same path works for other senses. Sound can enter as one relay group per pitch band, and touch as one group per patch of skin.

## Checking the engine

A working animation does not prove the dynamics are right, so the engine is tested before the interface is built. Each level must pass before the next one starts.

| Level | Test | Pass condition |
| --- | --- | --- |
| 1 | One LIF cell, constant current | Firing rate matches the formula |
| 2 | One cell of each model, with two parts and with many, compared with Brian2 | Voltage traces agree, and the gap shrinks with a smaller step |
| 3 | Two cells, one synapse | Arrival time, size and shape are correct |
| 4 | Small network, wiring and delays exported to Brian2 | Early spike times agree within one step |
| 5 | Same network, long run | Rates, irregularity and synchrony agree |
| 6 | pd14 at published size, every input on the soma and coupling set to zero | Layer firing rates agree with the published model |

Levels 4 and 5 differ for a reason. Recurrent spiking networks amplify tiny rounding differences, so two correct simulators drift apart after a while. Exact spike matching only makes sense early in a run. After that, compare statistics.

Both simulators must use the same step, solver, wiring list, delays and order of operations. Exporting the wiring from the workbench avoids comparing two different random networks.

Every run stores its random seed, model file and engine version. The same three inputs should give the same spikes on the same machine.

Level 6 switches the dendrites off because the published model uses single-part cells. It checks the engine against known results. After that, pd14 runs with dendrites like any other chip and will behave differently from the paper.

For dendrites, [Dendrify](https://pmc.ncbi.nlm.nih.gov/articles/PMC9832130) is a useful reference. It adds simplified dendrites to Brian2.

## Reports to share

A report is one click from a finished run. It exports as a single HTML file, and the model travels inside it, so a friend can read the result and then open the same network.

Each report holds:

- A short note on what was tried and what happened
- The drawing of the chip and of any array
- A table of settings that differ from the parent chip
- The raster, firing rate per population, and any voltage traces
- Summary numbers: mean rate, spike irregularity and synchrony
- The seed, step, solver and engine version
- The model file, its plug-ins and its scripts

Opening a friend’s report offers **Open as copy** and **Compare with mine**. Compare puts two rasters side by side and lists every setting that differs. That turns a shared result into a clear next experiment.

The app asks before it runs any script or plug-in from a report, because those are programs and not only data.

## Build plan

The work splits into seven stages, and each one leaves something usable. The first four make version one. The full tool is more than one month of work for two Kiro accounts.

| Stage | Build | Finished when |
| --- | --- | --- |
| 1. Model file | Format, starting values with mean, variance and range, chips inside chips, layers that split, checker, four example files | A broken file gives a clear error |
| 2. Engine core | LIF and Izhikevich with dendrites of any number of parts, synapses, delays, stepping, Python bindings | Test levels 1 to 4 pass on Windows and Linux |
| 3. Canvas | Layers, parts, wires, inspector, save and load | A column can be drawn, saved and reopened |
| 4. Live view | Run, pause, step, raster, first-order thalamus | A pulse can be followed layer by layer |
| 5. Chips and code | Pins, chip library, first task, grouping and nested chips, splitting layers, Python outline, script to canvas | A chip can be reused, edited from both sides, and scored on telling two patterns apart |
| 6. Arrays | Grids, connection rules, sheet view | An array of any size connects from one rule |
| 7. Research tools | Higher-order thalamus, active dendrites, STDP, plug-ins for data and models, reports, compare | A friend can open and repeat a result |

**New order since Dec 29, 2026.** Stages 1 to 4 are built. From stage 5 on, learning comes first: 5 learning, 6 training runs, 7 the pattern task, 8 chips and code, 9 arrays, then the rest. The table in `stage-5.md` replaces rows 5 to 7 here. Where an older document says stage 5, 6 or 7, it means the old order.

### Splitting it between two accounts

- **First account:** stages 1 and 2. This is the part that must be correct.
- **Second account:** stages 3 and 4, built against the finished file format.
- **Later months:** stages 5 to 7, split by feature.

Each person works from their own Kiro account and a shared GitHub repository. Unused student credits [do not roll over](https://kiro.dev/students/terms-2026/), so it pays to have the stage 1 spec ready before a month ends.

Give Kiro one stage at a time, with its “finished when” line as the acceptance test. Ask for the tests first. Do not give it this whole report as a single task.

### Left out of version one

Hodgkin-Huxley, a custom scripting language, graphics-card acceleration, branching dendrites, distributions other than Gaussian, and 3D views.

### Updates after the seven stages

1. **Long runs:** full-speed runs without the window, tuned for Linux servers with many cores.
2. **Sensory input:** the Picture part, pixel-to-spike methods, adaptive threshold and readout. Small tests can come earlier, but full MNIST needs long runs first.

## Sources

- [Usrey and Sherman, Corticofugal circuits](https://pmc.ncbi.nlm.nih.gov/articles/PMC6131091): first and higher order thalamus, layer 5 and layer 6 pathways
- [Potjans and Diesmann, The cell-type specific cortical microcircuit](https://pmc.ncbi.nlm.nih.gov/articles/PMC3920768): population sizes, connection probabilities, weights and delays
- [Pfeffer and others, Inhibition of inhibition in visual cortex](https://pmc.ncbi.nlm.nih.gov/articles/PMC3729586): PV, SST and VIP targets
- [NEST spatial networks tutorial](https://nest-simulator.readthedocs.io/en/v3.8/tutorials/pynest_tutorial/part_4_spatially_structured_networks.html): connection rules and masks

Read only as abstracts or search excerpts:

- [Carroll and others, Layer 5 of cortex innervates the thalamic reticular nucleus in mice](https://par.nsf.gov/servlets/purl/10422537)
- [POm input to barrel cortex](https://pmc.ncbi.nlm.nih.gov/articles/PMC6093433)
- [Connectivity concepts in neuronal network modeling](https://arxiv.org/pdf/2110.02883)
- [PV and VIP to SST connections, 2026](https://link.springer.com/10.1038/s42003-026-10418-2)
- [Brian2 numerical integration](https://brian2.readthedocs.io/en/2.2/user/numerical_integration.html)
- [nanobind documentation](https://nanobind.readthedocs.io/en/latest/why.html)
- [Kiro student terms](https://kiro.dev/students/terms-2026/)

* [Two-part models of L5 pyramidal cells](https://pmc.ncbi.nlm.nih.gov/articles/PMC4131408)
* [Networks with dendritic calcium spikes](https://arxiv.org/html/2508.08405)
* [Dendrify, dendrites for spiking networks](https://pmc.ncbi.nlm.nih.gov/articles/PMC9832130)
* [Diehl and Cook, digit recognition with STDP](https://pmc.ncbi.nlm.nih.gov/articles/PMC4522567)

- [Neuronal Dynamics, the cable equation](https://neuronaldynamics.epfl.ch/online/Ch3.S2.html)

* [Human L2 and L3 cell types](https://pmc.ncbi.nlm.nih.gov/articles/PMC8494638)
* [L2/3 cells and depth in mouse visual cortex](https://www.biorxiv.org/content/10.1101/2021.10.13.464276v1.full)

Solver steps and the build stages are design proposals, not published values.

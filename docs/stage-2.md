# Column workbench: stage 2 spec, the engine

Dec 25, 2026 · @Rowan

Stage 2 builds the C++ engine that runs a flattened network one time step at a time, with a Python package on top.

It takes the output of `colfile.flatten` from [stage 1](https://claude.ai/artifact/R6nsW69pckbAdyVhhmo1bF). Where this spec and the [design report](https://claude.ai/artifact/A3BS19TmJuvAMttVFThhvk) differ, this spec wins.

## Scope

| In stage 2 | Not in stage 2 |
| --- | --- |
| `lif` and `izhikevich` cells, and your own models written in Python | Compiling your own C++ models inside the app, stage 7 |
| Dendrites with any number of parts | Active dendrites, stage 7 |
| Exponential and alpha synapses, with delays | Short-term change and STDP, stage 7 |
| All six wiring rules | Arrays of chips, stage 6 |
| Spreads on any setting | Distributions other than Gaussian |
| Step, run, look inside, change values, go back | Drawing any of it, stages 3 and 4 |
| Background input, stimulators, recorders, probes | Pictures as input |
| One processor core | Many cores, in the later long-run update |

If a file uses something from the right-hand column, the engine refuses to start and says which stage brings it. It never ignores a setting quietly.

**Done means:** test levels 1 to 4 pass on Windows and Linux, and `pair` can be stepped, inspected and rewound from Python.

**Built on Dec 26, 2026.** Test levels 1 to 4 pass on Windows and Linux. See Results for the numbers.

## Design

Python handles everything with names. C++ only sees plain arrays and never opens a file.

*Diagram: Python builds the network once, then C++ does every step (How a chip file becomes a running network)*

colfile, stage 1 · Reads, checks and flattens · the chip file\
Plan, in Python · Turns names and settings into · plain arrays and picks solvers\
Build, in C++ · Draws synapses, weights, · delays and cell settings\
Engine, in C++ · One call moves the whole network one time step · Cells · a voltage for each part · Synapses · target, weight, delay · Spikes on the way · sorted by arrival step · History · saved states and edits\
Python: step, run, read a value, change a value, go back

### Main decisions

| Topic | Decision | Reason |
| --- | --- | --- |
| Time | Fixed step, 0.1 ms by default, kept as a whole number of steps | Time never drifts from rounding |
| Numbers | 64-bit floating point everywhere | Closest match to Brian2, and simple |
| Randomness | Every random number is worked out from its place, not from the one before it | Pausing, going back or adding a wire cannot shift the others |
| Dendrites | Solved together with the soma | Any number of parts stays stable at 0.1 ms |
| Sign | Weights stay positive, and the source’s `effect` makes them add or subtract | Same rule as the file |
| Limits | None. A network that does not fit in memory gives a clear error with the size it needed | No caps |
| Binding | pybind11 | Python stays outside the time loop, so a leaner binding would gain little |
| Installing | GitHub builds ready-made packages for Windows and Linux | You never need a C++ compiler to use it |

### Folder layout

```text
engine/
  colengine/          the Python package
    engine.py         Engine, the class you use
    plan.py           flat network to arrays, and solver choice
    model.py          neuron models written in Python
    export.py         writes the same network as a Brian2 script
  src/                the C++ code
    random.hpp        random numbers and the Gaussian
    build.hpp         wiring rules
    cells.hpp         voltages, synaptic currents and dendrites
    network.hpp       one step, spikes on the way, saved states
    models/           one file for each neuron model
    solvers/          one file for each numerical method
    bindings.cpp      the bridge to Python
  tests/
  README.md           how to install and use it
```

## One time step

Step k moves the network from time (k − 1)h to kh, where h is the step length. This order never changes, because a different order gives different spikes:

1. **Arrivals:** add every spike due at time (k − 1)h to the synaptic current of its target part.
2. **Input:** work out background spikes and stimulator current for this step.
3. **Cells:** move every voltage and synaptic current forward by h.
4. **Spikes:** find cells at or above threshold, reset them and start their refractory period.
5. **Send:** put each new spike on its way, with its delay counted in whole steps.
6. **Record:** hand spikes and voltages to the recorders and probes.

Two details matter when comparing with other simulators:

- **Spike time:** a spike found in step k has time kh. With a delay of d steps it is added at the start of step k + d + 1, so the current jumps exactly d steps after the spike.
- **Refractory period:** the soma stays at its reset voltage for the next r steps, where r is the refractory time divided by h and rounded. Synaptic currents and dendrites keep moving during that time.

Brian2 labels the same spike one step earlier, and its refractory period ends one step sooner. The export therefore adds one step to Brian2’s refractory time, and the comparison shifts its spike times by one step.

Times are rounded to the nearest step. A delay is at least one step, so a draw below that, or below zero, becomes one step.

## Cells, dendrites and synapses

Units are the file’s own: mV, ms, pA, pF and nS. These fit together with no conversion factors, because nS × mV = pA and pA × ms ÷ pF = mV. Two things do need converting: dendrite sizes and resistances, which use µm, Ω·cm² and µF/cm², and rates in Hz, which count per second and not per ms.

### Soma

```latex
\text{lif:}\quad C\frac{dV}{dt} = -\frac{C}{\tau_m}(V - E_{leak}) + I
```

```latex
\text{izhikevich:}\quad C\frac{dv}{dt} = k(v - v_{rest})(v - v_{threshold}) - u + I, \qquad \frac{du}{dt} = a\big(b(v - v_{rest}) - u\big)
```

A `lif` cell spikes when V reaches `threshold`, then V becomes `reset`. An `izhikevich` cell spikes when v reaches `v_peak`, then v becomes `c` and u grows by `d`. It has no refractory period, and u starts at b(v − v\_rest).

### Dendrite

The dendrite is a cylinder cut into m = `parts` − 1 equal pieces of length ℓ. Each piece has its own voltage, a leak, a capacitance and a link to its neighbours:

```latex
C_i\frac{dV_i}{dt} = -g_i(V_i - \text{rest}) + \sum_{j\,\text{next to}\,i} g_{ij}(V_j - V_i) + I_i
```

With diameter D, and `auto` coupling:

| Quantity | Value |
| --- | --- |
| Leak of a piece | πDℓ ÷ `membrane_resistance` |
| Capacitance of a piece | πDℓ × `membrane_capacitance` |
| Link between two pieces | πD² ÷ (4 × `inner_resistance` × ℓ) |
| Link between the soma and the first piece | Twice that, because only half a piece lies between them |

A number in `coupling` replaces every link. The soma receives the link current too, so whatever leaves one part arrives in the other.

**Starting voltage:** every part of a cell starts at the cell’s `start_voltage`. Where the flat network says `"resting"`, for `rest` or `start_voltage`, use that same cell’s own resting voltage and do not draw a new one.

For a default two-part cell, the leak is 2.5133 nS, the capacitance is 25.133 pF and the link to the soma is 25.133 nS.

### Where a wire lands

- `soma` is part 0.
- `distance` x picks the piece that contains x, where 0 is next to the soma and 1 is the tip.
- `layer` divides the dendrite evenly between the cell’s own layer and every standard layer above it up to L1, whether or not the chip has cells there. The wire lands in the middle of its layer’s stretch. In a layer that is apart, each sublayer has its own stretch, and a cell in a sublayer starts from that one. The flat network lists each population’s stretches in order as reaches, for example L3, L2, L1. Naming a whole layer that is apart lands in the middle of all its sublayers. If one wire covers several parts and names a sublayer above or below some of them, a cell that does not reach it takes the input in its own stretch.

### Synapses

Each part has one current for each different synapse shape and time constant that reaches it. A spike with weight w adds:

| Shape | Current after a spike | Peak |
| --- | --- | --- |
| `exponential` | w e^(−t/τ) | w, at once |
| `alpha` | w (t/τ) e^(1 − t/τ) | w, after τ |

Inhibition subtracts the same shape.

### Devices

| Device | What it does each step |
| --- | --- |
| `background` | Each target cell gets a random number of spikes, on average `rate` × `inputs` × h |
| `stimulator`, `spikes` | Each target cell gets its own random spikes at `size` Hz between start and start + length |
| `stimulator`, `current` | Adds `size` pA between start and start + length. The wire’s weight multiplies it, and 1 leaves it alone |
| `stimulator`, `pulse` | Adds `size` pA once, at start, to the synaptic current, so it fades like one strong spike. The weight multiplies it |

The file format does not yet say how `pulse` differs from `current`, so the last two rows are a proposal.

- **Sign:** devices always add. To push a cell down, give a `current` or `pulse` a negative `size`. A negative rate is an error.
- **Random spikes:** the key uses the wire’s path and the field `spikes`, so two wires from one device give independent spikes. One uniform number becomes a count by adding up Poisson chances from 0 until they pass it. A mean above 500 is split into equal draws with the fields `spikes`, `spikes2` and so on.
- **Weight and delay:** each target cell gets one weight and one delay for its spikes from that wire. For background, every one of the inputs has its own weight, so the cell gets their average, and a spread in weight mostly cancels out. The delay moves the start and end of the input.
- **Pulse:** `length` has no effect.
- **Recorder, `rate`:** spikes per second per cell, averaged over 10 ms windows. The window can be changed in Python.
- **Probe:** the voltage of every part of that cell after each step. In a step with a spike, it shows the reset value.

### Solvers

| Solver | Method | Used by `auto` for |
| --- | --- | --- |
| `exact` | Matrix exponential, no error between spikes | `lif` with up to 8 parts |
| `implicit` | Backward Euler over the whole cell, solved in one pass from tip to soma | `lif` with more than 8 parts, `izhikevich` with more than 2 |
| `rk2` | Midpoint method | `izhikevich` with 1 or 2 parts |
| `rk4`, `exponential_euler` | Standard forms | Never, only when chosen |
| `dormand_prince` | Not in stage 2 |  |

The switch at 8 parts is about speed: exact work grows with the square of the parts, implicit work grows evenly. For `izhikevich`, the implicit solver uses the slope of the voltage curve at the start of the step, so it still needs only one pass. A solver that cannot handle a model, such as `exact` for `izhikevich`, gives an error.

- **Exponential Euler** works for `lif` only. It treats the other parts and the synaptic current as fixed during a step. It never blows up, but with many short parts it is slow to settle, so it is not accurate there.
- **Implicit is less accurate than exact.** At 0.1 ms, a small response through 9 parts peaks 1.3% too low and 0.1 ms late. Halving the step roughly halves that.
- **Unstable choices are refused.** `rk2 and rk4` blow up when parts are short and tightly linked. The engine works out the largest safe step at the start, and gives an error that names it. For `izhikevich` with `implicit`, a steep part of the voltage curve is handled by splitting that cell’s step into smaller ones.

### Adding a solver later

Stage 2 has only the solvers above. Each one is a separate piece of code, so another can be added without touching the cells, the wiring or the step.

- **What a solver gets:** the state of the cells, the step length, and three things every cell model provides: its slope, how that slope changes with voltage, and its matrix if it is linear.
- **What a solver says:** its name, and which of those three it needs. The engine uses that to refuse a model it cannot handle.
- **What it takes to add one:** one new file in `engine/solvers/`, one line in the engine’s solver list, and its name in stage 1’s `fields.py`.
- **How it is checked:** the tests run every solver in the list against the known answers, so a new one is tested as soon as it is listed.

A solver always moves cells forward by one full step. One that picks its own step size, such as `dormand_prince`, takes smaller steps inside that one.

### Using another neuron model

Cells have the same kind of slot. A model says what it is, and the engine supplies the dendrite, synapses, wiring, spreads and stepping.

**What a model provides:**

- Its settings, each with a unit, a default and bounds
- Its variables, such as v and u, and where they start
- How fast each variable changes, given the input current
- When it spikes, and what the spike resets
- Which setting is its resting voltage
- If it can, how its slope changes with voltage, which `implicit` needs

**Two ways to add one:**

| Way | How | Speed |
| --- | --- | --- |
| Python | Write a small class and pass it in. The chip file calls it `plugin:name`. No compiler needed | Slower, good for trying ideas |
| C++ | One new file in `engine/models/` and one table in stage 1’s `fields.py` | Full speed |

```python
class Quadratic:
    settings = {"C": 100, "k": 0.7, "rest": -60, "threshold": -40, "peak": 35, "reset": -50}
    resting = "rest"

    def slope(self, v, current, s):         # every cell of the population at once
        return (s.k * (v - s.rest) * (v - s.threshold) + current) / s.C

    def spikes(self, v, s):
        return v >= s.peak

    def after_spike(self, v, s):
        return s.reset

net = Engine("my-chip.col.json", models={"quadratic": Quadratic})
```

The engine only runs a class you pass in yourself. It never runs code because a chip file names it.

## Building the network

The same file and seed must give the same wiring on Windows and Linux. C++’s own Gaussian cannot do that, because [each compiler may write it differently](https://www.open-std.org/jtc1/sc22/wg21/docs/papers/2020/p2059r0.pdf). So the engine has its own.

### Random numbers

The generator is Philox4x32 with 10 rounds. It turns a key and a position into random bits, with nothing to remember between calls:

- **Key:** the 64-bit result of `make_seed(run_seed, path, field)`, low half first.
- **Position:** two 64-bit numbers, i and t. For settings, i is the cell or synapse and t counts redraws. For devices, i is the target cell and t is the step. Cells count from 0 inside their population, or inside their part for a setting in own\_seeds.
- **Uniform:** join the first two outputs, low half first, drop the lowest 11 bits, add 0.5 and multiply by 2⁻⁵³. The result is never 0 or 1.
- **Gaussian:** put that through the inverse normal curve, using Wichura’s AS241 formula and the engine’s own logarithm.

The wiring code uses only operations that every processor rounds the same way, and is compiled with fused multiply-add off.

### Settings with a spread

A draw outside `min` and `max` is drawn again with the next t. So is one the format does not allow, such as a negative weight or capacitance. A part of a split layer uses its whole population’s path and its place in it, except for the settings listed in `own_seeds`.

### Wiring rules

Each wire uses its own seed with the field name `cells`.

| Rule | How pairs are picked |
| --- | --- |
| `random` | Walk through all pairs, source by source, jumping ahead by 1 + floor(ln u ÷ ln(1 − p)) |
| `random_multi` | Make the total from stage 1’s `synapse_count`, each with a random source and target |
| `fixed_in`, `fixed_out` | Each cell picks `count` different partners |
| `one_to_one` | Cell i to cell i |
| `all` | Every pair |

- When `self` is false, a cell never picks itself. It is left out of the walk, or drawn again.
- If `count` is larger than the number of possible partners, the engine stops with an error that names the wire.
- A wire without a sub list picks from the whole population even when its layer is apart, so splitting a layer leaves its wiring untouched.

Four details, so that two people writing this get the same network:

- **`random_multi`:** synapse i takes its source from the first two Philox outputs and its target from the last two, each as floor(u × cells). t counts the draws thrown away.
- **`fixed_in` and `fixed_out`:** cell i draws partners as floor(u × cells) with t = 0, 1, 2 and so on, skipping any it already has.
- **`random` with p of 0 or 1:** 0 makes nothing and 1 makes every pair.
- **`one_to_one` onto the same population:** each cell’s only partner is itself, so it needs `self` to be true. Otherwise it is an error.

### Memory

Each synapse takes 16 bytes: target, delay and weight. The 300 million synapses of full-size pd14 need about 4.8 GB, and at n = 500 its 12,599 synapses need 0.2 MB. Building needs some room on top, so full size takes about 6.2 GB in all. Cells and saved states are small next to that. A population above 4 billion cells switches to wider targets, so this is not a cap.

## Using it from Python

```python
from colengine import Engine

net = Engine("examples/pair.col.json")      # or a chip that is not saved yet
net.step()                                  # one time step
net.run(50)                                 # 50 ms
net.time                                    # 50.1

exc = net["L5.exc"]
exc.v                                       # soma voltages, one for each cell
exc.parts_v                                 # every part: cells by parts
exc.spiked                                  # who spiked in the last step
net["w1"].pairs, net["w1"].weight, net["w1"].delay

exc.set(threshold=-52, cells=[0, 1])        # change values while paused
net["w1"].set(weight=120)
net.back(10)                                # rewind 10 ms
net.edits                                   # every change, with its time
net.spikes                                  # times and cells recorded so far
```

- **Reading gives a copy.** Values change only through `set`, so every change is checked and logged.
- **Going back** loads the nearest saved state and plays forward from there. A state is saved every 10 ms, for the last 1,000 ms. Both numbers are settings. Going back further than that works too, but replays from the start, so it takes longer.
- **Edits after the point you go back to are dropped,** as with undo. `net.edits` can be saved and played again on a fresh network.
- **Names** are the flat paths from stage 1, such as `area1/L5.exc` or `L23.exc@L2`. A wrong name suggests the closest one.

## Requirements

Each line should have at least one test that names its number.

### 1. Starting

- 1.1 WHEN a chip file has problems, the engine SHALL raise stage 1’s list of problems and build nothing.
- 1.2 WHEN a network uses something from a later stage, the engine SHALL name it and the stage, and build nothing.
- 1.3 WHEN the network does not fit in memory, the engine SHALL say how much it needed.
- 1.4 The engine SHALL never refuse or warn because a network is large.

### 2. Repeatable

- 2.1 The same file and seed SHALL give the same pairs, weights, delays and cell settings on Windows and Linux.
- 2.2 The same file, seed and edits SHALL give the same spikes on the same computer.
- 2.3 WHEN a wire is added, no other wire’s random numbers SHALL change.
- 2.4 `step()` called many times SHALL give exactly the same result as one `run`.

### 3. Stepping

- 3.1 `step` SHALL follow the six-part order in this spec.
- 3.2 WHEN the network goes back and forward again with no edits, every value SHALL be identical.
- 3.3 WHEN a value is changed, it SHALL be checked by stage 1’s bounds and added to `edits`.
- 3.4 WHEN `edits` are played on a fresh network, the result SHALL be identical.

### 4. Correct

- 4.1 Every known answer in this spec SHALL be met.
- 4.2 WHEN the step gets smaller, `implicit` and `rk2` SHALL get closer to the reference.
- 4.3 A cell with any number of parts SHALL stay stable at a 0.1 ms step when solved with `exact` or `implicit`.
- 4.4 Adding a solver SHALL need no change to the cell models, the wiring or the order of a step. A small test-only solver SHALL prove it.
- 4.5 Adding a neuron model SHALL need no change to the solvers, the dendrite, the wiring or the order of a step. The tests SHALL write izhikevich again as a Python model and get the same spikes as the built-in one.
- 4.6 WHEN a chosen solver would be unstable, the engine SHALL refuse to start and name the largest safe step.

### 5. Checking against Brian2

- 5.1 `export_brian2` SHALL write a script holding the same pairs, weights, delays and settings, not a new random network.
- 5.2 Early spikes SHALL agree with Brian2 within one step.

### 6. Installing

- 6.1 Installing on Windows or Linux SHALL not need a compiler.

It works with Python 3.11 to 3.14 and needs only NumPy and `colfile`. The ready-made packages are attached to each release on GitHub, and `engine/README.md` has the lines to type.

## Tests and known answers

These numbers come from formulas and small separate scripts, before any engine code exists. The LIF, synapse, two-part cell and Izhikevich answers were also run in Brian2 2.11 and agree. Never change one to make a test pass.

**The test decides the setup.** If the reference has no dendrite, test without one. If it has one, test with one. The same goes for the model, the step and the input. Never pick the setup because it scores better.

### Random numbers

| Input | Result |
| --- | --- |
| Philox, key and position all 0 | 6627e8d5 e169c58d bc57ac4c 9b00dbd8 |
| Philox, every bit 1 | 408f276d 41c83b0e a20bc7c6 6d5451fd |
| Seed 42, `L5.exc`, `threshold`, i = 0, uniform | 0.5632430462147604 |
| The same, i = 1 | 0.4836274363015331 |
| The same, i = 0, Gaussian | 0.159196695120 |
| The same, i = 1, Gaussian | −0.041051458319 |

Match Gaussians to 12 decimal places.

### Wiring of `pair`, seed 0

| Item | Expected |
| --- | --- |
| Synapses | 96 |
| First four pairs, counting cells from 0 | (0, 9), (2, 6), (5, 9), (5, 16) |
| Last pair | (79, 17) |
| First three weights | 90.777436, 101.684649, 77.025121 pA |

The average over many seeds is 80 × 20 × 0.06 = 96. This seed happens to land on it exactly.

### Level 1: one `lif` cell, 500 pA

The cell has one part and starts at rest, with the current on from time 0. The first spike is at step 139, then one every 159 steps, giving 63 spikes in 1,000 ms. The formula gives 15.863 ms between spikes, and the engine’s 15.9 ms is that rounded up to a whole step.

### Level 2: dendrites and Izhikevich

A steady 100 pA into the tip of a default dendrite, on a `lif` cell held below threshold. Voltages are above rest:

| Parts | Soma, mV | Tip, mV |
| --- | --- | --- |
| 2 | 3.331859 | 6.646121 |
| 3 | 3.321447 | 8.525975 |
| 9 | 3.318093 | 9.983125 |
| 33 | 3.317882 | 10.353950 |
| 129 | 3.317869 | 10.447068 |
| Cable formula | 3.317868 | 10.478144 |

The tip rises with more parts because the last piece gets smaller, so its middle sits closer to the true end.

An `izhikevich` cell with one part and default settings, starting at rest, with 100 pA for 1,000 ms:

| Step | Spikes | First three, ms |
| --- | --- | --- |
| 0.1 ms, `rk2` | 13 | 48.2, 121.7, 197.6 |
| 0.001 ms, `rk2` | 13 | 48.181, 121.645, 197.767 |

**Against published values.** The [published regular spiking cell](https://d-arora.github.io/Doing-Physics-With-Matlab/mpDocs/ns802.htm) has no dendrite, so this test has none:

| Property | Published | This model |
| --- | --- | --- |
| Smallest steady current that makes it fire | 50 pA | 51.4 pA |
| Input resistance | 80 MΩ | 83.3 MΩ |
| Rate at 60 pA | 4.4 Hz | 4.4 Hz |
| Rate at 80 pA | 8.9 Hz | 8.9 Hz |
| Rate at 100 pA | 13.1 Hz | 13.2 Hz |

The first two are properties of the cell. The rates come from that page’s own simulation of the same equations. The page was read by an automated tool.

The same cell with its default dendrite, 100 pA into the soma. No published data uses this setup, so it is only compared with itself at smaller steps:

| Step | Spikes | First three, ms |
| --- | --- | --- |
| 0.1 ms, `rk2` | 20 | 92.8, 119.1, 175.8 |
| 0.01 ms, `rk2` | 18 | 92.79, 119.17, 199.55 |
| 0.0002 ms, `rk2` | 18 | 92.786, 119.272, 201.859 |

This cell bursts and is sensitive to tiny errors, so at 0.1 ms its later spikes are not exact. Test the first two spikes to 0.3 ms, and the third only at 0.01 ms, to 3 ms. Use a smaller step when exact burst timing matters.

### Level 3: one synapse, 87.8 pA, exponential, 0.5 ms

| Case | Peak at the soma | Steps after arrival |
| --- | --- | --- |
| Onto the soma, one part | 0.149977 mV | 16 |
| Alpha shape, one part | 0.391845 mV | 24 |
| Onto the dendrite, two parts | 0.114110 mV | 30 |

In the last case the dendrite itself peaks at 0.849550 mV after 7 steps. The first case matches the paper, which reports 0.15 mV for this weight.

### Level 4: small networks against Brian2

Run `pair` with a background device on each population, exported with the same wiring and the same background spikes. Compare every spike in the first 100 ms. Do the same with an `izhikevich` version and with one inhibitory wire back.

### Properties

- Stepping, going back and stepping again gives identical state, from any point.
- In every wiring rule, each pair is inside the two populations, and each cell gets or makes exactly the number of connections its rule promises.
- With no input and every cell at rest, nothing ever moves.
- In a cell that never spikes, responses add up: input A and B together gives A alone plus B alone.

## Results

**Against Brian2, level 4.** Every spike in 100 ms is in the same step, with the same wiring and input:

| Network | Spikes | Different |
| --- | --- | --- |
| `pair` with `lif` cells | 1,027 | 0 |
| `pair` with `izhikevich` cells | 1,359 | 0 |
| Four-part dendrites, alpha synapses, a current and a pulse | 349 | 0 |

**Against the published column, level 6.** Full-size pd14, 77,169 cells and 300 million synapses, with dendrites switched off as in the paper. Rates are spikes per second per cell over 2 seconds, after 1 second to settle:

| Population | [Paper](https://pmc.ncbi.nlm.nih.gov/articles/PMC3920768) | Engine |
| --- | --- | --- |
| L23.exc | 0.86 | 1.06 |
| L4.exc | 4.45 | 4.45 |
| L5.exc | 7.59 | 7.63 |
| L6.exc | 1.09 | 1.08 |
| L23.inh | not given | 3.11 |
| L4.inh | not given | 5.93 |
| L5.inh | not given | 8.77 |
| L6.inh | not given | 7.85 |

This is one run with one seed, so L23.exc being higher may be chance or a small difference in setup. The paper’s inhibitory rates are only in its figures. The first run gave 1.63 for L6.exc, which showed that this spec treated a background weight wrongly. That is fixed above.

**Speed on one core of a cloud computer, for 100 ms of pd14:**

| Cells | Build | Run |
| --- | --- | --- |
| 500 | under 0.1 s | 0.02 s |
| 5,000 | 0.1 s | 0.24 s |
| 20,000 | 2.6 s | 1.0 s |
| 77,169 | 51 s | 3.8 s |

## Tasks

Each task ends with its tests passing on Windows and Linux, and with a push.

1. Set up the C++ build, the Python package and GitHub builds for both systems. *Requirement 6*
2. Write random numbers and match the known answers. *Requirement 2*
3. Write the plan step and the wiring rules, and match `pair`. *Requirements 1 and 2*
4. Write the `lif` cell and stepping, and pass level 1. *Requirement 3*
5. Add synapses and delays, and pass level 3 for one part. *Requirement 4*
6. Add dendrites, and pass the rest of levels 2 and 3. *Requirement 4*
7. Add `izhikevich`, the other solvers, Python models and the slots for future ones. *Requirement 4*
8. Add devices, recorders and probes.
9. Add `set`, `edits` and `back`. *Requirement 3*
10. Write the Brian2 export and pass level 4. *Requirement 5*
11. Run pd14 at n = 500 and at full size, and record the time and memory each takes.
12. Write a short guide with one example to follow.

## Choices to confirm

Each has a default that is already written into this spec. Work can start on the defaults, and the first two are easy to change until task 8.

| Question | Default |
| --- | --- |
| What is a `pulse`, next to a `current`? | A pulse is one kick at the start. A current stays on for its length |
| How does a stimulator’s weight act for those two? | It multiplies the current, so 1 leaves it alone |
| May a cell pick the same partner twice in `fixed_in` and `fixed_out`? | No |
| Should going back be part of stage 2? | Yes, because it is much harder to add later |

## Sources

- [Potjans and Diesmann, 2014](https://pmc.ncbi.nlm.nih.gov/articles/PMC3920768): the 0.15 mV response, cell settings and 0.1 ms step
- [Make Pseudo-random Numbers Portable, C++ committee paper](https://www.open-std.org/jtc1/sc22/wg21/docs/papers/2020/p2059r0.pdf): why C++’s own Gaussian is not used. Read as a search excerpt
- [Phase-locked states of Izhikevich neurons](https://arxiv.org/pdf/2610.04025): confirms the regular spiking values, except b, which it varies from −2 to 5
- [Design report](https://claude.ai/artifact/A3BS19TmJuvAMttVFThhvk): the order of a step, the test levels and the cable formula

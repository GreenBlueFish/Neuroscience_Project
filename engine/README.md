# colengine

Runs a chip from `colfile` one time step at a time. The stepping is C++, and everything
else is Python. `docs/stage-2.md` says exactly what happens in a step.

## Install

You need no compiler. From the repo folder, install `colfile` and then the package for
your system from the [latest release](https://github.com/GreenBlueFish/Neuroscience_Project/releases):

```
python -m pip install -e .
python -m pip install colengine --no-index --no-deps --find-links https://github.com/GreenBlueFish/Neuroscience_Project/releases/expanded_assets/engine-v0.3.0
python -m pip install numpy
```

## A first look

Start with one excitatory cell type and one inhibitory one, and send in a current:

```python
from colengine import Engine
from colfile import read

chip = read("examples/pair.col.json")
chip["devices"] = [{"id": "push", "kind": "stimulator", "pattern": "current",
                    "start": 5, "length": 100, "size": 450}]
chip["wires"].append({"id": "push-in", "from": "push", "to": "L5.exc", "weight": 1, "delay": 0.1})

net = Engine("examples/pair.col.json", chip)
net.step()                              # one step of 0.1 ms
net.run(29.9)                           # 30 ms so far

exc = net["L5.exc"]
print(exc)                              # what it is and which solver it uses
print(exc.v[:3])                        # soma voltages of three cells
print(exc.parts_v[0])                   # soma and dendrite of the first cell
times, cells = exc.spikes
print(len(times), "spikes so far")
```

Look at the wire between them, change something, and take it back:

```python
print(net["w1"].pairs[:3])              # who connects to whom
exc.set(threshold=-52, cells=[0, 1])    # only these two cells
net["w1"].set(weight=200)
net.run(20)
net.back(30)                            # to 20 ms, before both changes
print(net.time, exc.threshold[0], net.edits)
```

`net.paths` lists every name. A wrong name or setting suggests the closest one.

## While it runs

Keep the network going and reach in without starting over:

```python
exc.fire([0, 1, 2])                     # these cells fire in the next step
net.step()
print(net.recent(net.time - 5)["L5.exc"])       # only the spikes of the last 5 ms
print(exc.partners(0))                  # everything one cell connects to
print(exc.partners(0, incoming=True))   # and everything that connects to it
watch = net.add_probe("watch", "L5.pv", cell=2)
net.run(10)
print(watch.times[0], watch.v[-1])      # it listens from the moment you add it
```

After editing the chip, hand it over. Every cell gets the value it would have in a new network:

```python
chip["devices"][0]["size"] = 500
print(net.update("examples/pair.col.json", chip))       # None, so the run goes on
chip["n"] += 1
print(net.update("examples/pair.col.json", chip))       # says what needs a new network
```

Every change and every pulse is in `net.edits`. Build the same network again and call
`play(edits)` to repeat a run exactly.

For long runs, `net.saving(None, spikes=100)` stops saving states and keeps only about the last
100 ms of spikes. It changes no spike, and `back` still works by running again from the start.
`Engine(..., progress=function)` tells you how far the building is, and stops when the function
raises an error. Use one network from one thread at a time.

## Learning

A wire learns when the chip gives it a rule. The four `learn-` examples go from one connection to a
group of cells that tells two patterns apart. This is the last one:

```python
net = Engine("examples/learn-4-patterns.col.json", save_every=None)
print(net["learns"].weight[:5])         # the starting weights
net.run(20000)                          # 200 rounds of practice
print(net["learns"].weight[:5], net["learns"].spread)
net.learning = False                    # every weight stays where it is now
net.run(1000)
print(net["patterns"].rounds(net.time - 500))   # when each round began, and which pattern it played
net.save_weights("practised.npz")
net.restart(weights="practised.npz")    # or restart() for the starting weights
```

Only the latest weights exist, because keeping those of every moment takes far too much memory. So
`back` changes no weight of a wire that has learned, and `net.earliest` says how far back it can go.

Two settings help cells to share the work. `spike_cost`, in the rule, makes every connection of a
cell pay a little for each of its spikes. `adaptive_threshold`, on a population, makes cells that
fire a lot harder to fire. Without both, most groups fail the last lesson.

`short_term` on a wire makes connections tire or build up within a burst, with or without learning.

### Your own learning rule

`colengine/rules.py` lists everything a rule can have, such as more memories and rewards.

```python
class Oja:
    settings = {"rate": 0.002, "w_max": 1600}

    def fires(self, w, x, y, s):        # the cells that these connections go to fired
        return w + s.rate * s.w_max * (x - w / s.w_max)

lesson = read("examples/learn-4-patterns.col.json")
lesson["wires"][0]["learning"] = {"rule": "plugin:oja", "rate": 0.003}
net = Engine("examples/learn-4-patterns.col.json", lesson, rules={"oja": Oja})
net.run(2000)
print(net["learns"].spread)
```

For full speed, write it in C++: one file in `src/learning/`, one line in `src/learning/all.hpp`,
its settings in `make_rule` in `colengine/rules.py`, and one table in `colfile/fields.py`.

## Your own neuron model

Write a class and pass it in. The chip calls it `plugin:` and the name you give it.
`colengine/model.py` lists everything a model can have.

```python
class Quadratic:
    settings = {"C": 100, "k": 0.7, "rest": -60, "threshold": -40, "peak": 35, "reset": -50}
    resting = "rest"

    def slope(self, v, current, s):     # every cell at once, in mV per ms
        return (s.k * (v - s.rest) * (v - s.threshold) + current) / s.C

    def spikes(self, v, s):
        return v >= s.peak

    def after_spike(self, v, s):
        return s.reset

for population in chip["populations"]:
    population["model"] = {"name": "plugin:quadratic", "C": 120}
net = Engine("examples/pair.col.json", chip, models={"quadratic": Quadratic})
net.run(50)
print(len(net["L5.exc"].spikes[0]), "spikes")
```

For full speed, write it in C++ instead: one file in `src/models/`, one line in
`src/models/all.hpp`, and one table in `colfile/fields.py`.

## Another numerical method

One file in `src/solvers/`, one line in `src/solvers/all.hpp`, and its name in
`colfile/fields.py`.

## Check it against Brian2

```
from colengine import Engine, export_brian2
export_brian2(Engine("examples/pair.col.json"), "pair_check", ms=100)
```

This writes `pair_check.py`, which runs the same synapses and input in Brian2. It covers STDP and
adaptive thresholds too, but not short-term change, the Patterns part or rules of your own.

## Work on the engine itself

This needs a C++ compiler:

```
python -m pip install -e . -e "./engine[dev,brian2]"
python -m pytest engine/tests
```

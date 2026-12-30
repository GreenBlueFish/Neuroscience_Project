# Column workbench: stage 1 spec, the model file

Dec 23, 2026 · @Rowan

Stage 1 builds a small Python library called `colfile`. It reads, checks, saves and flattens model files, and nothing else. The canvas, the engine and the reports all depend on it, so the format has to be right before they start.

This spec expands stage 1 of the [design report](https://claude.ai/artifact/A3BS19TmJuvAMttVFThhvk). Where the two differ, this spec wins.

## Scope

| In stage 1 | Not in stage 1 |
| --- | --- |
| The file format and its schema | Running a simulation |
| Reading, checking and saving | Drawing anything |
| Sizes, starting values and overrides | Drawing random numbers for cells and synapses |
| Chips inside chips, flattened to one network | Wiring rules between the chips of an array |
| Layers that can be split, such as L2/3 into L2 and L3 | The buttons that switch a layer on the canvas |
| Four example files and the tests | Generating `outline.py` |
| A command-line tool | Running plug-ins |

Arrays, sources, readouts and plug-ins have a reserved place in the format now, so later stages add behaviour without changing old files.

**Done means:** the four examples load, save and flatten correctly on Windows and Linux, and every broken example gives its expected error.

## Design

Only this library ever touches the JSON. The C++ engine receives plain arrays from it and never parses a file, so there is one reader to get right.

*Diagram: Every other part of the app goes through one library (What stage 1 builds and what will use it)*

Blue is built in stage 1. Dashed comes later.\
Project folder · Chip files as JSON\
Read · Text into objects\
Check · Lists every problem\
Flatten · One network, no chips\
Canvas, stage 3 · Shows and edits chips\
Engine, stage 2 · Runs plain arrays\
saves through the library

### Main decisions

| Topic | Decision | Reason |
| --- | --- | --- |
| Everything is a chip | A network is only the chip you opened first | Chips inside chips need no special case |
| One chip per file | Chips refer to each other by file path | Linked copies work, and Git shows clear changes |
| Units | Fixed for each field, never written in the file | No unit mix-ups |
| Sign of a weight | Always positive, and the source cell decides excite or inhibit | One cell type cannot do both by mistake |
| Names | An `id` for the file and a `label` for the screen | “L2/3” can be shown while the id stays `L23` |
| Split layers | One switch per layer, together or apart, with both setups kept in the file | Switching back and forth never loses work |
| Unknown fields | An error with a suggestion | A typo never gets silently ignored |
| Room to grow | An `ext` block that is kept but not checked | Experiments do not break the checker |
| Limits | None on counts, and never a size warning | The app has no caps |

### Tools

- Python 3.11 or newer, installed with pip from one pyproject.toml using setuptools
- A chip is plain dicts and lists, checked against one set of tables in `fields.py`
- pytest and Hypothesis for tests
- GitHub Actions running Windows and Ubuntu
- No other packages needed to use the library

### Folder layout

```text
colfile/
  fields.py     the format as tables, and the built-in defaults
  network.py    opens nested chips, checks and flattens them
  io.py         read and save
  sizes.py      cells and synapse counts
  seeds.py      stable seeds
  spread.py     mean and variance
  errors.py     what a problem looks like
  cli.py        command-line tool
schema/col.schema.json
examples/
  pair.col.json
  pd14.col.json
  two-areas.col.json
  split-layers.col.json
  broken/       one file per error code
tests/
```

## File format

A chip file ends in `.col.json` and holds one JSON object in UTF-8. This is a complete, valid file:

```json
{
  "format": 1,
  "name": "pair",
  "n": 100,
  "populations": [
    {"id": "L5.exc", "kind": "pyramidal", "layer": "L5", "share": 4,
     "model": {"name": "lif"}, "parts": 2},
    {"id": "L5.pv", "kind": "pv", "layer": "L5", "share": 1,
     "model": {"name": "lif"}}
  ],
  "wires": [
    {"id": "w1", "from": "L5.exc", "to": "L5.pv", "p": 0.06,
     "weight": {"dist": "gaussian", "mean": 87.8, "variance": 77.44,
                "min": 0, "source": "potjans2014"},
     "delay": 1.5}
  ],
  "references": {
    "potjans2014": "Potjans and Diesmann, Cerebral Cortex 2014"
  }
}
```

### Top level

| Field | Needed | Meaning |
| --- | --- | --- |
| `format` | Yes | Format version, 1 for now |
| `name` | Yes | Name of the chip |
| `label`, `notes` | No | Text for people |
| `n` | If any population uses `share` | Cells to split between the populations |
| `defaults` | No | Values for every item that does not set its own |
| layers | No | Layers that have a label or can be split into sublayers |
| `populations` | No | Groups of cells |
| `devices` | No | Stimulators, background input, recorders and probes |
| `chips` | No | Other chips placed inside this one |
| `wires` | No | Projections |
| `pins` | No | Connection points seen from outside |
| `run` | No | Step, seed and length, used only by the opened chip |
| `references` | No | Papers that `source` can name |
| `sources`, `readouts`, `tasks` | No | Reserved lists for real data |
| `ext` | No | Anything, kept but not checked |

### Ids and paths

- An id uses English letters, digits, `_`, `-` and `.`, and is unique within its chip. A `/` is not allowed, because it separates levels in a path.
- `area/col2/L5.exc` means population `L5.exc` in chip `col2` in chip `area`.
- L23.exc@L2 means the L2 part of population L23.exc, when layer L23 is split. The @ is only for this, so an id cannot contain it.
- `sheet[3,4]/L5.exc` means row 3, column 4 of an array, counting from zero.

### Values

A number field takes a plain number or a spread:

| Field | Meaning |
| --- | --- |
| `dist` | `gaussian`, the only choice in format 1 |
| `mean`, `variance` | Centre and spread, both needed |
| `min`, `max` | Optional range, and a draw outside it is drawn again |
| `source` | A key in `references`, or `estimate`, or `user` |
| `data` | The published `mean` and `variance`, kept so **Reset to data** works after an edit |

Whole-number fields such as `n`, `cells` and `parts` take plain numbers only.

`defaults` is an object with up to three keys, `population`, `wire` and `dendrite`. Each one holds the same fields as the item it fills in, without `id`, `from`, `to` or `sub`.

`references` is an object that maps a short key to a line of text about the paper.

A `share` may be a whole number or a decimal, read as the exact decimal that was typed. It must be above 0 for a population. A sublayer’s share may be 0.

### Populations

| Field | Default | Meaning |
| --- | --- | --- |
| `id` | Needed | Name inside this chip |
| `kind` | Needed | A cell type from the next table |
| `layer` | Needed | `L1`, `L23`, `L4`, `L5`, `L6` or `thalamus`, or any custom name |
| `share` or `cells` | One is needed | A share of `n`, or an exact count added on top of `n` |
| `model` | `lif` | Name and settings of the neuron model |
| `solver` | `auto` | Overrides the model’s default solver |
| `parts` | 2 for pyramidal, 1 for others | Pieces per cell, counting the soma |
| `dendrite` | From `defaults` | Used when `parts` is 2 or more |
| `start_voltage` | The model’s resting voltage | Voltage of every part at time zero |
| `adaptive_threshold` | `none` | Added in stage 5: `{"step": 1, "tau": 5000}` in mV and ms |
| sub | None | Settings that differ in one sublayer, used only when the layer is apart |

| Kind | Effect |
| --- | --- |
| `pyramidal`, `stellate` | Excites |
| `relay_first`, `relay_higher` | Excites |
| `pv`, `sst`, `vip`, `reticular` | Inhibits |
| `inhibitory` | Inhibits, for sources that do not say which type |

A pyramidal cell must have at least 2 parts. There is no maximum.

### Neuron models

| Model | Settings |
| --- | --- |
| `lif` | `C`, `tau_m`, `E_leak`, `threshold`, `reset`, `refractory` |
| `izhikevich` | `C`, `k`, `v_rest`, `v_threshold`, `a`, `b`, `c`, `d`, `v_peak` |
| `plugin:<name>` | Any, checked later by the plug-in |

The Izhikevich model uses its 2007 form, which has a capacitance and takes current in pA. The better-known 2003 form has no real current unit, so weights in pA would mean nothing. Values for a, b, c and d from the 2003 form cannot be copied across.

Solver names are `auto`, `exact`, `exponential_euler`, `rk2`, `rk4`, `implicit` and `dormand_prince`. Any other name is E09. Stage 1 checks only the name. Whether a solver suits a model is checked in stage 2.

### Built-in defaults

A file may leave out any model or dendrite setting. Flattening then fills in these values:

| Item | Built-in values | Where they come from |
| --- | --- | --- |
| `lif` | `C` 250, `tau_m` 10, `threshold` −50, `reset` −65, `refractory` 2 | Potjans and Diesmann |
| `lif` | `E_leak` −65 | Estimate |
| `izhikevich` | `C` 100, `k` 0.7, `v_rest` −60, `v_threshold` −40, `a` 0.03, `b` −2, `c` −50, `d` 100, `v_peak` 35 | Regular spiking cell, 2007 form |
| `dendrite` | `length` 500, `diameter` 2, `membrane_resistance` 12500, `inner_resistance` 50, `membrane_capacitance` 0.8 | Estimate |
| `dendrite` | `coupling` is `auto`, and `rest` is the cell’s own resting voltage | Rule |

Resting voltage means `E_leak` for `lif` and `v_rest` for `izhikevich`. Capacitance is in pF, times are in ms and voltages in mV. All of these are in one table in `fields.py`, so they are easy to change.

### Dendrite

| Field | Unit | Meaning |
| --- | --- | --- |
| `length`, `diameter` | µm | Size of the whole dendrite |
| `membrane_resistance` | Ω·cm² | Higher means less leak |
| `inner_resistance` | Ω·cm | Higher means signals travel less far |
| `membrane_capacitance` | µF/cm² | Slows voltage changes |
| `rest` | mV | Resting voltage |
| `coupling` | nS | `auto`, or a number between neighbouring parts |

One `dendrite` block describes the whole dendrite, whatever `parts` is:

- Part 0 is the soma, part 1 is next to it, and the last part is the tip.
- The dendrite is cut into `parts` − 1 pieces of equal length and the same diameter.
- A number in `coupling` applies between every pair of neighbours, including soma and part 1.

Stage 1 stores these settings and passes them on. The engine does the arithmetic in stage 2.

### Wires

| Field | Default | Meaning |
| --- | --- | --- |
| `id`, `from`, `to` | Needed | `from` and `to` are a population, a device, a pin of this chip, or `chip/pin` |
| `cells` | `random` | How cell pairs are picked, from the table below |
| `p` | Needed for `random` and `random_multi` | Connection probability, 0 to 1 |
| `count` | Needed for `fixed_in` and `fixed_out` | Connections per cell |
| `weight` | Needed | pA, zero or more |
| `delay` | Needed | ms, at least one time step |
| `synapse` | `exponential`, 0.5 ms | Shape and time constant |
| `site` | `soma` | `soma`, `{"layer": "L1"}` or `{"distance": 0.8}` |
| `short_term` | `none` | Fading or growing within a burst |
| `learning` | `none` | Long-term rule and its settings |
| `self` | `false` | Whether a cell may connect to itself |
| `chips` | None | Reserved: which chips of an array pair up |
| sub | None | Splits the wire between sublayers, used only when a layer is apart |

A wire from a device reaches every cell of its target, so it leaves out `cells` and `p`. A wire into a pin leaves out `p` and `site`, and may set `p_scale`.

`synapse`, `short_term` and `learning` are objects. For the last two, the text `"none"` is also allowed.

| Field | Allowed forms in format 1 |
| --- | --- |
| `synapse` | `{"shape": "exponential", "tau": 0.5}`, or `alpha` as the shape |
| `short_term` | `{"rule": "depress_facilitate", "U": 0.5, "tau_recover": 800, "tau_facilitate": 0}` |
| `learning` | `{"rule": "stdp", "a_plus": 0.01, "a_minus": 0.012, "tau_plus": 20, "tau_minus": 20, "w_max": 200}` |

The numbers only show the shape of each object, and are not defaults. Every setting shown is needed, and a missing one is E04. An unknown shape or rule is E09. Numbers out of bounds are E10:

- `U` is above 0 and at most 1.
- `tau_facilitate` is zero or more, and every other `tau` is above zero.
- `a_plus`, `a_minus` and `w_max` are zero or more. STDP subtracts `a_minus`, so it is written as a positive number.

Stage 5 added three settings that may be left out: `spike_cost`, a fraction of `w_max` that is 0 without it, and `fires_least` and `fires_most`, the limits for the advice on how often cells fire.

Times are in ms and `w_max` is in pA. `a_plus` and `a_minus` are fractions of `w_max`. A learning rule may also be `plugin:<name>`, and its settings are kept without being checked. Conductance synapses come later, because their weights need a different unit.

A distance runs from 0 at the soma to 1 at the tip.

| `cells` rule | Meaning |
| --- | --- |
| `random` | Each pair connects once with chance `p` |
| `random_multi` | A fixed total worked out from `p`, and a pair can connect more than once |
| `fixed_in`, `fixed_out` | Every cell gets or makes exactly `count` connections |
| `one_to_one` | Cell 1 to cell 1, and so on, with equal sizes |
| `all` | Every pair |

### Split layers

Any layer can hold sublayers, and one switch says whether they act as one layer or as separate ones. L2/3 is the main case, and L5 into L5a and L5b works the same way.

```json
"layers": [
  {"id": "L23", "label": "L2/3", "mode": "apart",
   "sublayers": [
     {"id": "L2", "label": "L2", "share": 1},
     {"id": "L3", "label": "L3", "share": 2}
   ]}
],
"populations": [
  {"id": "L23.exc", "kind": "pyramidal", "layer": "L23", "share": 20683,
   "sub": {"L3": {"dendrite": {"diameter": 3}}}}
],
"wires": [
  {"id": "w1", "from": "L4.exc", "to": "L23.exc", "p": 0.044,
   "weight": 175.6, "delay": 1.5,
   "sub": [{"to": "L2", "p": 0.02}]}
]
```

| Field | Meaning |
| --- | --- |
| `mode` | `together` (the default) or `apart` |
| `sublayers` | At least two when `mode` is `apart`, listed from the top of the cortex down |
| `share` of a sublayer | How a population’s cells divide between the sublayers |
| `sub` on a population | Changes for one sublayer, including its own `share` |
| `sub` on a wire | A list of changes, each naming a `from` sublayer, a `to` sublayer, or both |

- **Together:** each population is one group. Everything in `sub` is kept in the file and has no effect.
- **Apart:** each population in that layer becomes one part per sublayer, named like `L23.exc@L2`.

A population that belongs to only one sublayer gives the other a `share` of 0. There is no limit on the number of sublayers. A sublayer cannot hold sublayers of its own, so list finer divisions side by side, such as `L4A`, `L4B` and `L4C`.

Wires and pins can name one part directly, such as `L23.exc@L3` for an output that comes only from L3. A pin landing can also carry a `sub` list, the same as a wire.

### Pins

```json
"pins": [
  {"id": "sensory_in", "label": "Sensory in", "dir": "in",
   "lands": [
     {"on": "L4.exc", "site": "soma", "p": 0.0983},
     {"on": "L4.inh", "site": "soma", "p": 0.0619}
   ]},
  {"id": "l5_out", "label": "L5 out", "dir": "out", "from": "L5.exc"}
]
```

An input pin can land on several populations, each with its own probability. One wire to that pin becomes one projection per landing. The wire leaves out `p` and `site`, and can set `p_scale` to multiply every landing’s probability.

The `on` and `from` fields can also name a pin of an inner chip, such as `col1/sensory_in`. That landing leaves out `p` and `site`, because the inner pin supplies them.

Plugging a population or chip into a pin adds no cells and no delay.

The six standard pins, in file order:

| Id | Label | `dir` |
| --- | --- | --- |
| `sensory_in` | Sensory in | `in` |
| `lateral_in` | Lateral in | `in` |
| `top_down_in` | Top-down in | `in` |
| `l23_out` | L2/3 out | `out` |
| `l5_out` | L5 out | `out` |
| `l6_out` | L6 out | `out` |

An unfinished pin is valid. An input pin may have an empty `lands` list, and an output pin may leave out `from`. A wire to an unfinished pin makes no connections, and `show` lists it.

### Chips

```json
"chips": [
  {"id": "col1", "use": "pd14.col.json", "n": 500,
   "overrides": [
     {"at": "L5.inh", "set": {"share": 1300}}
   ]},
  {"id": "sheet", "use": "pd14.col.json", "array": [10, 10]}
]
```

`use` is a path relative to the file it appears in, written with `/` on every system. `n` replaces the chip’s own `n`.

A chip’s `n` covers only its own populations. Chips placed inside it keep their own `n`, so resizing an area does not resize its columns by surprise.

### Devices

| Kind | Settings |
| --- | --- |
| `background` | `rate` in Hz, `inputs` per cell |
| `stimulator` | `pattern`: `pulse`, `current` or `spikes`, with start, length and size |
| `recorder` | `on`: a list of paths, and `what`: `spikes` or `rate` |
| `probe` | `on`: one population path, and `cell`: a number |
| `patterns` | Added in stage 5. `on`: one population path, and `play`: how it makes those cells fire. `start` in ms and `seed` may be left out |

Background and stimulators send their output through ordinary wires. Recorders and probes have no wires, so they never change the network.

Every setting in this table is needed, and a missing one is E04. A stimulator’s `size` is in pA for `pulse` and `current`, and in Hz for `spikes`.

The `play` of a Patterns part has one of three kinds. All its settings are needed. `every` is how many ms there are from one round to the next.

| `kind` | Settings besides `every` | What it does in each round |
| --- | --- | --- |
| `together` | `cells`, `reliable` | The first `cells` cells fire at one random moment, each with this chance. Otherwise, and for all other cells, a cell fires at a moment of its own |
| `in_order` | `takes` in ms, `mixed` | All cells fire one after another. With `mixed`, their order is new in every round |
| `patterns` | `count`, `cells`, `shared`, `missing`, `wrong`, `spread` in ms | One of the patterns fires, picked at random. `shared` is the part of its cells that all patterns have in common, or `chance` |

### Run settings

`run` holds `step` in ms (default 0.1), `seed` (default 0) and `length` in ms (optional). Inner chips can have their own `run`, but only the opened chip’s is used.

### Layout file

Positions go in `<name>.layout.json`, next to the chip file. It holds `format` and a `positions` object that maps an id to `[x, y]`. A missing layout file is not an error.

## Rules

These six rules decide what a file means. Two programs that follow them must get the same network.

### Splitting n between populations

1. Each population with a share gets 1 cell.
2. Each further cell goes to the population furthest below its ideal, where ideal = n × share ÷ total of all shares.
3. Ties go to the population listed first.
4. If n is smaller than the number of populations, each still gets 1 cell, and `show` reports the real total.

This defines the result, not the method. For large n, compute it directly and do not loop over cells. Use whole-number or fraction arithmetic, because rounding errors would change the split.

### Which value wins

Later items in this list win over earlier ones:

1. The library’s built-in default
2. `defaults` of the opened chip
3. `defaults` of each inner chip, going inward
4. The item itself, then its sub entry for a part of a split layer
5. Overrides, with the outermost chip winning

Objects are merged field by field. A spread is replaced whole, so an old variance never mixes with a new mean. A plain number replaces a spread, and the other way round.

An override’s `at` is a path to a population, device, wire, chip or layer, and a layer is written layers/L23. It cannot add or remove items.

A wire’s path is its `id`, so `L23.exc-to-L23.exc` is a valid `at`. A wire inside an inner chip is `col1/L23.exc-to-L23.exc`.

### Flattening

Flattening opens every chip and gives one list of populations, one of devices and one of wires, with no chips or pins left.

- Each item’s id becomes its full path.
- Order is depth first: the chip’s own items in file order, then its inner chips in file order.
- Each population gets a start index, so cells are numbered from 0 with no gaps.
- A wire into a pin becomes one wire per landing, with `:` and the landing number added to its path, such as `w3:0`.
- `parts`, `site`, `source` and all spreads are kept, because the engine needs them.
- Pins left unconnected are fine.

### Splitting a layer

Every part starts as a copy: the same cell kind, model, settings and wires as the whole layer. Each part can then be edited on its own. Switching a layer to `apart` must not change the network by itself. Only an edit made afterwards does. These steps make that true:

1. **Size first.** The population gets its cells from `n` as usual, as if it were together.
2. **Then divide.** Its cells go to the sublayers by share, using the size rule without its first step. A sublayer can therefore get 0 cells, and the total never changes.
3. **Keep the order.** The first sublayer takes the first cells, and the next one follows. No cell changes its number.
4. **Keep the seeds.** A part uses the seed of its whole population and the cell’s place in it. If a part sets its own value for a field, that field uses the part’s path instead.
5. **Leave wires whole.** A wire to a split population, with no `sub`, stays one wire to all of its cells. It lands on each part by cell count, exactly as before.

A wire is only divided when it has `sub`, even an empty list. It then becomes one wire for each combination of parts at its split ends:

- Each new wire copies the original, then applies the matching `sub` entry. A later entry wins over an earlier one.
- `p`, weight and delay are copied unchanged. The synapses still spread by cell count, because larger parts have more pairs.
- For `fixed_in`, a split source divides `count` by cell count. For `fixed_out`, a split target does. Round with the size rule without its first step.
- An entry with `p` or `count` of 0 removes that combination.
- The new path is `w1@L2>L3`, with `*` for an end that is not split, such as `w1@*>L2`.

Dividing a wire gives it new seeds. The network then behaves the same on average, but not spike for spike.

**Going back to together:** a wire that names one part, such as `L23.exc@L2`, is left out. A pin, recorder or probe that names a part uses the whole population, so the chip still plugs in. `show` lists everything affected.

### Layer order

From the top down, the built-in order is `L1`, `L23`, `L4`, `L5`, `L6`. When a layer is apart, its sublayers take its place in the order they are listed.

- A dendrite can reach its own layer and every layer above it, up to `L1`.
- `thalamus` is not in the order, so a dendrite cannot target it.
- A `site` naming `L23` means both sublayers when the layer is apart. A `site` naming `L2` means all of `L23` when it is together.

### Flat file

`flatten` writes one JSON object with these fields:

| Field | Holds |
| --- | --- |
| `flat_format` | 1 |
| `run` | Step, seed and length, with defaults filled in |
| `groups` | One entry per whole population: `path`, `start`, `cells` |
| `populations` | One entry per population or part: `path`, `group`, `start`, `cells`, and all its settings |
| `devices` | One entry per device: `path` and its settings |
| `wires` | One entry per wire: `path`, `from`, `to`, and all its settings |

For a population that is not split, the group and the population have the same path. A wire’s `from` and `to` can name a group, a population or a device. Every default is filled in here, unlike in a saved chip file.

Each flat population also has `effect`, either `excites` or `inhibits`, taken from its `kind`. The engine needs it because weights are always positive.

A part of a split layer also has `own_seeds`, the settings it changed itself, which use the part’s path for their seeds. When a resting voltage has a spread, a dendrite’s `rest` and the `start_voltage` that follow it are written as `"resting"`, meaning the same draw as that cell’s resting voltage. A cell with a dendrite has `reaches`, the layers and sublayers its dendrite passes through, from its own layer up to L1. A wire from a device has `cells` set to `all`.

### Seeds

Every random choice gets its own seed, made from the run seed, the item’s path and the field name. Adding a wire then changes nothing about the others.

```python
def make_seed(run_seed: int, path: str, field: str) -> int:
    text = f"{run_seed}|{path}|{field}".encode("utf-8")
    digest = hashlib.blake2b(text, digest_size=8).digest()
    return int.from_bytes(digest, "little")
```

Stage 1 only makes seeds. **Note for stage 2:** the C++ engine must bring its own random and Gaussian code. The standard library’s Gaussian gives different numbers on different compilers, so Windows and Linux would build different networks.

### Saving

- UTF-8, `\n` line ends on every system, 2-space indent, one newline at the end
- Fields in the order this spec lists them, and `ext` last
- Only fields that were in the file or were set by the user, so defaults are never written in
- Written to a temporary file first, then renamed, so a crash cannot leave half a file

## Requirements

Each group is a user story followed by WHEN and SHALL lines. Each line should have at least one test that names its number.

### 1. Reading

As a user, I want to open a chip file and trust that nothing was lost or guessed.

- 1.1 WHEN a valid file is read, the library SHALL return an object holding every field in it.
- 1.2 WHEN a file is not valid JSON, the library SHALL report the line and column.
- 1.3 WHEN `format` is newer than the library knows, the library SHALL refuse the file and say which version it needs.
- 1.4 WHEN `format` is older, the library SHALL upgrade the object in memory and leave the file alone.
- 1.5 The library SHALL never run or import code from a project folder.
- 1.6 WHEN a file is readable but has problems, `read(path, allow_problems=True)` SHALL return the chip anyway, so unfinished work can be saved and reopened. Plain `read(path)` SHALL still raise.

Format 1 is the first version, so 1.4 has nothing to upgrade yet. Build the hook with an empty list of upgrades, and test it with a made-up upgrade inside the test. A `format` below 1 is E02.

### 2. Saving

As a user, I want small, clean changes in Git when I edit one thing.

- 2.1 WHEN a file is read, saved and read again, the two objects SHALL be equal.
- 2.2 WHEN a saved file is saved again with no edits, the bytes SHALL be identical on Windows and Linux.
- 2.3 WHEN saving fails partway, the old file SHALL still be intact.
- 2.4 The contents of `ext` SHALL be kept unchanged.
- 2.5 The library SHALL read and save layout files, and a missing layout file SHALL give empty positions.
- 2.6 WHEN a number was not edited, saving SHALL keep its value and whether it is whole or decimal, so 4 never becomes 4.0. Spelling may change, so 1.50 may be saved as 1.5.

### 3. Checking

As a user, I want every problem at once, in words I can act on.

- 3.1 WHEN a file has several problems, the checker SHALL report all of them in one run.
- 3.2 Each problem SHALL give a code, the file, the path to the item, what is wrong and how to fix it.
- 3.3 WHEN a field name is unknown, the checker SHALL suggest the closest known name.
- 3.4 The checker SHALL never report a problem or a warning because a network is large.

### 4. Starting values

As a user, I want to change any value or its spread and still find my way back to the data.

- 4.1 WHEN a number field holds a plain number, the library SHALL treat it as having no spread.
- 4.2 WHEN a value has `data`, `reset_to_data` SHALL restore the published mean and variance and keep the range.
- 4.3 The library SHALL give the standard deviation of a spread and accept one when setting it.
- 4.4 WHEN almost no draw could land inside a range, the checker SHALL report it. The limit is a chance below one in a million.

The names to use, on a class called `Spread`:

- `spread.sd` gives the standard deviation, the square root of the variance.
- `Spread.from_sd(mean, sd, ...)` makes a spread from one.
- `spread.reset_to_data()` returns a new spread and leaves the old one alone.

If the value has no `data`, `reset_to_data()` raises a clear error and changes nothing.

The chance in 4.4 is the part of the Gaussian that lies between `min` and `max`:

```latex
P = \Phi\!\left(\frac{\text{max} - \text{mean}}{\sigma}\right) - \Phi\!\left(\frac{\text{min} - \text{mean}}{\sigma}\right), \qquad \Phi(z) = \tfrac{1}{2}\,\text{erfc}\!\left(\frac{-z}{\sqrt{2}}\right)
```

A missing `min` or `max` counts as infinite. Use `math.erfc`, and when both ends are above the mean, use the mirrored tails so small chances stay accurate. With a variance of 0, the check is only whether the mean is inside the range.

Two tests: mean 0, variance 1 and `min` 4.7 passes, with a chance of 1.30 in a million. The same with `min` 4.8 is E11, with 0.79 in a million.

### 5. Sizes

As a user, I want to type one number and get a chip of that size.

- 5.1 WHEN `n` changes, the shares SHALL be split again by the size rule.
- 5.2 WHEN a population uses `cells`, that count SHALL stay fixed.
- 5.3 Sizes SHALL work up to the largest signed 64-bit number, without slowing down as n grows.

### 6. Chips inside chips

As a user, I want to nest chips to any depth and change one copy without breaking the rest.

- 6.1 WHEN a chip is flattened, the result SHALL contain no chips and no pins.
- 6.2 WHEN a chip contains itself at any depth, the checker SHALL report the full loop.
- 6.3 WHEN two copies use one file and one has overrides, only that copy SHALL change.
- 6.4 WHEN a wire from outside names an inner population and not a pin, the checker SHALL report it.
- 6.5 Nesting depth SHALL not be limited by Python’s recursion limit.
- 6.6 WHEN a file with arrays is flattened, the library SHALL say arrays arrive in stage 6. Reading, checking and saving it SHALL still work.

### 7. Repeatable

As a user, I want my friend to open my file and get my network.

- 7.1 The same files SHALL flatten to identical results on Windows and Linux.
- 7.2 `make_seed` SHALL match the known answers in this spec.

### 8. Command line

- 8.1 `colfile check <file>` SHALL print the problems and exit with 0 if there are none, or 1 if there are any.
- 8.2 `colfile show <file>` SHALL print the chip tree, cells per population and the number of wires.
- 8.3 `colfile flatten <file> -o <out>` SHALL write the flat network as JSON.
- 8.4 `colfile new <name>` SHALL make a blank chip with empty layers and the six standard pins.

In a blank chip, the six pins have no landings yet. Requirement 3 treats an empty pin as valid.

A blank chip also lists the layers `L1`, `L23`, `L4`, `L5` and `L6`, with `L23` able to split and set to together.

`show` prints plain text in this form. The notes section lists fallbacks, paused wires and unfinished pins:

```text
pair  100 cells, 2 populations, 1 wire
  L5.exc  pyramidal  80
  L5.pv   pv         20

notes
  (none)
```

Inner chips are indented under their parent. Tests should check the numbers and names, not the exact spacing.

### 9. Split layers

As a user, I want to run L2/3 as one layer, split it to play with L2 and L3, and go back without losing either version.

- 9.1 WHEN a layer is switched to `apart` with no other change, the flat network SHALL keep the same cell numbers, seeds and wires.
- 9.2 WHEN a layer is switched to `apart` and back, the file SHALL be identical to the one before.
- 9.3 WHEN a layer is `together`, everything in `sub` SHALL be kept and have no effect.
- 9.4 WHEN a wire has `sub`, the library SHALL divide it by the splitting rule. The one exception is a one_to_one wire, which is E27.
- 9.5 WHEN one copy of a chip overrides `layers/L23` with a new `mode`, only that copy SHALL change.
- 9.6 WHEN something names a part of a layer that is `together`, the library SHALL use the fallback in the splitting rule and list it in `show`.

## Checker errors

Each code gets one small file in `examples/broken/`, named after the code. The test is that the file gives that code and no other.

| Code | Problem |
| --- | --- |
| E01 | Not valid JSON |
| E02 | Format version is too new or missing |
| E03 | Unknown field |
| E04 | Needed field is missing |
| E05 | Wrong type, such as text where a number belongs |
| E06 | Id has a character that is not allowed |
| E07 | Two items in one chip share an id |
| E08 | A wire, pin, override or recorder names something that does not exist |
| E09 | Unknown kind, model, rule or distribution |
| E10 | Number out of bounds, such as p above 1 or a negative variance |
| E11 | Range is impossible or almost never reached |
| E12 | Population has both `share` and `cells`, or neither |
| E13 | `share` is used but the chip has no `n` |
| E14 | Pyramidal population has fewer than 2 parts |
| E15 | Wire targets a dendrite on a one-part cell |
| E16 | Rule is missing its setting, such as `random` with no `p` |
| E17 | Rule `one_to_one` joins populations of different sizes |
| E18 | Wire goes into an output pin or out of an input pin |
| E19 | Wire reaches past a pin into a chip |
| E20 | Wire from a device sets cells or p, or wire to a pin sets `p` or `site` |
| E21 | `p_scale` pushes a landing’s probability above 1 |
| E22 | Chip file cannot be found |
| E23 | Chip contains itself |
| E24 | `source` names a paper that is not in `references` |
| E25 | Delay is always shorter than one time step |
| E26 | Layer is apart but has fewer than two sublayers |
| E27 | Wire with the one_to_one rule has a sub list |
| E28 | All sublayer shares of a population are 0 |

A good message looks like this:

```text
E08  examples/pair.col.json  wires/w1/to
     "L5.pvv" does not exist in this chip.
     Did you mean "L5.pv"?
```

E15 also covers a wire whose `site` names a layer the dendrite cannot reach. A dendrite runs from the population’s own layer up to L1. A layer with a custom name reaches only itself, because the library does not know where it sits.

Some cases to get right:

- **E19** is the code for requirement 6.4, a wire that names an inner population and not a pin.
- **E16** does not apply to a wire from a device or a wire into a pin, since both leave out `p`.
- **E01** also covers `NaN`, `Infinity` and a field written twice in one object. Python’s JSON reader accepts all three unless it is told not to.
- **Several kinds at once:** a file with a misspelled field and a wire to nowhere must report both. So the checker works on the plain JSON data and does not stop at the first problem. `read` raises an error that carries the same list of problems.
- **Defaults count:** a field supplied by `defaults` is not missing, and the content of `defaults` is checked like the item it fills in.
- **Paths use ids:** a problem’s path names the item’s id, such as `wires/w1/to`. The position in the list is used only when the item has no usable id.
- **E25 for a spread:** it applies when fewer than one draw in a million would reach one time step.
- **E11 counts the field’s own bounds:** a weight with a mean of -50 is E11 even with no `min`, because a weight can never be below 0.
- **Stimulators:** a `spikes` stimulator needs a `size` of at least 0. A `pulse` or `current` may be negative.
- **`one_to_one` onto the same cells** needs `self` to be true, and is E16 without it.
- **Lowest values for E10:** `n`, `cells` and `parts` are at least 1, `count` and `inputs` are at least 0, and `step` is above 0.

## Example files

### 1. pair

The file shown under File format: one pyramidal population, one PV population and one wire. It is the smallest file that does something, and it is the first test.

### 2. pd14

The [Potjans and Diesmann column](https://pmc.ncbi.nlm.nih.gov/articles/PMC3920768). Generate it with a short script from the two tables below, and keep the script in the repo.

Populations, with the published counts as shares:

| Id | Kind | Share | Background inputs per cell |
| --- | --- | --- | --- |
| `L23.exc` | `pyramidal` | 20683 | 1600 |
| `L23.inh` | `inhibitory` | 5834 | 1500 |
| `L4.exc` | `stellate` | 21915 | 2100 |
| `L4.inh` | `inhibitory` | 5479 | 1900 |
| `L5.exc` | `pyramidal` | 4850 | 2000 |
| `L5.inh` | `inhibitory` | 1065 | 1900 |
| `L6.exc` | `pyramidal` | 14395 | 2900 |
| `L6.inh` | `inhibitory` | 2948 | 2100 |

Connection probabilities, with the target down the side and the source across the top:

```csv
target,L23.exc,L23.inh,L4.exc,L4.inh,L5.exc,L5.inh,L6.exc,L6.inh,sensory_in
L23.exc,0.101,0.169,0.044,0.082,0.032,0,0.008,0,0
L23.inh,0.135,0.137,0.032,0.052,0.075,0,0.004,0,0
L4.exc,0.008,0.006,0.050,0.135,0.007,0.0003,0.045,0,0.0983
L4.inh,0.069,0.003,0.079,0.160,0.003,0,0.106,0,0.0619
L5.exc,0.100,0.062,0.051,0.006,0.083,0.373,0.020,0,0
L5.inh,0.055,0.027,0.026,0.002,0.060,0.316,0.009,0,0
L6.exc,0.016,0.007,0.021,0.017,0.057,0.020,0.040,0.225,0.0512
L6.inh,0.036,0.001,0.003,0.001,0.028,0.008,0.066,0.144,0.0196
```

Every probability above zero becomes one wire, except the last column, which becomes the landings of the `sensory_in` pin.

That gives 55 wires. The 8 by 8 part has 64 entries, and 9 of them are zero:

- `L5.inh` to `L23.exc`, `L23.inh` and `L4.inh`
- `L6.inh` to `L23.exc`, `L23.inh`, `L4.exc`, `L4.inh`, `L5.exc` and `L5.inh`

The 0.0003 from `L5.inh` to `L4.exc` is small but not zero, so it counts as a wire.

| Setting | Value | Where it comes from |
| --- | --- | --- |
| `cells` rule | `random_multi` | Paper |
| Excitatory weight | Mean 87.8 pA, variance 77.44 | Paper |
| `L4.exc` to `L23.exc` weight | Mean 175.6 pA, doubled in the paper | Mean from paper, spread estimated |
| Inhibitory weight | Mean 351.2 pA | Mean from paper, spread estimated |
| Excitatory delay | Mean 1.5 ms, variance 0.5625 | Paper |
| Inhibitory delay | Mean 0.8 ms, variance 0.16 | Paper |
| Cell | `lif`, 250 pF, membrane 10 ms, refractory 2 ms, threshold −50 mV, reset −65 mV | Paper |
| Synapse | Exponential, 0.5 ms | Paper |
| Background rate | 8 Hz for each input | Paper |
| `E_leak` | −65 mV | Estimate |
| Start voltage | Mean −65 mV, variance 25 | Estimate |
| Dendrite size and resistances | Any sensible values | Estimate |

Mark each estimate with `"source": "estimate"`. For estimated weight spreads, use a standard deviation of 10% of the mean, the same ratio as the published excitatory weight. All weights have a minimum of 0, and all delays a minimum of one step.

The `top_down_in` and `lateral_in` pins have no published numbers here. Land `top_down_in` on the L1 dendrites of `L23.exc` and `L5.exc`, and `lateral_in` on `L23.exc` and `L23.inh`, each with p = 0.05 marked as an estimate. The output pins are `l23_out`, `l5_out` and `l6_out`, from the excitatory cells of those layers.

The paper treats L2/3 as one layer. Give pd14 an `L23` entry in `layers` with sublayers `L2` and `L3`, shares 1 and 2 as a made-up starting ratio, and `mode` set to `together`. It then matches the paper until someone splits it. JSON has no comments, so say in `notes` that the ratio is an estimate.

Name each wire after its ends, such as `L4.exc-to-L23.exc`.

### 3. two-areas

Two copies of pd14, both with n = 500, joined by the thalamus. It tests nesting, pins and every thalamus part. The three thalamus populations have 50 cells each.

| Wire | From | To |
| --- | --- | --- |
| 1 | `senses`, a stimulator | `relay_first` |
| 2 | `relay_first` | `area1/sensory_in` |
| 3 | `area1/l6_out` | `relay_first` |
| 4 | `area1/l6_out` | `trn` |
| 5 | `relay_first` | `trn` |
| 6 | `trn` | `relay_first` |
| 7 | `area1/l5_out` | `relay_higher` |
| 8 | `relay_higher` | `area2/top_down_in` |
| 9 | `area2/l6_out` | `relay_higher` |
| 10 | `trn` | `relay_higher` |
| 11 | `area1/l23_out` | `area2/sensory_in` |

Wire 1 comes from a device, so it has no p. Other wires that do not end at a pin use p = 0.1, marked as an estimate. Weights and delays are the general excitatory and inhibitory ones from pd14, also marked as estimates here.

### 4. split-layers

Two copies of pd14 in one file, both with n = 500 and no wires between them. The copy called `whole` is unchanged. The copy called `split` has two overrides:

```json
"overrides": [
  {"at": "layers/L23", "set": {"mode": "apart"}},
  {"at": "L23.exc-to-L23.exc", "set": {"sub": []}}
]
```

This tests the switch, a divided wire, and two versions of one chip side by side.

## Tests and known answers

The numbers here were computed separately from the code. A test that disagrees means the code is wrong, so never edit them to make a test pass.

### Sizes for pd14

| n | L23.exc | L23.inh | L4.exc | L4.inh | L5.exc | L5.inh | L6.exc | L6.inh |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 3 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 |
| 20 | 5 | 1 | 6 | 1 | 1 | 1 | 4 | 1 |
| 100 | 27 | 8 | 28 | 7 | 6 | 1 | 19 | 4 |
| 500 | 134 | 38 | 142 | 36 | 31 | 7 | 93 | 19 |
| 1000 | 268 | 76 | 284 | 71 | 63 | 14 | 186 | 38 |
| 77169 | 20683 | 5834 | 21915 | 5479 | 4850 | 1065 | 14395 | 2948 |

The pair example with n = 100 gives 80 and 20.

### Seeds

| Run seed | Path | Field | Result |
| --- | --- | --- | --- |
| 42 | `L5.exc` | `threshold` | 5468587285108236257 |
| 42 | `L5.exc` | `cells` | 11011023994086887418 |
| 43 | `L5.exc` | `threshold` | 10603860422816678610 |
| 42 | `area/col1/w1` | `weight` | 4166259390875847902 |

### Synapse counts for random\_multi

The total for one wire is this, rounded to the nearest whole number:

```latex
S = \frac{\ln(1 - p)}{\ln\left(1 - \frac{1}{N_{\text{from}} \, N_{\text{to}}}\right)}
```

| Case | Expected |
| --- | --- |
| pd14 at n = 77169, `L5.inh` to `L5.exc` | 2,411,184 |
| pd14 at n = 77169, all 55 wires | 299,681,554 |
| pd14 at n = 500, `L5.inh` to `L5.exc` | 101 |
| pd14 at n = 500, all 55 wires | 12,599 |

The full-size total agrees with the roughly 300 million synapses reported for this model. Use `log1p` for both logarithms, because the plain version loses accuracy when the populations are large.

### Flattening two-areas

| Item | Expected |
| --- | --- |
| Populations | 19 |
| Cells | 1,150 |
| Wires between populations, plus the one from `senses` | 128 |
| Chips and pins left | 0 |

The 128 are 55 inside each area and 18 from the 11 outer wires, since wires 2 and 11 each become 4 and wire 8 becomes 2. The background devices and their wires are counted separately: 8 of each per area, so 16 of each.

### Split layers

Sublayer sizes with shares 1 and 2:

| Cells in the population | L2 | L3 |
| --- | --- | --- |
| 1 | 0 | 1 |
| 8 | 3 | 5 |
| 38 | 13 | 25 |
| 134 | 45 | 89 |
| 20683 | 6894 | 13789 |

The divided wire `L23.exc-to-L23.exc` in pd14 at n = 500, with p = 0.101:

| New wire | Synapses |
| --- | --- |
| `@L2>L2` | 216 |
| `@L2>L3` | 426 |
| `@L3>L2` | 426 |
| `@L3>L3` | 843 |
| Total | 1911 |

The undivided wire has 1912. The difference of one comes from rounding four numbers in place of one, and it is expected.

Flattening `split-layers`:

| Item | Expected |
| --- | --- |
| Populations, counting each part | 18 |
| Cells | 1,000 |
| Wires between populations | 113 |

The 18 are 8 whole populations in one copy and 10 in the other. The 113 are 55 wires in one copy, and 54 plus the 4 divided ones in the other.

### Property tests

Hypothesis makes random valid chips and checks that these always hold:

- Read, save and read again gives the same object.
- Shares always add up to n when n is at least the number of populations.
- The fast size method matches the simple one-cell-at-a-time method for n up to 300.
- Changing the order of wires does not change any seed.
- Damaging one field of a valid file gives an error message, never a crash.

## Tasks

Build in this order. Each task ends with its tests passing on Windows and Linux, and with a commit.

1. Set up the repo, the package, pytest and GitHub Actions for both systems. *Requirement 7*
2. Write the data classes and reader, enough to load `pair`. *Requirements 1 and 4*
3. Write saving and layout files, with the round-trip tests. *Requirement 2*
4. Write the checker for a single file, with the broken examples for E01 to E16, E24 and E25. *Requirement 3*
5. Write the size rule and match the table, then add E17. *Requirement 5*
6. Write the script that generates `pd14`, and match the synapse counts.
7. Write seeds and match the known answers. *Requirement 7*
8. Load nested chips, then check pins, loops and overrides, with E18 to E23. *Requirement 6*
9. Write flattening, and match the `two-areas` numbers. *Requirements 6 and 7*
10. Add split layers with E26 to E28, and match the split-layers numbers. Requirement 9
11. Write the command-line tool. *Requirement 8*
12. Add the property tests, then export `col.schema.json` and a short README.

Each error code arrives with the task that can test it, so no task ends with failing tests.

## Sources

- [Potjans and Diesmann, The cell-type specific cortical microcircuit](https://pmc.ncbi.nlm.nih.gov/articles/PMC3920768): counts, probabilities, weights, delays and cell settings. These were read through an extracted summary, so check them against Table 5 before relying on pd14.
- [Design report](https://claude.ai/artifact/A3BS19TmJuvAMttVFThhvk): the design this stage belongs to

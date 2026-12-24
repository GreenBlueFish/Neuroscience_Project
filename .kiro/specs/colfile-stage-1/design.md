# Design — colfile, stage 1

This design realises `requirements.md`. It restates field names, rules and known
answers from `docs/stage-1.md` without changing them. No feature here goes beyond
the document.

## Overview

`colfile` is the only code that touches `.col.json`. Everything downstream (the
canvas, the C++ engine, the reports) consumes its objects or its flat output, so
there is one reader to get right. The library offers four jobs — **read**,
**check**, **flatten**, **save** — plus a size rule, a seed function and a CLI.

```text
project folder (.col.json) --read--> objects --check--> problem list
                                         \--flatten--> one flat network (JSON)
objects --save--> .col.json (atomic, stable bytes)
```

Constraints carried from the steering rules: tests before code; never edit a
known answer or broken example to pass; never add a size limit or warning; never
run or import code from a project folder; no packages beyond those listed; use
`pathlib`; Windows and Linux parity.

## Architecture

### Package layout

```text
colfile/
  __init__.py   public API surface
  model.py      Pydantic data classes for the format
  _json.py      raw JSON parsing shared by io and check (private)
  io.py         read and save
  check.py      all rules and error messages
  sizes.py      splitting n between populations
  flatten.py    nested chips to one network
  seeds.py      stable seeds (make_seed)
  cli.py        command-line tool (check, show, flatten, new)
schema/col.schema.json          exported from the Pydantic models
examples/
  pair.col.json
  pd14.col.json
  two-areas.col.json
  split-layers.col.json
  broken/       one file per error code E01..E28
  gen_pd14.py   script that generates pd14 (kept in the repo)
tests/
```

### Tooling

- Python 3.11+, installed with pip from one `pyproject.toml` using setuptools.
- Pydantic 2 for data classes and JSON Schema.
- pytest and Hypothesis for tests.
- GitHub Actions matrix: Windows and Ubuntu.
- No other runtime packages.

### Module responsibilities and dependencies

- `model.py` depends on nothing in the package. Defines the classes and defaults.
- `model.py` depends on nothing in the package. Defines the classes and defaults.
- `_json.py` depends on nothing. Private module holding the raw JSON parse:
  reads text to plain data, reports line/column (E01 / 1.2), and rejects `NaN`,
  `Infinity` and duplicate keys. Both `io.py` and `check.py` import it, so the
  shared parse never forces `check` to reach into `io`.
- `io.py` depends on `model`, `_json`, and — **from task 4 on** — `check`.
  Reading (version gate, upgrade hook, model construction), running the checker
  over the plain data, and atomic, stable-byte saving. The import is **one-way**:
  `io` may import `check`, and `check` never imports `io`.
- `sizes.py` depends on nothing. Pure integer/fraction size rule.
- `seeds.py` depends on nothing. `make_seed` exactly as specified.
- `check.py` depends on `model`, `_json`, `sizes` (for E11 and size-derived
  checks). Emits a full `Problem` list in one pass. It **never imports `io`** —
  it parses with `_json` directly, so `read` can call it without a cycle.
- `flatten.py` depends on `model`, `io` (to open inner chips), `sizes`, `seeds`.
  Resolves nesting, overrides, split layers, pins → flat network.
- `cli.py` depends on all of the above.

The dependency graph is acyclic: `_json` and `model` are leaves; `check` sits on
`_json` + `model` + `sizes` and imports nothing else in the package; `io` sits
on `_json` + `model` and, from task 4, on `check`; `sizes` and `seeds` are
leaves; `flatten` sits on `io`. The one direction `io → check` is safe because
`check` reads JSON through `_json`, never through `io`.

## Components and interfaces

### Public API (`colfile/__init__.py`)

```python
read(path: Path) -> Chip                       # 1.1–1.5
save(chip: Chip, path: Path) -> None           # 2.1–2.4, 2.6
read_layout(path: Path) -> dict                # 2.5
save_layout(positions: dict, path: Path) -> None   # 2.5
check(path: Path) -> list[Problem]             # 3.1–3.4, all E-codes
flatten(path: Path) -> FlatNetwork             # 6.1, 7.1, 9.*
make_seed(run_seed: int, path: str, field: str) -> int   # 7.2
split_sizes(n: int, shares: list[int | str | Decimal]) -> list[int]  # 5.*
```

`Problem` carries `code`, `file`, `path`, `message`, `fix` (3.2) and renders in
the three-line form shown in the requirements.

### `model.py` — data classes

Pydantic 2 models with `extra = "forbid"` on every checked object so an unknown
field is catchable (feeds E03 + suggestion). `ext` is `dict[str, Any]`, kept
verbatim and never validated (2.4, 3 room-to-grow). Top-level `Chip` fields in
document order:

`format`, `name`, `label`, `notes`, `n`, `defaults`, `layers`, `populations`,
`devices`, `chips`, `wires`, `pins`, `run`, `references`, `sources`, `readouts`,
`tasks`, `ext`.

Reserved lists (`sources`, `readouts`, `tasks`) and reserved fields (`chips[].array`,
`wires[].chips`) are accepted and stored but carry no stage-1 behaviour.

Key value objects:

- **`Spread`** — `dist` (`gaussian` only in format 1), `mean`, `variance`,
  optional `min`, `max`, `source`, `data`. API required by 4.2–4.3:
  - `spread.sd` → `sqrt(variance)`.
  - `Spread.from_sd(mean, sd, ...)` → variance = `sd**2`.
  - `spread.reset_to_data()` → new `Spread` with mean/variance from `data`, range
    kept, original untouched; if there is no `data`, it raises a clear error and
    changes nothing.
  A **number field** is either a plain number or a `Spread`; a plain number is
  treated as "no spread" (4.1). Whole-number fields (`n`, `cells`, `parts`) are
  plain integers only. A `share` may be a whole number or a decimal, read as the
  exact decimal typed; it must be above 0 for a population, and a sublayer's
  share may be 0.
- **`references`** — an object mapping a short key to a line of text about the
  paper; `source` on a spread names one of these keys (or `estimate`/`user`).
- **`Population`** — `id`, `kind`, `layer`, one of `share`/`cells`, `model`
  (default `lif`), `solver` (default `auto`), `parts` (default 2 for pyramidal
  else 1), `dendrite`, `start_voltage`, `sub`.
- **`Wire`** — `id`, `from`, `to`, `cells` (default `random`), `p`, `count`,
  `weight`, `delay`, `synapse` (default exponential 0.5 ms), `site` (default
  `soma`), `short_term` (`none`), `learning` (`none`), `self` (false),
  `p_scale`, `chips`, `sub`.
- **`Pin`** — `id`, `label`, `dir` (`in`/`out`), `lands` (for `in`), `from` (for
  `out`). Unfinished pins are valid (empty `lands`, or `out` with no `from`).
- **`Device`** — `background` (`rate`, `inputs`), `stimulator` (`pattern` of
  `pulse`/`current`/`spikes` with start, length, `size`), `recorder`
  (`on` list, `what` of `spikes`/`rate`), `probe` (`on` one path, `cell`). Every
  listed setting is required (missing → E04). A stimulator's `size` is pA for
  `pulse`/`current` and Hz for `spikes`. Recorders and probes have no wires.
- **`Layer`** — `id`, `label`, `mode` (`together` default / `apart`),
  `sublayers` (each `id`, `label`, `share`).
- **`Neuron model`** — `lif` (`C`, `tau_m`, `E_leak`, `threshold`, `reset`,
  `refractory`), `izhikevich` 2007 form (`C`, `k`, `v_rest`, `v_threshold`, `a`,
  `b`, `c`, `d`, `v_peak`), `plugin:<name>` (settings unchecked).
- **`Dendrite`** — `length`, `diameter`, `membrane_resistance`,
  `inner_resistance`, `membrane_capacitance`, `rest`, `coupling` (`auto` or a
  number). One block describes the whole dendrite whatever `parts` is: part 0 is
  the soma, the last part is the tip, the dendrite is cut into `parts − 1` equal
  pieces, and a numeric `coupling` applies between every neighbour pair including
  soma↔part 1. Stage 1 stores and passes these on; the engine does the arithmetic
  in stage 2.
- **Synapse / short_term / learning** are objects; `short_term` and `learning`
  also accept the text `"none"`. Allowed format-1 shapes:
  - `synapse`: `{shape: exponential|alpha, tau}`.
  - `short_term`: `{rule: depress_facilitate, U, tau_recover, tau_facilitate}`.
  - `learning`: `{rule: stdp, a_plus, a_minus, tau_plus, tau_minus, w_max}`, or
    `plugin:<name>` (settings kept, unchecked).
  Every shown setting is required (missing → E04); unknown shape/rule → E09;
  bounds below → E10.

**Built-in defaults** live in one table in `model.py` (easy to change). A file
may omit any model or dendrite setting; flattening fills these in. They are
precedence step 1 (lowest), written into the flat file but never into a saved
chip. Capacitance in pF, times in ms, voltages in mV.

| Item | Built-in values | Source |
| --- | --- | --- |
| `lif` | `C` 250, `tau_m` 10, `threshold` −50, `reset` −65, `refractory` 2 | Potjans and Diesmann |
| `lif` | `E_leak` −65 | Estimate |
| `izhikevich` | `C` 100, `k` 0.7, `v_rest` −60, `v_threshold` −40, `a` 0.03, `b` −2, `c` −50, `d` 100, `v_peak` 35 | Regular spiking, 2007 form |
| `dendrite` | `length` 500, `diameter` 2, `membrane_resistance` 12500, `inner_resistance` 50, `membrane_capacitance` 0.8 | Estimate |
| `dendrite` | `coupling` is `auto`, `rest` is the cell's own resting voltage | Rule |

Resting voltage is `E_leak` for `lif` and `v_rest` for `izhikevich`.

### `io.py` — reading and saving

**Reading (Req 1):**

- Parse via `_json.parse`, which yields **line and column** on failure (E01 /
  1.2) and rejects `NaN`, `Infinity` and a key written twice in one object (the
  stdlib reader accepts all three unless told not to, so `_json` passes
  `parse_constant` and an object-pairs hook that refuses duplicate keys). `io`
  and `check` both call this one function, so `check` never needs to import `io`;
  the only package import between the two is one-way, `io → check` from task 4.
- Version gate: `format` newer than known → refuse, naming the needed version
  (1.3); `format` below 1 or missing → E02; equal → load; older → run the
  **upgrade hook**.
- Upgrade hook (1.4): an ordered, currently **empty** list of upgrade steps
  applied in memory, leaving the file alone. Tested with a made-up upgrade
  injected inside the test.
- **Numbers preserved as read (2.6):** plain `int` and `float` carry this on
  their own — a JSON `4` reads as `int` and a `4.0`/`1.50` as `float`, so an
  unedited whole number stays whole and a decimal stays decimal. Only value and
  whole-vs-decimal are preserved, not spelling: `1.50` may save as `1.5`. No
  literal-preserving store is needed.
- 1.5: pure data loading. No `import`, no `eval`, no execution of anything from
  the project folder, ever.
- **Checker over plain JSON (task 4 onward):** once `check` exists, `read` parses
  with `_json`, runs the checker on the plain data, and only then constructs the
  Pydantic model — not stopping when Pydantic would reject the file, so one run
  reports unrelated problems (a misspelled field and a wire to nowhere) together,
  and `read` raises an error carrying the same `list[Problem]`.
  **Until task 4** there is no checker, so `read` surfaces only the errors it can
  raise itself: `_json` parse errors (E01 / 1.2) and Pydantic validation errors.

**Layout files (Req 2.5):**

- `read_layout(path) -> dict[id, [x, y]]` reads `<name>.layout.json` (fields
  `format` and `positions`); a **missing layout file gives empty positions**, not
  an error. `save_layout` writes it with the same byte rules as a chip file.

**Saving (Req 2):**

- UTF-8, `\n` line ends on every OS, 2-space indent, exactly one trailing
  newline (2.2 byte stability across Windows/Linux).
- Fields written in document order, `ext` last (`ext` content untouched — 2.4).
- Only fields present in the file or set by the user; built-in defaults are never
  written in.
- Unedited numbers keep their value and whole-vs-decimal type via plain
  `int`/`float` (2.6); spelling may change (`1.50` → `1.5`).
- Atomic write: serialise to a temp file in the same directory, then
  `os.replace` to the destination, so a crash leaves the old file intact (2.3).
  Round-trip equality (2.1) is a model-level `==`.

### `sizes.py` — splitting n (Req 5, size rule)

Largest-remainder method, defined by result not loops:

1. Each population with a share gets 1 cell.
2. Each further cell goes to the population furthest below its ideal,
   ideal = n × share ÷ Σ shares.
3. Ties go to the one listed first.
4. If n < number of populations, each still gets 1; `show` reports the real
   total.

Implemented directly with integer/`Fraction` arithmetic (no per-cell loop, 5.3),
so it is O(populations) and works to the largest signed 64-bit n. `cells`
populations are fixed and added on top of `n` (5.2). A "divide without step 1"
variant (used by layer splitting and `fixed_*` division) is the same method
skipping rule 1. A property test checks the fast method equals the one-cell
method for n ≤ 300.

**Decimal shares.** A `share` may be a decimal. `split_sizes` turns each share
into an **exact `Fraction` from its decimal text** (e.g. `Fraction("0.1")`), not
from the binary float (`Fraction(0.1)` would be `3602879701896397/36028797018963968`
and skew the split). The reader therefore keeps the share's original text / a
`Decimal` so the exact value reaches `split_sizes`; ideals and remainders are
then compared as exact fractions, so the result is deterministic across
platforms.

Must match the pd14 size table and the `pair` 80/20 answer exactly.

### `seeds.py` — stable seeds (Req 7)

Verbatim:

```python
def make_seed(run_seed: int, path: str, field: str) -> int:
    text = f"{run_seed}|{path}|{field}".encode("utf-8")
    digest = hashlib.blake2b(text, digest_size=8).digest()
    return int.from_bytes(digest, "little")
```

Tested against the four known seed answers. A property test checks reordering
wires changes no seed (seeds depend only on run seed, path and field).

### `check.py` — the checker (Req 3, all E-codes)

The checker parses with `_json` (the shared private module, not `io`) and runs
over the resulting **plain JSON data**, not the Pydantic model, in one pass that
collects **all** problems before returning (3.1). Working on the raw data lets
one run report an unknown field and a broken reference together, where a model
built with `extra = "forbid"` would abort on the first bad field. Each
`Problem` has code, file, item path, what is wrong, and a fix (3.2). Unknown
field → closest known name by edit distance (3.3, E03). The checker never flags
anything for being large (3.4). `read` calls the checker before constructing the
model and, on any problem, raises an error carrying the same `list[Problem]`.

Code-to-rule map (all 28):

| Code | Where checked |
| --- | --- |
| E01 | `_json` parse (line/col); also `NaN`, `Infinity`, duplicate keys |
| E02 | `format` too new/missing/below 1 |
| E03 | unknown field (`extra = forbid`) + suggestion |
| E04 | required field missing (incl. required synapse/short_term/learning settings) |
| E05 | wrong type |
| E06 | id has a disallowed character (allowed: letters, digits, `_`, `-`, `.`; no `/`, no `@`) |
| E07 | duplicate id within one chip |
| E08 | wire/pin/override/recorder names a missing item (+ "did you mean") |
| E09 | unknown kind / model / rule / distribution / solver |
| E10 | number out of bounds (p>1, negative variance, STDP/short_term bounds, etc.) |
| E11 | range impossible or almost never reached (Gaussian tail < 1e-6) |
| E12 | population has both `share` and `cells`, or neither |
| E13 | `share` used but chip has no `n` |
| E14 | pyramidal with fewer than 2 parts |
| E15 | wire targets a dendrite on a one-part cell, or a `site` layer the dendrite cannot reach |
| E16 | rule missing its setting (`random`/`random_multi` without `p`, `fixed_*` without `count`); **not** for a device wire or a pin wire, which legitimately omit `p` |
| E17 | `one_to_one` joins populations of different sizes |
| E18 | wire into an output pin or out of an input pin |
| E19 | wire reaches past a pin into a chip — **this is requirement 6.4** (a wire from outside naming an inner population and not a pin) |
| E20 | wire from a device sets `cells` or `p`, or wire to a pin sets `p` or `site` |
| E21 | `p_scale` pushes a landing's probability above 1 |
| E22 | chip file not found |
| E23 | chip contains itself (report the full loop) |
| E24 | `source` names a paper absent from `references` |
| E25 | delay always shorter than one time step |
| E26 | layer apart with fewer than two sublayers |
| E27 | `one_to_one` wire has a `sub` list |
| E28 | all sublayer shares of a population are 0 |

**Valid solver names:** `auto`, `exact`, `exponential_euler`, `rk2`, `rk4`,
`implicit`, `dormand_prince`; any other → E09 (name only; model/solver fit is
stage 2).

**E11 tail probability (4.4):** P = Φ((max−mean)/σ) − Φ((min−mean)/σ) with
Φ(z) = ½·erfc(−z/√2), `math.erfc`, mirrored tails when both ends are above the
mean, missing end = infinite, variance 0 ⇒ check only that the mean is in range.
Fixed tests: (mean 0, var 1, min 4.7) passes at 1.30e-6; min 4.8 → E11 at
0.79e-6.

**E06 vs `@`:** `@` is reserved for split-part references (`L23.exc@L2`), so an
id may not contain it, and `/` is reserved for path levels.

### `flatten.py` — nesting, overrides, pins, split layers (Reqs 6, 7, 9)

Produces a `FlatNetwork` with **no chips and no pins** (6.1). Flat-file fields in
document order: `flat_format` (=1), `run` (defaults filled), `groups`
(`path`, `start`, `cells`), `populations` (`path`, `group`, `start`, `cells`, all
settings), `devices` (`path` + settings), `wires` (`path`, `from`, `to`, all
settings). Every default is filled in here (unlike a saved chip). Each flat
population also carries **`effect`** (`excites` or `inhibits`), derived from its
`kind`, because weights are always positive and the engine needs the sign.

**Value precedence** (merge order, later wins):

1. library built-in default
2. opened chip's `defaults`
3. each inner chip's `defaults`, going inward
4. the item itself, then its `sub` entry for a split-layer part
5. overrides, outermost chip winning

Objects merge field by field; a spread replaces a spread whole (no mixing an old
variance with a new mean); a plain number replaces a spread and vice versa. An
override's `at` is a path to a population, device, wire, chip or layer (layer
written `layers/L23`; a wire by its `id`, e.g. `L23.exc-to-L23.exc`, inner wire
`col1/L23.exc-to-L23.exc`); an override cannot add or remove items.

**Nesting & paths:**

- Inner chips opened via `io.read` using `use` as a path **relative to the file
  it appears in**, always `/`-separated. A chip's `n` covers only its own
  populations; inner chips keep their own `n`. An `n` set on a placed chip
  (`chips[].n`) **replaces that chip's own `n`** for its populations; inner chips
  nested deeper are unaffected.
- Each item's id becomes its full path; depth-first order: own items in file
  order, then inner chips in file order.
- Each population gets a `start` index; cells numbered from 0 with no gaps.
- Self-containment at any depth → E23 with the full loop (6.2). Overrides apply
  per copy, so one copy changing leaves siblings alone (6.3, 9.5).
- A wire from outside naming an inner population (not a pin) → **E19** (this is
  requirement 6.4), not E08 or E04.
- **No Python recursion-limit dependence (6.5):** nesting walked with an explicit
  work stack, not native recursion.
- **Arrays (6.6):** reading/checking/saving a file with `array` works; flattening
  it reports "arrays arrive in stage 6" rather than expanding them.

**Pins:**

- A wire into a pin becomes one wire per landing, path suffixed `:<n>` (e.g.
  `w3:0`); the wire omits `p`/`site` and may set `p_scale` multiplying every
  landing's probability (E21 if any product > 1).
- `on`/`from` may name an inner chip's pin (`col1/sensory_in`); that landing omits
  `p`/`site` (supplied by the inner pin).
- A pin landing may carry a `sub` list, divided exactly like a wire's `sub` when
  the target layer is `apart`.
- Unconnected / unfinished pins are fine; a wire to an unfinished pin makes no
  connections and `show` lists it. Plugging adds no cells and no delay.

**Split layers (Req 9, splitting rule):** switching to `apart` alone must not
change the network.

1. Size first (population sized from `n` as if together).
2. Then divide cells to sublayers by share using the size rule **without rule 1**
   (a sublayer may get 0; total unchanged).
3. Keep order: first sublayer takes first cells; no cell renumbered.
4. Keep seeds: a part uses its whole population's seed and the cell's place; if a
   part overrides a field, that field uses the part's path.
5. Leave wires whole: a wire to a split population with no `sub` stays one wire,
   landing on each part by cell count.

A wire divides **only** with `sub` (even empty). It becomes one wire per
combination of split ends: copy original, apply matching `sub` entry (later wins);
`p`/weight/delay copied unchanged; synapses spread by cell count; `fixed_in`
splits `count` by source cell count, `fixed_out` by target, rounded with the
size rule minus rule 1; a `p`/`count` of 0 removes that combination; new path
`w1@L2>L3`, `*` for an unsplit end (`w1@*>L2`). Division gives new seeds (same
on average, not spike-for-spike). **`one_to_one` + `sub` → E27** (the one
exception to 9.4).

**Going back to together:** a wire naming one part (`L23.exc@L2`) is dropped; a
pin/recorder/probe naming a part uses the whole population. `flatten` records
each such fallback in its **notes data** (see the `FlatNetwork.notes` field
below), so 9.6 is verified against that structured data; `show` prints those
notes in the CLI (task 11).

**Layer order:** top-down `L1`, `L23`, `L4`, `L5`, `L6`; an `apart` layer's
sublayers take its place in listed order. A dendrite reaches its own layer and
every layer above up to `L1`; `thalamus` is outside the order so a dendrite
cannot target it (feeds E15). A `site` naming `L23` means both sublayers when
apart; a `site` naming `L2` means all of `L23` when together.

### `cli.py` — command line (Req 8)

- `colfile check <file>` → print problems; exit 0 if none, 1 if any (8.1).
- `colfile show <file>` → chip tree, cells per population, wire count; inner chips
  indented; a `notes` section that **prints the `FlatNetwork.notes` data** —
  fallbacks, paused wires, unfinished pins (8.2, and the printed side of 9.6).
  Sample form:

  ```text
  pair  100 cells, 2 populations, 1 wire
    L5.exc  pyramidal  80
    L5.pv   pv         20

  notes
    (none)
  ```

  Tests assert numbers and names, not spacing.
- `colfile flatten <file> -o <out>` → write the flat network JSON (8.3).
- `colfile new <name>` → blank chip: empty `layers` listing `L1`, `L23`, `L4`,
  `L5`, `L6` (with `L23` splittable and `together`), and the six standard pins
  with no landings (8.4). An empty pin is valid (Req 3).

### Example generation

`examples/gen_pd14.py` builds `pd14.col.json` from the two document tables.
**Wire count is computed by the script, not by eye:** iterate the 8×8 matrix,
emit one wire per entry > 0 (the `0.0003` L5.inh→L4.exc entry counts), and the
`sensory_in` column becomes pin landings. The script asserts it produced exactly
55 wires and the 9 listed zero entries are skipped. Weights/delays/cell/synapse
per the settings table; estimates marked `"source": "estimate"`; estimated weight
spreads use sd = 10% of mean; weights min 0; delays min one step. Pins:
`top_down_in` on L1 dendrites of `L23.exc`/`L5.exc`, `lateral_in` on
`L23.exc`/`L23.inh`, each p = 0.05 estimate; outputs `l23_out`/`l5_out`/`l6_out`
from the excitatory cells. `layers` has `L23` with sublayers `L2`/`L3`, shares
1/2, `mode: together`; `notes` records that the ratio is an estimate. Wires named
by ends (`L4.exc-to-L23.exc`).

`two-areas` and `split-layers` are authored from the document tables/overrides as
given; their flattened counts must match the known-answer tables.

## Data models (flat network)

```text
FlatNetwork
  flat_format: 1
  run: {step, seed, length?}        # defaults filled
  groups:      [{path, start, cells}]
  populations: [{path, group, start, cells, effect, ...settings}]
  devices:     [{path, ...settings}]
  wires:       [{path, from, to, ...settings}]
  notes:       [{kind, path, detail}]   # fallbacks, paused wires, unfinished pins
```

For an unsplit population the group and population share a path. Each population's
`effect` is `excites` or `inhibits`, taken from its `kind`. A wire's `from`/`to`
may name a group, a population or a device. **`notes`** is structured data, not
printed text: `flatten` fills it with the together-fallbacks (9.6), paused wires
and unfinished pins, so tests assert against the list and the CLI's `show`
renders it.

## Error handling

- JSON parse errors surface line and column (E01 / 1.2).
- The checker is fail-slow: collect every `Problem`, return the full list (3.1).
  A damaged field yields an error, never a crash (property test).
- Saving is fail-safe via temp-file-then-rename (2.3).
- Flattening raises a structured error carrying the loop path for E23 and names
  the offending item for E08/E19.

## Testing strategy

Tests are written before code (steering rule). Layers:

- **Known-answer tests** naming requirement numbers / E-codes: pd14 size table,
  `pair` 80/20, the four seeds, the four random_multi synapse totals, two-areas
  flatten counts (19 / 1,150 / 128 / 0), split-layers sublayer sizes, the divided
  wire totals (216/426/426/843 = 1911 vs undivided 1912), split-layers flatten
  (18 / 1,000 / 113), and the two E11 worked cases.
- **Broken examples:** one file per code E01..E28; each yields that code and no
  other.
- **Round-trip / byte-stability:** 2.1 and 2.2 across Windows and Linux (CI
  matrix).
- **Size-rule edge cases:** besides the pd14 table and `pair` 80/20, test very
  uneven shares such as `[1, 1, 1000000]` (each gets ≥ 1, the total is exact, and
  the large share takes the remainder), plus n smaller than the population count.
- **Property tests (Hypothesis):** round-trip equality; shares sum to n when
  n ≥ #populations; fast vs one-cell size method for n ≤ 300; wire reorder leaves
  seeds unchanged; damaging one field gives a message, never a crash.
- **CLI tests:** exit codes (8.1), `show` numbers/names, `flatten -o` output,
  `new` template contents.

## Open questions

None blocking. The updated `docs/stage-1.md` resolves every earlier ambiguity
(the 55 vs 63 wire count — confirmed 55 with the nine zero entries listed and to
be counted by script; solver names; `short_term`/`learning` shapes and bounds;
layer order and E15 reachability; the `Spread` API; the E11 formula and worked
cases; the `show` output form; the six pins with `dir`; blank-chip layers; the
empty format-1 upgrade hook with `format < 1` as E02; wire-id override paths;
`one_to_one` + `sub` as E27; packaging via pip + pyproject + setuptools; and the
flat-file schema). The latest review adds: E19 (not E08/E04) is requirement 6.4;
E20 also covers a device wire setting `cells`/`p`, and E16 is suppressed for
device and pin wires; the checker runs over plain JSON so unknown fields and
broken references report together; built-in model/dendrite defaults and the flat
`effect` field; layout files and number-literal preservation (reqs 2.5, 2.6); a
placed chip's `n` replacing that chip's own `n`; and pin landings carrying `sub`.

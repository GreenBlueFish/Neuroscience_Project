# Requirements — colfile, stage 1

Source of truth: `docs/stage-1.md`. Where that document and this spec differ, the
document wins. Requirement numbers, error codes, field names and known answers
are copied from it verbatim and must not be changed to make a test pass.

## Introduction

Stage 1 builds a small Python library called `colfile` that reads, checks, saves
and flattens cortical-column model files (`*.col.json`), plus a command-line
tool. It does not run simulations, draw anything, draw random numbers, wire array
chips, switch layers on a canvas, generate `outline.py`, or run plug-ins. Arrays,
sources, readouts and plug-ins keep a reserved place in the format so later
stages add behaviour without changing old files.

**Done means:** the four example files (`pair`, `pd14`, `two-areas`,
`split-layers`) load, save and flatten correctly on Windows and Linux, and every
broken example gives its one expected error code.

Each WHEN/SHALL line below should have at least one test naming its number.

## Requirement 1 — Reading

**User story:** As a user, I want to open a chip file and trust that nothing was
lost or guessed.

### Acceptance criteria

1. 1.1 WHEN a valid file is read, the library SHALL return an object holding every field in it.
2. 1.2 WHEN a file is not valid JSON, the library SHALL report the line and column.
3. 1.3 WHEN `format` is newer than the library knows, the library SHALL refuse the file and say which version it needs.
4. 1.4 WHEN `format` is older, the library SHALL upgrade the object in memory and leave the file alone.
5. 1.5 The library SHALL never run or import code from a project folder.

**Notes:** Format 1 is the first version, so 1.4 has nothing to upgrade yet.
Build the hook with an empty list of upgrades, and test it with a made-up upgrade
inside the test. A `format` below 1 is E02.

## Requirement 2 — Saving

**User story:** As a user, I want small, clean changes in Git when I edit one
thing.

### Acceptance criteria

1. 2.1 WHEN a file is read, saved and read again, the two objects SHALL be equal.
2. 2.2 WHEN a saved file is saved again with no edits, the bytes SHALL be identical on Windows and Linux.
3. 2.3 WHEN saving fails partway, the old file SHALL still be intact.
4. 2.4 The contents of `ext` SHALL be kept unchanged.
5. 2.5 The library SHALL read and save layout files, and a missing layout file SHALL give empty positions.
6. 2.6 WHEN a number was not edited, saving SHALL keep its value and whether it is whole or decimal, so 4 never becomes 4.0. Spelling may change, so 1.50 may be saved as 1.5.

## Requirement 3 — Checking

**User story:** As a user, I want every problem at once, in words I can act on.

### Acceptance criteria

1. 3.1 WHEN a file has several problems, the checker SHALL report all of them in one run.
2. 3.2 Each problem SHALL give a code, the file, the path to the item, what is wrong and how to fix it.
3. 3.3 WHEN a field name is unknown, the checker SHALL suggest the closest known name.
4. 3.4 The checker SHALL never report a problem or a warning because a network is large.

## Requirement 4 — Starting values

**User story:** As a user, I want to change any value or its spread and still find
my way back to the data.

### Acceptance criteria

1. 4.1 WHEN a number field holds a plain number, the library SHALL treat it as having no spread.
2. 4.2 WHEN a value has `data`, `reset_to_data` SHALL restore the published mean and variance and keep the range.
3. 4.3 The library SHALL give the standard deviation of a spread and accept one when setting it.
4. 4.4 WHEN almost no draw could land inside a range, the checker SHALL report it. The limit is a chance below one in a million.

**Spread API (names fixed by the document):**

- `spread.sd` gives the standard deviation, the square root of the variance.
- `Spread.from_sd(mean, sd, ...)` makes a spread from one.
- `spread.reset_to_data()` returns a new spread and leaves the old one alone.
  If the value has no `data`, `reset_to_data()` raises a clear error and changes
  nothing.

**Chance in 4.4** is the part of the Gaussian between `min` and `max`:

P = Φ((max − mean) / σ) − Φ((min − mean) / σ), with Φ(z) = ½·erfc(−z / √2)

A missing `min` or `max` counts as infinite. Use `math.erfc`, and when both ends
are above the mean use the mirrored tails so small chances stay accurate. With a
variance of 0, the check is only whether the mean is inside the range.

**Worked tests:** mean 0, variance 1, `min` 4.7 passes (chance 1.30 in a
million). The same with `min` 4.8 is E11 (0.79 in a million).

## Requirement 5 — Sizes

**User story:** As a user, I want to type one number and get a chip of that size.

### Acceptance criteria

1. 5.1 WHEN `n` changes, the shares SHALL be split again by the size rule.
2. 5.2 WHEN a population uses `cells`, that count SHALL stay fixed.
3. 5.3 Sizes SHALL work up to the largest signed 64-bit number, without slowing down as n grows.

## Requirement 6 — Chips inside chips

**User story:** As a user, I want to nest chips to any depth and change one copy
without breaking the rest.

### Acceptance criteria

1. 6.1 WHEN a chip is flattened, the result SHALL contain no chips and no pins.
2. 6.2 WHEN a chip contains itself at any depth, the checker SHALL report the full loop.
3. 6.3 WHEN two copies use one file and one has overrides, only that copy SHALL change.
4. 6.4 WHEN a wire from outside names an inner population and not a pin, the checker SHALL report it (E19).
5. 6.5 Nesting depth SHALL not be limited by Python's recursion limit.
6. 6.6 WHEN a file with arrays is flattened, the library SHALL say arrays arrive in stage 6. Reading, checking and saving it SHALL still work.

## Requirement 7 — Repeatable

**User story:** As a user, I want my friend to open my file and get my network.

### Acceptance criteria

1. 7.1 The same files SHALL flatten to identical results on Windows and Linux.
2. 7.2 `make_seed` SHALL match the known answers in this spec.

## Requirement 8 — Command line

### Acceptance criteria

1. 8.1 `colfile check <file>` SHALL print the problems and exit with 0 if there are none, or 1 if there are any.
2. 8.2 `colfile show <file>` SHALL print the chip tree, cells per population and the number of wires.
3. 8.3 `colfile flatten <file> -o <out>` SHALL write the flat network as JSON.
4. 8.4 `colfile new <name>` SHALL make a blank chip with empty layers and the six standard pins.

**Notes:** In a blank chip the six pins have no landings yet; Requirement 3 treats
an empty pin as valid. A blank chip also lists the layers `L1`, `L23`, `L4`, `L5`
and `L6`, with `L23` able to split and set to `together`. `show` prints plain
text in the form shown in the design; its notes section lists fallbacks, paused
wires and unfinished pins. Inner chips are indented under their parent. Tests
check the numbers and names, not the exact spacing.

## Requirement 9 — Split layers

**User story:** As a user, I want to run L2/3 as one layer, split it to play with
L2 and L3, and go back without losing either version.

### Acceptance criteria

1. 9.1 WHEN a layer is switched to `apart` with no other change, the flat network SHALL keep the same cell numbers, seeds and wires.
2. 9.2 WHEN a layer is switched to `apart` and back, the file SHALL be identical to the one before.
3. 9.3 WHEN a layer is `together`, everything in `sub` SHALL be kept and have no effect.
4. 9.4 WHEN a wire has `sub`, the library SHALL divide it by the splitting rule. The one exception is a one_to_one wire, which is E27.
5. 9.5 WHEN one copy of a chip overrides `layers/L23` with a new `mode`, only that copy SHALL change.
6. 9.6 WHEN something names a part of a layer that is `together`, the library SHALL use the fallback in the splitting rule and list it in `show`.

## Checker error codes

Each code gets one small file in `examples/broken/`, named after the code. The
test is that the file gives that code and no other.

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
| E21 | `p_scale` pushes a landing's probability above 1 |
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

E15 also covers a wire whose `site` names a layer the dendrite cannot reach. A
dendrite runs from the population's own layer up to L1. Layers with custom names
are not checked, because the library does not know their order.

Some cases to get right:

- **E19** is the code for requirement 6.4, a wire that names an inner population
  and not a pin.
- **E16** does not apply to a wire from a device or a wire into a pin, since both
  leave out `p`.
- **E01** also covers `NaN`, `Infinity` and a field written twice in one object.
  Python's JSON reader accepts all three unless it is told not to.
- **Several kinds at once:** a file with a misspelled field and a wire to nowhere
  must report both. The checker works on the plain JSON data and does not stop
  when Pydantic rejects a file. `read` raises an error that carries the same list
  of problems.

## Known answers (must never be edited to pass a test)

These numbers were computed separately from any code. A test that disagrees means
the code is wrong.

### Sizes for pd14

| n | L23.exc | L23.inh | L4.exc | L4.inh | L5.exc | L5.inh | L6.exc | L6.inh |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 3 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 |
| 20 | 5 | 1 | 6 | 1 | 1 | 1 | 4 | 1 |
| 100 | 27 | 8 | 28 | 7 | 6 | 1 | 19 | 4 |
| 500 | 134 | 38 | 142 | 36 | 31 | 7 | 93 | 19 |
| 1000 | 268 | 76 | 284 | 71 | 63 | 14 | 186 | 38 |
| 77169 | 20683 | 5834 | 21915 | 5479 | 4850 | 1065 | 14395 | 2948 |

The `pair` example with n = 100 gives 80 and 20.

### Seeds

| Run seed | Path | Field | Result |
| --- | --- | --- | --- |
| 42 | `L5.exc` | `threshold` | 5468587285108236257 |
| 42 | `L5.exc` | `cells` | 11011023994086887418 |
| 43 | `L5.exc` | `threshold` | 10603860422816678610 |
| 42 | `area/col1/w1` | `weight` | 4166259390875847902 |

### Synapse counts for random_multi

S = ln(1 − p) / ln(1 − 1 / (N_from · N_to)), rounded to the nearest whole number.
Use `log1p` for both logarithms.

| Case | Expected |
| --- | --- |
| pd14 at n = 77169, `L5.inh` to `L5.exc` | 2,411,184 |
| pd14 at n = 77169, all 55 wires | 299,681,554 |
| pd14 at n = 500, `L5.inh` to `L5.exc` | 101 |
| pd14 at n = 500, all 55 wires | 12,599 |

### Flattening two-areas

| Item | Expected |
| --- | --- |
| Populations | 19 |
| Cells | 1,150 |
| Wires between populations, plus the one from `senses` | 128 |
| Chips and pins left | 0 |

The 128 are 55 inside each area and 18 from the 11 outer wires, since wires 2 and
11 each become 4 and wire 8 becomes 2. Background devices and their wires are
counted separately: 8 of each per area, so 16 of each.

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

The undivided wire has 1912. The difference of one comes from rounding four
numbers in place of one, and it is expected.

Flattening `split-layers`:

| Item | Expected |
| --- | --- |
| Populations, counting each part | 18 |
| Cells | 1,000 |
| Wires between populations | 113 |

The 18 are 8 whole populations in one copy and 10 in the other. The 113 are 55
wires in one copy, and 54 plus the 4 divided ones in the other.

### Property tests

- Read, save and read again gives the same object.
- Shares always add up to n when n is at least the number of populations.
- The fast size method matches the one-cell-at-a-time method for n up to 300.
- Changing the order of wires does not change any seed.
- Damaging one field of a valid file gives an error message, never a crash.

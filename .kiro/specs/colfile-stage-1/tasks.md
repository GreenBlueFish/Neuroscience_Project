# Implementation plan — colfile, stage 1

Build in this order. Each task writes its tests first, ends with those tests
passing on Windows and Linux, and with a commit. Never edit a known answer or a
broken example to make a test pass. If credits run low, stop after task 7: that
leaves a complete single-chip library, with nesting and split layers deferred.
The reader must already accept `layers` and `sub` from task 2 so no file changes
later.

Each error code arrives with the task that can test it, so no task ends with
failing tests: **task 4** adds E01–E16, E24, E25; **task 5** adds E17; **task 8**
adds E18–E23; **task 10** adds E26–E28.

- [x] 1. Set up the repo, package, pytest and GitHub Actions for both systems
  - Create `pyproject.toml` (setuptools, pip-installable), the `colfile` package
    skeleton (`model`, `io`, `check`, `sizes`, `flatten`, `seeds`, `cli`,
    `__init__`), and the `examples/`, `examples/broken/`, `schema/`, `tests/`
    folders.
  - Pin runtime deps to Pydantic 2; dev deps to pytest and Hypothesis; add no
    other packages.
  - Add a GitHub Actions workflow with a Windows + Ubuntu matrix running the test
    suite.
  - Add a placeholder test proving the package imports on both OSes.
  - _Requirements: 7.1_

- [x] 2. Write the data classes and reader, enough to load `pair`
  - 2.1 Write tests first: load the `pair` file and assert every field is present
    (1.1); invalid JSON reports line and column (1.2); `format` newer than known
    is refused with the needed version (1.3); the upgrade hook runs for an older
    `format` using a made-up upgrade injected in the test and leaves the file
    alone (1.4); reading never imports or runs project code (1.5); `Spread`
    plain-number vs spread (4.1), `spread.sd`, `Spread.from_sd`, and
    `spread.reset_to_data` keeping the range (4.2, 4.3), and `reset_to_data()`
    raising a clear error and changing nothing when there is no `data`.
  - 2.2 Implement `model.py`: all top-level `Chip` fields in document order;
    `Population`, `Wire`, `Pin`, `Device`, `Layer`, neuron models, `Dendrite`,
    `Spread`, `references` (key→text), synapse/short_term/learning objects;
    reserved lists/fields accepted and stored; `ext` kept verbatim and unchecked;
    `extra = "forbid"` on checked objects; `layers` and `sub` accepted now even
    though behaviour comes later. Add the single **built-in defaults table**
    (lif, izhikevich, dendrite values from the spec) that flattening will later
    read.
  - 2.3 Implement `_json.py` (private): the raw JSON parse shared by `io` and
    `check`, reporting line/column and rejecting `NaN`/`Infinity`/duplicate keys
    (E01). Then implement `io.read` on top of it: version gate (new→refuse, `<1`
    or missing→E02, older→empty upgrade hook) and pure data load. Numbers stay as
    plain `int`/`float`, so an unedited whole number stays whole and a decimal
    stays decimal (2.6) with no literal-preserving store. Decimal shares are read
    as their exact decimal value (text / `Decimal`) so task 5 can turn them into
    exact fractions. **Until task 4 exists, `read` surfaces only `_json` parse
    errors and Pydantic validation errors** — the plain-JSON checker pass is
    wired in at task 4.
  - 2.3a Both `io` and `check` import `_json` for the shared parse. The import
    between the two packages is **one-way**: from task 4, `io` may import `check`,
    and `check` never imports `io`. At task 2 neither import exists yet, so there
    is no cycle to worry about.
  - 2.4 Create `examples/pair.col.json` matching the document's sample file.
  - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 4.1, 4.2, 4.3_

- [ ] 3. Write saving and layout files, with the round-trip tests
  - 3.1 Tests first: read→save→read equality (2.1); save-again byte-identical on
    Windows and Linux (2.2); interrupted save leaves the old file intact (2.3);
    `ext` unchanged (2.4); layout read/save round-trips and a missing layout file
    gives empty positions (2.5); an unedited whole number stays whole and a
    decimal stays decimal — `4` does not become `4.0` — while spelling may change,
    so `1.50` may save as `1.5` (2.6).
  - 3.2 Implement `io.save`: UTF-8, `\n` endings, 2-space indent, one trailing
    newline, document field order with `ext` last, only present/user-set fields
    (no defaults written in), unedited numbers keeping value and whole-vs-decimal
    type via plain `int`/`float`, atomic temp-file-then-`os.replace`. Implement
    `read_layout`/`save_layout` for `<name>.layout.json` (empty positions when
    the file is missing).
  - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6_

- [ ] 4. Write the checker for a single file, with the broken examples for
       E01–E16, E24 and E25
  - 4.1 Tests first: create one `examples/broken/` file per code in this task's
    set (E01–E16, E24, E25) and assert each yields exactly that code and no other;
    a multi-problem file (e.g. a misspelled field plus a wire to nowhere) reports
    all at once (3.1); each problem has code/file/path/what/fix (3.2); unknown
    field suggests the closest name (3.3, E03); nothing is flagged for size (3.4);
    E01 also catches `NaN`/`Infinity`/duplicate keys; E16 does **not** fire for a
    device wire or a pin wire; the two E11 worked cases — (mean 0, var 1, min 4.7)
    passes, min 4.8 is E11. (E17–E23 and E26–E28 arrive in tasks 5, 8 and 10.)
  - 4.2 Implement `check.py` to parse with `_json` and run over the **plain JSON
    data** (not the Pydantic model, so unrelated problems report together), with
    the rules for E01–E16, E24 and E25: solver-name validation (E09), the E11
    Gaussian-tail test with `math.erfc` and mirrored tails, E06 disallowing `/`
    and `@` in ids, device settings required (E04), and the fail-slow collector
    returning all problems in one pass. `check` parses with `_json` and **never
    imports `io`**. Wire the checker into `io.read` (so `io` imports `check`, the
    one-way direction) so, from this task on, `read` raises an error carrying that
    same problem list.
  - _Requirements: 3.1, 3.2, 3.3, 3.4, 4.4_

- [ ] 5. Write the size rule and match the table, then add E17
  - 5.1 Tests first: the pd14 size table for n = 3, 20, 100, 500, 1000, 77169; the
    `pair` 80/20 answer; very uneven shares such as `[1, 1, 1000000]` (each ≥ 1,
    exact total, large share takes the remainder); **decimal shares** turned into
    exact fractions from their decimal text, not from the binary float (e.g.
    `Fraction("0.1")`, so `0.1` behaves exactly and does not skew the split);
    n smaller than the population count; `cells` stays fixed and adds on top of
    `n` (5.2); runs to the largest signed 64-bit n without per-cell looping (5.3);
    the "divide without rule 1" variant; and the `one_to_one` different-size
    broken example (E17).
  - 5.2 Implement `sizes.py` with `split_sizes(n, shares)` accepting whole-number
    or decimal shares, converting each decimal to an exact `Fraction` from its
    decimal text (never `Fraction(float)`), as the largest-remainder rule with
    integer/`Fraction` arithmetic, O(populations), plus the no-rule-1 variant used
    later by layer splitting and `fixed_*` division. Add the E17 check
    (`one_to_one` joining populations of different sizes) and its broken example.
  - _Requirements: 5.1, 5.2, 5.3_

- [ ] 6. Write the script that generates pd14, and match the synapse counts
  - 6.1 Tests first: the four random_multi totals — n=77169 L5.inh→L5.exc =
    2,411,184; n=77169 all 55 wires = 299,681,554; n=500 L5.inh→L5.exc = 101;
    n=500 all 55 wires = 12,599; and that the generator emits exactly 55 wires
    with the nine listed zero entries skipped.
  - 6.2 Implement `examples/gen_pd14.py`: build populations/wires from the two
    tables, counting wires **by script** over the 8×8 matrix (entry > 0 → wire,
    including 0.0003; `sensory_in` column → pin landings); apply the settings
    table, estimate marks, sd = 10% of mean for estimated weight spreads, min 0
    weights, min-one-step delays; pins `top_down_in`/`lateral_in` at p=0.05
    estimate and outputs `l23_out`/`l5_out`/`l6_out`; `L23` layer with `L2`/`L3`
    shares 1/2 `together`; `notes` recording the estimated ratio; wires named by
    ends. Implement the random_multi total with `log1p` on both logarithms.
  - 6.3 Generate `examples/pd14.col.json` and keep the script in the repo.
  - _Requirements: 5.1_

- [ ] 7. Write seeds and match the known answers
  - 7.1 Tests first: the four seed rows (run seed/path/field → result) and a
    property test that reordering wires changes no seed.
  - 7.2 Implement `seeds.py` `make_seed` exactly as given (blake2b, 8-byte digest,
    little-endian).
  - _Requirements: 7.1, 7.2_

- [ ] 8. Load nested chips, then check pins, loops and overrides, with E18–E23
  - This task does **not** test flattening — task 9 builds it. Tests here work on
    the **loaded** nested chips: overrides, copies, depth, pin and loop checks.
  - 8.1 Tests first (broken examples E18–E23 added here): self-containment at any
    depth reports the full loop (6.2, E23); two copies of one file, one with
    overrides, only that copy changes (6.3); a wire from outside naming an inner
    population and not a pin is reported as **E19** — requirement 6.4, not E08 or
    E04; a placed chip's `n` replaces that chip's own `n`; deep nesting loads past
    Python's recursion limit (6.5); a file with arrays still **reads, checks and
    saves** (the "flattening says arrays arrive in stage 6" part of 6.6 is tested
    in task 9); the value-precedence merge order and object/spread/number
    replacement semantics on the loaded chip; E18 (wrong-direction pin), E20
    (device wire setting `cells`/`p`, or pin wire setting `p`/`site`), E21
    (`p_scale` > 1), E22 (chip file not found).
  - 8.2 Implement inner-chip loading in `io` (relative `/` paths, inner `n` kept,
    placed-chip `n` replacing the chip's own `n`), the explicit-stack nesting walk
    so loading is not bounded by Python's recursion limit, override resolution
    (`at` paths incl. wire-id and `layers/L23`; cannot add/remove), and the pin
    cross-chip and multi-landing checks feeding E18, E19, E20, E21, E22, E23.
  - _Requirements: 6.2, 6.3, 6.4, 6.5, (reading/checking/saving part of) 6.6_

- [ ] 9. Write flattening, and match the two-areas numbers
  - 9.1 Tests first: flatten contains no chips and no pins (6.1); flattening a file
    with arrays says arrays arrive in stage 6 (flatten part of 6.6); build
    `examples/two-areas.col.json` from the 11-wire table and assert the flatten
    counts — 19 populations, 1,150 cells, 128 population wires (incl. the one from
    `senses`; wires 2 and 11 → 4 each, wire 8 → 2), 0 chips and pins, and 16
    background devices/wires total; identical flatten on Windows and Linux (7.1).
  - 9.2 Implement `flatten.py` (depends on `io`) producing the flat-file schema
    (`flat_format`, `run`, `groups`, `populations`, `devices`, `wires`), full-path
    ids, depth-first order, per-population `start`, the `effect` field (`excites`/
    `inhibits` from `kind`), built-in defaults filled in, pin landings expanded
    with `:<n>` paths and `p_scale`, and the arrays-arrive-in-stage-6 message.
  - _Requirements: 6.1, 6.6, 7.1_

- [ ] 10. Add split layers with E26–E28, and match the split-layers numbers
  - 10.1 Tests first (broken examples E26–E28 added here): switching `apart` with
    no other change keeps cell numbers, seeds and wires (9.1); `apart` then back
    gives an identical file (9.2); `together` keeps `sub` with no effect (9.3); a
    wire with `sub` divides, with `one_to_one` + `sub` as E27 (9.4); overriding
    `layers/L23` mode changes only that copy (9.5); naming a part of a `together`
    layer uses the fallback and the fallback is reported in **`flatten`'s notes
    data** (9.6 — assert on the returned notes, not on `show`'s printed text; task
    11 tests that `show` prints them); a pin landing's `sub` divides like a wire's;
    E26 (apart with fewer than two sublayers), E28 (all sublayer shares of a
    population are 0). Match the sublayer-size table
    (1→0/1, 8→3/5, 38→13/25, 134→45/89, 20683→6894/13789), the divided-wire totals
    (216/426/426/843 = 1911 vs undivided 1912), and the split-layers flatten
    counts (18 populations, 1,000 cells, 113 wires). Build
    `examples/split-layers.col.json` from the two given overrides.
  - 10.2 Implement the splitting rule in `flatten.py`: size-first then divide by
    share (size rule minus rule 1), order and seed preservation, whole wires by
    default, `sub`-driven division (combination wires, `fixed_*` count division,
    0-removal, `@`/`*` paths, new seeds), pin-landing `sub` division, and the
    built-in layer order for `site` resolution and E15 reachability. `flatten`
    **returns its notes as structured data** on the `FlatNetwork` (fallbacks,
    paused wires, unfinished pins), so the together-fallback drops/aliases are
    recorded as notes rather than printed; `show` reads that data in task 11. Add
    the E26, E27 and E28 checks.
  - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.5, 9.6_

- [ ] 11. Write the command-line tool
  - 11.1 Tests first: `check` exits 0 with no problems and 1 with any (8.1);
    `show` prints the chip tree, cells per population and wire count with inner
    chips indented and a `notes` section that **prints the notes data `flatten`
    returned** (fallbacks, paused wires, unfinished pins — this is where 9.6's
    printed output is tested), asserting numbers and names not spacing (8.2);
    `flatten -o` writes the flat JSON (8.3); `new` makes a blank chip with the
    five layers (`L23` splittable, `together`) and the six standard pins with no
    landings (8.4).
  - 11.2 Implement `cli.py` with the four subcommands.
  - _Requirements: 8.1, 8.2, 8.3, 8.4_

- [ ] 12. Add the property tests, then export the schema and a short README
  - 12.1 Write the Hypothesis property tests: round-trip equality; shares sum to n
    when n ≥ #populations; fast vs one-cell size method for n ≤ 300; wire reorder
    leaves seeds unchanged; damaging one field gives a message, never a crash.
  - 12.2 Export `schema/col.schema.json` from the Pydantic models and add a short
    README covering install and the CLI.
  - _Requirements: 2.1, 5.1, 7.2_

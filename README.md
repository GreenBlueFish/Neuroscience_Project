# Cortical column workbench

Three parts so far. Stage 5 lets networks learn, and runs through all of them:

- **Stage 1, `colfile`:** reads, checks, saves and flattens column files. It is described here.
- **Stage 2, `colengine`:** runs them one time step at a time. See [engine/README.md](engine/README.md).
- **Stage 3, `workbench`:** the window where you draw columns. See [workbench/README.md](workbench/README.md).

## colfile

Stage 1 is `colfile`, a small Python library and command for cortical column files
(`.col.json`). It reads, checks, saves and flattens them. It needs Python 3.11 or
newer and nothing else. `docs/stage-1.md` says what every field and error code means.

```
python -m pip install -e ".[dev]"
python -m pytest
colfile show examples/two-areas.col.json
```

A chip is plain dicts and lists, the same shape as the file:

```python
from colfile import check, flatten, read, save

chip = read("examples/pd14.col.json")
chip["n"] = 1000
print(check("examples/pd14.col.json", chip))      # check edits before saving
network = flatten("examples/pd14.col.json", chip)
save(chip, "examples/small.col.json")
```

| File | What it does |
| --- | --- |
| `fields.py` | The format, as tables. Add a field here and nowhere else |
| `network.py` | Opens chips inside chips, checks them and flattens them |
| `io.py` | Reads and saves |
| `sizes.py`, `seeds.py`, `spread.py` | Cell counts, seeds, and means with variances |
| `errors.py` | What a problem looks like |
| `cli.py` | The `colfile` command |

A small copy of a large column fires far too much, because each cell loses most of its inputs.
Set `full_n` to the size it stands for and `calm` to true, and each cell gets as many inputs as at
that size, by connecting to the same cells more than once. It is off unless you turn it on. A box
that places a column can set both too, and `calm` on a drawing covers every column inside it that
does not say otherwise. This also makes cells fire together too much, so trust larger columns more.

After changing `fields.py`, run `python examples/make_examples.py` to update the schema.

## License

MIT. See `LICENSE`.

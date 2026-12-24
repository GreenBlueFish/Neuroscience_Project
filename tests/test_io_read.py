"""Task 2 reader tests: requirements 1.1-1.5 and 2.6.

Loading `pair`, JSON error line/column, version gate, the (empty) upgrade hook,
no code execution from a project folder, and int/float preservation.
"""

from pathlib import Path

import pytest

from colfile import io
from colfile._json import JsonParseError, parse
from colfile.model import Chip, Spread

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
PAIR = EXAMPLES / "pair.col.json"


# ---- 1.1 a valid file holds every field ----------------------------------

def test_read_pair_returns_chip_with_every_field():
    chip = io.read(PAIR)
    assert isinstance(chip, Chip)
    assert chip.format == 1
    assert chip.name == "pair"
    assert chip.n == 100
    assert len(chip.populations) == 2
    assert chip.populations[0].id == "L5.exc"
    assert chip.populations[0].parts == 2
    assert chip.populations[1].id == "L5.pv"
    assert len(chip.wires) == 1
    w = chip.wires[0]
    assert w.id == "w1"
    assert w.from_ == "L5.exc"
    assert w.to == "L5.pv"
    assert isinstance(w.weight, Spread)
    assert w.weight.mean == 87.8
    assert chip.references["potjans2014"].startswith("Potjans")


def test_read_pair_preserves_int_and_float_types():
    chip = io.read(PAIR)
    assert isinstance(chip.n, int)            # 100 stays int (2.6)
    assert isinstance(chip.wires[0].delay, float)  # 1.5 stays float
    # min was written as 0 (int) in the file
    assert isinstance(chip.wires[0].weight.min, int)


# ---- 1.2 invalid JSON reports line and column -----------------------------

def test_invalid_json_reports_line_and_column(tmp_path):
    bad = tmp_path / "bad.col.json"
    bad.write_text('{\n  "format": 1,\n  "name": ,\n}\n', encoding="utf-8")
    with pytest.raises(JsonParseError) as exc:
        io.read(bad)
    assert exc.value.line == 3
    assert exc.value.column >= 1


def test_json_rejects_nan_infinity_and_duplicate_keys(tmp_path):
    for text in ['{"x": NaN}', '{"x": Infinity}', '{"a": 1, "a": 2}']:
        p = tmp_path / "f.json"
        p.write_text(text, encoding="utf-8")
        with pytest.raises(JsonParseError):
            parse(p.read_text(encoding="utf-8"))


# ---- 1.3 newer format refused with needed version -------------------------

def test_newer_format_is_refused_and_names_version(tmp_path):
    f = tmp_path / "future.col.json"
    f.write_text('{"format": 2, "name": "x"}', encoding="utf-8")
    with pytest.raises(ValueError) as exc:
        io.read(f)
    # message names the version the library supports
    assert "1" in str(exc.value)


# ---- 1.4 older format upgraded in memory, file untouched ------------------

def test_older_format_runs_upgrade_hook(monkeypatch, tmp_path):
    # Inject a made-up upgrade from format 0 -> 1 just for this test.
    f = tmp_path / "old.col.json"
    original = '{"format": 0, "name": "x"}'
    f.write_text(original, encoding="utf-8")

    calls = []

    def fake_upgrade(data):
        calls.append(dict(data))
        data = dict(data)
        data["format"] = 1
        return data

    monkeypatch.setattr(io, "_UPGRADES", {0: fake_upgrade})
    chip = io.read(f)
    assert chip.format == 1
    assert calls  # hook ran
    # file on disk is unchanged (1.4)
    assert f.read_text(encoding="utf-8") == original


def test_format_zero_hook_list_is_empty_by_default(tmp_path):
    # By default there are no upgrades, so format 0 cannot be loaded (E02 range).
    f = tmp_path / "old.col.json"
    f.write_text('{"format": 0, "name": "x"}', encoding="utf-8")
    with pytest.raises(ValueError):
        io.read(f)


# ---- 1.5 never run or import code from a project folder --------------------

def test_read_does_not_execute_project_code(tmp_path):
    # A sibling module that would set a flag if imported.
    (tmp_path / "evil.py").write_text(
        "raise RuntimeError('project code was imported')\n", encoding="utf-8"
    )
    f = tmp_path / "x.col.json"
    f.write_text('{"format": 1, "name": "x"}', encoding="utf-8")
    # Reading must not import evil.py; it just parses data.
    chip = io.read(f)
    assert chip.name == "x"

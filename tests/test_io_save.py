"""Task 3 tests: saving and layout files (requirements 2.1-2.6). Tests first.

Watch items:
- compare saved files as raw bytes, writing "\n" explicitly even on Windows;
- for 2.3, make both the write and the final rename fail, leaving the old file
  intact with no temporary file left behind;
- pair's layout lives in pair.layout.json (not pair.col.layout.json);
- save, read, save again gives identical bytes for every example.
"""

import os
from pathlib import Path

import pytest

from colfile import io
from colfile.model import Chip

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
PAIR = EXAMPLES / "pair.col.json"


# ---- 2.1 read -> save -> read equality ------------------------------------

def test_read_save_read_is_equal(tmp_path):
    chip = io.read(PAIR)
    out = tmp_path / "pair.col.json"
    io.save(chip, out)
    again = io.read(out)
    assert again == chip


# ---- 2.2 save bytes are stable and use "\n" -------------------------------

def test_saved_bytes_use_lf_and_are_stable(tmp_path):
    chip = io.read(PAIR)
    a = tmp_path / "a.col.json"
    b = tmp_path / "b.col.json"
    io.save(chip, a)
    io.save(io.read(a), b)
    raw_a = a.read_bytes()
    raw_b = b.read_bytes()
    assert raw_a == raw_b                 # byte-identical
    assert b"\r\n" not in raw_a           # no CRLF, even on Windows
    assert raw_a.endswith(b"\n")          # exactly one trailing newline
    assert not raw_a.endswith(b"\n\n")


def test_save_read_save_identical_for_every_example(tmp_path):
    for src in EXAMPLES.glob("*.col.json"):
        chip = io.read(src)
        first = tmp_path / "first.col.json"
        second = tmp_path / "second.col.json"
        io.save(chip, first)
        io.save(io.read(first), second)
        assert first.read_bytes() == second.read_bytes(), src.name


# ---- 2.2 formatting: 2-space indent, field order, ext last ----------------

def test_two_space_indent(tmp_path):
    chip = io.read(PAIR)
    out = tmp_path / "pair.col.json"
    io.save(chip, out)
    lines = out.read_text(encoding="utf-8").splitlines()
    # top-level keys are indented by two spaces
    assert any(line.startswith('  "format"') for line in lines)


# ---- 2.3 no defaults written in -------------------------------------------

def test_defaults_are_not_written_in(tmp_path):
    chip = io.read(PAIR)
    out = tmp_path / "pair.col.json"
    io.save(chip, out)
    text = out.read_text(encoding="utf-8")
    # `cells` defaults to "random" on wires but was not in the file
    assert '"cells"' not in text
    # the pv population never set `parts`, so it must not appear for it
    assert text.count('"parts"') == 1  # only L5.exc set parts: 2


# ---- 2.6 int stays int, float stays float ---------------------------------

def test_numbers_keep_whole_or_decimal(tmp_path):
    chip = io.read(PAIR)
    out = tmp_path / "pair.col.json"
    io.save(chip, out)
    text = out.read_text(encoding="utf-8")
    assert '"n": 100' in text          # int stays int, not 100.0
    assert '"delay": 1.5' in text      # float stays float


# ---- 2.4 ext kept unchanged -----------------------------------------------

def test_ext_is_kept_unchanged(tmp_path):
    src = tmp_path / "x.col.json"
    src.write_text(
        '{"format": 1, "name": "x", "ext": {"anything": [1, 2, {"k": "v"}]}}',
        encoding="utf-8",
    )
    chip = io.read(src)
    out = tmp_path / "x2.col.json"
    io.save(chip, out)
    assert io.read(out).ext == {"anything": [1, 2, {"k": "v"}]}


# ---- 2.3 atomic save: write failure leaves old file intact ----------------

def test_write_failure_leaves_old_file_and_no_temp(tmp_path, monkeypatch):
    out = tmp_path / "pair.col.json"
    out.write_bytes(b'{"format": 1, "name": "OLD"}\n')
    chip = io.read(PAIR)

    import colfile.io as io_mod

    def fail_write(tmp, data):
        # Simulate a crash partway: the temp file may exist, then write fails.
        tmp.write_bytes(data[: len(data) // 2])
        raise OSError("disk full during write")

    monkeypatch.setattr(io_mod, "_write_temp", fail_write)

    with pytest.raises(OSError):
        io.save(chip, out)

    # Old file intact.
    assert out.read_bytes() == b'{"format": 1, "name": "OLD"}\n'
    # No temp file left behind.
    leftovers = [p for p in tmp_path.iterdir() if p.name != "pair.col.json"]
    assert leftovers == []


# ---- 2.3 atomic save: rename failure leaves old file intact ---------------

def test_rename_failure_leaves_old_file_and_no_temp(tmp_path, monkeypatch):
    out = tmp_path / "pair.col.json"
    out.write_bytes(b'{"format": 1, "name": "OLD"}\n')
    chip = io.read(PAIR)

    import colfile.io as io_mod

    def boom(src, dst):
        raise OSError("rename failed")

    monkeypatch.setattr(io_mod.os, "replace", boom)

    with pytest.raises(OSError):
        io.save(chip, out)

    assert out.read_bytes() == b'{"format": 1, "name": "OLD"}\n'
    leftovers = [p for p in tmp_path.iterdir() if p.name != "pair.col.json"]
    assert leftovers == []


# ---- 2.5 layout files ------------------------------------------------------

def test_layout_path_is_name_layout_json(tmp_path):
    chip_path = tmp_path / "pair.col.json"
    assert io.layout_path(chip_path).name == "pair.layout.json"


def test_missing_layout_gives_empty_positions(tmp_path):
    chip_path = tmp_path / "pair.col.json"
    assert io.read_layout(chip_path) == {}


def test_layout_round_trips(tmp_path):
    chip_path = tmp_path / "pair.col.json"
    positions = {"L5.exc": [10, 20], "L5.pv": [30, 40]}
    io.save_layout(positions, chip_path)
    assert io.layout_path(chip_path).exists()
    assert io.read_layout(chip_path) == positions
    # saved layout uses LF and one trailing newline
    raw = io.layout_path(chip_path).read_bytes()
    assert b"\r\n" not in raw
    assert raw.endswith(b"\n") and not raw.endswith(b"\n\n")

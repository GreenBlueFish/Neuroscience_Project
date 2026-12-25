"""Round-3 fixes for save/layout/JSON (requirements 2.x). Tests first.

Numbered to match the review list (1-8).
"""

from pathlib import Path

import pytest
from pydantic import ValidationError

from colfile import io
from colfile._json import JsonParseError, parse
from colfile.model import Chip, Layer

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
PAIR = EXAMPLES / "pair.col.json"


# ---- 1. positions come from the real token, not a text search -------------

def test_duplicate_p_in_first_of_three_wires_points_at_second_p():
    text = (
        '{\n'
        '  "format": 1,\n'
        '  "name": "x",\n'
        '  "wires": [\n'
        '    {"id": "w1", "from": "a", "to": "b", "p": 0.1, "p": 0.2},\n'
        '    {"id": "w2", "from": "a", "to": "b", "p": 0.3},\n'
        '    {"id": "w3", "from": "a", "to": "b", "p": 0.4}\n'
        '  ]\n'
        '}\n'
    )
    with pytest.raises(JsonParseError) as exc:
        parse(text)
    # The duplicate is the second "p" on line 5; not w2's or w3's p.
    assert exc.value.line == 5
    # The second "p" key starts after the first; column must be past column 40.
    assert exc.value.column > 40


def test_nan_in_notes_before_a_real_nan_points_at_the_real_nan():
    text = (
        '{\n'
        '  "format": 1,\n'
        '  "name": "x",\n'
        '  "notes": "watch out for NaN here",\n'
        '  "n": NaN\n'
        '}\n'
    )
    with pytest.raises(JsonParseError) as exc:
        parse(text)
    # The real NaN is the bare literal on line 5, not the word inside notes.
    assert exc.value.line == 5


def test_duplicate_key_written_with_unicode_escape_is_detected():
    # "\u0070" is "p"; the object has p twice, one spelled with an escape.
    text = '{"p": 1, "\\u0070": 2}'
    with pytest.raises(JsonParseError) as exc:
        parse(text)
    assert "p" in str(exc.value)


# ---- 2. save/save_layout refuse NaN and infinity, including ext -----------

def test_save_refuses_nan_in_ext_before_touching_disk(tmp_path):
    chip = Chip(format=1, name="x", ext={"bad": float("nan")})
    out = tmp_path / "x.col.json"
    with pytest.raises(ValueError):
        io.save(chip, out)
    assert not out.exists()


def test_save_refuses_infinity(tmp_path):
    chip = Chip(format=1, name="x", ext={"bad": float("inf")})
    out = tmp_path / "x.col.json"
    with pytest.raises(ValueError):
        io.save(chip, out)
    assert not out.exists()


def test_save_layout_refuses_nan(tmp_path):
    chip_path = tmp_path / "x.col.json"
    with pytest.raises(ValueError):
        io.save_layout({"a": [float("nan"), 0]}, chip_path)
    assert not io.layout_path(chip_path).exists()


# ---- 3. save refuses a chip that would not load back ----------------------

def test_save_refuses_chip_that_would_not_load_back(tmp_path):
    import warnings

    out = tmp_path / "x.col.json"
    out.write_bytes(b'{"format": 1, "name": "OLD"}\n')
    chip = io.read(PAIR)
    # Append a plain dict with a wrong type where a Layer belongs.
    object.__setattr__(chip, "layers", [{"not": "a layer"}])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # the bad value trips a serializer warning
        with pytest.raises(ValueError):
            io.save(chip, out)
    # Old file intact.
    assert out.read_bytes() == b'{"format": 1, "name": "OLD"}\n'


# ---- 4. None means "remove"; nulls kept in ext/reserved/plugin ------------

def test_none_optional_field_is_left_out_when_saving(tmp_path):
    chip = io.read(PAIR)
    chip.label = None  # optional, set to None => omit
    out = tmp_path / "x.col.json"
    io.save(chip, out)
    assert '"label"' not in out.read_text(encoding="utf-8")


def test_null_is_kept_inside_ext(tmp_path):
    chip = Chip(format=1, name="x", ext={"keepme": None})
    out = tmp_path / "x.col.json"
    io.save(chip, out)
    assert '"keepme": null' in out.read_text(encoding="utf-8")


# ---- 5. read_layout raises clear errors for bad layout files --------------

def _layout_for(tmp_path):
    return io.layout_path(tmp_path / "x.col.json")


def test_read_layout_rejects_non_utf8(tmp_path):
    _layout_for(tmp_path).write_bytes(b'{"format": 1, "positions": {"a\xe9": [1,2]}}')
    with pytest.raises(JsonParseError):
        io.read_layout(tmp_path / "x.col.json")


def test_read_layout_rejects_non_object(tmp_path):
    _layout_for(tmp_path).write_text("[1, 2, 3]", encoding="utf-8")
    with pytest.raises(ValueError):
        io.read_layout(tmp_path / "x.col.json")


def test_read_layout_rejects_bad_or_newer_format(tmp_path):
    _layout_for(tmp_path).write_text('{"format": 2, "positions": {}}', encoding="utf-8")
    with pytest.raises(ValueError):
        io.read_layout(tmp_path / "x.col.json")


def test_read_layout_rejects_position_that_is_not_two_numbers(tmp_path):
    _layout_for(tmp_path).write_text(
        '{"format": 1, "positions": {"a": [1, 2, 3]}}', encoding="utf-8"
    )
    with pytest.raises(ValueError):
        io.read_layout(tmp_path / "x.col.json")


# ---- 6. unique temp name; never delete a file save did not create ---------

def test_save_uses_unique_temp_and_keeps_unrelated_tmp(tmp_path, monkeypatch):
    out = tmp_path / "x.col.json"
    # A pre-existing file that looks like a temp file but is not ours.
    bystander = tmp_path / "x.col.json.tmp"
    bystander.write_bytes(b"do not touch")

    import colfile.io as io_mod

    def fail_write(tmp, data):
        raise OSError("boom")

    monkeypatch.setattr(io_mod, "_write_temp", fail_write)
    chip = Chip(format=1, name="x")
    with pytest.raises(OSError):
        io.save(chip, out)

    # The bystander .tmp file must be untouched (save used a unique name).
    assert bystander.read_bytes() == b"do not touch"


# ---- 7. integer too long to convert -> JsonParseError ---------------------

def test_absurdly_long_integer_raises_json_parse_error():
    text = '{"n": ' + "9" * 10000 + "}"
    with pytest.raises(JsonParseError):
        parse(text)


# ---- 8. UTF-8 BOM -> say to save as UTF-8 without BOM ----------------------

def test_utf8_bom_message_says_without_bom(tmp_path):
    f = tmp_path / "bom.col.json"
    f.write_bytes(b"\xef\xbb\xbf" + b'{"format": 1, "name": "x"}')
    with pytest.raises(JsonParseError) as exc:
        io.read(f)
    assert "bom" in str(exc.value).lower()

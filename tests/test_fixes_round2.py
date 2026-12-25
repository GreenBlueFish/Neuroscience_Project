"""Round-2 fixes: one failing test each, then the fix (same commit).

Numbered to match the review list (1-11). Item 12 (ticking task 2) is a doc
change with no test.
"""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from pydantic import TypeAdapter

from colfile import io
from colfile._json import JsonParseError, parse
from colfile.model import (
    Device,
    Chip,
    Dendrite,
    Population,
    Spread,
    SpreadData,
    Wire,
)

_device = TypeAdapter(Device)

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
PAIR = EXAMPLES / "pair.col.json"


# ---- 1. from_sd: no unset args marked set; dump has dist and no nulls -----

def test_from_sd_does_not_mark_unset_arguments_as_set():
    s = Spread.from_sd(mean=10.0, sd=5.0)
    # Only mean and variance were really provided; range/source/data were not.
    assert "min" not in s.model_fields_set
    assert "max" not in s.model_fields_set
    assert "source" not in s.model_fields_set
    assert "data" not in s.model_fields_set


def test_from_sd_dump_includes_dist_and_writes_no_null():
    s = Spread.from_sd(mean=10.0, sd=5.0)
    dumped = s.dump()
    assert dumped["dist"] == "gaussian"
    assert all(v is not None for v in dumped.values())
    assert "min" not in dumped and "max" not in dumped


# ---- 2. typed model settings; unknown settings rejected; plugin loose -----

def test_lif_settings_typed_and_accept_number_or_spread():
    pop = Population(
        id="p", kind="pyramidal", layer="L5", share=1,
        model={"name": "lif", "C": 250, "threshold": {"dist": "gaussian",
                                                       "mean": -50, "variance": 1}},
    )
    assert pop.model.C == 250
    assert isinstance(pop.model.threshold, Spread)


def test_lif_rejects_unknown_setting():
    with pytest.raises(ValidationError):
        Population(id="p", kind="pyramidal", layer="L5", share=1,
                   model={"name": "lif", "nonsense": 1})


def test_izhikevich_rejects_unknown_setting():
    with pytest.raises(ValidationError):
        Population(id="p", kind="pyramidal", layer="L5", share=1,
                   model={"name": "izhikevich", "nonsense": 1})


def test_plugin_model_stays_loose():
    pop = Population(id="p", kind="pyramidal", layer="L5", share=1,
                     model={"name": "plugin:fancy", "whatever": 7})
    assert pop.model.name == "plugin:fancy"


def test_device_kind_settings_typed_and_reject_unknown():
    ok = _device.validate_python(
        {"id": "bg", "kind": "background", "rate": 8, "inputs": 1600}
    )
    assert ok.rate == 8
    with pytest.raises(ValidationError):
        _device.validate_python(
            {"id": "bg", "kind": "background", "rate": 8, "inputs": 1600,
             "nonsense": 1}
        )


# ---- 3. Spread.data is a strict class with required mean and variance -----

def test_spread_data_is_typed_with_required_fields():
    s = Spread(mean=1, variance=1, data={"mean": 87.8, "variance": 77.44})
    assert isinstance(s.data, SpreadData)
    assert s.data.mean == 87.8
    with pytest.raises(ValidationError):
        Spread(mean=1, variance=1, data={"mean": 87.8})  # variance missing


# ---- 4. Dendrite.coupling takes "auto", a number or a Spread --------------

def test_dendrite_coupling_accepts_auto_number_and_spread():
    assert Dendrite(coupling="auto").coupling == "auto"
    assert Dendrite(coupling=5).coupling == 5
    d = Dendrite(coupling={"dist": "gaussian", "mean": 5, "variance": 1})
    assert isinstance(d.coupling, Spread)


# ---- 5. overflow numbers (1e999 -> inf) are E01 ---------------------------

def test_overflow_number_is_rejected_as_e01():
    with pytest.raises(JsonParseError):
        parse('{"x": 1e999}')


# ---- 6. validate_assignment: chip.n = "500" is rejected -------------------

def test_assignment_is_validated():
    chip = io.read(PAIR)
    with pytest.raises(ValidationError):
        chip.n = "500"


# ---- 7. "from_" / "self_" in a file are rejected --------------------------

def test_file_using_from_underscore_is_rejected():
    with pytest.raises(ValidationError):
        Wire.model_validate({"id": "w", "from_": "a", "to": "b"})


def test_file_using_self_underscore_is_rejected():
    with pytest.raises(ValidationError):
        Wire.model_validate({"id": "w", "from": "a", "to": "b", "self_": True})


# ---- 8. Wire.chips reserved, any JSON value -------------------------------

def test_wire_chips_accepts_non_list_values():
    w = Wire.model_validate({"id": "w", "from": "a", "to": "b",
                             "chips": {"pairing": "diagonal"}})
    assert w.chips == {"pairing": "diagonal"}
    w2 = Wire.model_validate({"id": "w", "from": "a", "to": "b", "chips": 3})
    assert w2.chips == 3


# ---- 9. duplicate keys / NaN name the key/value and report real position --

def test_duplicate_key_names_key_and_real_position():
    text = '{\n  "a": 1,\n  "a": 2\n}\n'
    with pytest.raises(JsonParseError) as exc:
        parse(text)
    assert "a" in str(exc.value)
    assert exc.value.line == 3          # second "a" is on line 3
    assert not (exc.value.line == 1 and exc.value.column == 1)


def test_nan_names_value_and_real_position():
    text = '{\n  "x": NaN\n}\n'
    with pytest.raises(JsonParseError) as exc:
        parse(text)
    assert "NaN" in str(exc.value)
    assert exc.value.line == 2
    assert not (exc.value.line == 1 and exc.value.column == 1)


# ---- 10. non-UTF-8 and too-deep files raise JsonParseError ----------------

def test_non_utf8_file_raises_clear_json_parse_error(tmp_path):
    f = tmp_path / "latin.col.json"
    f.write_bytes(b'{"name": "caf\xe9"}')  # 0xe9 is Latin-1 e-acute, not UTF-8
    with pytest.raises(JsonParseError) as exc:
        io.read(f)
    assert "utf-8" in str(exc.value).lower() or "encod" in str(exc.value).lower()


def test_too_deeply_nested_file_raises_json_parse_error():
    deep = "[" * 20000 + "]" * 20000
    with pytest.raises(JsonParseError):
        parse(deep)


# ---- 11. 1.3 message names the version the file needs (format 2) ----------

def test_newer_format_message_names_format_2(tmp_path):
    f = tmp_path / "future.col.json"
    f.write_text('{"format": 2, "name": "x"}', encoding="utf-8")
    with pytest.raises(ValueError) as exc:
        io.read(f)
    assert "2" in str(exc.value)

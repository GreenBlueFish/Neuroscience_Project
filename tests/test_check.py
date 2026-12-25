"""Task 4: the single-file checker (E01-E16, E24, E25). Tests first.

The checker runs over plain JSON data, returns every problem as a list, and
never crashes whatever it is given. Each broken example yields exactly its one
code. (E17 is task 5; E18-E23 task 8; E26-E28 task 10.)
"""

import json
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from colfile import check
from colfile.check import Problem

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"
BROKEN = EXAMPLES / "broken"

# Codes introduced by task 4 (each has one broken example file).
TASK4_CODES = [
    "E01", "E02", "E03", "E04", "E05", "E06", "E07", "E08", "E09",
    "E10", "E11", "E12", "E13", "E14", "E15", "E16", "E24", "E25",
]


def codes(problems):
    return sorted({p.code for p in problems})


# ---- each broken example gives exactly its code ---------------------------

@pytest.mark.parametrize("code", TASK4_CODES)
def test_broken_example_gives_only_its_code(code):
    path = BROKEN / f"{code}.col.json"
    assert path.exists(), f"missing broken example {path.name}"
    problems = check(path)
    assert codes(problems) == [code], (
        f"{code}.col.json gave {codes(problems)}"
    )


# ---- Problem shape (3.2) --------------------------------------------------

def test_problem_has_code_file_path_message_fix():
    problems = check(BROKEN / "E08.col.json")
    p = problems[0]
    assert p.code and p.file and p.path and p.message
    rendered = str(p)
    assert p.code in rendered and p.path in rendered


# ---- 3.1 several problems reported at once --------------------------------

def test_several_problems_reported_at_once(tmp_path):
    # A misspelled top-level field (E03) and a wire to nowhere (E08).
    f = tmp_path / "m.col.json"
    f.write_text(
        json.dumps({
            "format": 1, "name": "x", "n": 10,
            "populatons": [],  # misspelled -> E03
            "populations": [{"id": "a", "kind": "pv", "layer": "L5", "share": 1}],
            "wires": [{"id": "w", "from": "a", "to": "ghost", "weight": 1,
                       "delay": 1, "p": 0.1}],
        }),
        encoding="utf-8",
    )
    cs = codes(check(f))
    assert "E03" in cs and "E08" in cs


# ---- 3.3 unknown field suggests the closest name --------------------------

def test_unknown_field_suggests_closest_name(tmp_path):
    f = tmp_path / "s.col.json"
    f.write_text('{"format": 1, "name": "x", "populaton": []}', encoding="utf-8")
    problems = [p for p in check(f) if p.code == "E03"]
    assert problems
    assert "populations" in problems[0].fix


# ---- 3.4 never flagged for size -------------------------------------------

def test_large_network_is_not_flagged(tmp_path):
    f = tmp_path / "big.col.json"
    f.write_text(
        json.dumps({"format": 1, "name": "x", "n": 9_000_000_000,
                    "populations": [{"id": "a", "kind": "pv", "layer": "L5",
                                     "share": 1}]}),
        encoding="utf-8",
    )
    assert check(f) == []


# ---- E02 variants ---------------------------------------------------------

@pytest.mark.parametrize("fmt", [None, 0, -1, 2, 99])
def test_format_missing_or_out_of_range_is_e02(tmp_path, fmt):
    body = {"name": "x"}
    if fmt is not None:
        body["format"] = fmt
    f = tmp_path / "f.col.json"
    f.write_text(json.dumps(body), encoding="utf-8")
    assert "E02" in codes(check(f))


# ---- E05 wrong type, including true / "1" / null --------------------------

@pytest.mark.parametrize("value", [True, "1", 1.5])
def test_wrong_type_for_n_is_e05(tmp_path, value):
    f = tmp_path / "t.col.json"
    f.write_text(json.dumps({"format": 1, "name": "x", "n": value}),
                 encoding="utf-8")
    cs = codes(check(f))
    assert "E05" in cs


def test_null_is_e05_outside_ext(tmp_path):
    f = tmp_path / "t.col.json"
    f.write_text('{"format": 1, "name": "x", "n": null}', encoding="utf-8")
    assert "E05" in codes(check(f))


def test_null_is_allowed_inside_ext_reserved_and_plugin(tmp_path):
    f = tmp_path / "t.col.json"
    f.write_text(
        json.dumps({
            "format": 1, "name": "x", "n": 1,
            "ext": {"anything": None},
            "sources": [None],
            "populations": [{"id": "a", "kind": "pv", "layer": "L5", "share": 1,
                             "model": {"name": "plugin:x", "opt": None}}],
        }),
        encoding="utf-8",
    )
    assert check(f) == []


# ---- one mistake, one problem ---------------------------------------------

def test_wrong_type_does_not_also_trigger_e04_or_e10(tmp_path):
    # p is text, not a number: E05 only, not also E16/E10.
    f = tmp_path / "o.col.json"
    f.write_text(
        json.dumps({
            "format": 1, "name": "x", "n": 10,
            "populations": [{"id": "a", "kind": "pv", "layer": "L5", "share": 1}],
            "wires": [{"id": "w", "from": "a", "to": "a", "p": "lots",
                       "weight": 1, "delay": 1}],
        }),
        encoding="utf-8",
    )
    cs = codes(check(f))
    assert cs == ["E05"], cs


# ---- E11 worked cases (4.4) -----------------------------------------------

def _chip_with_weight_range(tmp_path, mean, variance, mn=None, mx=None):
    weight = {"dist": "gaussian", "mean": mean, "variance": variance}
    if mn is not None:
        weight["min"] = mn
    if mx is not None:
        weight["max"] = mx
    body = {
        "format": 1, "name": "x", "n": 10,
        "populations": [{"id": "a", "kind": "pv", "layer": "L5", "share": 1}],
        "wires": [{"id": "w", "from": "a", "to": "a", "p": 0.1,
                   "weight": weight, "delay": 1}],
    }
    f = tmp_path / "e11.col.json"
    f.write_text(json.dumps(body), encoding="utf-8")
    return f


def test_e11_min_4_7_passes(tmp_path):
    f = _chip_with_weight_range(tmp_path, 0, 1, mn=4.7)
    assert "E11" not in codes(check(f))


def test_e11_min_4_8_fails(tmp_path):
    f = _chip_with_weight_range(tmp_path, 0, 1, mn=4.8)
    assert "E11" in codes(check(f))


def test_e11_zero_variance_mean_outside_range(tmp_path):
    f = _chip_with_weight_range(tmp_path, 100, 0, mn=0, mx=50)
    assert "E11" in codes(check(f))


def test_e11_zero_variance_mean_inside_range_ok(tmp_path):
    f = _chip_with_weight_range(tmp_path, 25, 0, mn=0, mx=50)
    assert "E11" not in codes(check(f))


def test_e11_only_min_or_only_max(tmp_path):
    # Only a min far above the mean -> almost never reached.
    f = _chip_with_weight_range(tmp_path, 0, 1, mn=10)
    assert "E11" in codes(check(f))


# ---- E08 must not fire for a path into an inner chip ----------------------

def test_e08_not_reported_for_inner_chip_path(tmp_path):
    f = tmp_path / "inner.col.json"
    f.write_text(
        json.dumps({
            "format": 1, "name": "x", "n": 10,
            "populations": [{"id": "a", "kind": "pv", "layer": "L5", "share": 1}],
            "chips": [{"id": "col1", "use": "other.col.json"}],
            "wires": [{"id": "w", "from": "a", "to": "col1/sensory_in",
                       "weight": 1, "delay": 1, "p": 0.1}],
        }),
        encoding="utf-8",
    )
    assert "E08" not in codes(check(f))


# ---- checking inside loose dicts: synapse / short_term / learning ---------

def _wire_chip(tmp_path, **wire_extra):
    body = {
        "format": 1, "name": "x", "n": 10,
        "populations": [{"id": "a", "kind": "pv", "layer": "L5", "share": 1}],
        "wires": [{"id": "w", "from": "a", "to": "a", "p": 0.1, "weight": 1,
                   "delay": 1, **wire_extra}],
    }
    f = tmp_path / "w.col.json"
    f.write_text(json.dumps(body), encoding="utf-8")
    return f


def test_synapse_unknown_shape_is_e09(tmp_path):
    f = _wire_chip(tmp_path, synapse={"shape": "square", "tau": 0.5})
    assert codes(check(f)) == ["E09"]


def test_synapse_missing_setting_is_e04(tmp_path):
    f = _wire_chip(tmp_path, synapse={"shape": "exponential"})
    assert codes(check(f)) == ["E04"]


def test_short_term_bad_U_is_e10(tmp_path):
    f = _wire_chip(tmp_path, short_term={
        "rule": "depress_facilitate", "U": 2, "tau_recover": 800,
        "tau_facilitate": 0})
    assert codes(check(f)) == ["E10"]


def test_learning_unknown_rule_is_e09(tmp_path):
    f = _wire_chip(tmp_path, learning={"rule": "hebbian"})
    assert codes(check(f)) == ["E09"]


def test_short_term_none_text_is_ok(tmp_path):
    f = _wire_chip(tmp_path, short_term="none", learning="none")
    assert check(f) == []


def test_learning_plugin_settings_kept_loose(tmp_path):
    f = _wire_chip(tmp_path, learning={"rule": "plugin:fancy", "whatever": 1})
    assert check(f) == []


# ---- samples and pair give no problems ------------------------------------

def test_pair_has_no_problems():
    assert check(EXAMPLES / "pair.col.json") == []


# ---- never crashes, whatever JSON it is given (Hypothesis) ----------------

_json_values = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False, allow_infinity=False)
    | st.text(),
    lambda children: st.lists(children, max_size=4)
    | st.dictionaries(st.text(max_size=6), children, max_size=4),
    max_leaves=20,
)


@settings(max_examples=200, deadline=None)
@given(data=_json_values)
def test_check_never_crashes_on_arbitrary_data(tmp_path_factory, data):
    f = tmp_path_factory.mktemp("fuzz") / "x.col.json"
    f.write_text(json.dumps(data), encoding="utf-8")
    result = check(f)
    assert isinstance(result, list)
    assert all(isinstance(p, Problem) for p in result)

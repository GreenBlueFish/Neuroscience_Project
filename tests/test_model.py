"""Task 2 model tests: Spread API, strict types, `from` alias, field presence.

Covers requirements 4.1, 4.2, 4.3 and the task-2 watch items (strict numbers,
`from` keyword alias, presence tracking for task 3, int/float preservation).
"""

import math

import pytest
from pydantic import ValidationError

from colfile.model import Chip, Population, Spread, Wire


# ---- 4.1 plain number vs spread ------------------------------------------

def test_plain_number_field_has_no_spread():
    # A number field holding a plain number is not a Spread (4.1).
    w = Wire(id="w1", **{"from": "a", "to": "b"}, p=0.06, weight=87.8, delay=1.5)
    assert w.weight == 87.8
    assert not isinstance(w.weight, Spread)


def test_spread_field_parsed_as_spread():
    w = Wire(
        id="w1",
        **{"from": "a", "to": "b"},
        p=0.06,
        weight={"dist": "gaussian", "mean": 87.8, "variance": 77.44, "min": 0},
        delay=1.5,
    )
    assert isinstance(w.weight, Spread)
    assert w.weight.mean == 87.8
    assert w.weight.variance == 77.44


# ---- 4.3 standard deviation ----------------------------------------------

def test_spread_sd_is_sqrt_of_variance():
    s = Spread(mean=10.0, variance=77.44)
    assert s.sd == pytest.approx(math.sqrt(77.44))


def test_spread_from_sd_sets_variance():
    s = Spread.from_sd(mean=10.0, sd=5.0)
    assert s.variance == pytest.approx(25.0)
    assert s.mean == 10.0


# ---- 4.2 reset_to_data ----------------------------------------------------

def test_reset_to_data_restores_mean_variance_and_keeps_range():
    s = Spread(
        mean=200.0,
        variance=400.0,
        min=0.0,
        max=500.0,
        data={"mean": 87.8, "variance": 77.44},
    )
    out = s.reset_to_data()
    assert out.mean == 87.8
    assert out.variance == 77.44
    assert out.min == 0.0
    assert out.max == 500.0
    # original untouched
    assert s.mean == 200.0
    assert s.variance == 400.0


def test_reset_to_data_without_data_raises_and_changes_nothing():
    s = Spread(mean=200.0, variance=400.0)
    with pytest.raises(ValueError):
        s.reset_to_data()
    assert s.mean == 200.0
    assert s.variance == 400.0


# ---- strict types: "4" and True are not numbers --------------------------

def test_string_is_not_accepted_as_a_number():
    with pytest.raises(ValidationError):
        Population(id="p", kind="pv", layer="L5", share="4")


def test_bool_is_not_accepted_as_a_number():
    with pytest.raises(ValidationError):
        Population(id="p", kind="pv", layer="L5", cells=True)


def test_bool_is_not_accepted_as_a_float_field():
    with pytest.raises(ValidationError):
        Wire(id="w", **{"from": "a", "to": "b"}, p=0.06, weight=True, delay=1.5)


# ---- int stays int, float stays float ------------------------------------

def test_int_stays_int_and_float_stays_float():
    # whole-number field
    pop = Population(id="p", kind="pv", layer="L5", cells=4)
    assert isinstance(pop.cells, int) and not isinstance(pop.cells, bool)
    # float field given an int is kept as int; given a float stays float
    w_int = Wire(id="w", **{"from": "a", "to": "b"}, p=0.06, weight=4, delay=1)
    assert isinstance(w_int.weight, int)
    w_flt = Wire(id="w", **{"from": "a", "to": "b"}, p=0.06, weight=4.0, delay=1.5)
    assert isinstance(w_flt.weight, float)


# ---- `from` keyword alias -------------------------------------------------

def test_from_alias_round_trips_as_json_key():
    w = Wire(id="w1", **{"from": "L5.exc", "to": "L5.pv"}, p=0.06, weight=1.0, delay=1.5)
    assert w.from_ == "L5.exc"
    dumped = w.model_dump(by_alias=True, exclude_unset=True)
    assert dumped["from"] == "L5.exc"
    assert "from_" not in dumped


# ---- field-presence tracking for task 3 ----------------------------------

def test_only_set_fields_are_recorded():
    # `parts` is not given, so it must not count as set (task 3 won't save it).
    pop = Population(id="p", kind="pyramidal", layer="L5", share=4)
    assert "parts" not in pop.model_fields_set
    assert "share" in pop.model_fields_set


def test_defaults_do_not_leak_into_set_fields():
    w = Wire(id="w1", **{"from": "a", "to": "b"}, p=0.06, weight=1.0, delay=1.5)
    # `cells` defaults to "random" but was not in the input
    assert "cells" not in w.model_fields_set

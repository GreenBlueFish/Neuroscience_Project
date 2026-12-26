"""Small chips for the tests."""

from pathlib import Path

from colengine import Engine

EXAMPLES = Path(__file__).parent.parent.parent / "examples"


def pop(id="a", cells=1, kind="pv", **more):
    return {"id": id, "kind": kind, "layer": "L5", "cells": cells} | more


def wire(id="w", start="a", stop="b", **more):
    return {"id": id, "from": start, "to": stop, "weight": 1, "delay": 0.1} | more


def current(size, to="a", length=1e6, start=0, pattern="current", **more):
    """A steady current from the first step on. The wire's own delay is taken off the start."""
    return ({"id": f"stim.{to}", "kind": "stimulator", "pattern": pattern, "start": start,
             "length": length, "size": size},
            wire(f"stim-to-{to}", f"stim.{to}", to, **more))


def chip(*populations, wires=(), devices=(), inputs=(), **more):
    return {"format": 1, "name": "test", "populations": list(populations),
            "devices": [*devices, *(device for device, _ in inputs)],
            "wires": [*wires, *(wire for _, wire in inputs)]} | more


def run(chip, **options):
    return Engine(EXAMPLES / "test.col.json", chip, **options)

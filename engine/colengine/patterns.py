"""The Patterns part: which cells fire together, one after another, or as one of several patterns."""

import numpy as np

from colfile import make_seed

from . import _engine


def places(ms, h):
    return int(np.floor(ms / h + 0.5))


def mixed_order(key, cells):
    """All cells in an order that depends only on the seed."""
    return np.argsort(_engine.draw(_engine.Spread(0, 1, -np.inf, np.inf, False), key, 0, cells), kind="stable")


def choose_sets(play, cells, key):
    """The cells of each pattern."""
    count, size, shared = play["count"], play["cells"], play["shared"]
    if shared == "chance":
        return [np.sort(mixed_order(make_seed(key, "set", str(i)), cells)[:size]) for i in range(count)]
    common = int(np.floor(size * shared + 0.5))
    order, own = mixed_order(make_seed(key, "set", ""), cells), size - common
    return [np.sort(np.concatenate([order[:common], order[common + i * own:common + (i + 1) * own]]))
            for i in range(count)]


def for_engine(device, cells, seed, h):
    """The arguments of `set_pattern` in C++."""
    key = make_seed(device.get("seed", seed), device["path"], "patterns")
    play = device["play"]
    every = max(1, places(play["every"], h))
    begin = max(1, places(device.get("start", 0), h) + 1)
    when, shuffle, at_once, hit, width, stray_in, stray_out, stray_width = [], False, False, 1, 1, 0, 0, 1
    if play["kind"] == "together":      # the rest fires as often, but at moments of its own
        sets, at_once, width = [np.arange(play["cells"])], True, every
        hit, stray_in, stray_out, stray_width = play["reliable"], 1 - play["reliable"], 1, every
    elif play["kind"] == "in_order":
        sets, shuffle = [np.arange(cells)], play["mixed"]
        when = [places(play["takes"] * i / cells, h) for i in range(cells)]
    else:
        sets, hit = choose_sets(play, cells, key), 1 - play["missing"]
        width = stray_width = max(1, places(play["spread"], h))
        stray_out = play["wrong"]
    return key, begin, every, [s.tolist() for s in sets], when, shuffle, at_once, hit, width, stray_in, stray_out, stray_width

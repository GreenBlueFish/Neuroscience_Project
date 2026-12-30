"""Numbers worked out separately from this code. Never change one to make a test pass."""

from pathlib import Path

import pytest

from colfile import check, flatten, make_seed, read, split_sizes, synapse_count

EXAMPLES = Path(__file__).parent.parent / "examples"
PD14 = [20683, 5834, 21915, 5479, 4850, 1065, 14395, 2948]
SIZES = {
    3: [1] * 8,
    20: [5, 1, 6, 1, 1, 1, 4, 1],
    100: [27, 8, 28, 7, 6, 1, 19, 4],
    500: [134, 38, 142, 36, 31, 7, 93, 19],
    1000: [268, 76, 284, 71, 63, 14, 186, 38],
    77169: PD14,
}


def network(name, chip=None):
    flat = flatten(EXAMPLES / f"{name}.col.json", chip)
    wires = [w for w in flat["wires"] if "background" not in w["path"]]
    return flat, wires, {g["path"]: g["cells"] for g in flat["groups"]}


def synapses(wire, cells):
    return synapse_count(wire["p"], cells[wire["from"]], cells[wire["to"]])


@pytest.mark.parametrize("name", ["pair", "pd14", "two-areas", "split-layers", "learn-1-pair", "learn-2-together",
                                  "learn-3-order", "learn-4-patterns"])
def test_examples_have_no_problems(name):
    assert check(EXAMPLES / f"{name}.col.json") == []


@pytest.mark.parametrize("n", SIZES)
def test_5_1_pd14_sizes(n):
    assert split_sizes(n, PD14) == SIZES[n]


def test_5_1_pair_sizes():
    assert list(network("pair")[2].values()) == [80, 20]


def test_5_3_sizes_up_to_64_bits():
    n = 2**63 - 1
    assert sum(split_sizes(n, PD14)) == n
    assert split_sizes(10**12, [1, 1, 1_000_000]) == [999998, 999998, 10**12 - 2 * 999998]
    assert split_sizes(10, [0.1, 0.2, 0.7]) == [1, 2, 7]


@pytest.mark.parametrize("cells, sizes", {1: [0, 1], 8: [3, 5], 38: [13, 25], 134: [45, 89],
                                          20683: [6894, 13789]}.items())
def test_sublayer_sizes(cells, sizes):
    assert split_sizes(cells, [1, 2], 0) == sizes


@pytest.mark.parametrize("seed, path, field, result", [
    (42, "L5.exc", "threshold", 5468587285108236257),
    (42, "L5.exc", "cells", 11011023994086887418),
    (43, "L5.exc", "threshold", 10603860422816678610),
    (42, "area/col1/w1", "weight", 4166259390875847902),
])
def test_7_2_seeds(seed, path, field, result):
    assert make_seed(seed, path, field) == result


@pytest.mark.parametrize("n, one, every", [(77169, 2_411_184, 299_681_554), (500, 101, 12_599)])
def test_pd14_synapses(n, one, every):
    chip = read(EXAMPLES / "pd14.col.json") | {"n": n}
    _, wires, cells = network("pd14", chip)
    counts = {w["path"]: synapses(w, cells) for w in wires}
    assert len(wires) == 55
    assert counts["L5.inh-to-L5.exc"] == one
    assert sum(counts.values()) == every


def test_6_1_two_areas():
    _, _, cells = network("two-areas")
    assert sum(cells.values()) == 2 * 2000 + 902 + 50 + 50          # its size since stage 4
    chip = read(EXAMPLES / "two-areas.col.json")
    chip["populations"][0]["cells"] = 50                            # the size this answer was worked out for
    for box in chip["chips"]:
        box["n"] = 500
    flat, wires, cells = network("two-areas", chip)
    assert (len(flat["populations"]), sum(cells.values()), len(wires)) == (19, 1150, 128)
    assert len(flat["wires"]) == 128 + 16
    assert len(flat["devices"]) == 1 + 16
    assert "chips" not in flat and "pins" not in flat


def test_split_layers():
    flat, wires, _ = network("split-layers")
    assert (len(flat["populations"]), sum(g["cells"] for g in flat["groups"]), len(wires)) == (18, 1000, 113)
    cells = {p["path"]: p["cells"] for p in flat["populations"]}
    divided = [synapses(w, cells) for w in wires if "@" in w["path"]]
    assert divided == [216, 426, 426, 843]
    assert synapse_count(0.101, 134, 134) == 1912

"""The document, with no window: edits, undo, names, layers, saving and checkpoints."""

import copy
import json
import random
import subprocess
import sys
import time
from pathlib import Path

import pytest

from colfile import check, flatten, read, read_canvas
from workbench import checkpoints
from workbench import view as V
from workbench.document import GONE, Document, Refused

ROOT = Path(__file__).parents[2]
NAMES = ("pair", "pd14", "two-areas", "split-layers")


def opened(folder, name):
    return Document.open(folder / f"{name}.col.json")


def codes(document):
    return [p.code for p in document.check()[0]]


def by(document, kind, name):
    return next(v for v in document.chip[kind] if v["id"] == name)


def test_draw_pair_with_no_window(tmp_path):
    d = Document.new(tmp_path / "pair.col.json")
    assert [b.label for b in d.view.bands] == ["L1", "L2/3", "L4", "L5", "L6", "Thalamus"]
    y = d.view.band("L5").top + 60
    a, b = d.add_cell("pyramidal", 0, y), d.add_cell("pv", 200, y)
    assert (a, b) == ("L5.exc", "L5.pv")
    assert d.connect(a, b) == "w1" and d.connect(b, a) == "w2" and d.connect(a, a) == "w3"
    assert codes(d) == []
    assert by(d, "wires", "w2")["weight"]["mean"] == 351.2 and by(d, "wires", "w1")["weight"]["mean"] == 87.8
    assert by(d, "populations", a)["cells"] == 100 and by(d, "populations", b)["cells"] == 25


@pytest.mark.parametrize("name", NAMES)
def test_opening_writes_nothing_and_saving_loses_nothing(folder, name):
    path = folder / f"{name}.col.json"
    before, chip = path.read_bytes(), read(path)
    d = opened(folder, name)
    d.view, d.check(), d.save()
    assert path.read_bytes() == before and not (folder / f"{name}.layout.json").exists()
    d.move({next(iter(d.view.parts)): (5, 70)})
    d.undo()
    d.set(("chip", "notes"), "x")
    d.save()
    assert read(path) == chip | {"notes": "x"}


def test_moving_changes_the_picture_or_only_the_layer(folder):
    d = opened(folder, "pair")
    chip = d.chip
    p = d.view.parts["L5.exc"]
    d.move({"L5.exc": (p.x + 300, p.y + 5)})
    assert d.chip is chip
    d.move({"L5.exc": (0, d.view.band("L6").top + 60)})
    changed = by(d, "populations", "L5.exc")
    assert changed["layer"] == "L6"
    assert {k: v for k, v in changed.items() if k != "layer"} == \
        {k: v for k, v in chip["populations"][0].items() if k != "layer"}


def test_a_crowded_layer_grows_and_pushes_the_rest_down(tmp_path):
    d = Document.new(tmp_path / "a.col.json")
    top = d.view.band("L4").top
    low = d.add_cell("pyramidal", 0, d.view.band("L6").top + 60)
    a = d.add_cell("stellate", 0, top + 60)
    wire = d.connect(low, low, bends=[[50, d.view.band("L6").top + 60]])
    before = d.view
    d.add_cell("stellate", 0, top + 118)
    after = d.view
    grown = after.band("L4").height - before.band("L4").height
    assert grown > 0 and after.parts[low].y == pytest.approx(before.parts[low].y + grown)
    assert after.parts[a] == before.parts[a]
    assert d.state["bends"][wire][0][1] == pytest.approx(before.band("L6").top + 60 + grown)


def test_rename_changes_every_use(folder):
    d = opened(folder, "pair")
    d.add_device("recorder", 0, 0), d.add_device("probe", 0, 0)
    d.connect("L5.exc", "recorder"), d.connect("L5.exc", "probe")
    d.set(("chip", "pins"), [{"id": "in", "dir": "in", "lands": [{"on": "L5.exc", "p": 0.1}]},
                             {"id": "out", "dir": "out", "from": "L5.exc"}])
    d.bend("w1", [[1, 2]])
    d.bend("L5.exc>recorder", [[3, 4]])
    assert codes(d) == []
    text = json.dumps(d.chip)
    d.rename("L5.exc", "big")
    assert "L5.exc" not in json.dumps(d.state) and codes(d) == []
    assert json.dumps(d.chip) == text.replace("L5.exc", "big")
    assert d.state["bends"] == {"w1": [[1, 2]], "big>recorder": [[3, 4]]}
    d.undo()
    assert json.dumps(d.chip) == text
    for bad in ("L5.pv", "two words", ""):
        with pytest.raises(Refused):
            d.rename("L5.exc", bad)


def test_rename_a_box_and_a_device(folder):
    d = opened(folder, "two-areas")
    d.rename("area1", "V1_left"), d.rename("senses", "eye")
    assert codes(d) == [] and by(d, "wires", "w2")["to"] == "V1_left/sensory_in"
    assert by(d, "wires", "w1")["from"] == "eye"


def test_delete_leaves_no_name_behind(folder):
    for name in NAMES:
        d = opened(folder, name)
        start = d.state
        for key, part in list(d.view.parts.items()):
            d.delete([key])
            assert "E08" not in codes(d), (name, key)
            assert f'"{part.id}"' not in json.dumps(d.state)
            d.undo()
            assert d.state is start


def test_delete_lines(folder):
    d = opened(folder, "pd14")
    for key in list(d.view.lines):
        d.delete([key])
        assert key not in d.view.lines and codes(d) == []
        d.undo()
    d.delete(list(d.view.lines))
    assert d.view.lines == {} and codes(d) == []


def test_copying_a_box_gives_another_copy_of_the_column(folder):
    d = opened(folder, "two-areas")
    [new] = d.paste(d.copy(["area1"]))
    assert new == "area12" and by(d, "chips", new) == {"id": "area12", "use": "pd14.col.json", "n": 2000}
    many = d.paste(d.copy(list(d.view.parts)))
    assert len(many) == 7 and codes(d) == [] and len(d.chip["wires"]) == 22


def test_paste_into_another_file(folder):
    a, b = opened(folder, "pd14"), opened(folder, "pair")
    keys = [k for k, p in a.view.parts.items() if p.group == "cell"]
    new = b.paste(a.copy(keys))
    assert len(new) == 8 and codes(b) == [p.code for p in check(folder / "x.col.json", b.chip)]
    for key in new:
        part = b.view.parts[key]
        assert b.view.band(part.band).top <= part.y < b.view.band(part.band).bottom
    assert b.paste("not ours") == [] and b.paste('{"a": 1}') == [] and b.paste("[1]") == []


def test_paste_from_a_split_layer_into_one_that_is_not(folder):
    a, b = opened(folder, "pd14"), opened(folder, "pair")
    a.split("L23")
    a.set((*a.at("L23.exc@L3"), "start_voltage"), -60)
    a.connect("L23.exc@L3", "L23.inh@L2")
    text = a.copy([k for k in a.view.parts if k.startswith("L23.")])
    new = b.paste(text)
    assert set(new) == {"L23.exc", "L23.inh"} and "sub" not in by(b, "populations", "L23.exc")
    assert "E08" not in codes(b) and "@" not in json.dumps(b.chip["wires"])
    again = a.paste(text)               # in its own file, the sublayers stay
    assert "L23.exc2@L3" in again and "sub" in by(a, "populations", "L23.exc2") and codes(a) == []


@pytest.mark.parametrize("name", ["pd14", "blank"])
def test_split_and_join_gives_the_same_file(folder, name):
    d = opened(folder, "pd14") if name == "pd14" else Document.new(folder / "blank.col.json")
    chip, view = copy.deepcopy(d.chip), d.view
    d.settle()
    d.split("L23")
    assert [b.label for b in d.view.bands][:4] == ["L1", "L2", "L3", "L4"] and codes(d) == []
    if name == "pd14":
        assert sorted(k for k in d.view.parts if "@" in k) == \
            ["L23.exc@L2", "L23.exc@L3", "L23.inh@L2", "L23.inh@L3"]
    d.join("L23")
    assert d.chip == chip and list(d.chip) == list(chip)
    assert d.view.parts.keys() == view.parts.keys()
    for key, part in view.parts.items():
        assert (d.view.parts[key].x, d.view.parts[key].y) == (part.x, part.y)


def test_split_any_layer_after_naming_its_parts(folder):
    d = opened(folder, "pd14")
    for bad in (None, [("L5a", 1)], [("L5a", 1), ("L5a", 1)], [("L4", 1), ("x", 1)], [("a b", 1), ("c", 1)]):
        with pytest.raises(Refused):
            d.split("L5", bad)
    before = d.chip
    d.split("L5", [("L5a", 1), ("L5b", 3)])
    assert codes(d) == [] and {"L5.exc@L5a", "L5.exc@L5b"} <= set(d.view.parts)
    d.join("L5")
    layers = d.chip["layers"]
    assert layers[0] == before["layers"][0] and layers[1]["sublayers"] == [
        {"id": "L5a", "share": 1}, {"id": "L5b", "share": 3}]
    assert {k: v for k, v in d.chip.items() if k != "layers"} == {k: v for k, v in before.items() if k != "layers"}


def test_editing_one_side_leaves_the_other(folder):
    d = opened(folder, "pd14")
    d.split("L23")
    d.set((*d.at("L23.exc@L3"), "model"), {"name": "izhikevich"})
    models = {p["path"]: p["model"]["name"] for p in flatten(d.path, d.chip)["populations"]}
    assert models["L23.exc@L2"] == "lif" and models["L23.exc@L3"] == "izhikevich"
    edited = d.chip
    d.join("L23")
    assert {p["path"]: p["model"]["name"] for p in flatten(d.path, d.chip)["populations"]}["L23.exc"] == "lif"
    d.split("L23")
    assert d.chip == edited


def test_a_cell_dropped_on_one_sublayer_goes_only_there(folder):
    d = opened(folder, "pd14")
    d.split("L23")
    key = d.add_cell("stellate", 900, d.view.band("L3").top + 60)
    assert key == "L23.exc2@L3" and "L23.exc2@L2" not in d.view.parts and codes(d) == []
    sizes = {p["path"]: p["cells"] for p in flatten(d.path, d.chip)["populations"]}
    assert sizes["L23.exc2@L3"] == 100 and sizes["L23.exc2@L2"] == 0
    d.connect(key, "L4.exc")
    d.move({key: (900, d.view.band("L2").top + 60)})
    assert "L23.exc2@L2" in d.view.parts and "L23.exc2@L3" not in d.view.parts and codes(d) == []
    assert d.chip["wires"][-1]["from"] == "L23.exc2@L2"
    d.join("L23")
    assert "L23.exc2" in d.view.parts and d.view.lines[d.chip["wires"][-1]["id"]].paused
    assert any("paused" in note for note in d.check()[1])


def test_leaving_a_split_layer(folder):
    d = opened(folder, "pd14")
    d.split("L23")
    d.set((*d.at("L23.exc@L3"), "start_voltage"), -60)
    d.connect("L23.exc@L3", "L4.exc")
    d.move({"L23.exc@L3": (0, d.view.band("L4").top + 60)})
    item = by(d, "populations", "L23.exc")
    assert item["layer"] == "L4" and "sub" not in item and codes(d) == []
    assert {k for k in d.view.parts if k.startswith("L23.exc")} == {"L23.exc"}


def test_a_cell_in_a_file_of_boxes_leaves_them_alone(folder):
    """Its layers go below the thalamus, so nothing else moves, and they go when it does."""
    d = opened(folder, "two-areas")
    assert [b.id for b in d.view.bands] == ["thalamus"]
    before = d.view
    offered = d.bands_for("sst")
    assert [b.label for b in offered] == ["Thalamus", "L1", "L2/3", "L4", "L5", "L6"]
    key = d.add_cell("sst", 0, next(b for b in offered if b.id == "L4").top + 60)
    assert key == "L4.sst" and d.view.bands == offered
    for name, part in before.parts.items():
        assert (d.view.parts[name].x, d.view.parts[name].y) == (part.x, part.y)
    d.delete([key])
    assert [(b.id, b.top, b.height) for b in d.view.bands] == [(b.id, b.top, b.height) for b in before.bands]
    for name, part in before.parts.items():
        assert (d.view.parts[name].x, d.view.parts[name].y) == (part.x, part.y)
    assert d.add_cell("reticular", 0, 60) == "trn2" and codes(d) == []


def test_layers_shrink_back(tmp_path):
    """What a part pushed down comes back up when it is moved away or deleted."""
    d = Document.new(tmp_path / "a.col.json")
    low = d.add_cell("pyramidal", 0, d.view.band("L6").top + 60)
    wire = d.connect(low, low, bends=[[50, d.view.band("L6").top + 60]])
    before = d.state
    y = d.view.band("L4").top
    for undo in ("delete", "move"):
        key = d.add_cell("stellate", 0, y + 118)
        assert d.view.band("L6").top > V.build(before).band("L6").top
        d.delete([key]) if undo == "delete" else d.move({key: (300, d.view.band("L6").top + 60)})
        assert d.view.band("L6").top == V.build(before).band("L6").top and d.state["heights"] == {}
        assert d.state["positions"][low] == before["positions"][low] and d.state["bends"][wire] == before["bends"][wire]


def test_the_thalamus_changes_place_when_the_last_box_goes(folder):
    d = opened(folder, "two-areas")
    key = d.add_cell("sst", 0, next(b for b in d.bands_for("sst") if b.id == "L4").top + 60)
    d.delete(["area1", "area2"])
    assert [b.id for b in d.view.bands][-1] == "thalamus"
    for name in (key, "relay_first", "trn"):
        part = d.view.parts[name]
        assert d.view.band(part.band).top <= part.y < d.view.band(part.band).bottom


def test_tidy_up_and_colours(folder):
    d = opened(folder, "pd14")
    fresh, wire = d.view, d.chip["wires"][0]["id"]
    d.paint(["L4.exc", wire, "background.L4.exc"], "red")
    d.move({"L4.exc": (700, d.view.band("L6").top + 90)})
    d.move({"L4.exc": (900, d.view.band("L4").top + 60)})
    d.rename("L4.exc", "input")
    assert d.state["colors"] == {"input": "red", wire: "red", "background.L4.exc": "red"}
    [new] = d.paste(d.copy(["input"]))
    assert d.state["colors"][new] == "red"
    d.delete([new, wire])
    assert set(d.state["colors"]) == {"input", "background.L4.exc"}
    d.undo()
    d.delete([new])
    d.paint([wire], None)
    d.rename("input", "L4.exc")
    d.tidy()
    assert {k: (p.x, p.y) for k, p in d.view.parts.items()} == {k: (p.x, p.y) for k, p in fresh.parts.items()}
    d.paint(["L4.exc", "background.L4.exc"], None)
    assert d.state["colors"] == {}
    d.save()
    assert Document.open(d.path).state["colors"] == {}


def test_rename_a_layer(folder):
    d = opened(folder, "pd14")
    d.split("L23")
    d.set((*d.at("L23.exc@L3"), "start_voltage"), -60)
    d.connect("L23.exc@L3", "L4.exc")
    d.connect("L4.exc", "L23.exc@L3", site={"layer": "L3"})
    places = {k: (p.x, p.y) for k, p in d.view.parts.items()}
    d.rename_layer("L3", "deep")
    assert codes(d) == [] and '"L3"' not in json.dumps(d.chip) and "@L3" not in json.dumps(d.chip)
    assert {k.replace("@L3", "@deep"): v for k, v in places.items()} == {k: (p.x, p.y) for k, p in d.view.parts.items()}
    d.rename_layer("L23", "upper")
    assert by(d, "populations", "L23.exc")["layer"] == "upper"
    assert set(codes(d)) == {"E15"}         # only the layers the format knows have dendrites that reach out
    for bad in ("L4", "a b"):
        with pytest.raises(Refused):
            d.rename_layer("upper", bad)


def test_devices_and_pins_connect_the_way_the_file_wants(tmp_path):
    d = Document.new(tmp_path / "a.col.json")
    cell = d.add_cell("pyramidal", 0, d.view.band("L5").top + 60)
    names = {k: d.add_device(k, -200, 0) for k in ("background", "stimulator", "recorder", "probe")}
    assert codes(d) == ["E04"]                          # the probe watches nothing yet
    for kind in ("background", "stimulator"):
        d.connect(names[kind], cell)
    d.connect(cell, names["recorder"]), d.connect(names["probe"], cell)     # either way round
    d.connect("sensory_in", cell, site={"distance": 1}), d.connect(cell, "l5_out")
    assert codes(d) == [] and by(d, "devices", "recorder")["on"] == [cell]
    assert by(d, "wires", "w1")["weight"]["mean"] == 87.8 and by(d, "wires", "w2")["weight"] == 1
    assert by(d, "pins", "sensory_in")["lands"] == [{"on": cell, "p": 0.1, "site": {"distance": 1}}]
    for a, b in (("sensory_in", "l5_out"), ("background", "recorder"), ("stimulator", "l5_out"),
                 ("recorder", "probe"), ("background", "stimulator"), ("sensory_in", "lateral_in")):
        before = d.state
        with pytest.raises(Refused):
            d.connect(a, b)
        assert d.state is before


def test_defaults_are_not_written_into_new_items(folder):
    d = opened(folder, "pd14")
    key = d.add_cell("pv", 0, d.view.band("L4").top + 60)
    d.connect("L4.exc", key)
    assert set(by(d, "populations", key)) == {"id", "kind", "layer", "cells", "parts"}
    assert set(d.chip["wires"][-1]) == {"id", "from", "to", "p"} and codes(d) == []


def test_every_edit_can_be_undone(folder):
    """Thousands of random edits, then all of them taken back, and forward again."""
    for seed, name in enumerate(NAMES * 3):
        rnd = random.Random(seed)
        d = opened(folder, name)
        start, deep = d.state, copy.deepcopy(d.state)
        for _ in range(170):
            try:
                random_edit(d, rnd)
            except Refused:
                pass
            view = d.view
            names = d.names()       # bends of a forked wire wait while its layer is joined
            assert all(k.partition("@")[0].partition("<")[0].partition(">")[0] in names for k in d.state["bends"])
            assert "E07" not in codes(d) and "E08" not in codes(d) and "E03" not in codes(d)
            for part in view.parts.values():
                if part.group == "cell":
                    band = view.band(part.band)
                    assert band.top <= part.rect[1] + 1 and part.rect[3] <= band.bottom + 1
        end = copy.deepcopy(d.state)
        steps = len(d.done)
        while d.done:
            d.undo()
        assert d.state is start and d.state == deep and steps > 60
        while d.undone:
            d.redo()
        assert d.state == end


def random_edit(d, rnd):
    view = d.view
    parts, lines = list(view.parts), list(view.lines)
    low = max((b.bottom for b in view.bands), default=100)
    pick = rnd.random()
    if pick < 0.2:
        kinds = "pyramidal stellate pv sst vip inhibitory relay_first relay_higher reticular".split()
        d.add_cell(rnd.choice(kinds), rnd.uniform(-300, 900), rnd.uniform(-50, low + 50))
    elif pick < 0.25:
        d.add_device(rnd.choice(["background", "stimulator", "recorder", "probe"]), rnd.uniform(-300, 0), 50)
    elif pick < 0.5 and parts:
        a, b = rnd.choice(parts), rnd.choice(parts)
        pins = [rnd.choice([p[0] for p in view.parts[k].pins] or [""]) for k in (a, b)]
        d.connect(a, b, *pins, bends=rnd.choice([None, [[rnd.uniform(0, 500), rnd.uniform(0, low)]]]))
    elif pick < 0.65 and parts:
        d.move({k: (rnd.uniform(-300, 900), rnd.uniform(-50, low + 50)) for k in rnd.sample(parts, min(2, len(parts)))})
    elif pick < 0.72 and parts:
        d.rename(view.parts[rnd.choice(parts)].id, f"n{rnd.randrange(10**6)}")
    elif pick < 0.8 and parts:
        d.delete(rnd.sample(parts + lines, 1))
    elif pick < 0.85 and parts:
        d.paste(d.copy(rnd.sample(parts, min(4, len(parts)))))
    elif pick < 0.9 and lines:
        d.bend(rnd.choice(lines), rnd.choice([None, [[1, 2], [3, 4]]]))
    elif view.bands:
        layer = rnd.choice(view.bands)
        if layer.part:
            d.join(layer.layer)
        else:
            n = rnd.randrange(10**6)
            d.split(layer.layer, [(f"s{n}", 1), (f"t{n}", 2)])


# -- saving ------------------------------------------------------------------------

def test_an_outside_change_is_never_written_over(folder):
    d = opened(folder, "pair")
    d.set(("chip", "notes"), "mine")
    other = read(d.path) | {"notes": "theirs"}
    d.path.write_text(json.dumps(other), "utf-8")
    assert d.save() is False and read(d.path)["notes"] == "theirs"
    d.take_theirs()
    assert d.chip["notes"] == "theirs" and not d.dirty
    d.undo()
    assert d.chip["notes"] == "mine" and d.save() and read(d.path)["notes"] == "mine"


def test_problems_and_broken_files(folder):
    from colfile import ChipError
    for path in sorted((ROOT / "examples" / "broken").glob("*.col.json")):
        try:
            d = Document.open(path)
        except ChipError as error:
            assert path.name[:3] in ("E01", "E02") and error.problems[0].code == path.name[:3]
            continue
        d.view
        assert codes(d) == [p.code for p in check(path)] and path.name[:3] in codes(d)


def test_checkpoints(folder):
    d = opened(folder, "pair")
    first = checkpoints.make(d, "Before I break it")
    start = d.state
    d.move({"L5.exc": (400, d.view.band("L4").top + 60)})
    d.bend("w1", [[1, 2]])
    changed = d.state
    kept = checkpoints.go_back(d, first)
    assert d.state == start and "Before I break it" in kept.name
    assert checkpoints.go_back(d, kept) and d.state == changed
    names = [c.name for c in checkpoints.every(d)]
    assert len(names) == 3 and names[-1] == "Before I break it"
    checkpoints.rename(first, "Good")
    path = checkpoints.save_as(d, first, "copy")
    assert read(path) == start["chip"] | {"name": "copy"}
    assert checkpoints.make(d).name.count(":") == 2
    checkpoints.delete(first)
    assert "Good" not in [c.name for c in checkpoints.every(d)]
    with pytest.raises(FileExistsError):
        checkpoints.save_as(d, kept, "copy")


def test_stopped_without_warning(folder):
    """The app is killed in the middle of saving, over and over. The file always opens."""
    code = ("import sys\nfrom workbench.document import Document\nd = Document.open(sys.argv[1])\n"
            "for i in range(10**9):\n    d.move({'L5.exc': (i % 500, 360)})\n"
            "    d.set(('chip', 'notes'), str(i))\n    d.save()\n"
            "    if not i:\n        print('go', flush=True)\n")             # killed only after the first save
    path = folder / "pair.col.json"
    for i in range(6):
        run = subprocess.Popen([sys.executable, "-c", code, str(path)], stdout=subprocess.PIPE, cwd=ROOT)
        run.stdout.readline()
        time.sleep(0.05 + 0.03 * i)
        run.kill()
        run.wait()
        run.stdout.close()
        assert read(path)["notes"].isdigit() and "L5.exc" in read_canvas(path)["positions"]

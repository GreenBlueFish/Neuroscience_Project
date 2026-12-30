"""Reading, saving, spreads, layouts and the command line."""

import json
import os
from pathlib import Path

import pytest

import colfile.io
from colfile import ChipError, Spread, check, flatten, read, read_canvas, read_layout, save, save_canvas, save_layout
from colfile.cli import main
from colfile.fields import json_schema

ROOT = Path(__file__).parent.parent
EXAMPLES = [ROOT / "examples" / f"{name}.col.json" for name in ("pair", "pd14", "two-areas", "split-layers", "learn-1-pair", "learn-2-together",
                                                      "learn-3-order", "learn-4-patterns")]
SMALL = '{"format": 1, "name": "x"}'


def refused(path):
    with pytest.raises(ChipError) as error:
        read(path)
    [problem] = error.value.problems
    return problem


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.name)
def test_1_1_2_1_2_2_nothing_is_lost(path, tmp_path):
    chip = read(path)
    assert chip == json.loads(path.read_text("utf-8"))
    os.makedirs(tmp_path / "a")
    first, second = tmp_path / "1.col.json", tmp_path / "2.col.json"
    save(chip, first)
    save(read(first, allow_problems=True), second)
    assert first.read_bytes() == second.read_bytes()
    assert b"\r" not in first.read_bytes() and first.read_bytes().endswith(b"}\n")
    if path.name != "pair.col.json":        # pair is written by hand, more tightly
        assert first.read_bytes() == path.read_bytes()


@pytest.mark.parametrize("text, place, words", [
    ('{"format": 1,\n "name": }', "line 2, column 10", ""),
    ('{"a": [{"p": 1, "p": 2},\n{"p": 3}]}', "line 1, column 17", '"p" is written twice'),
    ('{"id": 1,\n"id": 2,\n"x": {"id": 3}}', "line 2, column 1", '"id" is written twice'),
    ('{"p": 1,\n"\\u0070": 2}', "line 2, column 1", '"p" is written twice'),
    ('{"notes": "NaN {",\n"n": NaN}', "line 2, column 6", "NaN"),
    ('{"n": -Infinity}', "line 1, column 7", "-Infinity"),
    ('{"n":\n1e999}', "line 2, column 1", "1e999"),
    ('{"n": ' + "9" * 5000 + "}", "line 1, column 7", "99999"),
])
def test_1_2_says_where_the_json_is_wrong(text, place, words, tmp_path):
    path = tmp_path / "x.col.json"
    path.write_text(text)
    problem = refused(path)
    assert (problem.code, problem.path) == ("E01", place)
    assert words in problem.message


@pytest.mark.parametrize("data", [b"\xef\xbb\xbf{}", SMALL.encode("utf-16"), b"\xff", b"", b"[" * 100_000])
def test_unreadable_files(data, tmp_path):
    path = tmp_path / "x.col.json"
    path.write_bytes(data)
    assert refused(path).code == "E01"


def test_1_3_newer_format(tmp_path):
    path = tmp_path / "x.col.json"
    path.write_text('{"format": 2}')
    problem = refused(path)
    assert problem.code == "E02" and "needs format 2" in problem.message


def test_1_4_older_format_is_upgraded_in_memory(tmp_path, monkeypatch):
    path = tmp_path / "x.col.json"
    path.write_text('{"format": 0, "title": "old"}')
    monkeypatch.setitem(colfile.io.UPGRADES, 0, lambda old: {"format": 1, "name": old["title"]})
    assert read(path) == {"format": 1, "name": "old"}
    assert path.read_text() == '{"format": 0, "title": "old"}'


def test_1_5_never_runs_project_code(tmp_path):
    (tmp_path / "pydoc.py").write_text("raise SystemExit('this ran')")
    (tmp_path / "x.col.json").write_text(SMALL)
    assert read(tmp_path / "x.col.json")["name"] == "x"


def test_1_6_unfinished_work_can_be_saved_and_opened(tmp_path):
    path = tmp_path / "x.col.json"
    unfinished = {"format": 1, "name": "x", "wires": [{"id": "w", "from": "a"}]}
    save(unfinished, path)
    with pytest.raises(ChipError):
        read(path)
    assert read(path, allow_problems=True) == unfinished


@pytest.mark.parametrize("broken", ["fsync", "replace"])
def test_2_3_a_failed_save_leaves_the_old_file(broken, tmp_path, monkeypatch):
    path = tmp_path / "x.col.json"
    path.write_text(SMALL)

    def fail(*_):
        raise OSError("disk full")
    monkeypatch.setattr(os, broken, fail)
    with pytest.raises(OSError):
        save({"format": 1, "name": "new"}, path)
    assert [p.name for p in tmp_path.iterdir()] == ["x.col.json"]
    assert path.read_text() == SMALL


def test_a_number_that_cannot_be_read_back_is_not_saved(tmp_path):
    with pytest.raises(ValueError):
        save({"format": 1, "name": "x", "ext": {"a": float("inf")}}, tmp_path / "x.col.json")
    assert list(tmp_path.iterdir()) == []


def test_2_2_2_4_2_6_order_ext_and_numbers(tmp_path):
    path = tmp_path / "x.col.json"
    save({"ext": {"z": [None, 1.0], "a": 4}, "run": {"seed": 4, "step": 4.0}, "name": "é", "format": 1}, path)
    text = path.read_text("utf-8")
    assert list(json.loads(text)) == ["format", "name", "run", "ext"]
    assert '"step": 4.0,\n    "seed": 4' in text and '"é"' in text
    assert '"z": [\n      null,\n      1.0\n    ],\n    "a": 4' in text


def test_canvas_keeps_bends_and_heights(tmp_path):
    chip = tmp_path / "pair.col.json"
    canvas = {"positions": {"a": [1, 2]}, "bends": {"w": [[0, 1], [2.5, 1]]}, "heights": {"L5": 240}, "colors": {"w": "red"}, "labels": {"probe": "Relay, cell 3"},
              "watch": {"slower": 20}, "run": {"mark": "x"}}
    save_canvas(canvas, chip)
    assert read_canvas(chip) == canvas and read_layout(chip) == {"a": [1, 2]}
    for key, bad in (("bends", {"w": [1, 2]}), ("heights", {"L5": "tall"}), ("colors", {"w": 3}), ("labels", {"probe": 3})):
        save_canvas(canvas | {key: bad}, chip)
        with pytest.raises(ChipError):
            read_canvas(chip)


def test_2_5_layout(tmp_path):
    chip = tmp_path / "pair.col.json"
    assert read_layout(chip) == {}
    save_layout({"a": [1, 2.5]}, chip)
    assert (tmp_path / "pair.layout.json").exists()
    assert read_layout(chip) == {"a": [1, 2.5]}
    for bad in ('{"format": 1, "positions": {"a": "hi"}}', '{"format": 9}', "[]"):
        (tmp_path / "pair.layout.json").write_text(bad)
        with pytest.raises(ChipError):
            read_layout(chip)


def test_4_2_4_3_spread():
    spread = Spread.from_sd(200, 5, min=0, data={"mean": 87.8, "variance": 77.44})
    assert spread == {"dist": "gaussian", "mean": 200, "variance": 25, "min": 0,
                      "data": {"mean": 87.8, "variance": 77.44}}
    assert spread.sd == 5
    back = spread.reset_to_data()
    assert (back["mean"], back["variance"], back["min"], spread["mean"]) == (87.8, 77.44, 0, 200)
    with pytest.raises(ValueError):
        Spread.from_sd(1, 1).reset_to_data()


def test_8_1_check(capsys):
    assert main(["check", str(EXAMPLES[0])]) == 0
    assert "No problems" in capsys.readouterr().out


def test_8_2_show(capsys):
    assert main(["show", str(EXAMPLES[0])]) == 0
    words = capsys.readouterr().out.split()
    assert " ".join(words) == ("pair 100 cells, 2 populations, 1 wire L5.exc pyramidal 80 L5.pv pv 20 "
                               "notes (none)")


def test_8_3_flatten(tmp_path):
    out = tmp_path / "flat.json"
    assert main(["flatten", str(EXAMPLES[2]), "-o", str(out)]) == 0
    assert json.loads(out.read_text("utf-8")) == json.loads(json.dumps(flatten(EXAMPLES[2])))


def test_8_4_new(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(["new", "mine"]) == 0
    chip = read("mine.col.json")
    assert [pin["id"] for pin in chip["pins"]] == ["sensory_in", "lateral_in", "top_down_in",
                                                   "l23_out", "l5_out", "l6_out"]
    assert [layer["id"] for layer in chip["layers"]] == ["L1", "L23", "L4", "L5", "L6"]
    assert main(["new", "mine"]) == 1       # never overwrites


def test_schema_file_is_up_to_date():
    assert json.loads((ROOT / "schema" / "col.schema.json").read_text("utf-8")) == json_schema()

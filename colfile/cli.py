"""The colfile command: check, show, flatten and new."""

import argparse
import sys
from pathlib import Path

from .errors import ChipError
from .io import _write, blank, save
from .network import Network, check, flatten


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="colfile", description="Work with cortical column files.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (("check", "list every problem"), ("show", "list chips, cells and wires"),
                       ("flatten", "write one network with no chips")):
        command = commands.add_parser(name, help=text)
        command.add_argument("file")
    command.add_argument("-o", "--out", required=True)
    commands.add_parser("new", help="make a blank chip").add_argument("name")
    args = parser.parse_args(argv)
    try:
        return {"check": _check, "show": _show, "flatten": _flatten, "new": _new}[args.command](args)
    except (ChipError, OSError, NotImplementedError) as error:
        print(error, file=sys.stderr)
        return 1


def _check(args):
    problems = check(args.file)
    print("\n".join(map(str, problems)) or "No problems.")
    return 1 if problems else 0


def _flatten(args):
    _write(flatten(args.file), args.out)
    return 0


def _new(args):
    path = Path(args.name.removesuffix(".col.json") + ".col.json")
    if path.exists():
        raise FileExistsError(f"{path} already exists.")
    save(blank(path.name.removesuffix(".col.json")), path)
    print(f"Made {path}")
    return 0


def _show(args):
    network = Network(args.file)
    if network.problems:
        raise ChipError(network.problems)
    print(describe(network))
    return 0


def describe(network):
    flat = network.flat()
    lines = []
    for node in network.nodes:
        indent = "  " * (node.path.count("/") + 1 if node.path else 0)
        if node.path:
            lines.append(f"{indent}{node.path.rpartition('/')[2]}  ({node.file.chip['name']})")
        else:
            lines.append(f"{node.file.chip['name']}  {_count(sum(g['cells'] for g in flat['groups']), 'cell')}, "
                         f"{_count(len(flat['populations']), 'population')}, {_count(len(flat['wires']), 'wire')}")
        rows = []
        for name, population in node.populations.items():
            rows.append((name, population.settings["kind"], population.cells))
            rows += [(f"  @{part.name}", "", part.cells) for part in population.parts]
        wide = [max((len(row[i]) for row in rows), default=0) for i in (0, 1)]
        lines += [f"{indent}  {a:<{wide[0]}}  {b:<{wide[1]}}  {c}" for a, b, c in rows]
    notes = network.notes + [f"{path} is an array, counted once here. Arrays run from stage 6."
                             for path in network.arrays]
    return "\n".join([*lines, "", "notes", *(f"  {note}" for note in notes or ["(none)"])])


def _count(number, word):
    return f"{number} {word}" + ("" if number == 1 else "s")


if __name__ == "__main__":
    sys.exit(main())

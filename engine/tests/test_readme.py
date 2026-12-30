"""The examples in the README run, in order, as written."""

import re
from pathlib import Path

ENGINE = Path(__file__).parent.parent


def test_readme(monkeypatch, capsys):
    monkeypatch.chdir(ENGINE.parent)
    practised = ENGINE.parent / "practised.npz"
    names = {}
    for block in re.findall(r"```python\n(.*?)```", (ENGINE / "README.md").read_text("utf-8"), re.S):
        exec(block, names)
    practised.unlink()
    out = capsys.readouterr().out
    assert "20.0 -50.0 []" in out
    assert " 0 spikes" not in out

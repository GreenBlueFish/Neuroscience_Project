"""Task 1 placeholder: the package and its modules import on every OS."""

import importlib

import pytest

MODULES = [
    "colfile",
    "colfile.model",
    "colfile._json",
    "colfile.io",
    "colfile.check",
    "colfile.sizes",
    "colfile.flatten",
    "colfile.seeds",
    "colfile.cli",
]


@pytest.mark.parametrize("name", MODULES)
def test_module_imports(name):
    assert importlib.import_module(name) is not None


def test_version_is_exposed():
    import colfile

    assert isinstance(colfile.__version__, str)
    assert colfile.__version__

"""colfile — read, check, save and flatten cortical-column model files.

Stage 1 public API surface. Implementations arrive across the tasks; this module
re-exports the stable entry points described in the design document.
"""

from .check import Problem, check
from .io import read, read_layout, save, save_layout

__all__ = [
    "__version__",
    "check",
    "Problem",
    "read",
    "save",
    "read_layout",
    "save_layout",
]

__version__ = "0.1.0"

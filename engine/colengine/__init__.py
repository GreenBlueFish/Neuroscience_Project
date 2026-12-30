"""Run cortical column networks one time step at a time, and let them learn."""

try:
    import colfile as _colfile  # noqa: F401
except ImportError:
    raise ImportError("colengine needs colfile. Install it from the repo folder: pip install .") from None

from .engine import Engine
from .export import export_brian2

__all__ = ["Engine", "export_brian2"]

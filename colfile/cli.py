"""Command-line tool: check, show, flatten, new (task 11).

Only a placeholder entry point exists at task 1 so the ``colfile`` console
script resolves and the package imports. The real subcommands arrive in task 11.
"""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    """Placeholder entry point. Returns a non-zero code until task 11."""
    print("colfile CLI is not implemented yet (arrives in task 11).", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

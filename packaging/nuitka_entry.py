"""Frozen entry point for the Nuitka package."""

from __future__ import annotations

import sys


# The application deliberately stores portable user data beside the executable.
# Set the frozen contract before importing modules that resolve paths.
sys.frozen = True

from gui import run_gui  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(run_gui())

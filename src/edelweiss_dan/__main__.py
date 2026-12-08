"""Allow running via `python -m edelweiss_dan`."""

from __future__ import annotations

from edelweiss_dan.cli import main

if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Development launcher: python pae.py ... works without installation."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from personal_ai_evolution.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())

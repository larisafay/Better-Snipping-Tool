"""Windowless launcher for Better-Snipping-Tool (run with .venv\\Scripts\\pythonw.exe)."""

import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from main import main

if __name__ == "__main__":
    raise SystemExit(main())

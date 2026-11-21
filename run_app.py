"""Run from a source checkout without installing the package."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from rfi_desktop.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())


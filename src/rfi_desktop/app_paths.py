"""Resource locations that also work in the portable Windows build."""

from pathlib import Path
import os
import sys


def resource_path(relative: str = "") -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    return base / relative


def user_data_path() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share"))
    target = base / "RFI Desktop"
    target.mkdir(parents=True, exist_ok=True)
    return target


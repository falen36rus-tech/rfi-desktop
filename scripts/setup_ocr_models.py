"""Download or verify the three pinned local OCR models."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rfi_desktop.ocr import download_models


if __name__ == "__main__":
    download_models(progress=lambda current, total, message: print(f"{current}/{total}: {message}", flush=True))


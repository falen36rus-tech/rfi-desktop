"""Render the repository's vector icon for the Windows executable."""
from pathlib import Path
from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from PIL import Image

root = Path(__file__).resolve().parents[1]
renderer = QSvgRenderer(str(root / "assets" / "app_icon.svg"))
canvas = QImage(256, 256, QImage.Format.Format_ARGB32)
canvas.fill(0)
painter = QPainter(canvas)
renderer.render(painter, QRectF(0, 0, 256, 256))
painter.end()
png = root / "assets" / "app_icon.png"
canvas.save(str(png))
Image.open(png).save(root / "assets" / "app_icon.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])


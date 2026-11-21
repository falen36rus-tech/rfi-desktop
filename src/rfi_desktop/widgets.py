"""PDF viewing widgets. Evidence coordinates use the displayed PDF page in points."""
from __future__ import annotations

from math import floor
from pathlib import Path

import fitz
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap, QTransform
from PySide6.QtWidgets import QAbstractItemView, QGraphicsScene, QGraphicsView, QRubberBand, QTreeWidget


class PdfDropTree(QTreeWidget):
    pdfs_dropped = Signal(list)
    remove_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.import_enabled = True
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DropOnly)
        self.setToolTip("Перетащите сюда один или несколько PDF — обработка начнётся автоматически")

    def keyPressEvent(self,event):
        if event.key()==Qt.Key.Key_Delete:
            self.remove_requested.emit();event.accept();return
        super().keyPressEvent(event)

    def pdf_paths(self, mime):
        if not self.import_enabled or not mime.hasUrls():
            return []
        paths = {}
        for url in mime.urls():
            if url.isLocalFile():
                path = Path(url.toLocalFile())
                if path.suffix.casefold() == ".pdf" and path.is_file():
                    paths.setdefault(str(path.resolve()).casefold(), str(path.resolve()))
        return list(paths.values())

    def dragEnterEvent(self, event):
        if self.pdf_paths(event.mimeData()):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        paths = self.pdf_paths(event.mimeData())
        if paths:
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
            self.pdfs_dropped.emit(paths)
        else:
            event.ignore()


class PdfView(QGraphicsView):
    """A PDF page canvas with an explicit source-region selection mode."""

    region_selected = Signal(object)
    page_loaded = Signal(int, int)
    problem = Signal(str)
    zoom_changed = Signal(int)
    rotation_changed = Signal(int, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setBackgroundBrush(QColor("#e9eef3"))
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._pdf = None
        self._path = ""
        self._page_number = 1
        self._zoom = 1.0
        self._rotation = 0
        self._page_rotations = {}
        self._wheel_remainder = 0
        self._fit = True
        self._render_matrix = fitz.Matrix(1, 1)
        self._offset = (0, 0)
        self._evidence = []
        self._selection = False
        self._origin = QPoint()
        self._rubber = QRubberBand(QRubberBand.Shape.Rectangle, self.viewport())
        self.setMinimumSize(280, 240)

    @property
    def page_number(self):
        return self._page_number

    @property
    def page_count(self):
        return len(self._pdf) if self._pdf is not None else 0

    @property
    def document_path(self):
        return self._path

    def open_document(self, path: str, page: int = 1):
        try:
            from .validation import local_source_path
            local_source_path(str(path))
            if str(path) != self._path or self._pdf is None:
                candidate = fitz.open(str(path))
                if candidate.needs_pass:
                    candidate.close()
                    raise ValueError("PDF защищён паролем. Откройте доступную копию.")
                if self._pdf is not None:
                    self._pdf.close()
                self._pdf = candidate
                self._path = str(path)
            self._page_number = max(1, min(page, len(self._pdf)))
            self._rotation = self._page_rotations.get((self._path, self._page_number), 0)
            self._evidence = []
            self.render_page()
            self.page_loaded.emit(self._page_number, len(self._pdf))
        except Exception as exc:
            self.problem.emit(f"Не удалось открыть {Path(path).name}: {exc}")

    def set_page(self, number: int):
        if self._pdf is not None:
            self._page_number = max(1, min(number, len(self._pdf)))
            self._rotation = self._page_rotations.get((self._path, self._page_number), 0)
            self._evidence = []
            self.render_page()
            self.page_loaded.emit(self._page_number, len(self._pdf))

    def set_zoom(self, percent: int):
        center = self.mapToScene(self.viewport().rect().center())
        pdf_center = fitz.Point(center.x() + self._offset[0], center.y() + self._offset[1]) * ~self._render_matrix
        self._apply_zoom(percent, pdf_center)

    def _apply_zoom(self, percent, pdf_center):
        scale = max(10, min(400, ((int(percent) + 5) // 10) * 10)) / 100
        if self._fit or self._zoom != scale:
            self._fit = False
            self._zoom = scale
            self.render_page()
        center = pdf_center * self._render_matrix
        self.centerOn(center.x - self._offset[0], center.y - self._offset[1])
        self.zoom_changed.emit(round(self._zoom * 100))

    def fit_page(self):
        self._fit = True
        self.render_page()
        self.zoom_changed.emit(0)

    def rotate(self, delta: int = 90):
        if self._pdf is None:
            return
        self._rotation = (self._rotation + delta) % 360
        self._page_rotations[(self._path, self._page_number)] = self._rotation
        self.render_page()
        self.rotation_changed.emit(self._page_number, self._rotation)

    def restore_page_rotations(self, path, rotations):
        for page, angle in rotations.items():
            if str(page).isdigit() and int(page) > 0 and angle in (0,90,180,270):
                self._page_rotations[(str(path), int(page))] = angle

    def wheelEvent(self, event):
        if self._pdf is None:
            super().wheelEvent(event)
            return
        delta = event.angleDelta().y() or event.pixelDelta().y()
        self._wheel_remainder += delta
        steps = int(self._wheel_remainder / 120)
        if steps:
            self._wheel_remainder -= steps*120
            anchor = self.mapToScene(event.position().toPoint())
            pdf_anchor = fitz.Point(anchor.x()+self._offset[0], anchor.y()+self._offset[1]) * ~self._render_matrix
            scale = self._render_matrix.a if self._rotation in (0, 180) else self._render_matrix.b
            percent = round(abs(scale) * self.transform().m11() * 100)
            self._apply_zoom(percent + steps * 10, pdf_anchor)
            scene_anchor = pdf_anchor * self._render_matrix
            scene_anchor = fitz.Point(scene_anchor.x-self._offset[0], scene_anchor.y-self._offset[1])
            mapped = self.mapFromScene(QPointF(scene_anchor.x, scene_anchor.y))
            difference = mapped - event.position().toPoint()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value()+difference.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value()+difference.y())
        event.accept()

    def set_selection_mode(self, enabled: bool):
        self._selection = enabled
        self.setDragMode(QGraphicsView.DragMode.NoDrag if enabled else QGraphicsView.DragMode.ScrollHandDrag)
        self.viewport().setCursor(Qt.CursorShape.CrossCursor if enabled else Qt.CursorShape.OpenHandCursor)

    def focus_evidence(self, boxes=None):
        if boxes is not None and self._evidence != boxes:
            self.set_evidence(boxes)
        if self._pdf is None or not self._evidence:
            return
        extent = self._pdf[self._page_number - 1].rect
        boxes = [fitz.Rect(box) & extent for box in self._evidence]
        boxes = [box for box in boxes if not box.is_empty and not box.is_infinite]
        if not boxes:
            return
        area = fitz.Rect(boxes[0])
        for box in boxes[1:]:
            area |= box
        margin_x = max(36, area.width * .16)
        margin_y = max(32, area.height * .5)
        frame = fitz.Rect(area.x0 - margin_x, area.y0 - margin_y,
                          area.x1 + margin_x, area.y1 + margin_y) & extent
        width, height = frame.width, frame.height
        if self._rotation in (90, 270):
            width, height = height, width
        scale = self._fit_scale(width, height)
        self._apply_zoom(floor(scale * 10) * 10, (area.tl + area.br) / 2)

    def set_evidence(self, boxes):
        self._evidence = [tuple(b) for b in boxes if b and len(b) == 4]
        self.render_page()

    def search(self, text: str):
        if self._pdf is None or not text.strip():
            return 0
        page = self._pdf[self._page_number - 1]
        self._evidence = [tuple(rect * page.rotation_matrix) for rect in page.search_for(text)]
        self.render_page()
        return len(self._evidence)

    def _fit_scale(self, width, height):
        return max(0.05, min((self.viewport().width() - 32) / max(width, 1),
                             (self.viewport().height() - 32) / max(height, 1)))

    def render_page(self):
        if self._pdf is None:
            return
        try:
            page = self._pdf[self._page_number - 1]
            extent = page.rect
            if self._rotation in (90, 270):
                width, height = extent.height, extent.width
            else:
                width, height = extent.width, extent.height
            scale = self._zoom
            if self._fit:
                scale = self._fit_scale(width, height)
            # Bound bitmap memory even for very large construction drawing sheets.
            requested_scale = scale
            scale = min(scale, 6000 / max(width, height, 1))
            self.setTransform(QTransform.fromScale(requested_scale/scale, requested_scale/scale))
            self._render_matrix = fitz.Matrix(scale, scale).prerotate(self._rotation)
            pix = page.get_pixmap(matrix=self._render_matrix, colorspace=fitz.csRGB, alpha=False)
            self._offset = (pix.x, pix.y)
            image = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
            scene = self.scene()
            scene.clear()
            scene.addPixmap(QPixmap.fromImage(image))
            for coords in self._evidence:
                rect = fitz.Rect(coords) * self._render_matrix
                rect.x0 -= pix.x
                rect.x1 -= pix.x
                rect.y0 -= pix.y
                rect.y1 -= pix.y
                scene.addRect(QRectF(rect.x0, rect.y0, rect.width, rect.height), QPen(QColor("#dc7b00"), 2), QColor(255, 192, 0, 48))
            scene.setSceneRect(0, 0, pix.width, pix.height)
        except Exception as exc:
            self.problem.emit(f"Не удалось отобразить страницу: {exc}")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._pdf is not None and self._fit:
            self.render_page()

    def mousePressEvent(self, event):
        if self._selection and event.button() == Qt.MouseButton.LeftButton:
            self._origin = event.position().toPoint()
            self._rubber.setGeometry(QRect(self._origin, self._origin))
            self._rubber.show()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._selection and self._rubber.isVisible():
            self._rubber.setGeometry(QRect(self._origin, event.position().toPoint()).normalized())
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._selection and event.button() == Qt.MouseButton.LeftButton:
            geometry = self._rubber.geometry()
            self._rubber.hide()
            if geometry.width() >= 5 and geometry.height() >= 5 and self._pdf is not None:
                a = self.mapToScene(geometry.topLeft())
                b = self.mapToScene(geometry.bottomRight())
                rect = fitz.Rect(a.x() + self._offset[0], a.y() + self._offset[1], b.x() + self._offset[0], b.y() + self._offset[1]) * ~self._render_matrix
                rect = rect & self._pdf[self._page_number - 1].rect
                if not rect.is_empty:
                    self.set_evidence([tuple(rect)])
                    self.region_selected.emit(tuple(rect))
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def close_document(self):
        if self._pdf is not None:
            self._pdf.close()
        self._pdf = None
        self._path = ""
        self.scene().clear()

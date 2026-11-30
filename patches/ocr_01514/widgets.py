"""Preview wheel zoom immediately and redraw the PDF once the wheel pauses."""

from math import hypot
from PySide6.QtCore import QTimer

_WHEEL_RERENDER_MS = 60
_previous_render_page = PdfView.render_page


def _cursor_pdf_point(view, position):
    point = view.mapToScene(position)
    return fitz.Point(point.x() + view._offset[0], point.y() + view._offset[1]) * ~view._render_matrix


def _pin_pdf_point(view, point, position):
    scene = point * view._render_matrix
    mapped = view.mapFromScene(QPointF(scene.x - view._offset[0], scene.y - view._offset[1]))
    difference = mapped - position
    horizontal, vertical = view.horizontalScrollBar(), view.verticalScrollBar()
    horizontal.setValue(horizontal.value() + difference.x())
    vertical.setValue(vertical.value() + difference.y())


def _render_with_wheel_timer(self):
    timer = getattr(self, '_wheel_render_timer', None)
    if timer is not None:
        timer.stop()
    _previous_render_page(self)


def _finish_wheel_zoom(view):
    if view._pdf is None:
        return
    position = view._wheel_position
    anchor = _cursor_pdf_point(view, position)
    view.render_page()
    _pin_pdf_point(view, anchor, position)


def _wheel_zoom(self, event):
    if self._pdf is None:
        QGraphicsView.wheelEvent(self, event)
        return
    angle = event.angleDelta().y()
    pixels = event.pixelDelta().y()
    self._wheel_remainder += pixels * 3 if pixels else angle
    steps = int(self._wheel_remainder / 120)
    self._wheel_remainder -= steps * 120
    event.accept()
    if not steps:
        return

    bitmap_scale = hypot(self._render_matrix.a, self._render_matrix.b)
    current = round(bitmap_scale * self.transform().m11() * 100)
    multiplier = 1.25 ** max(-20, min(steps, 20))
    requested = 10 * round(current * multiplier / 10)
    target = (max(current + 10, requested) if steps > 0 else min(current - 10, requested))
    target = max(10, min(400, target))
    if (steps > 0 and target <= current) or (steps < 0 and target >= current):
        return

    position = event.position().toPoint()
    anchor = _cursor_pdf_point(self, position)
    self._fit = False
    self._zoom = target / 100
    preview = self._zoom / bitmap_scale
    self.setTransform(QTransform.fromScale(preview, preview))
    _pin_pdf_point(self, anchor, position)
    self.zoom_changed.emit(target)
    self._wheel_position = position
    timer = getattr(self, '_wheel_render_timer', None)
    if timer is None:
        timer = self._wheel_render_timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(lambda: _finish_wheel_zoom(self))
    timer.start(_WHEEL_RERENDER_MS)


PdfView.render_page = _render_with_wheel_timer
PdfView.wheelEvent = _wheel_zoom

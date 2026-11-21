"""Show processing and review navigation status on each document row."""

from PySide6.QtGui import QBrush, QIcon, QPainter, QPixmap

_DOCUMENT_ROW_COLORS = {
    'processing': ('#e5effe', '#407bc4', 'Обрабатывается'),
    'ready': ('#e8f3ea', '#47805a', 'Извлечён'),
    'viewed': ('#eee8f7', '#79659a', 'Просмотрен'),
}


def _paint_document_statuses(self):
    viewed = getattr(self, '_viewed_document_ids', set())
    documents = {doc.id: doc for doc in self.project.documents}
    viewed.intersection_update(documents)
    icons = {}
    for index in range(self.documents_tree.topLevelItemCount()):
        item = self.documents_tree.topLevelItem(index)
        doc = documents[item.data(0, Qt.ItemDataRole.UserRole)[0]]
        if doc.status in {'queued', 'processing'}:
            viewed.discard(doc.id)
        status = 'viewed' if doc.id in viewed and doc.status == 'ready' else doc.status
        colors = _DOCUMENT_ROW_COLORS.get(status)
        if colors is None:
            continue
        background, dot, label = colors
        item.setBackground(0, QBrush(QColor(background)))
        if status not in icons:
            pixmap = QPixmap(12, 12)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(dot))
            painter.drawEllipse(2, 2, 8, 8)
            painter.end()
            icons[status] = QIcon(pixmap)
        item.setIcon(0, icons[status])
        item.setText(0, f'{doc.name or Path(doc.path).name}\n{label} · {doc.page_count} стр.')
        item.setToolTip(0, f'{doc.path}\n{label}')


_status_previous_populate_documents = MainWindow._populate_documents


def _populate_documents_with_status(self):
    _status_previous_populate_documents(self)
    _paint_document_statuses(self)


MainWindow._populate_documents = _populate_documents_with_status

_status_previous_show_document = MainWindow._show_document


def _show_document_with_status(self, document_id, page=1):
    previous = self._doc()
    mark_viewed = (previous is not None and previous.id != document_id
                   and previous.status == 'ready' and self.viewer.page_count > 0
                   and self.viewer.document_path == previous.path)
    result = _status_previous_show_document(self, document_id, page)
    if mark_viewed and self._current_document_id == document_id:
        if not hasattr(self, '_viewed_document_ids'):
            self._viewed_document_ids = set()
        self._viewed_document_ids.add(previous.id)
        _paint_document_statuses(self)
    return result


MainWindow._show_document = _show_document_with_status

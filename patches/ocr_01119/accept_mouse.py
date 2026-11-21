from PySide6.QtCore import QEvent


class _AcceptCandidateOnLeftDoubleClick(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window

    def eventFilter(self, watched, event):
        if event.type() != QEvent.Type.MouseButtonDblClick or event.button() != Qt.MouseButton.LeftButton:
            return False
        table = self.window.candidates_table
        item = table.itemAt(event.position().toPoint())
        if item is None:
            return False
        table.setCurrentItem(item)
        self.window.accept_candidate()
        return True


_init_before_mouse_accept = MainWindow.__init__


def _init_with_mouse_accept(self, *args, **kwargs):
    _init_before_mouse_accept(self, *args, **kwargs)
    table = self.candidates_table
    table.itemDoubleClicked.disconnect()
    table.setToolTip('Дважды щёлкните левой кнопкой по кандидату, чтобы принять его.')
    self._candidate_mouse_filter = _AcceptCandidateOnLeftDoubleClick(self)
    table.viewport().installEventFilter(self._candidate_mouse_filter)


MainWindow.__init__ = _init_with_mouse_accept

from datetime import date
from PySide6.QtWidgets import QLineEdit, QStyledItemDelegate


class _RequisiteDateDelegate(QStyledItemDelegate):
    def _is_inspection_date(self, index):
        return index.column() == 1 and index.siblingAtColumn(0).data(Qt.ItemDataRole.UserRole) == 'inspection_date'

    def createEditor(self, parent, option, index):
        if not self._is_inspection_date(index):
            return super().createEditor(parent, option, index)
        editor = QLineEdit(parent)
        editor.setPlaceholderText('ДД.ММ.ГГГГ')
        editor.textEdited.connect(lambda text: self._format_date(editor, text))
        return editor

    @staticmethod
    def _format_date(editor, text):
        cursor = editor.cursorPosition()
        digits_before_cursor = sum(char in '0123456789' for char in text[:cursor])
        digits = re.sub(r'[^0-9]', '', text)[:8]
        formatted = '.'.join(part for part in (digits[:2], digits[2:4], digits[4:]) if part)
        if text == formatted:
            return
        editor.setText(formatted)
        if digits_before_cursor:
            positions = [position + 1 for position, char in enumerate(formatted) if char.isascii() and char.isdigit()]
            editor.setCursorPosition(positions[min(digits_before_cursor, len(positions)) - 1] if positions else 0)
        else:
            editor.setCursorPosition(0)

    def setModelData(self, editor, model, index):
        if not self._is_inspection_date(index):
            return super().setModelData(editor, model, index)
        value = editor.text().strip()
        if not value:
            model.setData(index, '', Qt.ItemDataRole.EditRole)
            return
        match = re.fullmatch(r'(\d{2})\.(\d{2})\.(\d{2}|\d{4})', value)
        try:
            if not match:
                raise ValueError
            day, month, year = map(int, match.groups())
            if len(match[3]) == 2:
                year += 2000
            parsed = date(year, month, day)
        except ValueError:
            self.parent().window().statusBar().showMessage(
                'Введите действительную дату проверки в формате ДД.ММ.ГГ или ДД.ММ.ГГГГ.', 7000)
            return
        model.setData(index, f'{parsed.day:02d}.{parsed.month:02d}.{parsed.year:04d}', Qt.ItemDataRole.EditRole)


_init_before_date_editor = MainWindow.__init__


def _init_with_date_editor(self, *args, **kwargs):
    _init_before_date_editor(self, *args, **kwargs)
    self.header_table.setItemDelegate(_RequisiteDateDelegate(self.header_table))


MainWindow.__init__ = _init_with_date_editor

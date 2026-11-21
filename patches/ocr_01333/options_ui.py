from PySide6.QtWidgets import QStyle, QStyleOptionViewItem, QWidgetAction


def _checkbox_requisite_field(index):
    if index.column() == 1:
        return index.siblingAtColumn(0).data(Qt.ItemDataRole.UserRole)
    return None


class _RequisiteOptionsDelegate(_RequisiteDateDelegate):
    def createEditor(self, parent, option, index):
        if _checkbox_requisite_field(index) in CHECKBOX_REQUISITES:
            return None
        return super().createEditor(parent, option, index)

    def paint(self, painter, option, index):
        if _checkbox_requisite_field(index) not in CHECKBOX_REQUISITES:
            return super().paint(painter, option, index)
        text_option = QStyleOptionViewItem(option)
        text_option.rect.adjust(0, 0, -20, 0)
        super().paint(painter, text_option, index)
        arrow = QStyleOptionViewItem(option)
        arrow.rect.setLeft(max(arrow.rect.left(), arrow.rect.right() - 17))
        arrow.rect.adjust(3, 6, -4, -6)
        style = option.widget.style() if option.widget else QApplication.style()
        style.drawPrimitive(QStyle.PrimitiveElement.PE_IndicatorArrowDown, arrow, painter, option.widget)


_layout_before_checkbox_option_rows = header_layout


def header_layout(project):
    rows = _layout_before_checkbox_option_rows(project)
    document = next((doc for doc in project.documents if doc.id == project.active_document_id), None)
    if document is not None and document.status in {'ready', 'partial', 'reviewed'}:
        for field, _ in rows:
            if field in CHECKBOX_REQUISITES:
                project.header.setdefault(field, '')
    return rows


def _show_requisite_options(self, row, column):
    if self._loading or column != 1:
        return
    table = self.header_table
    modifiers = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
    if QApplication.keyboardModifiers() & modifiers or len(table.selectionModel().selectedRows()) > 1:
        return
    index = table.model().index(row, column)
    field = _checkbox_requisite_field(index)
    if field not in CHECKBOX_REQUISITES:
        return
    document_id = self.project.active_document_id
    active = parse_checkbox_display(field, index.data()) or set()
    menu = QMenu(self)
    action = QWidgetAction(menu)
    contents = QWidget(menu)
    layout = QVBoxLayout(contents)
    layout.setContentsMargins(10, 6, 10, 8)
    boxes = {}
    for _, label, value in CHECKBOX_REQUISITES[field]:
        box = QCheckBox(label, contents)
        box.setChecked(value in active)
        layout.addWidget(box, alignment=Qt.AlignmentFlag.AlignLeft)
        boxes[value] = box
    apply = QPushButton('Применить', contents)
    layout.addWidget(apply)

    def commit():
        if self.project.active_document_id == document_id:
            values = {value for value, box in boxes.items() if box.isChecked()}
            for current_row in range(table.rowCount()):
                current = table.model().index(current_row, 1)
                if _checkbox_requisite_field(current) == field:
                    table.item(current_row, 1).setText(format_checkbox_display(field, values))
                    break
        menu.close()

    apply.clicked.connect(commit)
    action.setDefaultWidget(contents)
    menu.addAction(action)
    menu.aboutToHide.connect(menu.deleteLater)
    self._checkbox_requisite_menu = menu
    menu.popup(table.viewport().mapToGlobal(table.visualRect(index).bottomLeft()))


_init_before_checkbox_options = MainWindow.__init__


def _init_with_checkbox_options(self, *args, **kwargs):
    _init_before_checkbox_options(self, *args, **kwargs)
    self.header_table.setItemDelegate(_RequisiteOptionsDelegate(self.header_table))
    self.header_table.cellClicked.connect(lambda row, column: _show_requisite_options(self, row, column))


MainWindow.__init__ = _init_with_checkbox_options


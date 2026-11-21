"""Copy one complete RFI row for each section range."""

from itertools import zip_longest


def _nv_section_rows(titles, values):
    columns = [titles.index(label) for _, label in _CLIPBOARD_SECTION_COLUMNS]
    # The existing payload aligns the four section columns, including empty
    # endpoints and numbered coordinate subranges. Keep their empty lines.
    sections = [values[column].split('\n') for column in columns]
    for endpoints in zip_longest(*sections, fillvalue=''):
        row = list(values)
        for column, value in zip(columns, endpoints):
            row[column] = value
        yield row


def _copy_nvk_section_rows(self):
    if not self._doc():
        self.statusBar().showMessage('Сначала выберите обработанный документ', 5000)
        return False
    try:
        titles, values, unmapped = self._nv_payload()
        if unmapped:
            self._show_problem('Неизвестные реквизиты в шаблоне буфера: ' + ', '.join(unmapped))
            return False
        rows = list(_nv_section_rows(titles, values))
    except Exception as error:
        self._show_problem('Не удалось подготовить реквизиты для буфера: ' + str(error))
        return False

    stream = _nv_io.StringIO()
    _nv_csv.writer(stream, delimiter='\t', lineterminator='\r\n').writerows(rows)
    mime = QMimeData()
    mime.setText(stream.getvalue().removesuffix('\r\n'))
    html_rows = []
    for row in rows:
        cells = ''.join(
            "<td style=\"mso-number-format:'\\@'\">"
            + _nv_html.escape(value).replace('\r\n', '\n').replace('\n', '<br>') + '</td>'
            for value in row
        )
        html_rows.append('<tr>' + cells + '</tr>')
    mime.setHtml('<html><body><table>' + ''.join(html_rows) + '</table></body></html>')
    QApplication.clipboard().setMimeData(mime)
    self.statusBar().showMessage(f'Скопировано строк RFI: {len(rows)}', 8000)
    return True


MainWindow.copy_nvk_buffer = _copy_nvk_section_rows

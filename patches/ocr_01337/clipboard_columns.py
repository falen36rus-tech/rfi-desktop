def _copy_nvk_section_rows(self):
    if not self._doc():
        self.statusBar().showMessage('Сначала выберите обработанный документ', 5000)
        return False
    try:
        titles, values, unmapped = self._nv_payload()
        if unmapped:
            self._show_problem('Неизвестные реквизиты в шаблоне буфера: ' + ', '.join(unmapped))
            return False
        # Tabs and line breaks delimit cells and records in the text buffer.
        rows = [[re.sub(r'[\t\r\n\u0085\u2028\u2029]+', ' ', value) for value in row]
                for row in _nv_section_rows(titles, values)]
    except Exception as error:
        self._show_problem('Не удалось подготовить реквизиты для буфера: ' + str(error))
        return False

    mime = QMimeData()
    mime.setText('\r\n'.join('\t'.join(row) for row in rows))
    html_rows = []
    for row in rows:
        cells = ''.join(
            "<td style=\"mso-number-format:'\\@'\">"
            + _nv_html.escape(value) + '</td>'
            for value in row
        )
        html_rows.append('<tr>' + cells + '</tr>')
    mime.setHtml('<html><body><table>' + ''.join(html_rows) + '</table></body></html>')
    QApplication.clipboard().setMimeData(mime)
    self.statusBar().showMessage(f'Скопировано строк RFI: {len(rows)}', 8000)
    return True


MainWindow.copy_nvk_buffer = _copy_nvk_section_rows


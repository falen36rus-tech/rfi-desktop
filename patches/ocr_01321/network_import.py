from .validation import select_pdf_source

_network_previous_import = MainWindow.import_paths


def _import_selected_pdfs(self, paths, *, force_ocr=False):
    valid, failed = [], []
    for value in paths:
        value = str(value)
        try:
            valid.append(str(select_pdf_source(value)))
        except (OSError, ValueError) as error:
            failed.append(f'{Path(value).name}: {error}')
    if valid:
        _network_previous_import(self, valid, force_ocr=force_ocr)
    if failed:
        self._show_problem('Не удалось добавить PDF:\n' + '\n'.join(failed))


MainWindow.import_paths = _import_selected_pdfs

_network_previous_show_document = MainWindow._show_document


def _show_selected_pdf(self, document_id, page=1):
    try:
        return _network_previous_show_document(self, document_id, page)
    except OSError as error:
        self.viewer.close_document()
        self.document_status.setText('Недоступный источник')
        self.page_info.setText(f'Не удалось прочитать исходный PDF: {error}')
        self._update_state()


MainWindow._show_document = _show_selected_pdf

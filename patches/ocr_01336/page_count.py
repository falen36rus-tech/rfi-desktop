def _pluralize_page_status(self):
    text = self.document_status.text()

    def inflect(match):
        number = int(match[1])
        ending = 'страниц'
        if not 11 <= number % 100 <= 14:
            if number % 10 == 1:
                ending = 'страница'
            elif 2 <= number % 10 <= 4:
                ending = 'страницы'
        return f'{number} {ending}'

    corrected = re.sub(r'(?m)^(\d+) страниц$', inflect, text)
    if corrected != text:
        self.document_status.setText(corrected)


_show_before_page_plural = MainWindow._show_document
_confirm_before_page_plural = MainWindow.confirm_document


def _show_document_with_page_plural(self, document_id, page=1):
    result = _show_before_page_plural(self, document_id, page)
    _pluralize_page_status(self)
    return result


def _confirm_document_with_page_plural(self):
    result = _confirm_before_page_plural(self)
    _pluralize_page_status(self)
    return result


MainWindow._show_document = _show_document_with_page_plural
MainWindow.confirm_document = _confirm_document_with_page_plural

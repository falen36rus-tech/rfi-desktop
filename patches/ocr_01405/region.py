"""Store operator-selected OCR text as an editable requisite."""

def _is_region_candidate(candidate):
    return any(item.method == 'manual-ocr' for item in candidate.evidence)


def _keep_region_spelling(format_project):
    def apply(project):
        scanned = [(candidate, candidate.value) for candidate in project.candidates
                   if _is_region_candidate(candidate)]
        accepted = {c.field: value for c, value in scanned
                    if c.selected and project.header.get(c.field) == value}
        result = format_project(project)
        for candidate, value in scanned:
            candidate.value = value
        project.header.update(accepted)
        return result
    return apply


header_layout = _keep_region_spelling(header_layout)
_format_workspace_coordinates = _keep_region_spelling(_format_workspace_coordinates)


def _apply_free_requisite_region(self, result):
    window = self.window
    window._requisite_region_busy = False
    document, number, bbox, field, previous, raw, error = result
    if window._doc() is not document:
        return
    if error:
        window.statusBar().showMessage(error, 9000)
        return
    if window.project.header.get(field, '') != previous:
        window.statusBar().showMessage('Реквизит изменился во время сканирования. Проверьте его значение.', 9000)
        return
    value = raw.strip()
    if not value:
        window.statusBar().showMessage('В выделенной области не удалось прочитать текст.', 9000)
        return
    table = window.header_table
    for row in range(table.rowCount()):
        label = table.item(row, 0)
        if label.data(Qt.ItemDataRole.UserRole) != field:
            continue
        for candidate in window.project.candidates:
            if candidate.field == field:
                candidate.selected = False
                candidate.needs_review = False
        evidence = Evidence(document.id, number, bbox, raw, 'manual-ocr')
        candidate = Candidate(field, value, [evidence], needs_review=False,
                              reason='Текст распознан в выделенной области PDF', selected=True)
        candidate.value = value
        window.project.candidates.append(candidate)
        window.project.header[field] = value
        window.project.header_originals[field] = value
        window.project.header_reviewed = False
        with QSignalBlocker(table):
            item = table.item(row, 1)
            item.setText(value)
            item.setToolTip(value)
        with QSignalBlocker(window.header_review):
            window.header_review.setChecked(False)
        with QSignalBlocker(window.candidates_table):
            window._populate_candidates()
        window._mark_dirty()
        if field == 'rfi_number' and re.fullmatch(r'[A-Za-z0-9]+(?:[-_/][A-Za-z0-9]+)*', value):
            window._nv_lookup(document.id, value)
        window.statusBar().showMessage(f'Реквизит «{label.text()}» заполнен из PDF.', 7000)
        return


_RequisiteRegionResult.apply = _apply_free_requisite_region

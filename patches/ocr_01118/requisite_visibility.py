_populate_header_before_visibility = MainWindow._populate_header


def _populate_present_requisites(self):
    settings = _requisite_settings(self.project)
    hidden = settings.get('hidden', [])
    restored = {c.field for c in self.project.candidates
                if c.selected and self.project.header.get(c.field) and c.field in hidden}
    if restored:
        settings['hidden'] = [key for key in hidden if key not in restored]
        self.project.header[_REQUISITE_SETTINGS] = json.dumps(settings, ensure_ascii=False)
    with QSignalBlocker(self.header_table):
        _populate_header_before_visibility(self)
        for row in range(self.header_table.rowCount() - 1, -1, -1):
            key = self.header_table.item(row, 0).data(Qt.ItemDataRole.UserRole)
            if key not in self.project.header:
                self.header_table.removeRow(row)


MainWindow._populate_header = _populate_present_requisites


def _add_requisite_row(self, family):
    from uuid import uuid4

    settings = _requisite_settings(self.project)
    hidden = settings.setdefault('hidden', [])
    rows = [(key, label) for key, label in _all_requisite_rows(self.project)
            if _requisite_family(label) == family]
    if not rows:
        return
    visible = [(key, label) for key, label in rows if key in self.project.header and key not in hidden]
    if not visible:
        key = rows[0][0]
    else:
        last = max(int(label[len(family):].strip().split('.')[0] or 1) for _, label in visible)
        title = f'{family} {last + 1}'
        key = next((key for key, label in rows if label == title), None)
        if key is None:
            key = '_extra_' + uuid4().hex
            settings.setdefault('custom', {})[key] = title
    if key in hidden:
        hidden.remove(key)
    self.project.header.setdefault(key, '')
    _save_requisite_rows(self, settings)
    for row in range(self.header_table.rowCount()):
        if self.header_table.item(row, 0).data(Qt.ItemDataRole.UserRole) == key:
            item = self.header_table.item(row, 1)
            self.header_table.setCurrentItem(item)
            self.header_table.scrollToItem(item)
            self.header_table.editItem(item)
            break

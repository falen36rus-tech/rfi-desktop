def _invalid_candidate_reason(candidate):
    from .material_fields import split_field
    from .supplied_fields import valid_point

    value = str(candidate.value).strip()
    field = candidate.field
    if not any(char.isalnum() for char in value) or '\ufffd' in value:
        return 'Распознанный текст повреждён или пуст.'
    if field == 'inspection_date':
        match = re.fullmatch(r'([0-9]{2})\.([0-9]{2})\.([0-9]{4})', value)
        if match:
            day, month, year = map(int, match.groups())
            try:
                date(year, month, day)
                return None
            except ValueError:
                pass
        return 'Дата проверки должна быть действительной датой в формате ДД.ММ.ГГГГ.'
    parts = split_field(field)
    if (field.startswith(('section_coordinate_', 'work_coordinates_'))
            or (parts and parts[0] in {'coordinates_from', 'coordinates_to', 'scheme_point'})):
        if not valid_point(value):
            return 'Координата должна содержать две читаемые оси с числовыми значениями.'
        return None
    if re.search(r'[^\w\s]{4,}', value) or sum(char.isalnum() for char in value) * 2 < len(re.sub(r'\s', '', value)):
        return 'В распознанном тексте слишком много посторонних символов.'
    if field in {'inspector', 'inspector_position', 'work_name'} or (parts and parts[0] == 'material'):
        mixed_words = [word for word in re.findall(r'[A-Za-zА-Яа-яЁё]{5,}', value)
                       if re.search('[A-Za-z]', word) and re.search('[А-Яа-яЁё]', word)]
        if len(mixed_words) >= 2:
            return 'В нескольких словах смешаны кириллица и латиница. Сверьте текст с PDF.'
    return None


_accept_before_candidate_validation = MainWindow.accept_candidate


def _accept_readable_candidate(self):
    index = self.candidates_table.currentRow()
    if 0 <= index < len(self.project.candidates):
        candidate = self.project.candidates[index]
        if reason := _invalid_candidate_reason(candidate):
            self.statusBar().showMessage(reason + ' Введите проверенное значение в реквизитах.', 10000)
            return
    _accept_before_candidate_validation(self)


MainWindow.accept_candidate = _accept_readable_candidate

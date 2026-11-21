"""Fixed 1C clipboard column order for the RFI card."""

_RFI_CLIPBOARD_COLUMNS = (
    ('rd_code', 'Шифр РД'),
    ('coordinate_range', 'Координаты от и до'),
    ('rfi_number', 'Номер RFI'),
    ('discipline', 'Дисциплина'),
    ('short_code', 'Короткий код'),
    ('inspection_status', 'Заключение осмотра'),
    ('inspector', 'Инспектор по качеству'),
    ('inspector_position', 'Должность'),
    ('inspection_date', 'Дата проверки'),
    ('brigade', 'Бригада'),
    ('quality_plan', 'План контроля качества'),
    ('work_name', 'Основание работ'),
    ('inspection_location', 'Место осмотра'),
    ('control_point', 'Точка контроля качества'),
)


def _fixed_rfi_clipboard_payload(self):
    # Layout refreshes the combined coordinate values and accounts for hidden rows.
    layout = header_layout(self.project)
    visible_fields = {field for field, _ in layout}
    header = self.project.header
    values = []
    for field, _ in _RFI_CLIPBOARD_COLUMNS:
        if field == 'discipline':
            values.append('NVK')
        elif field in {'rd_code', 'coordinate_range'}:
            # Keep all sections/codes in their column, without shifting later fields.
            parts = [str(header[key]) for key, _ in layout
                     if (key == field or key.startswith(field + '__')) and header.get(key)]
            values.append('\n'.join(parts))
        else:
            values.append(str(header.get(field) or '') if field in visible_fields else '')
    return [title for _, title in _RFI_CLIPBOARD_COLUMNS], values, []


MainWindow._nv_payload = _fixed_rfi_clipboard_payload

"""Excel export of reviewed RFI headers, work rows, and source evidence."""
from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import re
import tempfile

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from .models import HEADER_FIELDS, OMITTED_HEADER_FIELDS, Evidence, Project
from .material_fields import layout as header_layout
from .validation import ValidationIssue, parse_decimal, validate_project, validate_sources


class ExportBlockedError(ValueError):
    def __init__(self, issues: list[ValidationIssue]):
        self.issues = issues
        super().__init__("Финальная выгрузка заблокирована: " + "; ".join(i.message for i in issues if i.blocking))


ROW_COLUMNS = (
    ("section", "Участок / система"), ("work_name", "Наименование работ"),
    ("material", "Материал / изделие"), ("diameter", "Диаметр / размер"),
    ("coordinates_from", "Координаты начала"), ("coordinates_to", "Координаты конца"),
    ("quantity_detected", "Количество из документа"),
    ("unit", "Единица измерения"), ("document_id", "Документ-источник"),
    ("source_page", "Страница"), ("reviewed", "Проверено человеком"),
)


def _text(cell, value: object) -> None:
    # Explicit string type preserves identifiers and prevents formula execution
    # without adding an apostrophe to the data consumed by 1C.
    cell.value = "" if value is None else str(value)
    cell.data_type = "s"
    cell.number_format = "@"


def _append_text(sheet, values) -> None:
    row = sheet.max_row + 1 if sheet.cell(1, 1).value is not None else 1
    for col, value in enumerate(values, 1):
        _text(sheet.cell(row, col), value)


def _style(sheet, widths: list[int]) -> None:
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    sheet.row_dimensions[1].height = 34
    for cell in sheet[1]:
        cell.font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="234C63")
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.font = Font(name="Calibri", size=11)
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    from openpyxl.utils import get_column_letter
    for index, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A3
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.print_title_rows = "1:1"


def export_project(project: Project, path: str | Path, draft: bool = True) -> Path:
    """Write the selected PDF atomically; never combine other documents' fields."""
    root=project if project.document_states else None
    if root:
        from .workspace import view,put
        project=view(project)
    from .models import canonical_inspection_status
    if 'inspection_status' in project.header:project.header['inspection_status']=canonical_inspection_status(project.header['inspection_status'])
    target = Path(path)
    if target.suffix.lower() != ".xlsx":
        raise ValueError("Выгрузка сохраняется в файл .xlsx")
    source_issues = validate_sources(project) if not draft else []
    if root and project.documents:put(root,project.documents[0].id,project)
    issues = source_issues + validate_project(project, final=not draft)
    if not draft and any(i.blocking for i in issues):
        raise ExportBlockedError(issues)
    book = Workbook()
    header = book.active
    header.title = "RFI"
    _append_text(header, ["Реквизит", "Значение"])
    _append_text(header, ["Статус выгрузки", "ЧЕРНОВИК — ДЛЯ СВЕРКИ" if draft else "ПРОВЕРЕНО ЧЕЛОВЕКОМ"])
    for key, title in header_layout(project):
        value = project.export_section() if key == "section" else project.header.get(key, "")
        _append_text(header, [title, value])
        if key in {"inspection_date", "issue_date"} and re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", value):
            try:
                parsed_date = datetime.strptime(value, "%d.%m.%Y")
            except ValueError:
                pass  # Invalid draft dates stay literal and appear in checks.
            else:
                cell = header.cell(header.max_row, 2)
                cell.value = parsed_date
                cell.data_type = "d"
                cell.number_format = "dd.mm.yyyy"
    _append_text(header, ["Реквизиты проверены", "Да" if project.header_reviewed else "Нет"])

    rows = book.create_sheet("Состав работ")
    _append_text(rows, [title for _, title in ROW_COLUMNS])
    document_names = {d.id: d.name or Path(d.path).name or d.id for d in project.documents}
    for item in project.rows:
        row_number = rows.max_row + 1
        for col, (key, _) in enumerate(ROW_COLUMNS, 1):
            value = getattr(item, key)
            cell = rows.cell(row_number, col)
            if key.startswith("quantity_"):
                try:
                    amount = parse_decimal(value)
                except ValueError:
                    amount = None
                if amount is not None and len(amount.as_tuple().digits) <= 15:
                    cell.value = amount
                    scale = max(0, -amount.as_tuple().exponent)
                    cell.number_format = "0" + ("." + "0" * min(scale, 15) if scale else "")
                else:
                    _text(cell, value)
            elif key == "document_id":
                _text(cell, document_names.get(value, value))
            elif key == "source_page" and isinstance(value, int):
                cell.value = value
            elif key == "reviewed":
                _text(cell, "Да" if value else "Нет")
            else:
                _text(cell, value)

    _style(header, [32, 85])
    _style(rows, [25, 45, 55, 24, 32, 32, 25, 18, 48, 14, 22])
    for sheet in book:
        sheet.oddHeader.center.text = ("ЧЕРНОВИК — ДЛЯ СВЕРКИ" if draft else
            ("RFI — реквизиты проверены человеком" if sheet.title == "RFI" else "Состав работ — автоматическое извлечение"))
        sheet.oddFooter.right.text = "Страница &P из &N"
        if draft:
            sheet.sheet_properties.tabColor = "DDA31D"
    book.properties.title = "RFI — ЧЕРНОВИК" if draft else "RFI — проверенная выгрузка"
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".xlsx", dir=target.parent, delete=False) as stream:
            temporary = Path(stream.name)
        book.save(temporary)
        os.replace(temporary, target)
        temporary = None
    finally:
        book.close()
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return target

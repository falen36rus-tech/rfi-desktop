from copy import deepcopy

from rfi_desktop.form_parser import apply_page_sections, parse_coordinate_points
from rfi_desktop.models import DocumentRecord, Evidence, MaterialRow, PageRecord, Project
from rfi_desktop.export import export_project
from openpyxl import load_workbook


def page_with_points(raw_axis=False):
    def e(text, x, y, width=75):
        return Evidence("doc", 1, (x, y, x + width, y + 10), text, "ocr")
    return PageRecord(number=1, width=600, height=800, text="Схема участка", evidence=[
        e("T4", 100, 100, 20), e("13A+92,30", 75, 114), e("115+03,20" if raw_axis else "11Б+03,20", 75, 126),
        e("T5", 400, 300, 20), e("13A+92,30", 375, 314), e("10Б+89,76", 375, 326),
    ])


def test_axis_proposal_keeps_original_reading_and_requires_review():
    page = page_with_points(raw_axis=True)
    original = deepcopy(page.evidence)
    assert len(parse_coordinate_points(page)) == 1
    points = parse_coordinate_points(page, suggest_axes=True)
    assert len(points) == 2
    corrected = next(p for p in points if p.label == "T4")
    assert "11Б+03,20" in corrected.value
    assert "115+03,20" in corrected.warnings[0]
    assert page.evidence == original
    row = MaterialRow(document_id="doc", source_page=1)
    apply_page_sections(DocumentRecord(id="doc", pages=[page]), [row])
    assert row.section == "T4 — T5"
    assert not row.reviewed
    assert any(e.method == "section-proposal" and "115+03,20" in e.text for e in row.evidence)


def test_explicit_direction_and_page_isolation_preserve_manual_data():
    page = page_with_points()
    page.text = "Участок от T5 до T4"
    rows = [MaterialRow(document_id="doc", source_page=1), MaterialRow(document_id="doc", source_page=2),
            MaterialRow(document_id="other", source_page=1),
            MaterialRow(document_id="doc", source_page=1, coordinates_from="manual", reviewed=True)]
    apply_page_sections(DocumentRecord(id="doc", pages=[page]), rows)
    assert rows[0].section == "T5 — T4"
    assert rows[0].coordinates_from.endswith("10Б+89,76")
    assert rows[1].section == rows[2].section == ""
    assert rows[3].coordinates_from == "manual" and rows[3].reviewed


def test_section_and_coordinates_reach_excel_as_text(tmp_path):
    page = page_with_points()
    row = MaterialRow(document_id="doc", source_page=1, material="Pipe", quantity_rfi="13.44", unit="м")
    document = DocumentRecord(id="doc", pages=[page], page_count=1)
    apply_page_sections(document, [row])
    output = export_project(Project(header={"rfi_number": "TEST"}, documents=[document], rows=[row]), tmp_path / "sections.xlsx")
    book = load_workbook(output)
    sheet = book["Состав работ"]
    headers = {cell.value: cell.column for cell in sheet[1]}
    assert sheet.cell(2, headers["Участок / система"]).value == "T4 — T5"
    assert sheet.cell(2, headers["Координаты начала"]).value == row.coordinates_from
    assert sheet.cell(2, headers["Координаты конца"]).data_type == "s"
    assert book.sheetnames == ["RFI","Состав работ"]
    assert any(e.method=="section-proposal" for e in row.evidence)
    book.close()


def test_installation_is_not_a_pipeline_section():
    from rfi_desktop.form_parser import parse_form_candidates
    page = PageRecord(width=600, height=800, evidence=[
        Evidence("doc", 1, (20, 100, 70, 110), "Unit", "ocr"),
        Evidence("doc", 1, (150, 100, 190, 110), "LAO", "ocr")])
    assert parse_form_candidates([page]) == []

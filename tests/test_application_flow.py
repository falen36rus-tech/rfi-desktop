"""End-to-end smoke tests using actual local PDF bytes, without an OCR model."""
from __future__ import annotations

from pathlib import Path
import threading

import fitz
from openpyxl import load_workbook
import pytest

from rfi_desktop.export import ExportBlockedError, export_project
from rfi_desktop.extraction import extract_document, extract_documents
from rfi_desktop.models import Project
from rfi_desktop.storage import load_project, save_project
from rfi_desktop.validation import validate_project, validate_sources


class NoOCR:
    available = False
    status = "OCR intentionally disabled for native-PDF smoke tests"


@pytest.fixture
def source_pdf(tmp_path):
    source = tmp_path / "GCC-CC7-LAO-ADD3-WS-RFI-99079.pdf"
    with fitz.open() as pdf:
        page = pdf.new_page(width=720, height=500)
        page.insert_text((40, 45), "GCC-CC7-LAO-ADD3-WS-RFI-99079", fontsize=12)
        page.insert_text((40, 70), "Inspection date: 29.10.2026", fontsize=11)
        page.insert_text((40, 92), "Work code: 003.02", fontsize=11)
        page.insert_text((40, 114), "Comments: check pipe dimensions against the original design", fontsize=11)
        xs = (40, 340, 420, 690)
        ys = (145, 180, 220)
        for x in xs:
            page.draw_line((x, ys[0]), (x, ys[-1]), color=(0, 0, 0))
        for y in ys:
            page.draw_line((xs[0], y), (xs[-1], y), color=(0, 0, 0))
        for x, label in zip(xs[:-1], ("Material name", "Unit", "Quantity")):
            page.insert_text((x + 6, 166), label, fontsize=10)
        for x, value in zip(xs[:-1], ('=SUM(1,2) Pipe DN160', "m", "0.50")):
            page.insert_text((x + 6, 205), value, fontsize=11)
        rotated = pdf.new_page(width=600, height=400)
        rotated.insert_text((120, 100), "ROTATED-TARGET-001", fontsize=16)
        rotated.insert_text((40, 150), "This is a searchable native PDF page with a rotation and a source evidence marker.", fontsize=10)
        rotated.set_rotation(90)
        pdf.save(source)
    return source


def reviewed_project(result):
    project = Project(documents=[result.document], candidates=result.candidates, rows=result.rows)
    for candidate in project.candidates:
        if candidate.field not in project.header:
            project.header[candidate.field] = candidate.value
            candidate.selected = True
        candidate.needs_review = False
    project.header_reviewed = True
    for row in project.rows:
        row.work_code = project.header.get("work_code", "")
        row.reviewed = True
    return project


def test_import_review_save_reopen_and_excel_export(source_pdf, tmp_path):
    result = extract_document(source_pdf, ocr=NoOCR())
    assert result.document.status == "ready", result.warnings
    assert result.document.page_count == 2
    assert result.document.sha256
    assert any(c.field == "rfi_number" and c.value.endswith("99079") for c in result.candidates)
    assert result.rows, "The explicit material/quantity table must propose a row"
    assert all(not row.reviewed for row in result.rows)
    assert all(candidate.needs_review for candidate in result.candidates)
    unreviewed = Project(documents=[result.document], candidates=result.candidates, rows=result.rows)
    with pytest.raises(ExportBlockedError):
        export_project(unreviewed, tmp_path / "before-review.xlsx", draft=False)
    project = reviewed_project(result)
    assert not [issue for issue in validate_project(project, final=True) if issue.blocking]
    assert validate_sources(project) == []
    restored = load_project(save_project(project, tmp_path / "project.json"))
    assert restored == project
    assert restored.header_reviewed
    assert restored.rows[0].reviewed
    workbook = load_workbook(export_project(restored, tmp_path / "export.xlsx", draft=False))
    try:
        sheet = workbook["Состав работ"]
        headers={cell.value:cell.column for cell in sheet[1]}
        material=sheet.cell(2,headers["Материал / изделие"])
        assert material.value == '=SUM(1,2) Pipe DN160'
        assert material.data_type == "s"
        assert sheet.cell(2,headers["Количество из документа"]).value==0.5
        assert workbook.sheetnames==["RFI","Состав работ"]
        assert restored.documents[0].sha256==result.document.sha256
    finally:
        workbook.close()


def test_rotated_evidence_matches_actual_rendered_source_region(source_pdf):
    result = extract_document(source_pdf, ocr=NoOCR())
    record = result.document.pages[1]
    assert record.rotation == 90
    assert (record.width, record.height) == (400, 600)
    marker = next(e for e in record.evidence if e.text == "ROTATED-TARGET-001")
    assert marker.page == 2
    with fitz.open(source_pdf) as pdf:
        page = pdf[1]
        expected = page.search_for("ROTATED-TARGET-001")[0] * page.rotation_matrix
        assert marker.bbox == pytest.approx(tuple(expected), abs=0.05)
        clip = fitz.Rect(marker.bbox)
        assert clip.x0 >= 0 and clip.y0 >= 0
        assert clip.x1 <= page.rect.width and clip.y1 <= page.rect.height
        # Opening/rendering the recorded display coordinates must contain the
        # printed marker, not an empty area caused by a rotation-space mismatch.
        pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), clip=clip, colorspace=fitz.csGRAY, alpha=False)
        assert pix.width > 10 and pix.height > 10
        assert sum(sample < 200 for sample in pix.samples) > 100
        assert source_pdf.read_bytes().startswith(b"%PDF-")
        assert page.rotation == 90


def test_source_change_after_reopen_blocks_final_but_allows_draft(source_pdf, tmp_path):
    project = reviewed_project(extract_document(source_pdf, ocr=NoOCR()))
    saved = save_project(project, tmp_path / "project.json")
    with source_pdf.open("ab") as stream:
        stream.write(b"\n% source was replaced or edited\n")
    restored = load_project(saved)
    with pytest.raises(ExportBlockedError) as blocked:
        export_project(restored, tmp_path / "final.xlsx", draft=False)
    assert "source_changed" in {issue.code for issue in blocked.value.issues}
    assert not restored.header_reviewed
    assert all(not row.reviewed for row in restored.rows)
    assert export_project(restored, tmp_path / "draft.xlsx", draft=True).exists()


def test_cancel_and_unreadable_pdf_do_not_produce_approved_records(source_pdf, tmp_path):
    event = threading.Event()
    event.set()
    cancelled = extract_document(source_pdf, ocr=NoOCR(), cancel_event=event)
    assert cancelled.cancelled
    assert cancelled.document.status == "cancelled"
    assert all(not row.reviewed for row in cancelled.rows)
    assert extract_documents([source_pdf], ocr=NoOCR(), cancel_event=event).documents == []
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"this is not a PDF")
    failed = extract_document(broken, ocr=NoOCR())
    assert failed.document.status == "error"
    assert failed.warnings
    assert failed.rows == []

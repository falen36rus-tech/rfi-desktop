"""Contract tests for geometry, material quantities, and partial/cancelled OCR."""
import hashlib
import threading

import fitz

from rfi_desktop.extraction import extract_document
from rfi_desktop.ocr import OCRResult, OCRWord


def _save_pdf(path, *, rotation=0):
    with fitz.open() as pdf:
        page = pdf.new_page(width=400, height=300)
        page.insert_text((40, 60), "TEST-PROJECT-RFI-12345", fontsize=12)
        page.insert_text((40, 90), "Inspection date: 12.03.2026", fontsize=12)
        page.insert_text((40, 120), "Reference material for review and evidence geometry", fontsize=10)
        page.set_rotation(rotation)
        pdf.save(path)


def test_rotated_pdf_geometry_and_original_are_preserved(tmp_path):
    path = tmp_path / "rotated.pdf"
    _save_pdf(path, rotation=90)
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    result = extract_document(path)
    assert result.document.status == "ready"
    assert result.document.pages[0].rotation == 90
    assert (result.document.pages[0].width, result.document.pages[0].height) == (300, 400)
    candidate = next(c for c in result.candidates if c.field == "rfi_number")
    assert candidate.value == "TEST-PROJECT-RFI-12345"
    assert candidate.needs_review and not candidate.selected
    with fitz.open(path) as pdf:
        expected = pdf[0].search_for(candidate.value)[0] * pdf[0].rotation_matrix
    box = candidate.evidence[0].bbox
    assert all(abs(a - b) < 0.1 for a, b in zip(box, expected))
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before


def test_cancellation_before_read_never_returns_ready(tmp_path):
    path = tmp_path / "cancel.pdf"
    _save_pdf(path)
    event = threading.Event()
    event.set()
    result = extract_document(path, cancel_event=event)
    assert result.cancelled
    assert result.document.status == "cancelled"
    assert not result.candidates


def test_explicit_design_and_rfi_table_quantities_are_kept_separate(tmp_path):
    path = tmp_path / "table.pdf"
    with fitz.open() as pdf:
        page = pdf.new_page(width=700, height=300)
        xs, ys = [30, 280, 360, 500, 650], [40, 80, 120, 160]
        for x in xs:
            page.draw_line((x, ys[0]), (x, ys[-1]))
        for y in ys:
            page.draw_line((xs[0], y), (xs[-1], y))
        rows = [["Material name", "Unit", "Design quantity", "RFI quantity"],
                ["Steel pipe DN100", "m", "13.44", "12.92"],
                ["Support ring", "pcs", "10", "8"]]
        for r, row in enumerate(rows):
            for c, text in enumerate(row):
                page.insert_text((xs[c] + 5, ys[r] + 23), text, fontsize=10)
        pdf.save(path)
    result = extract_document(path)
    assert len(result.rows) == 2
    pipe = next(row for row in result.rows if "pipe" in row.material)
    assert pipe.quantity_design == pipe.quantity_rfi == ""
    assert pipe.quantity_detected == "13.44 / 12.92"
    assert pipe.diameter == "100"
    assert pipe.evidence[0].bbox is not None
    assert not pipe.reviewed


class _PartialEngine:
    available = True
    status = "test OCR"

    def __init__(self, event=None):
        self.calls = 0
        self.event = event

    def recognize(self, image, *, cancel_event=None):
        self.calls += 1
        if self.event is not None:
            self.event.set()
        if self.calls == 2:
            raise RuntimeError("one tile failed")
        return OCRResult([OCRWord("READABLE-TEXT", (20, 20, 220, 50), .9)])


def test_one_failed_ocr_tile_does_not_discard_other_pages(tmp_path):
    path = tmp_path / "partial.pdf"
    with fitz.open() as pdf:
        pdf.new_page(width=1000, height=300)
        pdf.new_page(width=300, height=300)
        pdf.save(path)
    result = extract_document(path, ocr=_PartialEngine())
    assert result.document.status == "partial"
    assert len(result.document.pages) == 2
    assert result.document.pages[0].evidence
    assert result.document.pages[1].evidence
    assert result.document.pages[1].method == "ocr"
    assert any("one tile failed" in warning for warning in result.warnings)


def test_cancel_preserves_finished_tiles_as_partial_evidence(tmp_path):
    path = tmp_path / "cancel-between-tiles.pdf"
    with fitz.open() as pdf:
        pdf.new_page(width=1000, height=300)
        pdf.save(path)
    event = threading.Event()
    engine = _PartialEngine(event)
    result = extract_document(path, ocr=engine, cancel_event=event)
    assert result.document.status == "cancelled"
    assert result.document.pages[0].evidence
    assert engine.calls == 1


def test_generic_quantity_in_rfi_is_not_assumed_actual(tmp_path):
    # This filename is deliberately an RFI: generic quantities still need a
    # design/actual allocation confirmed by the user.
    path = tmp_path / "TEST-RFI-12345.pdf"
    with fitz.open() as pdf:
        page = pdf.new_page(width=500, height=200)
        xs, ys = [20, 270, 350, 470], [20, 60, 100]
        for x in xs:
            page.draw_line((x, 20), (x, 100))
        for y in ys:
            page.draw_line((20, y), (470, y))
        for r, row in enumerate([["Material name", "Unit", "Quantity"], ["Steel pipe", "m", "12.92"]]):
            for c, text in enumerate(row):
                page.insert_text((xs[c] + 5, ys[r] + 25), text, fontsize=10)
        pdf.save(path)
    row = extract_document(path).rows[0]
    assert row.quantity_rfi == row.quantity_design == ""
    assert row.quantity_detected == "12.92"
    assert "12.92" in row.evidence[0].text


def test_variant_inherits_material_and_count_does_not_use_mass(tmp_path):
    path = tmp_path / "EXAMPLE-SPE-001.pdf"
    with fitz.open() as pdf:
        page = pdf.new_page(width=650, height=250)
        xs, ys = [20, 330, 410, 500, 620], [20, 60, 100, 140]
        for x in xs:
            page.draw_line((x, 20), (x, 140))
        for y in ys:
            page.draw_line((20, y), (620, y))
        data = [["Material name", "Unit", "Quantity", "Unit weight kg"],
                ["Pressure pipe PE100", "", "", ""],
                ["DN160 x 14.6", "m / m", "0.5", "6.67"]]
        for r, row in enumerate(data):
            for c, text in enumerate(row):
                page.insert_text((xs[c] + 4, ys[r] + 23), text, fontsize=9, fontname="helv")
        pdf.save(path)
    # The generated PDF uses Latin text so it does not rely on host fonts.
    from rfi_desktop.extraction import _unit
    assert _unit("m / м") == "м"
    assert _unit("pcs / шт.") == "шт"
    assert _unit("pcs / м") == ""
    result = extract_document(path)
    row = next(r for r in result.rows if "DN160" in r.material)
    assert "Pressure pipe" in row.material
    assert row.quantity_detected == "0.5"
    assert row.quantity_detected == "0.5"
    assert "6.67" in row.evidence[-1].text

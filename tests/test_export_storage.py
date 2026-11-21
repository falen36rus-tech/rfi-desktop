from __future__ import annotations

from copy import deepcopy
from datetime import datetime
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from openpyxl import load_workbook

from rfi_desktop.export import ExportBlockedError, export_project
from rfi_desktop.models import Candidate, DocumentRecord, Evidence, MaterialRow, PageRecord, Project
from rfi_desktop.storage import ProjectFormatError, load_project, save_project
from rfi_desktop.validation import parse_decimal, validate_project, validate_sources


def example_project() -> Project:
    evidence = Evidence("doc1", 2, (10.5, 20.0, 100.0, 45.0), "Труба 0,50 м", "text")
    document = DocumentRecord(id="doc1", path=r"C:\Исходники\001.pdf", name="001.pdf", sha256="a" * 64, page_count=2,
                              pages=[PageRecord(number=2, width=595, height=842, text=evidence.text, method="text", evidence=[evidence])], status="ready")
    row = MaterialRow(id="row1", document_id="doc1", section="FW", work_code="003.02", work_name="Укладка трубы",
                      material="Труба ПЭ100", diameter="160×14,6", coordinates_from="0010.0200", coordinates_to="0010.0300",
                      quantity_detected="0,50", quantity_design="3,20", quantity_rfi="0,50", unit="м", source_page=2, evidence=[evidence], reviewed=True)
    return Project(header={"rfi_number": "000079", "inspection_date": "29.10.2026"},
                   candidates=[Candidate("rfi_number", "000079", [evidence], needs_review=False, selected=True)],
                   documents=[document], rows=[row], header_reviewed=True)


class ExportStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def project(self):
        project = example_project()
        source = self.folder / "001.pdf"
        source.write_bytes(b"%PDF-1.4\noriginal source bytes\n")
        project.documents[0].path = str(source)
        project.documents[0].sha256 = hashlib.sha256(source.read_bytes()).hexdigest()
        return project

    def test_roundtrip_retains_evidence_selection_and_exact_raw_values(self):
        project = self.project()
        path = save_project(project, self.folder / "проект.json")
        restored = load_project(path)
        self.assertEqual(project, restored)
        self.assertIsInstance(restored.rows[0].evidence[0].bbox, tuple)
        self.assertEqual(restored.rows[0].quantity_rfi, "")
        self.assertEqual(restored.rows[0].quantity_detected, "0,50")
        self.assertTrue(restored.candidates[0].selected)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["version"], 1)

    def test_atomic_save_failure_keeps_existing_project(self):
        path = save_project(self.project(), self.folder / "project.json")
        original = path.read_bytes()
        changed = self.project()
        changed.header["rfi_number"] = "changed"
        with patch("rfi_desktop.storage.os.replace", side_effect=PermissionError("busy")):
            with self.assertRaises(PermissionError):
                save_project(changed, path)
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(list(self.folder.glob("*.tmp")), [])

    def test_unknown_version_does_not_silently_load(self):
        path = self.folder / "future.json"
        path.write_text('{"version": 99, "project": {}}', encoding="utf-8")
        with self.assertRaises(ProjectFormatError):
            load_project(path)

    def test_decimal_parse_keeps_precision_and_rejects_ambiguity(self):
        self.assertEqual(parse_decimal("0,10") + parse_decimal("0.20"), Decimal("0.30"))
        self.assertEqual(parse_decimal("0"), Decimal(0))
        self.assertIsNone(parse_decimal("  "))
        for value in ("1,234.5", "1 234", "12 м", "1-2", "NaN", "1e3", 0.1, True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_decimal(value)

    def test_final_export_keeps_identifiers_text_quantities_numeric_and_sources(self):
        project = self.project()
        path = export_project(project, self.folder / "final.xlsx", draft=False)
        book = load_workbook(path, data_only=False)
        try:
            self.assertEqual(book.sheetnames, ["RFI", "Состав работ"])
            sheet = book["Состав работ"]
            columns={cell.value:cell.column for cell in sheet[1]}
            self.assertNotIn("ID строки",columns)
            self.assertNotIn("Код работ",columns)
            self.assertNotIn("Объем по проекту",columns)
            self.assertNotIn("Объем по RFI",columns)
            self.assertEqual(sheet.cell(2,columns["Координаты начала"]).value,"0010.0200")
            amount=sheet.cell(2,columns["Количество из документа"])
            self.assertEqual(Decimal(str(amount.value)),Decimal("0.5"))
            self.assertEqual(amount.number_format,"0.00")
            self.assertEqual(project.rows[0].evidence[0].text,"Труба 0,50 м")
            self.assertEqual(project.rows[0].quantity_rfi, "")
        finally:
            book.close()

    def test_formula_payloads_stay_plain_text_in_all_export_sections(self):
        project = self.project()
        payload = '=HYPERLINK("https://invalid.example", "click")'
        project.header["comments"] = payload
        project.rows[0].material = payload
        project.rows[0].coordinates_from = "+0010.000"
        project.documents[0].name = "@SUM(A1:A2)"
        project.rows[0].evidence[0].text = payload
        path = export_project(project, self.folder / "plain.xlsx", draft=False)
        book = load_workbook(path, data_only=False)
        try:
            found = []
            for sheet in book:
                for row in sheet:
                    for cell in row:
                        self.assertNotEqual(cell.data_type, "f")
                        if cell.value == payload:
                            found.append(cell)
            self.assertGreaterEqual(len(found), 2)
            self.assertTrue(all(cell.data_type == "s" for cell in found))
        finally:
            book.close()

    def test_final_gates_review_and_draft_is_explicit(self):
        project = self.project()
        project.header_reviewed = False
        project.rows[0].reviewed = False
        project.candidates[0].needs_review = True
        with self.assertRaises(ExportBlockedError) as blocked:
            export_project(project, self.folder / "blocked.xlsx", draft=False)
        self.assertTrue({"header_unreviewed", "candidate_unreviewed"}.issubset({i.code for i in blocked.exception.issues}))
        self.assertNotIn('row_unreviewed',{i.code for i in blocked.exception.issues})
        self.assertFalse((self.folder / "blocked.xlsx").exists())
        book = load_workbook(export_project(project, self.folder / "draft.xlsx"))
        try:
            self.assertIn("ЧЕРНОВИК", book["RFI"]["B2"].value)
            for sheet in book:
                self.assertIn("ЧЕРНОВИК", sheet.oddHeader.center.text)
        finally:
            book.close()

    def test_conflict_requires_a_single_explicit_choice(self):
        project = self.project()
        project.candidates[0].selected = False
        alternative = deepcopy(project.candidates[0])
        alternative.value = "000080"
        project.candidates.append(alternative)
        self.assertIn("candidate_conflict", {i.code for i in validate_project(project, final=True)})
        project.candidates[0].selected = True
        self.assertFalse(any(i.blocking for i in validate_project(project, final=True)))
        project.header["rfi_number"] = "000080"
        self.assertIn("candidate_header_mismatch", {i.code for i in validate_project(project, final=True)})

    def test_source_range_status_dates_and_excel_precision_block_final(self):
        cases = [
            ("row_page_invalid", lambda p: setattr(p.rows[0], "source_page", 3)),
            ("row_document_missing", lambda p: setattr(p.rows[0], "document_id", "missing")),
            ("document_incomplete", lambda p: setattr(p.documents[0], "status", "cancelled")),
            ("invalid_date", lambda p: p.header.update(inspection_date="31.02.2026")),
            ("invalid_date", lambda p: p.header.update(inspection_date="2026-10-29")),
            ("excel_precision", lambda p: setattr(p.rows[0], "quantity_detected", "1234567890123456")),
            ("negative_quantity", lambda p: setattr(p.rows[0], "quantity_detected", "-0,5")),
        ]
        for code, change in cases:
            with self.subTest(code=code):
                project = self.project()
                change(project)
                self.assertIn(code, {i.code for i in validate_project(project, final=True)})
                with self.assertRaises(ExportBlockedError):
                    export_project(project, self.folder / "blocked.xlsx", draft=False)

    def test_partial_ocr_requires_reviewed_fields_without_document_button(self):
        project = self.project()
        project.documents[0].status = "partial"
        issues = validate_project(project, final=True)
        self.assertIn("document_partial", {i.code for i in issues if not i.blocking})
        self.assertFalse(any(i.blocking for i in issues))
        self.assertTrue(export_project(project, self.folder / "reviewed_partial.xlsx", draft=False).is_file())
        project.rows[0].reviewed = False
        self.assertTrue(export_project(project, self.folder / "automatic_rows.xlsx", draft=False).is_file())

    def test_changed_source_blocks_final_resets_review_and_preserves_old_export(self):
        project = self.project()
        target = export_project(project, self.folder / "final.xlsx", draft=False)
        old_export = target.read_bytes()
        Path(project.documents[0].path).write_bytes(b"%PDF-1.4\nchanged source bytes\n")
        with self.assertRaises(ExportBlockedError) as blocked:
            export_project(project, target, draft=False)
        self.assertIn("source_changed", {i.code for i in blocked.exception.issues})
        self.assertEqual(target.read_bytes(), old_export)
        self.assertFalse(project.header_reviewed)
        self.assertFalse(project.rows[0].reviewed)
        self.assertTrue(project.candidates[0].needs_review)

    def test_missing_source_project_can_load_and_export_draft(self):
        project = self.project()
        saved = save_project(project, self.folder / "project.json")
        Path(project.documents[0].path).unlink()
        restored = load_project(saved)
        self.assertFalse(restored.header_reviewed)
        self.assertFalse(restored.rows[0].reviewed)
        self.assertEqual(validate_sources(restored)[0].code, "source_missing")
        self.assertTrue(export_project(restored, self.folder / "draft.xlsx", draft=True).is_file())
        with self.assertRaises(ExportBlockedError):
            export_project(restored, self.folder / "final.xlsx", draft=False)

    def test_uri_source_rejected_without_network_access_and_date_issue_validated(self):
        project = self.project()
        project.documents[0].path = "https://example.invalid/source.pdf"
        issues = validate_sources(project)
        self.assertEqual(issues[0].code, "source_unavailable")
        project.header["issue_date"] = "30.02.2026"
        self.assertFalse(any(i.code == "invalid_date" and i.field == "issue_date" for i in validate_project(project)))

    def test_dates_export_as_native_excel_dates_with_invalid_draft_left_literal(self):
        project = self.project()
        project.header["issue_date"] = "28.10.2026"
        workbook = load_workbook(export_project(project, self.folder / "dates.xlsx", draft=False))
        try:
            header = {row[0].value: row[1] for row in workbook["RFI"].iter_rows(min_row=2)}
            self.assertEqual(header["Дата проверки"].value, datetime(2026, 10, 29))
            self.assertNotIn("Дата выпуска",header)
            self.assertEqual(header["Дата проверки"].data_type,"d")
        finally:
            workbook.close()
        project.header["inspection_date"] = "31.02.2026"
        workbook = load_workbook(export_project(project, self.folder / "invalid-draft.xlsx", draft=True))
        try:
            header = {row[0].value: row[1] for row in workbook["RFI"].iter_rows(min_row=2)}
            self.assertEqual(header["Дата проверки"].value, "31.02.2026")
            self.assertEqual(header["Дата проверки"].data_type, "s")
        finally:
            workbook.close()

    def test_malformed_project_types_are_rejected_before_ui_can_use_them(self):
        valid = self.project().to_dict()
        changes = [
            lambda d: d.update(header_reviewed="false"),
            lambda d: d["rows"][0].update(reviewed="false"),
            lambda d: d["candidates"][0].update(selected="true"),
            lambda d: d["candidates"][0].update(needs_review=0),
            lambda d: d["documents"][0].update(page_count=True),
            lambda d: d["documents"][0]["pages"][0].update(number=2.0),
            lambda d: d["rows"][0].update(source_page=True),
            lambda d: d["rows"][0]["evidence"][0].update(page="2"),
            lambda d: d["rows"][0]["evidence"][0].update(bbox=[1, 2, 3]),
            lambda d: d["rows"][0]["evidence"][0].update(bbox=[1, 2, "3", 4]),
            lambda d: d["rows"][0]["evidence"][0].update(bbox=[1, 2, True, 4]),
            lambda d: d["rows"][0]["evidence"][0].update(bbox=[1, 2, float("inf"), 4]),
            lambda d: d["documents"][0].update(warnings="unexpected string"),
            lambda d: d["rows"][0].update(material=["pipe"]),
            lambda d: d.update(documents={}),
            lambda d: d["documents"][0].update(pages=["not a page record"]),
            lambda d: d["rows"][0].update(evidence=None),
        ]
        for change in changes:
            payload = deepcopy(valid)
            change(payload)
            path = self.folder / "malformed.json"
            path.write_text(json.dumps({"version": 1, "project": payload}), encoding="utf-8")
            with self.subTest(payload=payload), self.assertRaises(ProjectFormatError):
                load_project(path)

    def test_old_schema_one_without_new_optional_fields_still_loads(self):
        project = self.project()
        payload = project.to_dict()
        payload["rows"][0].pop("quantity_detected")
        payload["rows"][0].update(quantity_rfi="0,50",quantity_design="3,20")
        page = payload["documents"][0]["pages"][0]
        page.pop("ocr_rotation")
        path = self.folder / "older-v1.json"
        path.write_text(json.dumps({"version": 1, "project": payload}), encoding="utf-8")
        restored = load_project(path)
        self.assertEqual(restored.rows[0].quantity_detected, "0,50")
        self.assertEqual(restored.documents[0].pages[0].ocr_rotation, 0)


if __name__ == "__main__":
    unittest.main()

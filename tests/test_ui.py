"""Headless UI checks of review state and asynchronous import lifecycle."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import fitz
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QPushButton, QToolBar

from rfi_desktop.models import Candidate, DocumentRecord, Evidence, MaterialRow, PageRecord, Project
from rfi_desktop.ui import MainWindow, ROW_COLUMNS


class ReviewUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.pdf_path = Path(self.temporary.name) / "source.pdf"
        with fitz.open() as pdf:
            page = pdf.new_page(width=400, height=300)
            page.insert_text((30, 60), "RFI-1001")
            pdf.save(self.pdf_path)
        self.doc = DocumentRecord(
            id="doc1", path=str(self.pdf_path), name="source.pdf", page_count=1,
            sha256=hashlib.sha256(self.pdf_path.read_bytes()).hexdigest(), status="ready",
        )
        self.window = None

    def tearDown(self):
        if self.window:
            if self.window._thread:
                self.window.cancel_extraction()
                self.wait_until(lambda: self.window._thread is None)
            self.window._dirty = False
            self.window.close()
            self.window.deleteLater()
            self.app.processEvents()
        self.temporary.cleanup()

    def window_for(self, project):
        self.window = MainWindow(project)
        self.window.show()
        self.app.processEvents()
        return self.window

    def wait_until(self, predicate, seconds=5):
        deadline = time.monotonic() + seconds
        while not predicate() and time.monotonic() < deadline:
            # Release the GIL to Python workers before pumping Qt events.
            time.sleep(0.01)
            self.app.processEvents()
        self.assertTrue(predicate(), "Background UI operation did not finish")

    def test_simplified_form_hides_service_controls_and_keeps_pdf_sources(self):
        bbox = (20, 30, 150, 90)
        row = MaterialRow(document_id="doc1", source_page=1, material="Pipe",
                          evidence=[Evidence(document_id="doc1", page=1, bbox=bbox)])
        window = self.window_for(Project(documents=[self.doc], rows=[row]))
        actions = [action.text() for toolbar in window.findChildren(QToolBar)
                   for action in toolbar.actions() if not action.isSeparator()]
        self.assertEqual(actions, ["Добавить PDF", "Экспорт Excel", "Память исправлений",'Анализ схем'])
        for widget in (window.confirm_document_button, window.relocate_button,
                       window.page_info, window.goto_source_button, window.source_text):
            self.assertFalse(widget.isVisible())
        buttons = [button.text() for button in window.findChildren(QPushButton) if button.isVisible()]
        self.assertNotIn("Количество → RFI", buttons)
        self.assertNotIn("Количество → РД", buttons)
        self.assertEqual(window.tabs.count(),1)
        self.assertEqual(window.tabs.tabText(0),'Реквизиты')
        self.assertFalse(window._legacy_rows.isVisible())
        self.assertNotIn('строк проверено',window.state_label.text())
        window.tabs.setCurrentIndex(1)
        window.rows_table.selectRow(0)
        window._row_selected()
        self.assertEqual(window._source_evidence[0].bbox, bbox)
        self.assertEqual(window.viewer.page_number, 1)

    def test_page_number_can_be_typed_without_spin_buttons_or_prefix(self):
        with fitz.open(self.pdf_path) as pdf:
            for _ in range(43):pdf.new_page(width=400,height=300)
            pdf.save(self.pdf_path.with_name('many.pdf'))
        self.doc.path=str(self.pdf_path.with_name('many.pdf'));self.doc.page_count=44
        window=self.window_for(Project(documents=[self.doc]))
        window._show_document(self.doc.id,1)
        self.assertEqual(window.page_label.text(),'Стр.')
        self.assertEqual(window.page_spin.prefix(),'')
        self.assertEqual(window.page_spin.buttonSymbols(),window.page_spin.ButtonSymbols.NoButtons)
        window.page_spin.setFocus();window.page_spin.selectAll()
        QTest.keyClicks(window.page_spin,'34')
        self.assertEqual(window.viewer.page_number,1)
        QTest.keyClick(window.page_spin,Qt.Key.Key_Return)
        self.assertEqual(window.viewer.page_number,34)

    def test_session_is_saved_and_restored_without_project_dialogs(self):
        from rfi_desktop.storage import load_project
        folder = Path(self.temporary.name)
        window = self.window_for(Project(documents=[self.doc], header={"rfi_number": "RFI-1001"}))
        window._dirty = True
        with patch("rfi_desktop.app_paths.user_data_path", return_value=folder), \
                patch.object(QFileDialog, "getSaveFileName", side_effect=AssertionError("Unexpected dialog")):
            self.assertTrue(window._can_replace_project())
            self.assertFalse(window._dirty)
            self.assertEqual(load_project(folder / "last_session.json").header["rfi_number"], "RFI-1001")
            window.project = Project()
            self.assertTrue(window.restore_last_session())
            self.wait_until(lambda: window._thread is None)
            self.assertEqual(window.project.header["rfi_number"], "RFI-1001")

    def test_nested_rfi_candidate_is_never_implicitly_selected(self):
        evidence = [Evidence(document_id="doc1", page=1, bbox=(20, 30, 150, 70), text="RFI-1001")]
        project = Project(documents=[self.doc], candidates=[
            Candidate(field="rfi_number", value="RFI-OLD", evidence=evidence),
            Candidate(field="rfi_number", value="RFI-1001", evidence=evidence),
        ])
        window = self.window_for(project)
        self.assertNotIn("rfi_number", project.header)
        self.assertFalse(any(c.selected for c in project.candidates))
        window.candidates_table.selectRow(1)
        window.accept_candidate()
        self.assertEqual(project.header["rfi_number"], "RFI-1001")
        self.assertEqual([c.selected for c in project.candidates], [False, True])
        self.assertFalse(any(c.needs_review for c in project.candidates))
        self.assertFalse(project.header_reviewed)
        window.header_review.setChecked(True)
        self.assertTrue(project.header_reviewed)
        index = next(i for i in range(window.header_table.rowCount()) if window.header_table.item(i, 0).data(Qt.ItemDataRole.UserRole) == "rfi_number")
        window.header_table.item(index, 1).setText("RFI-MANUAL")
        self.assertFalse(project.header_reviewed)
        self.assertEqual(project.header["rfi_number"], "RFI-MANUAL")

    def test_any_material_edit_invalidates_row_approval(self):
        row = MaterialRow(document_id="doc1", source_page=1, material="Pipe", reviewed=True)
        window = self.window_for(Project(documents=[self.doc], rows=[row]))
        col = next(i for i, (key, _) in enumerate(ROW_COLUMNS) if key == "material")
        window.rows_table.item(0, col).setText("Pipe corrected")
        self.assertFalse(row.reviewed)
        self.assertEqual(window.rows_table.item(0, 0).checkState(), Qt.CheckState.Unchecked)

    def test_dropping_pdf_on_document_list_starts_import(self):
        from PySide6.QtCore import QMimeData, QPoint, QPointF, QUrl
        from PySide6.QtGui import QDragEnterEvent, QDropEvent
        window = self.window_for(Project())
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(self.pdf_path)), QUrl('https://example.invalid/file.pdf'),
                      QUrl.fromLocalFile(str(Path(self.temporary.name) / 'missing.pdf'))])

        def fake_extract(path, **kwargs):
            from rfi_desktop.extraction import DocumentExtraction
            return DocumentExtraction(DocumentRecord(id=kwargs['document_id'],path=str(path), name='source.pdf', status='ready', page_count=1))

        with patch('rfi_desktop.extraction.extract_document', fake_extract):
            enter = QDragEnterEvent(QPoint(20, 20), Qt.DropAction.CopyAction, mime,
                                    Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
            self.app.sendEvent(window.documents_tree.viewport(), enter)
            self.assertTrue(enter.isAccepted())
            drop = QDropEvent(QPointF(20, 20), Qt.DropAction.CopyAction, mime,
                              Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
            self.app.sendEvent(window.documents_tree.viewport(), drop)
            self.assertTrue(drop.isAccepted())
            self.assertIsNotNone(window._thread)
            self.wait_until(lambda: window._thread is None)
        self.assertEqual([d.path for d in window.project.documents], [str(self.pdf_path.resolve())])

    def test_drop_rejects_non_pdf_and_busy_import(self):
        from PySide6.QtCore import QMimeData, QUrl
        window = self.window_for(Project())
        mime = QMimeData()
        text = Path(self.temporary.name) / 'file.txt'
        text.write_text('Not a PDF')
        mime.setUrls([QUrl.fromLocalFile(str(text)), QUrl('https://example.invalid/file.pdf')])
        self.assertEqual(window.documents_tree.pdf_paths(mime), [])
        mime.setUrls([QUrl.fromLocalFile(str(self.pdf_path))])
        window.documents_tree.import_enabled = False
        self.assertEqual(window.documents_tree.pdf_paths(mime), [])

    def test_accepted_work_name_fills_rows_and_excel_preserving_specific_names(self):
        from openpyxl import load_workbook
        from rfi_desktop.export import export_project
        name = "Сварочно-монтажные работы; Укладка трубопровода в траншею"
        candidate = Candidate(field="work_name", value=name,
                              evidence=[Evidence(document_id="doc1", page=1)])
        rows = [MaterialRow(material="Труба", reviewed=True),
                MaterialRow(material="Кольцо", work_name="Монтаж колец", reviewed=True)]
        project = Project(documents=[self.doc], candidates=[candidate], rows=rows)
        window = self.window_for(project)
        window.candidates_table.selectRow(0)
        window.accept_candidate()
        column = next(i for i, (key, _) in enumerate(ROW_COLUMNS) if key == "work_name")
        self.assertEqual(window.rows_table.item(0, column).text(), name)
        self.assertFalse(rows[0].reviewed)
        self.assertEqual(rows[1].work_name, "Монтаж колец")
        self.assertTrue(rows[1].reviewed)
        window.add_row()
        self.assertEqual(project.rows[-1].work_name, name)
        book = load_workbook(export_project(project, Path(self.temporary.name) / "works.xlsx"))
        try:
            sheet = book["Состав работ"]
            self.assertEqual([sheet.cell(i, 2).value for i in range(2, 5)],
                             [name, "Монтаж колец", name])
        finally:
            book.close()

    def test_work_name_changes_follow_header_until_row_is_edited_and_survive_reload(self):
        from rfi_desktop.storage import load_project, save_project
        rows = [MaterialRow(material="Труба", reviewed=True),
                MaterialRow(material="Кольцо")]
        project = Project(header={"work_name": "Монтаж трубопровода"}, rows=rows)
        window = self.window_for(project)
        self.assertEqual([r.work_name for r in rows], ["Монтаж трубопровода"] * 2)
        self.assertFalse(rows[0].reviewed)
        column = next(i for i, (key, _) in enumerate(ROW_COLUMNS) if key == "work_name")
        window.rows_table.item(1, column).setText("Монтаж кольца")
        index = next(i for i in range(window.header_table.rowCount())
                     if window.header_table.item(i, 0).data(Qt.ItemDataRole.UserRole) == "work_name")
        rows[0].reviewed = True
        window.header_table.item(index, 1).setText("Укладка трубопровода в траншею")
        self.assertEqual(rows[0].work_name, "Укладка трубопровода в траншею")
        self.assertFalse(rows[0].reviewed)
        self.assertEqual(rows[1].work_name, "Монтаж кольца")
        window.rows_table.item(1, column).setText("")
        restored = load_project(save_project(project, Path(self.temporary.name) / "names.json"))
        restored.header["work_name"] = "Испытания"
        self.assertTrue(restored.sync_work_names())
        self.assertEqual([r.work_name for r in restored.rows], ["Испытания", ""])
        self.assertEqual(restored.rows[1].work_name_origin, "manual")
        self.assertIn("Богдан Петрович", window.build_info.text())
        from rfi_desktop import __version__
        self.assertIn(__version__, window.build_info.text())
        self.assertTrue(window.build_info.isVisible())

    def test_quantity_edit_is_learned_only_after_confirmation(self):
        from rfi_desktop.learning import apply_memory
        row = MaterialRow(document_id="doc1", source_page=1, material="Pipe",unit="m", quantity_detected="13,44")
        apply_memory(self.doc,[],[row])
        window = self.window_for(Project(documents=[self.doc], rows=[row]))
        column=next(i for i,(field,_) in enumerate(ROW_COLUMNS) if field=="quantity_detected")
        window.rows_table.item(0,column).setText("13,45")
        self.assertEqual(window._memory.entries(),[])
        window.rows_table.item(0,0).setCheckState(Qt.CheckState.Checked)
        entries=window._memory.entries()
        self.assertEqual(len(entries),1)
        self.assertEqual(entries[0]["field"],"quantity_detected")
        self.assertEqual(entries[0]["replacement"],"13,45")

    def test_removed_fields_and_volume_columns_are_not_visible(self):
        from rfi_desktop.models import OMITTED_HEADER_FIELDS
        window=self.window_for(Project(header={field:"old" for field in OMITTED_HEADER_FIELDS}))
        self.assertFalse({field for field,_ in ROW_COLUMNS}.intersection({"id","work_code","quantity_design","quantity_rfi"}))
        displayed={window.header_table.item(i,0).data(Qt.ItemDataRole.UserRole) for i in range(window.header_table.rowCount())}
        self.assertFalse(displayed.intersection(OMITTED_HEADER_FIELDS))

    def test_pdf_render_rotation_and_evidence(self):
        window = self.window_for(Project(documents=[self.doc]))
        window._show_document("doc1", 1)
        window.viewer.set_evidence([(20, 30, 150, 70)])
        self.assertEqual(window.viewer.page_count, 1)
        self.assertEqual(len(window.viewer.scene().items()), 2)
        before = window.viewer.sceneRect()
        window.viewer.rotate()
        after = window.viewer.sceneRect()
        self.assertGreater(before.width(), before.height())
        self.assertLess(after.width(), after.height())

    def test_wheel_zoom_steps_and_limits_sync_with_percentage_selector(self):
        from PySide6.QtCore import QPoint,QPointF
        from PySide6.QtGui import QWheelEvent
        window=self.window_for(Project(documents=[self.doc]))
        window._show_document("doc1",1)
        def wheel(delta):
            event=QWheelEvent(QPointF(100,100),QPointF(100,100),QPoint(),QPoint(0,delta),
                              Qt.MouseButton.NoButton,Qt.KeyboardModifier.NoModifier,Qt.ScrollPhase.NoScrollPhase,False)
            self.app.sendEvent(window.viewer.viewport(),event)
        wheel(120)
        self.assertEqual(window.zoom.currentText(),"110%")
        wheel(-120)
        self.assertEqual(window.zoom.currentText(),"100%")
        wheel(-120)
        self.assertEqual(window.viewer._zoom,1.0)
        wheel(120*100)
        self.assertEqual(window.zoom.currentText(),"400%")
        wheel(120)
        self.assertEqual(window.viewer._zoom,4.0)
        window.viewer.set_zoom(100)
        wheel(60)
        self.assertEqual(window.viewer._zoom,1.0)
        wheel(60)
        self.assertEqual(window.viewer._zoom,1.1)

    def test_rotation_is_per_page_and_survives_project_roundtrip(self):
        from rfi_desktop.storage import save_project,load_project
        with fitz.open(self.pdf_path) as original:
            pdf=fitz.open()
            pdf.insert_pdf(original)
            pdf.new_page(width=400,height=300)
            target=Path(self.temporary.name)/"two.pdf"
            pdf.save(target);pdf.close()
        self.doc.path=str(target)
        self.doc.page_count=2
        self.doc.sha256=hashlib.sha256(target.read_bytes()).hexdigest()
        window=self.window_for(Project(documents=[self.doc]))
        window._show_document("doc1",1)
        window.viewer.rotate()
        self.assertEqual(self.doc.view_rotations,{"1":90})
        window.viewer.set_page(2)
        self.assertEqual(window.viewer._rotation,0)
        window.viewer.rotate()
        window.viewer.rotate()
        self.assertEqual(self.doc.view_rotations,{"1":90,"2":180})
        window.viewer.set_page(1)
        self.assertEqual(window.viewer._rotation,90)
        project_file=Path(self.temporary.name)/"view.json"
        save_project(window.project,project_file)
        restored=load_project(project_file)
        self.assertEqual(restored.documents[0].view_rotations,{"1":90,"2":180})
        self.assertEqual(hashlib.sha256(target.read_bytes()).hexdigest(),self.doc.sha256)

    def test_import_cancel_runs_in_worker_and_keeps_partial_results(self):
        window = self.window_for(Project())

        import threading
        started=threading.Event()
        def fake_extract(path, *, cancel_event, progress, force_ocr,document_id,ocr):
            from rfi_desktop.extraction import DocumentExtraction
            started.set()
            progress(0, 1, "test page")
            deadline = time.monotonic() + 3
            while not cancel_event.is_set() and time.monotonic() < deadline:
                time.sleep(0.01)
            doc = DocumentRecord(id=document_id, path=str(path), name="source.pdf", page_count=1, status="cancelled", cancelled=True)
            return DocumentExtraction(doc,candidates=[Candidate('rfi_number','PARTIAL-RFI',[Evidence(document_id,1)])],cancelled=True)

        with patch("rfi_desktop.extraction.extract_document", fake_extract):
            window.import_paths([str(self.pdf_path)])
            self.assertIsNotNone(window._thread)
            self.assertTrue(window.cancel_button.isEnabled())
            self.assertFalse(window.save_action.isEnabled())
            self.wait_until(started.is_set)
            window.cancel_extraction()
            self.wait_until(lambda: window._thread is None)
        self.assertEqual(len(window.project.documents), 1)
        self.assertEqual(window.project.documents[0].status, "cancelled")
        self.assertEqual(window.project.candidates[0].value,'PARTIAL-RFI')
        self.assertFalse(window.save_action.isVisible())

    def test_open_project_verifies_source_hash_without_blocking_ui(self):
        from rfi_desktop.storage import save_project
        original = Project(
            header={"rfi_number": "RFI-1001"}, header_reviewed=True,
            documents=[self.doc],
            candidates=[Candidate(field="rfi_number", value="RFI-1001", needs_review=False, evidence=[Evidence(document_id="doc1", page=1)])],
            rows=[MaterialRow(document_id="doc1", source_page=1, material="Pipe", unit="m", quantity_rfi="1", reviewed=True)],
        )
        path = Path(self.temporary.name) / "project.json"
        save_project(original, path)
        with self.pdf_path.open("ab") as stream:
            stream.write(b"\n% changed after save\n")
        window = self.window_for(Project())
        self.assertTrue(window.load_project_path(path))
        self.assertIsNotNone(window._thread)
        self.wait_until(lambda: window._thread is None)
        self.assertFalse(window.project.header_reviewed)
        self.assertFalse(window.project.rows[0].reviewed)
        self.assertTrue(window.project.candidates[0].needs_review)
        self.assertTrue(any(issue.code == "source_changed" for issue in window._source_issues))

    def test_source_page_edit_replaces_stale_evidence(self):
        row = MaterialRow(document_id="doc1", source_page=1, material="Pipe", reviewed=True,
                          evidence=[Evidence(document_id="doc1", page=1, bbox=(20, 20, 80, 80), text="old")])
        self.doc.page_count = 2
        window = self.window_for(Project(documents=[self.doc], rows=[row]))
        column = next(i for i, (key, _) in enumerate(ROW_COLUMNS) if key == "source_page")
        window.rows_table.item(0, column).setText("2")
        self.assertFalse(row.reviewed)
        self.assertEqual(row.evidence[0].page, 2)
        self.assertIsNone(row.evidence[0].bbox)
        window._row_document_changed(row, "")
        self.assertIsNone(row.source_page)
        self.assertEqual(row.evidence, [])

    def test_relocating_changed_bytes_requires_explicit_reset(self):
        evidence = Evidence(document_id="doc1", page=1, bbox=(20, 20, 80, 80), text="old")
        row = MaterialRow(document_id="doc1", source_page=1, material="Pipe", reviewed=True, evidence=[evidence])
        candidate = Candidate(field="rfi_number", value="RFI-1001", needs_review=False, evidence=[Evidence(document_id="doc1", page=1, bbox=(20, 20, 80, 80))])
        window = self.window_for(Project(documents=[self.doc], rows=[row], candidates=[candidate], header_reviewed=True))
        new_pdf = Path(self.temporary.name) / "replacement.pdf"
        with fitz.open() as pdf:
            pdf.new_page(width=300, height=400)
            pdf.save(new_pdf)
        info = {"path": str(new_pdf), "sha256": hashlib.sha256(new_pdf.read_bytes()).hexdigest(), "page_count": 1}
        self.assertFalse(window._apply_relocation("doc1", info))
        self.assertTrue(row.reviewed)
        self.assertTrue(window._apply_relocation("doc1", info, allow_changed=True))
        self.assertFalse(row.reviewed)
        self.assertFalse(window.project.header_reviewed)
        self.assertTrue(candidate.needs_review)
        self.assertIsNone(row.evidence[0].bbox)
        self.assertEqual(self.doc.status, "partial")

    def test_removing_supporting_source_invalidates_row_review(self):
        other = DocumentRecord(id="doc2", path=str(self.pdf_path), name="support.pdf", page_count=1, status="ready")
        row = MaterialRow(document_id="doc1", source_page=1, reviewed=True,
                          evidence=[Evidence(document_id="doc2", page=1)])
        window = self.window_for(Project(documents=[self.doc, other], rows=[row]))
        window.documents_tree.setCurrentItem(window.documents_tree.topLevelItem(1))
        with patch("rfi_desktop.ui.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            window.remove_document()
        self.assertFalse(row.reviewed)
        self.assertEqual(row.document_id, "doc1")

    def test_remove_document_clears_all_candidates_values_and_old_export_rows(self):
        evidence=Evidence('doc1',1,(20,20,140,60),'OLD-RFI-12345','ocr')
        project=Project(documents=[self.doc],header={'rfi_number':'OLD-RFI-12345','material':'Ручной материал'},
            header_originals={'material':'старое OCR'},header_reviewed=True,
            candidates=[Candidate('rfi_number','OLD-RFI-12345',[evidence],False,selected=True),
                        Candidate('material','Ручной материал',[],False,selected=True)],
            rows=[MaterialRow(document_id='doc1',material='Old pipe',source_page=1),
                  MaterialRow(document_id='',material='Old orphan')])
        window=self.window_for(project)
        window._show_document('doc1',1)
        window._display_evidence([evidence])
        window._active_candidate_index=0
        window._selection_bbox=(20,20,140,60)
        with patch('rfi_desktop.ui.QMessageBox.question',return_value=QMessageBox.StandardButton.Yes):
            window.remove_document()
        self.assertEqual(project.documents,[])
        self.assertEqual(project.candidates,[])
        self.assertEqual(project.header,{})
        self.assertEqual(project.header_originals,{})
        self.assertEqual(project.rows,[])
        self.assertFalse(project.header_reviewed)
        self.assertEqual(window.candidates_table.rowCount(),0)
        self.assertTrue(all(not window.header_table.item(i,1).text() for i in range(window.header_table.rowCount())))
        self.assertEqual(window._source_evidence,[])
        self.assertIsNone(window._active_candidate_index)
        self.assertIsNone(window._selection_bbox)
        self.assertFalse(window.attach_button.isEnabled())
        self.assertEqual(window.viewer.page_count,0)
        self.assertTrue(self.pdf_path.exists())
        incoming=Project(documents=[DocumentRecord(id='new',path=str(self.pdf_path),status='ready',page_count=1)],
                         candidates=[Candidate('rfi_number','NEW-RFI-54321',[Evidence('new',1)])])
        window._extraction_done(incoming)
        self.assertEqual([c.value for c in project.candidates],['NEW-RFI-54321'])
        self.assertEqual(project.header,{})

    def test_removing_one_pdf_keeps_other_document_data_after_reload(self):
        from rfi_desktop.storage import save_project,load_project
        from rfi_desktop.supplied_fields import add_missing_supplied_candidates
        other=DocumentRecord(id='doc2',path=str(self.pdf_path),name='remaining.pdf',sha256=self.doc.sha256,page_count=1,status='ready',
            pages=[PageRecord(number=1,width=600,height=800,method='ocr',evidence=[
                Evidence('doc2',1,(10,30,180,40),'Supplied material, tag No.','ocr'),
                Evidence('doc2',1,(210,30,580,40),'31A+1.2-42B+3.4;31A+5.6-42B+7.8','ocr'),
                Evidence('doc2',1,(210,60,580,70),'Труба ПЭ100 SDR11 160х14,6','ocr')])])
        project=Project(documents=[self.doc,other],candidates=[Candidate('rfi_number','OTHER-RFI-99999',[Evidence('doc2',1)])],
                        rows=[MaterialRow(document_id='doc1',material='Remove'),MaterialRow(document_id='doc2',material='Keep')])
        window=self.window_for(project)
        window._current_document_id='doc1'
        with patch('rfi_desktop.ui.QMessageBox.question',return_value=QMessageBox.StandardButton.Yes):
            window.remove_document()
        self.assertEqual([d.id for d in project.documents],['doc2'])
        self.assertIn('OTHER-RFI-99999',[c.value for c in project.candidates])
        self.assertEqual([r.material for r in project.rows],['Keep'])
        restored=load_project(save_project(project,Path(self.temporary.name)/'reset.json'))
        self.assertFalse(add_missing_supplied_candidates(restored))
        self.assertIn('OTHER-RFI-99999',[c.value for c in restored.candidates])
        self.assertEqual(restored.header,{})

    def test_cancel_document_removal_preserves_working_values(self):
        project=Project(documents=[self.doc],header={'rfi_number':'KEEP-RFI-12345'},
                        candidates=[Candidate('rfi_number','KEEP-RFI-12345',[Evidence('doc1',1)])])
        window=self.window_for(project);window._current_document_id='doc1'
        before=project.to_dict()
        with patch('rfi_desktop.ui.QMessageBox.question',return_value=QMessageBox.StandardButton.No):
            window.remove_document()
        self.assertEqual(project.to_dict(),before)

    def _check_new_file_preserves_old_results(self,mode):
        from rfi_desktop.extraction import DocumentExtraction
        new_pdf=Path(self.temporary.name)/'new.pdf';new_pdf.write_bytes(self.pdf_path.read_bytes())
        project=Project(documents=[self.doc],header={'rfi_number':'OLD-RFI-10001','material':'Old material'},
            header_reviewed=True,candidates=[Candidate('rfi_number','OLD-RFI-10001',[Evidence('doc1',1)],False,selected=True)])
        window=self.window_for(project);window._show_document('doc1',1)
        def fake(path,**kwargs):
            key=kwargs['document_id']
            return DocumentExtraction(DocumentRecord(id=key,path=str(path),name='new.pdf',status='ready',page_count=1),
                [Candidate('rfi_number','NEW-RFI-20002',[Evidence(key,1)])])
        with patch('rfi_desktop.extraction.extract_document',fake):
            if mode=='button':
                with patch.object(QFileDialog,'getOpenFileNames',return_value=([str(new_pdf)],'')):window.add_pdfs()
            else:
                window.documents_tree.pdfs_dropped.emit([str(new_pdf)])
            self.assertEqual(project.header['rfi_number'],'OLD-RFI-10001')
            self.assertTrue(project.header_reviewed)
            self.wait_until(lambda:window._thread is None)
        self.assertEqual(len(project.documents),2)
        self.assertEqual(project.header['rfi_number'],'OLD-RFI-10001')
        self.assertTrue(project.header_reviewed)
        fresh=next(d for d in project.documents if d.id!='doc1')
        window._show_document(fresh.id,1)
        self.assertEqual(project.header,{})
        self.assertEqual([c.value for c in project.candidates],['NEW-RFI-20002'])
        window._show_document('doc1',1)
        self.assertEqual(project.header['material'],'Old material')
        self.assertTrue(project.header_reviewed)

    def test_add_pdf_button_preserves_existing_document_values(self):
        self._check_new_file_preserves_old_results('button')

    def test_accepting_second_material_keeps_first_material_and_its_own_coordinates(self):
        project=Project(documents=[self.doc],candidates=[
            Candidate('material','Труба D110x10',[Evidence('doc1',1)]),
            Candidate('coordinates_from','31А+1,25 — 42Б+2,50',[Evidence('doc1',1)]),
            Candidate('material__2','Труба D225x20',[Evidence('doc1',1)]),
            Candidate('coordinates_from__2','51А+5,10 — 62Б+6,20',[Evidence('doc1',1)]),
            Candidate('quantity_design__2','20',[Evidence('doc1',1)]),
            Candidate('quantity_rfi__2','18',[Evidence('doc1',1)])])
        window=self.window_for(project)
        labels={window.header_table.item(i,0).data(Qt.ItemDataRole.UserRole):window.header_table.item(i,0).text()
                for i in range(window.header_table.rowCount())}
        self.assertEqual(labels['material'],'Материал 1')
        self.assertEqual(labels['material__2'],'Материал 2')
        self.assertEqual(labels['quantity_design__2'],'Объем по РД 2')
        for index in range(len(project.candidates)):
            window.candidates_table.selectRow(index);window.accept_candidate()
        self.assertEqual(project.header['material'],'Труба D110x10')
        self.assertEqual(project.header['material__2'],'Труба D225x20')
        self.assertEqual(project.header['coordinates_from'],'31А+1,25 — 42Б+2,50')
        self.assertEqual(project.header['coordinates_from__2'],'51А+5,10 — 62Б+6,20')
        self.assertEqual(project.header['quantity_design__2'],'20')
        self.assertEqual(project.header['quantity_rfi__2'],'18')
        self.assertTrue(all(c.selected for c in project.candidates))
        self.assertEqual(window.tabs.count(),1)
        window._current_document_id='doc1'
        with patch('rfi_desktop.ui.QMessageBox.question',return_value=QMessageBox.StandardButton.Yes):window.remove_document()
        self.assertNotIn('material__2',{window.header_table.item(i,0).data(Qt.ItemDataRole.UserRole)
                                     for i in range(window.header_table.rowCount())})
        self.assertEqual(project.header,{})

    def test_pdf_drop_preserves_existing_document_values(self):
        self._check_new_file_preserves_old_results('drop')

    def test_new_batch_can_include_multiple_pdfs_and_cancel_keeps_old_values(self):
        second=Path(self.temporary.name)/'second.pdf';second.write_bytes(self.pdf_path.read_bytes())
        project=Project(documents=[self.doc],header={'rfi_number':'OLD'})
        window=self.window_for(project)
        before=project.to_dict()
        with patch.object(QFileDialog,'getOpenFileNames',return_value=([],'')):
            window.add_pdfs()
        self.assertEqual(project.to_dict(),before)
        with patch.object(window,'_launch_extraction') as launch:
            window.import_paths([str(self.pdf_path),str(second),str(second)])
        self.assertEqual([d.path for d in project.documents],[str(self.pdf_path),str(second)])
        self.assertEqual(project.header,{'rfi_number':'OLD'})
        launch.assert_called_once_with([str(second)],force_ocr=False)

    def test_search_highlights_saved_ocr_evidence_when_pdf_has_no_match(self):
        page = PageRecord(number=1, text="Pipe OCR 13,44", method="ocr", warnings=["Check scan"],
                          evidence=[Evidence(document_id="doc1", page=1, bbox=(30, 100, 150, 130), text="Pipe OCR 13,44", method="ocr")])
        self.doc.pages = [page]
        window = self.window_for(Project(documents=[self.doc]))
        window._show_document("doc1", 1)
        self.assertTrue(window.highlight_page_search("OCR 13,44", page))
        self.assertEqual(len(window.viewer.scene().items()), 2)
        self.assertIn("Pipe OCR 13,44", window.page_text_content())
        self.assertIn("Check scan", window.page_text_content())

    def test_forced_ocr_replaces_auto_records_without_duplicate_document_id(self):
        from rfi_desktop.extraction import DocumentExtraction
        self.doc.view_rotations = {"1":90}
        auto_evidence = [Evidence(document_id="doc1", page=1, text="old OCR", method="pdf-text")]
        manual_evidence = [Evidence(document_id="doc1", page=1, text="manual source", method="manual")]
        auto_row = MaterialRow(document_id="doc1", source_page=1, material="Old automatic", evidence=auto_evidence, reviewed=True)
        manual_row = MaterialRow(document_id="doc1", source_page=1, material="Manual", evidence=manual_evidence, reviewed=True)
        project = Project(documents=[self.doc], header={"rfi_number": "OLD"}, header_reviewed=True,
                          rows=[auto_row, manual_row], candidates=[Candidate(field="rfi_number", value="OLD", selected=True, needs_review=False, evidence=auto_evidence)])
        window = self.window_for(project)
        seen = {}

        def fake_extract(path, *, document_id, cancel_event, progress, force_ocr):
            seen.update(force_ocr=force_ocr, document_id=document_id)
            document = DocumentRecord(id=document_id, path=path, name="source.pdf", page_count=1, status="ready", sha256=self.doc.sha256)
            new_evidence = [Evidence(document_id=document_id, page=1, text="new OCR", method="ocr")]
            return DocumentExtraction(document=document,
                                      candidates=[Candidate(field="rfi_number", value="NEW", evidence=new_evidence)],
                                      rows=[MaterialRow(document_id=document_id, source_page=1, material="New automatic", evidence=new_evidence)])

        with patch("rfi_desktop.extraction.extract_document", fake_extract):
            self.assertTrue(window.start_reprocess("doc1"))
            self.wait_until(lambda: window._thread is None)
        self.assertEqual(seen, {"force_ocr": True, "document_id": "doc1"})
        self.assertEqual([doc.id for doc in project.documents], ["doc1"])
        self.assertEqual(project.documents[0].view_rotations,{"1":90})
        self.assertEqual({row.material for row in project.rows}, {"Manual", "New automatic"})
        self.assertFalse(manual_row.reviewed)
        self.assertNotIn("rfi_number", project.header)
        self.assertEqual([c.value for c in project.candidates], ["NEW"])
        self.assertFalse(project.header_reviewed)

    def test_coordinate_choice_preserves_primary_row_source(self):
        row = MaterialRow(document_id="doc1", source_page=1, material="Pipe", reviewed=True)
        window = self.window_for(Project(documents=[self.doc], rows=[row]))
        start = SimpleNamespace(value="13А+92,30-11Б+03,20", evidence=[Evidence(document_id="doc1", page=1, bbox=(10, 10, 80, 30), method="ocr")])
        end = SimpleNamespace(value="13А+92,30-10Б+89,76", evidence=[Evidence(document_id="doc1", page=1, bbox=(10, 40, 80, 60), method="ocr")])
        window.apply_coordinate_points(0, start, end)
        self.assertEqual(row.coordinates_from, start.value)
        self.assertEqual(row.coordinates_to, end.value)
        self.assertEqual((row.document_id, row.source_page), ("doc1", 1))
        self.assertEqual(len(row.evidence), 2)
        self.assertFalse(row.reviewed)


if __name__ == "__main__":
    unittest.main()

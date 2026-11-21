import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from unittest.mock import patch
import fitz
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QMessageBox
from rfi_desktop.models import Project,DocumentRecord,Candidate,Evidence
from rfi_desktop.ui import MainWindow
from rfi_desktop import workspace

def test_batch_selection_remove_once_preserves_other_pdf_and_sources(tmp_path):
 app=QApplication.instance() or QApplication([])
 docs=[]
 for n in range(3):
  path=tmp_path/f'{n}.pdf'
  with fitz.open() as pdf:pdf.new_page();pdf.save(path)
  docs.append(DocumentRecord(id=str(n),path=str(path),name=path.name,page_count=1,status='ready'))
 p=Project(documents=docs);workspace.initialize(p)
 for d in docs:
  workspace.activate(p,d.id);p.header={'rfi_number':'RFI-'+d.id};p.header_reviewed=True
  p.candidates=[Candidate('rfi_number','RFI-'+d.id,[Evidence(d.id,1)],False,selected=True)]
 workspace.activate(p,'2')
 w=MainWindow(p);w.show();app.processEvents()
 try:
  w._show_document('2',1)
  tree=w.documents_tree;tree.clearSelection()
  QTest.mouseClick(tree.viewport(),Qt.MouseButton.LeftButton,pos=tree.visualItemRect(tree.topLevelItem(0)).center())
  QTest.mouseClick(tree.viewport(),Qt.MouseButton.LeftButton,Qt.KeyboardModifier.ShiftModifier,pos=tree.visualItemRect(tree.topLevelItem(1)).center())
  assert len(tree.selectedItems())==2
  for expected in [3,2]:
   QTest.mouseClick(tree.viewport(),Qt.MouseButton.LeftButton,Qt.KeyboardModifier.ControlModifier,pos=tree.visualItemRect(tree.topLevelItem(2)).center())
   assert len(tree.selectedItems())==expected
  w._refresh_document_tree()
  assert len(tree.selectedItems())==2
  with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes) as question:w.remove_document()
  assert question.call_count==1
  assert [d.id for d in p.documents]==['2']
  assert p.header['rfi_number']=='RFI-2' and p.header_reviewed
  assert set(p.document_states)=={'2'}
  assert all(__import__('pathlib').Path(d.path).exists() for d in docs)
  tree.setFocus();QTest.keyClick(tree,Qt.Key.Key_A,Qt.KeyboardModifier.ControlModifier)
  assert tree.selectedItems()
  with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.No):QTest.keyClick(tree,Qt.Key.Key_Delete)
  assert len(p.documents)==1
  with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes):QTest.keyClick(tree,Qt.Key.Key_Delete)
  assert not p.documents and not p.candidates and not p.header
 finally:
  w._dirty=False;w.close();w.deleteLater();app.processEvents()

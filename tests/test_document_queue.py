import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import hashlib,threading,time
import fitz
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QLineEdit
from rfi_desktop.models import Project,DocumentRecord,Candidate,Evidence
from rfi_desktop.ui import MainWindow
from rfi_desktop.extraction import DocumentExtraction


def test_queue_releases_each_pdf_and_keeps_edits_while_next_pdf_is_processing(tmp_path,monkeypatch):
    app=QApplication.instance() or QApplication([])
    files=[]
    for name in ['old','first','second','queued']:
        path=tmp_path/(name+'.pdf')
        with fitz.open() as pdf:
            page=pdf.new_page();page.insert_text((30,50),name);pdf.save(path)
        files.append(path)
    old=DocumentRecord(id='old',path=str(files[0]),name='old.pdf',status='ready',page_count=1)
    p=Project(documents=[old],header={'rfi_number':'RFI-OLD'},header_reviewed=True,
        candidates=[Candidate('rfi_number','RFI-OLD',[Evidence('old',1)],False,selected=True)])
    started=threading.Event();release=threading.Event();seen=[]
    def fake(path,**kwargs):
        seen.append(str(path));key=kwargs['document_id']
        if str(path)==str(files[2]):
            started.set()
            while not release.wait(.01):
                if kwargs['cancel_event'].is_set():break
        return DocumentExtraction(DocumentRecord(id=key,path=str(path),name=path.name if hasattr(path,'name') else os.path.basename(path),
            sha256=hashlib.sha256(open(path,'rb').read()).hexdigest(),page_count=1,status='ready'),
            [Candidate('rfi_number','RFI-'+os.path.basename(path),[Evidence(key,1)])])
    monkeypatch.setattr('rfi_desktop.extraction.extract_document',fake)
    window=MainWindow(p);window.show();window._show_document('old',1);app.processEvents()
    def wait(predicate):
        deadline=time.monotonic()+8
        while not predicate() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
        assert predicate()
    try:
        window.import_paths([str(files[1]),str(files[2])])
        wait(lambda:started.is_set() and any(d.path==str(files[1]) and d.status=='ready' for d in p.documents))
        assert p.header_reviewed and p.header['rfi_number']=='RFI-OLD'
        first=next(d for d in p.documents if d.path==str(files[1]))
        window._show_document(first.id,1)
        assert window.tabs.isEnabled() and window.export_action.isEnabled()
        window.candidates_table.selectRow(0);window.accept_candidate()
        window.header_review.setChecked(True);assert p.header_reviewed
        window.import_paths([str(files[3])]);assert len(window._import_queue)==1
        row=next(i for i in range(window.header_table.rowCount()) if window.header_table.item(i,0).data(Qt.ItemDataRole.UserRole)=='rfi_number')
        window.header_table.setCurrentCell(row,1);window.header_table.editItem(window.header_table.item(row,1))
        editor=window.header_table.findChild(QLineEdit);assert editor is not None
        editor.setText('RFI-USER-EDIT')
        release.set();wait(lambda:window._thread is None)
        assert editor.text()=='RFI-USER-EDIT'
        QTest.keyClick(editor,Qt.Key.Key_Return);app.processEvents()
        assert p.header['rfi_number']=='RFI-USER-EDIT'
        window._show_document('old',1);assert p.header_reviewed and p.header['rfi_number']=='RFI-OLD'
        window._show_document(first.id,1);assert p.header['rfi_number']=='RFI-USER-EDIT'
        assert seen==[str(path) for path in files[1:]]
        roots=[window.documents_tree.topLevelItem(i) for i in range(window.documents_tree.topLevelItemCount())]
        roots[0].setExpanded(True);roots[1].setExpanded(True)
        assert roots[1].isExpanded() and not roots[0].isExpanded()
    finally:
        release.set()
        if window._thread is not None:window.cancel_extraction();wait(lambda:window._thread is None)
        window._dirty=False;window.close();window.deleteLater();app.processEvents()

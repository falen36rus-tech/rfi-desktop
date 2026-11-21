import hashlib
import pytest
from openpyxl import load_workbook
from rfi_desktop.models import Project,DocumentRecord,Candidate,Evidence,PageRecord
from rfi_desktop import workspace
from rfi_desktop.storage import save_project,load_project
from rfi_desktop.export import export_project
from rfi_desktop.rfi_lengths import prefer_scheme_lengths


def test_per_document_decisions_survive_switch_save_and_export(tmp_path):
    docs=[]
    for name in ['a','b']:
        path=tmp_path/(name+'.pdf');path.write_bytes(b'%PDF-1.4 '+name.encode())
        docs.append(DocumentRecord(id=name,path=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    p=Project(documents=docs,candidates=[Candidate('rfi_number','RFI-A',[Evidence('a',1)],False,selected=True),
        Candidate('rfi_number','RFI-B',[Evidence('b',1)])],header={'rfi_number':'RFI-A'},header_reviewed=True)
    workspace.initialize(p)
    assert p.header=={'rfi_number':'RFI-A'}
    workspace.activate(p,'b');assert p.header=={}
    p.header['rfi_number']='RFI-B';p.header_reviewed=True;p.candidates[0].selected=True;p.candidates[0].needs_review=False
    workspace.activate(p,'a');assert p.header_reviewed and p.header['rfi_number']=='RFI-A'
    restored=load_project(save_project(p,tmp_path/'workspace.json'))
    workspace.initialize(restored);workspace.activate(restored,'b')
    assert restored.header_reviewed and restored.header['rfi_number']=='RFI-B'
    book=load_workbook(export_project(restored,tmp_path/'b.xlsx'))
    assert dict(book['RFI'].values)['Номер RFI']=='RFI-B';book.close()
    workspace.activate(restored,'a');assert restored.header['rfi_number']=='RFI-A'


def test_named_lengths_on_scheme_are_rfi_not_design_and_do_not_change_other_materials():
    page=PageRecord(number=4,width=800,height=600,kind='diagram',method='ocr',evidence=[
        Evidence('a',4,(440,100,700,112),'Длина трубы = 27.375 м'),
        Evidence('a',4,(440,120,700,132),'Длина футляра = 19.625 м')])
    doc=DocumentRecord(id='a',pages=[page])
    cs=[Candidate('material','Труба D110x10',[Evidence('a',1)]),
        Candidate('material__2','Футляр D355x12',[Evidence('a',1)]),
        Candidate('material__3','Манжета 110/355',[Evidence('a',1)]),
        Candidate('quantity_rfi','10'),Candidate('quantity_rfi__2','11'),
        Candidate('quantity_design','30'),Candidate('quantity_design__2','22')]
    result=prefer_scheme_lengths([doc],cs)
    assert [c.value for c in result if c.field=='quantity_rfi']==['27,375']
    assert [c.value for c in result if c.field=='quantity_rfi__2']==['19,625']
    assert [c.value for c in result if c.field=='quantity_design']==['30']
    assert [c.value for c in result if c.field=='quantity_design__2']==['22']
    assert not any(c.field=='quantity_rfi__3' for c in result)


def test_unspecified_length_is_not_assigned_to_two_different_pipe_models():
    doc=DocumentRecord(id='a',pages=[PageRecord(number=1,kind='diagram',evidence=[
        Evidence('a',1,(20,20,250,35),'Длина трубы = 14.125 м')])])
    cs=[Candidate('material','Труба D110x10',[Evidence('a',1)]),
        Candidate('material__2','Труба D225x20',[Evidence('a',1)])]
    assert not any(c.field.startswith('quantity_rfi') for c in prefer_scheme_lengths([doc],cs))


def test_missing_inactive_source_invalidates_only_its_own_review(tmp_path):
    from rfi_desktop.validation import validate_sources
    docs=[]
    for name in ['a','b']:
        path=tmp_path/(name+'.pdf');path.write_bytes(b'%PDF '+name.encode())
        docs.append(DocumentRecord(id=name,path=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    p=Project(documents=docs);workspace.initialize(p)
    for doc in docs:
        workspace.activate(p,doc.id);p.header_reviewed=True
        p.candidates=[Candidate('rfi_number',doc.id,[Evidence(doc.id,1)],False,selected=True)]
    workspace.activate(p,'a');PathB=tmp_path/'b.pdf';PathB.unlink()
    restored=load_project(save_project(p,tmp_path/'session.json'))
    assert restored.active_document_id=='a' and restored.header_reviewed
    assert not restored.document_states['b'].header_reviewed
    assert restored.document_states['b'].candidates[0].needs_review
    validate_sources(restored)
    assert restored.header_reviewed and restored.document_states['a'].header_reviewed


def test_unselected_workspace_export_never_combines_documents(tmp_path):
    from rfi_desktop.models import DocumentState
    p=Project(documents=[DocumentRecord(id='a'),DocumentRecord(id='b')],
        document_states={'a':DocumentState(header={'rfi_number':'RFI-A'}),'b':DocumentState(header={'rfi_number':'RFI-B'})})
    book=load_workbook(export_project(p,tmp_path/'first.xlsx'))
    assert dict(book['RFI'].values)['Номер RFI']=='RFI-A';book.close()

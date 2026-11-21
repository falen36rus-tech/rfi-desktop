import hashlib

from rfi_desktop.learning import CorrectionMemory,apply_memory,ROW_FIELDS
from rfi_desktop.models import Project,DocumentRecord,MaterialRow,Evidence,Candidate


def document(tmp_path,body=b"original"):
    path=tmp_path/"source.pdf";path.write_bytes(body)
    return DocumentRecord(id="doc",path=str(path),sha256=hashlib.sha256(body).hexdigest(),page_count=1,status="ready")


def row():
    return MaterialRow(document_id="doc",source_page=1,material="Труба напровная ПЭ 100",unit="м",diameter="400",quantity_detected="13.44",
                       evidence=[Evidence("doc",1,(10,20,150,40),"Original","ocr")])


def test_reusable_text_proposal_requires_review_and_keeps_original(tmp_path):
    doc=document(tmp_path);r=row();memory=CorrectionMemory()
    apply_memory(doc,[],[r]);r.material="Труба напорная ПЭ 100"
    r.reviewed=True
    memory.learn_row(Project(documents=[doc]),r)
    # Another document can reuse an exact text correction in the same context.
    doc2=DocumentRecord(id="doc",sha256="b"*64)
    fresh=row();apply_memory(doc2,[],[fresh])
    assert fresh.material=="Труба напорная ПЭ 100" and not fresh.reviewed
    assert fresh.original_values["material"]=="Труба напровная ПЭ 100"
    assert any(e.method=="local-memory" for e in fresh.evidence)


def test_quantities_and_dates_never_transfer_to_another_document(tmp_path):
    doc=document(tmp_path);r=row();memory=CorrectionMemory()
    apply_memory(doc,[],[r]);r.quantity_detected="13.45"
    r.reviewed=True
    memory.learn_row(Project(documents=[doc]),r)
    same=row();apply_memory(doc,[],[same]);assert same.quantity_detected=="13.45"
    other=row();apply_memory(DocumentRecord(id="doc",sha256="b"*64),[],[other])
    assert other.quantity_detected=="13.44"
    memory.learn("inspection_date","10.02.2026","11.02.2026",doc.sha256)
    assert memory.lookup("inspection_date","10.02.2026",doc.sha256)
    assert not memory.lookup("inspection_date","10.02.2026","b"*64)


def test_conflicts_are_not_silently_resolved_and_can_be_forgotten(tmp_path):
    doc=document(tmp_path);memory=CorrectionMemory()
    memory.learn("inspector","Fu Chonq","Fu Chong",doc.sha256)
    memory.learn("inspector","Fu Chonq","Другой инспектор",doc.sha256)
    candidates=[Candidate("inspector","Fu Chonq",[Evidence("doc",1,text="Fu Chonq",method="ocr")])]
    apply_memory(doc,candidates,[])
    assert len(candidates)==3 and all(c.needs_review and not c.selected for c in candidates)
    entries=memory.entries();memory.forget([entry["id"] for entry in entries])
    assert memory.entries()==[]


def test_repeated_confirmation_is_not_counted_as_new_training_document(tmp_path):
    doc=document(tmp_path);memory=CorrectionMemory()
    for _ in range(3):memory.learn("inspector","Fu Chonq","Fu Chong",doc.sha256)
    assert memory.entries()[0]["examples"]==1
    memory.learn("inspector","Fu Chonq","Fu Chong","b"*64)
    assert memory.entries()[0]["examples"]==2


def test_changed_source_is_not_learned_and_reviewed_rows_are_not_rewritten(tmp_path):
    doc=document(tmp_path);r=row();memory=CorrectionMemory()
    apply_memory(doc,[],[r]);r.material="Исправлено"
    r.reviewed=True
    from pathlib import Path
    Path(doc.path).write_bytes(b"changed")
    memory.learn_row(Project(documents=[doc]),r)
    assert memory.entries()==[]
    r.reviewed=True
    apply_memory(doc,[],[r]);assert r.material=="Исправлено" and r.reviewed


def test_header_corrections_use_the_original_evidence(tmp_path):
    doc=document(tmp_path);memory=CorrectionMemory()
    project=Project(documents=[doc],header={"inspector":"Fu Chong"},header_reviewed=True,header_originals={"inspector":"Fu Chonq"},
                    candidates=[Candidate("inspector","Fu Chonq",[Evidence("doc",1,text="Fu Chonq",method="ocr")])])
    memory.learn_header(project)
    assert memory.lookup("inspector","Fu Chonq",doc.sha256)[0]["replacement"]=="Fu Chong"


def test_confirmed_missing_header_can_be_recalled_only_for_identical_pdf(tmp_path):
    doc=document(tmp_path);memory=CorrectionMemory()
    project=Project(documents=[doc],header={"rfi_number":"RFI-1","inspection_date":"23.04.2026"},header_reviewed=True)
    memory.learn_header(project)
    proposals=[];apply_memory(doc,proposals,[])
    assert {c.field:c.value for c in proposals}==project.header
    assert all(c.needs_review and not c.selected for c in proposals)
    other=DocumentRecord(id="doc",sha256="b"*64,page_count=1)
    proposals=[];apply_memory(other,proposals,[])
    assert proposals==[]

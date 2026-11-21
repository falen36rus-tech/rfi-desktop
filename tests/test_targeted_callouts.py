import fitz,pytest
from types import SimpleNamespace
from rfi_desktop.models import DocumentRecord,PageRecord,Evidence,Candidate
from rfi_desktop import local_callout_reader as reader
from rfi_desktop.drawing_specs import is_spec_heading

def test_legend_is_not_specification_heading():
 assert not is_spec_heading('— обозначение элемента по спецификации')
 assert is_spec_heading('FABRICATION MATERIAL / СПЕЦИФИКАЦИЯ')

def test_finished_point_survives_next_request_failure(tmp_path,monkeypatch):
 from rfi_desktop import ollama_local as local, drawing_specs,app_paths
 path=tmp_path/'drawing.pdf'
 with fitz.open() as pdf:
  page=pdf.new_page(width=200,height=200)
  page.insert_text((12,24),'first');page.insert_text((12,95),'second');pdf.save(path)
 page=PageRecord(number=1,width=200,height=200,kind='diagram',method='ocr')
 for y in (10,80):
  page.evidence.extend([Evidence('d',1,(10,y,90,y+50),'region','scheme-callout-region-v1'),
   Evidence('d',1,(12,y+3,75,y+15),'13A+96,50','scheme-callout-text-v1'),
   Evidence('d',1,(12,y+17,75,y+30),'116+48,75','scheme-callout-text-v1')])
 doc=DocumentRecord(id='d',path=str(path),pages=[page]);calls=[]
 monkeypatch.setattr(local,'ensure_server',lambda *_:None)
 monkeypatch.setattr(drawing_specs,'specification_rows',lambda *_:[SimpleNamespace(material='Труба D400')])
 monkeypatch.setattr(app_paths,'user_data_path',lambda:tmp_path)
 def request(*args):
  calls.append(1)
  if len(calls)>1:raise local.LocalModelError('timeout')
  if 'points' in args[0]['format']['properties']:
   return {'points':[{'index':0,'text':'13A+96,50\n11B+48,75'}]}
  return {'text':'13A+96,50\n11B+48,75'}
 monkeypatch.setattr(local,'request',request)
 result=reader.analyze(doc,[Candidate('material','Труба D400')],settings={},force=True)
 assert any(c.value=='13А+96,50 — 11Б+48,75' for c in result)
 assert len(calls)==2

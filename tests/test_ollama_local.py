import threading,time
from PIL import Image
import pytest
from rfi_desktop import ollama_local as local
from rfi_desktop.ocr import OCRCancelled


def test_existing_server_and_model_are_reused_without_launch(monkeypatch):
 monkeypatch.setattr(local,'get_json',lambda path: {'version':'x'} if path.endswith('version') else {'models':[{'name':local.MODEL,'digest':'hash','capabilities':['vision']}]})
 monkeypatch.setattr(local.subprocess,'Popen',lambda *a,**k:pytest.fail('Must reuse running server'))
 assert local.ensure_server()=='hash'


def test_local_model_never_routes_to_cloud_or_downloads_missing_model(monkeypatch):
 monkeypatch.setattr(local,'get_json',lambda path:{'models':[]})
 with pytest.raises(local.LocalModelError,match='не найдена'):local.ensure_server()
 with pytest.raises(local.LocalModelError):local.ensure_server('qwen3-vl:235b-cloud')
 with pytest.raises(local.LocalModelError):local.request({'model':'gpt-6-astra'})


def test_auto_start_hidden_and_wait_until_local_model_ready(tmp_path,monkeypatch):
 calls=[];count=[0]
 def get(path):
  count[0]+=1
  if count[0]==1:raise OSError('not running')
  return {'models':[{'name':local.MODEL,'digest':'abc'}]}
 monkeypatch.setattr(local,'get_json',get);monkeypatch.setattr(local,'find_executable',lambda:tmp_path/'ollama.exe')
 monkeypatch.setattr(local,'user_data_path',lambda:tmp_path)
 monkeypatch.setattr(local.subprocess,'Popen',lambda *a,**kw:calls.append((a,kw)))
 assert local.ensure_server()=='abc'
 assert calls[0][0][0]==[str(tmp_path/'ollama.exe'),'serve']
 env=calls[0][1]['env'];assert env['OLLAMA_HOST']=='127.0.0.1:11434' and env['OLLAMA_NO_CLOUD']=='1'
 assert 'shell' not in calls[0][1]


def test_panel_local_ids_and_segments_are_not_mixed(monkeypatch):
 from rfi_desktop.cloud_vision import SCHEMA
 payloads=[]
 def fake(payload,event):
  payloads.append(payload)
  return {'findings':[{'field':'coordinates_from','material_ref':'new_1','segment':1,'image_index':0}], 'unresolved':[]}
 monkeypatch.setattr(local,'request',fake)
 answer=local.ask([Image.new('RGB',(100,100)) for _ in range(2)],'test',SCHEMA,'instructions',{'model':local.MODEL})
 a,b=answer['findings'];assert a['material_ref']!=b['material_ref'] and a['segment']!=b['segment']
 assert [a['image_index'],b['image_index']]==[0,1]
 assert all(len(p['messages'][1]['images'])==1 and p['think'] is False and p['stream'] is False for p in payloads)
 assert all(p['options']['num_ctx']==8192 for p in payloads)


def test_cancel_interrupts_waiting_inference(monkeypatch):
 started=threading.Event();released=threading.Event();event=threading.Event()
 class Socket:
  def settimeout(self,*args):pass
  def shutdown(self,*args):released.set()
 class Conn:
  sock=Socket()
  def __init__(self,*args,**kwargs):pass
  def connect(self):pass
  def request(self,*args):started.set()
  def getresponse(self):released.wait(5);raise OSError('closed')
  def close(self):released.set()
 monkeypatch.setattr(local.http.client,'HTTPConnection',Conn)
 timer=threading.Timer(.2,event.set);timer.start();begin=time.monotonic()
 with pytest.raises(OCRCancelled):local.request({'model':local.MODEL},event)
 assert time.monotonic()-begin<2 and released.is_set()


def test_local_pipeline_uses_double_read_and_local_evidence(tmp_path,monkeypatch):
 import fitz
 from rfi_desktop import cloud_vision as cv
 from rfi_desktop.models import DocumentRecord,PageRecord,Candidate,Evidence
 path=tmp_path/'one.pdf'
 with fitz.open() as pdf:pdf.new_page(width=600,height=800);pdf.save(path)
 doc=DocumentRecord(id='one',path=str(path),sha256='a'*64,pages=[PageRecord(number=1,width=600,height=800,kind='diagram',method='ocr')])
 monkeypatch.setattr(local,'ensure_server',lambda *a,**k:'digest')
 monkeypatch.setattr(cv,'user_data_path',lambda:tmp_path)
 findings=[dict(field=f,value=v,material_ref='material',material_name='Труба D110x10',role='pipe',segment=1,
  source_kind='diagram_callout',source_text=v,image_index=0,box=[10,20,300,80]) for f,v in [('coordinates_from','31А+7,125 — 42Б+9,625'),('coordinates_to','31А+8,375 — 42Б+10,875')]]
 reads=[]
 def ask(images,text,schema,instructions,settings,cancel_event):
  if schema==cv.SCHEMA:return {'findings':findings,'unresolved':[]}
  assert len(images)==1
  import json
  mapping=json.loads(text[text.rfind('[{'):]);idx=mapping[0]['index'];reads.append(idx)
  return {'readings':[{'index':idx,'visible':True,'value':findings[idx]['value']}]}
 monkeypatch.setattr(local,'ask',ask)
 result=cv.analyze_document(doc,[Candidate('material','Труба D110x10',[Evidence('one',1)])],settings={'provider':'ollama','enabled':True,'model':local.MODEL,'key':''})
 coords=[c for c in result if c.field.startswith('coordinates_')]
 assert len(coords)==2 and reads==[0,1]
 assert all(c.needs_review and c.evidence[0].method=='local-vision-verified' for c in coords)

def test_local_vision_skips_forms_without_starting_server(monkeypatch):
 from rfi_desktop.cloud_vision import analyze_document
 from rfi_desktop.models import DocumentRecord,PageRecord
 monkeypatch.setattr(local,'ensure_server',lambda *a,**k:pytest.fail('Form sent to model'))
 doc=DocumentRecord(pages=[PageRecord(number=1,kind='rfi_form',method='ocr')])
 assert analyze_document(doc,[],settings={'enabled':True,'provider':'ollama'})==[]


def test_deadline_interrupts_inference_and_closes_socket(monkeypatch):
 released=threading.Event()
 class Socket:
  def settimeout(self,*args):pass
  def shutdown(self,*args):released.set()
 class Conn:
  sock=Socket()
  def __init__(self,*args,**kwargs):pass
  def connect(self):pass
  def request(self,*args):pass
  def getresponse(self):released.wait(3);raise OSError('closed')
  def close(self):released.set()
 monkeypatch.setattr(local.http.client,'HTTPConnection',Conn)
 begin=time.monotonic()
 with pytest.raises(local.LocalModelError,match='Лимит'):
  local.request({'model':local.MODEL,'_deadline':begin+.15})
 assert released.is_set() and time.monotonic()-begin<1

def test_specification_size_is_document_local_requisite():
 from rfi_desktop.material_fields import split_field,layout
 from rfi_desktop.models import Project,Candidate
 from rfi_desktop.cloud_vision import SCHEMA,normalize,INSTRUCTIONS
 p=Project(candidates=[Candidate('material__2','Труба'),Candidate('material_size__2','325x12')])
 assert split_field('material_size__2')==('material_size',2,1)
 assert 'material_size__2' in dict(layout(p))
 assert 'material_size' in SCHEMA['properties']['findings']['items']['properties']['field']['enum']
 assert normalize('material_size','325x12')=='325x12'
 assert 'FABRICATION MATERIAL' in INSTRUCTIONS

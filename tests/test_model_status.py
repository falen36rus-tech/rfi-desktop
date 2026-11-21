import os,time
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import pytest
from rfi_desktop import model_status as status
from rfi_desktop.models import Project

SETTINGS={'enabled':True,'provider':'ollama'}

def service(monkeypatch,models=None,installed=True):
 calls=[]
 def get(path):
  calls.append(path)
  if path=='/api/version':return {'version':'test'}
  if path=='/api/tags':return {'models':[{'name':status.MODEL}] if installed else []}
  return {'models':models or []}
 monkeypatch.setattr(status,'get_json',get);return calls

def test_disabled_and_cloud_status_do_not_call_local_server(monkeypatch):
 monkeypatch.setattr(status,'get_json',lambda *_:pytest.fail('Unexpected request'))
 assert status.read_status({'enabled':False})['state']=='disabled'
 assert status.read_status({'enabled':True,'provider':'openai'})['state']=='cloud'

def test_stopped_server_is_distinguished_from_unloaded_model(monkeypatch):
 def unavailable(*_):raise OSError('refused')
 monkeypatch.setattr(status,'get_json',unavailable)
 assert status.read_status(SETTINGS)['state']=='offline'
 calls=service(monkeypatch)
 assert status.read_status(SETTINGS)['state']=='waiting'
 assert calls==['/api/version','/api/tags','/api/ps']

@pytest.mark.parametrize('vram,total,device',[(0,4000,'CPU'),(4000,4000,'GPU'),(2000,4000,'CPU/GPU')])
def test_loaded_model_reports_actual_device(monkeypatch,vram,total,device):
 service(monkeypatch,[{'name':status.MODEL,'size':total,'size_vram':vram}])
 value=status.read_status(SETTINGS)
 assert value['state']=='loaded' and value['device']==device

def test_missing_model_and_another_loaded_model_do_not_show_qwen_running(monkeypatch):
 service(monkeypatch,installed=False)
 assert status.read_status(SETTINGS)['state']=='missing'
 service(monkeypatch,[{'name':'different-model','size_vram':1000}])
 assert status.read_status(SETTINGS)['state']=='waiting'

def test_indicator_updates_without_resetting_review_or_values(monkeypatch):
 from PySide6.QtWidgets import QApplication
 from rfi_desktop.ui import MainWindow
 app=QApplication.instance() or QApplication([])
 p=Project(header={'rfi_number':'RFI-ONE'},header_reviewed=True)
 w=MainWindow(p)
 try:
  w._receive_model_status({'state':'loaded','device':'CPU','text':'Qwen загружена · CPU'})
  assert 'Qwen загружена' in w.state_label.text() and 'Черновик' not in w.state_label.text()
  w._extraction_progress(1,2,'Qwen на этом ПК: фрагмент 1/2')
  assert 'анализ схемы' in w.state_label.text()
  w._receive_model_status({'state':'offline','text':'Ollama не запущена / недоступна'})
  assert 'недоступна' in w.state_label.text()
  assert p.header_reviewed and p.header['rfi_number']=='RFI-ONE'
  assert w._model_status_timer.interval()==3000
 finally:w._dirty=False;w.close();w.deleteLater();app.processEvents()

def test_poll_runs_outside_gui_thread_and_prevents_overlapping_requests(monkeypatch):
 import threading
 from PySide6.QtWidgets import QApplication
 from rfi_desktop.ui import MainWindow
 app=QApplication.instance() or QApplication([]);w=MainWindow();release=threading.Event();started=threading.Event();calls=[]
 monkeypatch.setattr('rfi_desktop.cloud_config.load_settings',lambda:SETTINGS)
 def slow(settings):
  calls.append(threading.get_ident());started.set();release.wait(3)
  return {'state':'waiting','text':'Ollama запущена · Qwen ожидает запроса'}
 monkeypatch.setattr(status,'read_status',slow)
 try:
  w._poll_model_status();assert started.wait(1)
  w._poll_model_status();assert len(calls)==1 and calls[0]!=threading.get_ident()
  release.set();deadline=time.monotonic()+2
  while w._model_status_busy and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
  assert not w._model_status_busy and 'ожидает' in w.state_label.text()
 finally:release.set();w._dirty=False;w.close();w.deleteLater();app.processEvents()

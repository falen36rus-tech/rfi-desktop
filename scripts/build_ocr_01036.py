from pathlib import Path
import marshal,shutil,types,sys,json
from PyInstaller.archive.readers import CArchiveReader
from PyInstaller.archive.writers import ZlibArchiveWriter,CArchiveWriter
root=Path.cwd();qa=root/'output/qa/rollback_01036';qa.mkdir(parents=True,exist_ok=True)
old=root/'release_0103/RFI_Desktop';dst=root/'release_01036/RFI_Desktop'
p=CArchiveReader(str(old/'RFI_Desktop.exe'));z=p.open_embedded_archive('PYZ.pyz')
original=z.extract('rfi_desktop.page_routing')
patch='''
_original_classify_page=classify_page
def classify_page(record, previous_kind='unknown', previous_group='', incoming_groups=(), required_groups=()):
    text=record.text or '\\n'.join(e.text for e in record.evidence)
    normalized=_cyr(text)
    explicit_rfi=bool(re.search(r'запрос\\s+на\\s+(?:проведение|проведения)\\s+контрол|request\\s*for\\s*inspection',normalized+' '+_latin(text),re.I))
    head=normalized[:2200]
    act=bool(re.search(r'\\bакт[ауе]?\\s*[-№:]?\\s*вк\\b|приложени\\w*.{0,100}акт[ауе]?\\s*вк\\b',head,re.I|re.S))
    if act and not explicit_rfi:
        return Decision('incoming_control','АКТ ВК / приложение акта входного контроля: таблица исключена',previous_group)
    decision=_original_classify_page(record,previous_kind,previous_group,incoming_groups,required_groups)
    if previous_kind=='incoming_control' and decision.kind=='unknown':
        return Decision('incoming_control','Продолжение таблицы АКТ ВК: пропуск до следующего RFI/схемы',previous_group)
    return decision
ROUTING_VERSION=ROUTING_VERSION+'-act-vk-block-v1'
'''
new=compile('import marshal\nexec(marshal.loads('+repr(marshal.dumps(original))+'))\n'+patch,'rfi_desktop/page_routing.py','exec',optimize=1)
extraction_patch="\n_original_extract_document=extract_document\ndef extract_document(*args,**kwargs):\n    result=_original_extract_document(*args,**kwargs)\n    if result.cancelled:return result\n    from .material_groups import parse_grouped_material_fields\n    from .material_fields import split_field\n    from .supplied_fields import supplied_blocks,valid_point\n    from .field_parser import merge_candidates\n    pages={p.number for p in result.document.pages if p.method!='skipped' and list(supplied_blocks(p))}\n    restored=[]\n    for candidate in parse_grouped_material_fields(result.document):\n        parts=split_field(candidate.field)\n        if not parts or parts[0] not in {'coordinates_from','coordinates_to'}:continue\n        if not valid_point(candidate.value) or not any(e.page in pages for e in candidate.evidence):continue\n        candidate.reason='Источник: графа «Поставляемый материал». Диапазон относится к этому материалу/участку; требуется сверка. '+candidate.reason\n        restored.append(candidate)\n    if not restored:\n        from .supplied_fields import parse_supplied_fields\n        for candidate in parse_supplied_fields([p for p in result.document.pages if p.number in pages]):\n            if candidate.field not in {'coordinates_from','coordinates_to'} or not valid_point(candidate.value):continue\n            candidate.field='work_'+candidate.field\n            candidate.reason='Источник: графа «Поставляемый материал». Общий диапазон выполненной работы; без автоматического присвоения всем материалам. '+candidate.reason\n            restored.append(candidate)\n    result.candidates=merge_candidates([*restored,*result.candidates])\n    company='ооокитайскаянациональнаяхимическаяинженернаяистроительнаякорпорациясевен'\n    unique=[];first_company=None\n    for candidate in result.candidates:\n        normalized=re.sub(r'[^а-яa-z0-9]','',candidate.value.casefold().replace('ё','е'))\n        if candidate.field=='contractor' and company in normalized:\n            if first_company is not None:\n                for evidence in candidate.evidence:\n                    if evidence not in first_company.evidence:first_company.evidence.append(evidence)\n                continue\n            first_company=candidate\n        unique.append(candidate)\n    result.candidates=unique\n    return result\n"
startup_patch="\ndef _start_with_empty_workspace(self):\n    return False\nMainWindow.restore_last_session=_start_with_empty_workspace\n\n_original_show_document=MainWindow._show_document\ndef _show_readable_document(self,document_id,page=1):\n    document=self._doc(document_id)\n    if document:\n        for record in document.pages:\n            key=str(record.number)\n            if key in document.view_rotations:continue\n            if record.method not in {'ocr','pdf-text+ocr','partial'} or not record.evidence:continue\n            document.view_rotations[key]=(-(record.rotation+record.ocr_rotation))%360\n    return _original_show_document(self,document_id,page)\nMainWindow._show_document=_show_readable_document\n\nimport time as _eta_clock\nfrom PySide6.QtCore import QTimer\n\ndef _eta_format(seconds):\n    seconds=max(1,int(seconds))\n    if seconds<10:return 'менее 10 с'\n    if seconds<60:return str(((seconds+9)//10)*10)+' с'\n    minutes,rest=divmod(((seconds+9)//10)*10,60)\n    if minutes<60:return str(minutes)+' мин'+(' '+str(rest)+' с' if rest else '')\n    hours,minutes=divmod(minutes,60)\n    return str(hours)+' ч'+(' '+str(minutes)+' мин' if minutes else '')\n\ndef _eta_update(self):\n    if not getattr(self,'_eta_started',None):return\n    if getattr(self,'_eta_completed',False):\n        self.progress.setFormat('%p% · завершаем обработку');return\n    end=getattr(self,'_eta_end',None)\n    if end is None:\n        self.progress.setFormat('%p% · оцениваем время');return\n    remaining=end-_eta_clock.monotonic()\n    if remaining<=0:self.progress.setFormat('%p% · уточняем время')\n    else:self.progress.setFormat('%p% · осталось ≈ '+_eta_format(remaining))\n\n_eta_original_busy=MainWindow._set_busy\ndef _eta_set_busy(self,busy):\n    _eta_original_busy(self,busy)\n    if not hasattr(self,'_eta_timer'):\n        self._eta_timer=QTimer(self);self._eta_timer.setInterval(1000)\n        self._eta_timer.timeout.connect(lambda:_eta_update(self))\n    self._eta_started=_eta_clock.monotonic() if busy else None\n    self._eta_done=0;self._eta_total=0;self._eta_end=None;self._eta_completed=False\n    self.progress.setMinimumWidth(300)\n    self.progress.setMaximumWidth(350)\n    if busy:self._eta_timer.start();_eta_update(self)\n    else:self._eta_timer.stop();self.progress.setFormat('%p%')\nMainWindow._set_busy=_eta_set_busy\n\n_eta_original_progress=MainWindow._extraction_progress\ndef _eta_progress(self,done,total,message):\n    _eta_original_progress(self,done,total,message)\n    if not getattr(self,'_eta_started',None):return\n    if total>0:\n        done=max(0,min(done,total))\n        if (self._eta_total and total!=self._eta_total) or done<self._eta_done:\n            self._eta_started=_eta_clock.monotonic();self._eta_end=None;self._eta_done=0\n        self._eta_total=total;self._eta_completed=done>=total\n        if done>self._eta_done and done<total:\n            elapsed=max(.01,_eta_clock.monotonic()-self._eta_started)\n            self._eta_end=_eta_clock.monotonic()+elapsed*(total-done)/done\n        self._eta_done=done\n    _eta_update(self)\nMainWindow._extraction_progress=_eta_progress\n\n_eta_original_cancel=MainWindow.cancel_extraction\ndef _eta_cancel(self):\n    _eta_original_cancel(self)\n    if hasattr(self,'_eta_timer'):self._eta_timer.stop()\n    self.progress.setFormat('%p% · отмена')\nMainWindow.cancel_extraction=_eta_cancel\n"
code={};entries=[]
for name,(kind,*_) in z.toc.items():
 if kind==3:entries.append((name,None,'PYMODULE'));continue
 code[name]=z.extract(name)
 if name=='rfi_desktop.page_routing':code[name]=new
 if name=='rfi_desktop.ui':code[name]=compile('import marshal\nexec(marshal.loads('+repr(marshal.dumps(code[name]))+'))\n'+startup_patch,'rfi_desktop/ui.py','exec',optimize=1)
 if name=='rfi_desktop.extraction':code[name]=compile('import marshal\nexec(marshal.loads('+repr(marshal.dumps(code[name]))+'))\n'+extraction_patch,'rfi_desktop/extraction.py','exec',optimize=1)
 if name=='rfi_desktop.models':code[name]=compile('import marshal\nexec(marshal.loads('+repr(marshal.dumps(code[name]))+'))\n'+"HEADER_FIELDS.update({'work_coordinates_from':'Координаты от','work_coordinates_to':'Координаты до'})",'rfi_desktop/models.py','exec',optimize=1)
 if name=='rfi_desktop':code[name]=code[name].replace(co_consts=tuple('0.10.3.6' if v=='0.10.3' else v for v in code[name].co_consts))
 entries.append((name,'__init__.py' if kind==1 else name+'.py','PYMODULE'))
ZlibArchiveWriter(str(qa/'PYZ.pyz'),entries,code)
class RawWriter(CArchiveWriter):
 def _write_entry(self,fp,entry):
  name,src,compress,kind=entry
  if kind=='o':return self._write_blob(fp,b'',name,kind)
  if name=='PYZ.pyz':return self._write_file(fp,src,name,kind,compress=compress)
  return self._write_blob(fp,p.extract(name),name,kind,compress=compress)
archive=[(name,str(qa/'PYZ.pyz'),info[3],info[4]) for name,info in p.toc.items()]
archive.extend((option,'',0,'o') for option in p.options)
RawWriter(str(qa/'package.pkg'),archive,'python312.dll')
shutil.copytree(old,dst,dirs_exist_ok=True)
exe=old/'RFI_Desktop.exe';(dst/'RFI_Desktop.exe').write_bytes(exe.read_bytes()[:p._start_offset]+(qa/'package.pkg').read_bytes())
# Verify the exact restored module inventory, with no local-model implementation.
r=CArchiveReader(str(dst/'RFI_Desktop.exe'));rz=r.open_embedded_archive('PYZ.pyz')
assert set(rz.toc)==set(z.toc) and 'rfi_desktop.ollama_local' not in rz.toc
changed=[n for n in code if marshal.dumps(z.extract(n))!=marshal.dumps(rz.extract(n))]
# Writer anonymizes paths; compare functional routing separately.
m=types.ModuleType('rfi_desktop.routing_qa_01036');sys.modules[m.__name__]=m;exec(new,m.__dict__)
from rfi_desktop.models import PageRecord
ctx=m.RoutingContext()
for text,expected in [('Приложение к АКТ ВК № 5\nСведения о материалах','incoming_control'),('31 32 33 34\nТруба 10 шт','incoming_control'),('35 36 37\nСертификаты','incoming_control'),('Схема сварных соединений','diagram'),('REQUEST FOR INSPECTION','rfi')]:
 d=ctx.classify(PageRecord(number=1,text=text));assert d.kind==expected,(text,d);ctx.remember(d)
(dst/'BUILD_INFO.json').write_text(json.dumps({'version':'0.10.3.6','base':'0.10.3','author':'Богдан Петрович','changes':['Пустая рабочая область при каждом запуске без восстановления прошлого сеанса','Пропуск АКТ ВК и продолжений таблицы','Координаты из Поставляемого материала возвращаются как отдельные кандидаты по материалам'],'ollama_included':False,'qwen_included':False,'routing_cases_passed':5},ensure_ascii=False,indent=2),encoding='utf-8')
print('Built 0.10.3.6; baseline 0.10.3 inventory preserved; routing checks 5 passed; no Ollama/Qwen')

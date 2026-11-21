from pathlib import Path
import marshal,shutil,types,sys,json
from PyInstaller.archive.readers import CArchiveReader
from PyInstaller.archive.writers import ZlibArchiveWriter,CArchiveWriter
root=Path.cwd();qa=root/'output/qa/rollback_01031';qa.mkdir(parents=True,exist_ok=True)
old=root/'release_0103/RFI_Desktop';dst=root/'release_01031/RFI_Desktop'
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
code={};entries=[]
for name,(kind,*_) in z.toc.items():
 if kind==3:entries.append((name,None,'PYMODULE'));continue
 code[name]=z.extract(name)
 if name=='rfi_desktop.page_routing':code[name]=new
 if name=='rfi_desktop':code[name]=code[name].replace(co_consts=tuple('0.10.3.1' if v=='0.10.3' else v for v in code[name].co_consts))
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
m=types.ModuleType('rfi_desktop.routing_qa_01031');sys.modules[m.__name__]=m;exec(new,m.__dict__)
from rfi_desktop.models import PageRecord
ctx=m.RoutingContext()
for text,expected in [('Приложение к АКТ ВК № 5\nСведения о материалах','incoming_control'),('31 32 33 34\nТруба 10 шт','incoming_control'),('35 36 37\nСертификаты','incoming_control'),('Схема сварных соединений','diagram'),('REQUEST FOR INSPECTION','rfi')]:
 d=ctx.classify(PageRecord(number=1,text=text));assert d.kind==expected,(text,d);ctx.remember(d)
(dst/'BUILD_INFO.json').write_text(json.dumps({'version':'0.10.3.1','base':'0.10.3','author':'Богдан Петрович','changes':['Пропуск АКТ ВК и всех продолжений таблицы до следующего RFI или схемы'],'ollama_included':False,'qwen_included':False,'routing_cases_passed':5},ensure_ascii=False,indent=2),encoding='utf-8')
print('Built 0.10.3.1; baseline 0.10.3 inventory preserved; routing checks 5 passed; no Ollama/Qwen')

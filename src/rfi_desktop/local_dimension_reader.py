"""Resolve a disputed SIZE cell against a clear, separately printed pipe label."""
import re,io,json,base64,hashlib
from PIL import Image

def refine(document,row,size_text,pdf,cancel_event=None,progress=None,force=False):
 from .material_groups import dimensions,family
 from .drawing_specs import specification_rows,russian_name
 from .form_parser import _items
 from .ollama_local import MODEL,request,LocalModelError
 from .app_paths import user_data_path
 from .rfi_rules import display_box
 parsed=dimensions(size_text)
 if not parsed:return '',None,False
 matches=[]
 for page in document.pages:
  if page.kind!='diagram' or page.method=='skipped':continue
  for item in _items(page):
   dim=dimensions(item.text)
   if dim and dim[1]==parsed[1] and (family(item.text)=='pipe' or re.search(r'[ТT][рp][уy][б6]',item.text,re.I)):
    matches.append((dim,page,item))
 other={dim for dim,_,_ in matches if dim!=parsed}
 if not other:return size_text,None,False
 pipe_names={russian_name(r.material) for p in document.pages for r in specification_rows(p,document.id,document.name) if family(r.material)=='pipe'}
 if len(pipe_names)!=1:return '',None,True
 if len(other)!=1:return '',None,True
 expected=next(iter(other));choices=[(p,i) for dim,p,i in matches if dim==expected]
 page,item=min(choices,key=lambda pair:len(pair[1].text))
 # The answer is read without supplying either conflicting number in the prompt.
 pix=pdf[page.number-1].get_pixmap(matrix=__import__('fitz').Matrix(8,8),alpha=False)
 image=Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
 angle=(page.rotation+page.ocr_rotation)%360
 if angle:image=image.rotate(angle,expand=True)
 box=(max(0,item.box[0]-3),max(0,item.box[1]-3),item.box[2]+3,item.box[3]+3)
 image=image.crop(tuple(int(v*8) for v in box));buf=io.BytesIO();image.save(buf,format='PNG')
 path=user_data_path()/'local_dimension_cache';path.mkdir(exist_ok=True);path=path/(hashlib.sha256(buf.getvalue()+MODEL.encode()+b'dimension-v1').hexdigest()+'.json')
 if progress:progress(page.number,len(document.pages),'Qwen на этом ПК: сверка размера по отдельной подписи схемы')
 try:
  try:answer=None if force else json.loads(path.read_text(encoding='utf-8'))
  except (OSError,ValueError):answer=None
  if answer is None:
   answer=request({'model':MODEL,'stream':False,'think':False,'keep_alive':'5m','format':{'type':'object','properties':{'text':{'type':'string'}},'required':['text']},'options':{'num_ctx':2048,'num_predict':256,'temperature':0},'messages':[{'role':'user','content':'Прочитай размер трубы на изображении, включая толщину стенки. Верни text только с размером. Не исправляй числа по догадке.','images':[base64.b64encode(buf.getvalue()).decode()]}]},cancel_event)
   tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(answer,ensure_ascii=False),encoding='utf-8');tmp.replace(path)
 except LocalModelError:return '',None,True
 value=answer.get('text','')
 if dimensions(value)!=expected:return '',None,True
 from .models import Evidence
 evidence=Evidence(document.id,page.number,display_box(page,box),item.text,'local-dimension-label-read')
 return f'{expected[0]}×{expected[1]}'.replace('.',','),evidence,True

"""Read the bracketed factual endpoints of a profile coordinate row."""
import io,re,json,base64,hashlib
from types import SimpleNamespace
from PIL import Image
from .models import Candidate,Evidence
from .material_fields import split_field,field_key
from .supplied_fields import valid_point,normalize_point,components

def analyze_profiles(document,candidates,cancel_event=None,progress=None,force=False):
 import fitz
 from .scheme_coordinates import _tables
 from .material_groups import dimensions,family
 from .form_parser import _items
 from .rfi_rules import display_box
 from .ollama_local import request,MODEL,LocalModelError
 from .app_paths import user_data_path
 from .section_groups import choose_segment
 result=list(candidates);read=0;failed=0
 cache=user_data_path()/'local_profile_cache';cache.mkdir(exist_ok=True)
 letters=list('АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ')
 props={}
 for n in (1,2):
  props[f'grid{n}']={'type':'string','pattern':'^[0-9]{2}$'}
  props[f'axis{n}']={'type':'string','enum':letters}
  props[f'offset{n}']={'type':'string','pattern':'^[0-9]+[.,][0-9]+$'}
 schema={'type':'object','properties':props,'required':list(props),'additionalProperties':False}
 with fitz.open(document.path) as pdf:
  for page in document.pages:
   if page.kind!='diagram' or page.method=='skipped':continue
   for table in _tables(page):
    # Match this drawing's printed pipe dimensions to an identified material.
    dims={dimensions(i.text) for i in _items(page) if family(i.text)=='pipe' and dimensions(i.text)}
    slots={p[1] for c in result if (p:=split_field(c.field)) and p[0] in {'material','material_size'} and dimensions(c.value) in dims}
    if len(slots)!=1:failed+=1;continue
    slot=next(iter(slots))
    axes=[];first_axis=None
    for cell in sorted(table.cells,key=lambda c:c.box[0]):
     parts=components(cell.text)
     if '(' not in cell.text or len(parts)!=1:continue
     if first_axis is None:first_axis=parts[0].axis
     if parts[0].axis!=first_axis:continue
     if axes and abs(cell.box[0]-axes[-1].box[0])<4:continue
     axes.append(cell)
    if len(axes)<2:failed+=1;continue
    ends=[]
    for anchor in (axes[0],axes[-1]):
     other=[c for c in table.cells if anchor.box[0]+4<c.box[0]<anchor.box[0]+22 and '+' in c.text and '(' in c.text]
     if not other:break
     b=min(other,key=lambda c:c.box[0]);box=(anchor.box[0],min(anchor.box[1],b.box[1]),b.box[2],max(anchor.box[3],b.box[3]))
     pix=pdf[page.number-1].get_pixmap(matrix=fitz.Matrix(6,6),alpha=False)
     image=Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
     angle=(page.rotation+page.ocr_rotation)%360
     if angle:image=image.rotate(angle,expand=True)
     image=image.crop(tuple(int(v*6) for v in box))
     if image.height>image.width:image=image.rotate(270,expand=True)
     stream=io.BytesIO();image.save(stream,format='PNG')
     path=cache/(hashlib.sha256(stream.getvalue()+b'profile-axis-v3-'+MODEL.encode()).hexdigest()+'.json')
     if progress:progress(page.number,len(document.pages),'Qwen на этом ПК: фактические координаты в таблице схемы')
     try:
      try:answer=None if force else json.loads(path.read_text(encoding='utf-8'))
      except (OSError,ValueError):answer=None
      if answer is None:
       answer=request({'model':MODEL,'stream':False,'think':False,'keep_alive':'5m','format':schema,'options':{'num_ctx':2048,'num_predict':1024,'temperature':0},'messages':[{'role':'user','content':'Прочитай две координатные оси в скобках. Каждая строка: ДВЕ цифры сетки grid, РУССКАЯ БУКВА axis, плюс, дробное число offset. Буква оси может быть похожа на цифру, но это буква. Верни отдельно grid1,axis1,offset1,grid2,axis2,offset2. Сохрани все цифры без округления.','images':[base64.b64encode(stream.getvalue()).decode()]}]},cancel_event)
       tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(answer,ensure_ascii=False),encoding='utf-8');tmp.replace(path)
     except LocalModelError:break
     text='\n'.join(str(answer.get(f'grid{n}',''))+str(answer.get(f'axis{n}',''))+'+'+str(answer.get(f'offset{n}','')) for n in (1,2))
     point=normalize_point(text) if valid_point(text) else ''
     numeric=lambda s:re.findall(r'\+\s*(\d+(?:[.,]\d+)?)',s.replace('.',','))
     prefixes=[re.search(r'\d{2}',s).group() if re.search(r'\d{2}',s) else '' for s in (anchor.text,b.text)]
     if not point or numeric(point)!=numeric(anchor.text+' '+b.text) or re.findall(r'(\d{2})[А-ЯЁ]\s*\+',point)!=prefixes:break
     ends.append((point,Evidence(document.id,page.number,display_box(page,box),point,'local-profile-coordinate-read')))
    if len(ends)!=2:failed+=1;continue
    segment=choose_segment(result,slot,[SimpleNamespace(value=p) for p,_ in ends],None)
    for base,(value,evidence) in zip(('coordinates_from','coordinates_to'),ends):
     result.append(Candidate(field_key(base,slot,segment),value,[evidence],True,'Приоритет схемы: фактические координаты предъявленного участка в скобках. Qwen и числовые значения OCR совпали. Требуется сверка.'))
    read+=2
 # Prefer the explicitly factual profile over another projection carrying the
 # same pair of named nodes. Other sections/materials remain independent.
 factual={(p[1],p[2]) for c in result if (p:=split_field(c.field)) and any(e.method=='local-profile-coordinate-read' for e in c.evidence)}
 labels={group:{c.value for c in result if (p:=split_field(c.field)) and p[0]=='segment_section' and p[1:]==group} for group in factual}
 superseded=set()
 for c in result:
  p=split_field(c.field)
  if not p or p[0]!='segment_section' or p[1:] in factual:continue
  if any(p[1]==slot and c.value in labels[(slot,segment)] for slot,segment in factual):superseded.add(p[1:])
 result=[c for c in result if not ((p:=split_field(c.field)) and p[0] in {'coordinates_from','coordinates_to','scheme_point','segment_section'} and p[1:] in superseded)]
 return result,read,failed

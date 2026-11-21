"""Read individual specification rows with their printed column headings."""
import io,base64,json,hashlib,re
from PIL import Image
from .models import Candidate,Evidence
from .material_fields import field_key,split_field,max_slot

def analyze_rows(document,candidates,cancel_event=None,progress=None,force=False):
 import fitz
 from .ollama_local import request,MODEL,LocalModelError
 from .drawing_specs import specification_rows,is_spec_heading,russian_name
 from .form_parser import _items
 from .rfi_rules import display_box
 from .app_paths import user_data_path
 result=list(candidates);count=0;failed=0
 schema={'type':'object','properties':{k:{'type':'string'} for k in ('material','size','quantity','unit')},'required':['material','size','quantity','unit'],'additionalProperties':False}
 cache=user_data_path()/'local_spec_cache';cache.mkdir(exist_ok=True)
 with fitz.open(document.path) as pdf:
  for page in document.pages:
   if page.kind!='diagram' or page.method=='skipped':continue
   rows=specification_rows(page,document.id,document.name)
   if not rows:continue
   items=_items(page);heads=[i for i in items if is_spec_heading(i.text)]
   if not heads:failed+=len(rows);continue
   pix=pdf[page.number-1].get_pixmap(matrix=fitz.Matrix(4,4),alpha=False)
   image=Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
   angle=(page.rotation+page.ocr_rotation)%360
   if angle:image=image.rotate(angle,expand=True)
   for row in rows:
    own=[i for i in items if any(i.evidence.bbox==e.bbox for e in getattr(row,'evidence',[]))]
    if not own:failed+=1;continue
    left=min(i.box[0] for i in heads)-5;top=min(i.box[1] for i in own)-4;bottom=max(i.box[3] for i in own)+4
    header_top=min(i.box[1] for i in heads)-3
    header_bottom=min(top,max(i.box[3] for i in heads)+20)
    box=(left,top,image.width/4,bottom)
    a=image.crop(tuple(int(v*4) for v in (left,header_top,image.width/4,header_bottom)))
    b=image.crop(tuple(int(v*4) for v in box))
    panel=Image.new('RGB',(max(a.width,b.width),a.height+b.height+12),'white');panel.paste(a,(0,0));panel.paste(b,(0,a.height+12))
    stream=io.BytesIO();panel.save(stream,format='PNG')
    path=cache/(hashlib.sha256(stream.getvalue()+b'region-v2-'+MODEL.encode()).hexdigest()+'.json')
    if progress:progress(page.number,len(document.pages),'Qwen на этом ПК: строка спецификации материала')
    try:
     try:answer=None if force else json.loads(path.read_text(encoding='utf-8'))
     except (OSError,ValueError):answer=None
     if answer is None:
      answer=request({'model':MODEL,'stream':False,'think':False,'keep_alive':'5m','format':schema,'options':{'num_ctx':2048,'num_predict':1024,'temperature':0},'messages':[{'role':'user','content':'Прочитай одну строку спецификации под заголовком. material: только русское название из COMPONENT DESCRIPTION. size: только ячейка SIZE, не CODE. quantity: число из Quantity без единицы, unit: единица. Нечитаемое поле пустая строка. Не исправляй числа по догадке.','images':[base64.b64encode(stream.getvalue()).decode()]}]},cancel_event)
      tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(answer,ensure_ascii=False),encoding='utf-8');tmp.replace(path)
    except LocalModelError:failed+=1;continue
    name=russian_name(answer.get('material',''))
    if not name:failed+=1;continue
    # Match only against the same physically identified specification row.
    from .material_groups import name_key
    if name_key(name)!=name_key(row.material) and not (name_key(name).startswith(name_key(row.material)) or name_key(row.material).startswith(name_key(name))):failed+=1;continue
    slots={p[1] for c in result if (p:=split_field(c.field)) and p[0]=='material' and name_key(c.value)==name_key(row.material)}
    slot=next(iter(slots)) if len(slots)==1 else max_slot(result)+1
    evidence=Evidence(document.id,page.number,display_box(page,box),json.dumps(answer,ensure_ascii=False),'local-spec-row-read')
    from .local_dimension_reader import refine
    refined,size_evidence,disputed=refine(document,row,answer.get('size',''),pdf,cancel_event,progress,force)
    answer=dict(answer);answer['size']=refined
    if disputed and not refined:failed+=1
    if disputed and refined:
     document.warnings.append('Размер SIZE перечитан по отдельной подписи трубы на схеме; первоначальное чтение ячейки противоречило подписи.')
    for field,value in [('material',name),('material_size',answer.get('size','')),('quantity_design',answer.get('quantity','')),('material_unit',answer.get('unit',''))]:
     if not isinstance(value,str) or not value.strip():continue
     if field=='quantity_design' and not re.fullmatch(r'\d+(?:[.,]\d+)?',value.strip()):continue
     if field=='material_unit':value={'m':'м','pcs':'шт','шт.':'шт'}.get(value.casefold(),value)
     if field=='quantity_design':value=value.replace('.',',')
     result.append(Candidate(field_key(field,slot),value.strip(),[size_evidence or evidence] if field=='material_size' else [evidence],True,'Qwen: чтение отдельной строки спецификации схемы. Требуется сверка с оригиналом.'))
    count+=1
 return result,count,failed

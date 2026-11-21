"""Read tiny drawing callouts; keep each finished read when later calls time out."""
import base64,io,json,re,time,hashlib
from PIL import Image
from .models import Candidate,Evidence
from .material_fields import split_field,field_key
from .supplied_fields import normalize_point,valid_point

def analyze(document,candidates,cancel_event=None,progress=None,settings=None,force=False):
 import fitz
 from .ollama_local import request,MODEL,LocalModelError,ensure_server
 from .drawing_specs import specification_rows,russian_name
 from .form_parser import _items,_POINT
 from .rfi_rules import display_box
 from .field_parser import merge_candidates
 ensure_server(MODEL,cancel_event)
 from .local_spec_reader import analyze_rows
 result,material_reads,material_failed=analyze_rows(document,candidates,cancel_event,progress,force)
 reads=0;unresolved=0;complex_pages=set()
 schema={'type':'object','properties':{'text':{'type':'string'}},'required':['text'],'additionalProperties':False}
 with fitz.open(document.path) as pdf:
  for page in document.pages:
   if page.kind!='diagram' or page.method=='skipped':continue
   specs=specification_rows(page,document.id,document.name)
   from .scheme_coordinates import _tables
   if not specs and list(_tables(page)):continue
   # Assign only when the sheet has exactly one distinct Russian material.
   names=list(dict.fromkeys(russian_name(r.material) for r in specs if russian_name(r.material)))
   slots={p[1] for c in result if (p:=split_field(c.field)) and p[0]=='material' and c.value in names}
   if len(names)!=1 or len(slots)!=1:
    unresolved+=1;complex_pages.add(page.number);continue
   slot=next(iter(slots));regions=[]
   for item in _items(page):
    if item.evidence.method!='scheme-callout-region-v1':continue
    if any(abs((item.box[0]+item.box[2]-other.box[0]-other.box[2])/2)<12 and
           abs((item.box[1]+item.box[3]-other.box[1]-other.box[3])/2)<16 for other in regions):continue
    regions.append(item)
   if not regions:unresolved+=1;complex_pages.add(page.number);continue
   # Batch mode remains excluded: live QA found incorrect grid prefixes.
   prefetched=set()
   points=[]
   for item in regions:
    box=item.box
    region_evidence=item.evidence
    source=pdf[page.number-1];pix=source.get_pixmap(matrix=fitz.Matrix(5,5),alpha=False)
    image=Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
    angle=(page.rotation+page.ocr_rotation)%360
    if angle:image=image.rotate(angle,expand=True)
    image=image.crop(tuple(int(v*5) for v in box));stream=io.BytesIO();image.save(stream,format='PNG')
    if progress:progress(page.number,len(document.pages),'Qwen на этом ПК: точечное чтение координат схемы')
    payload={'model':MODEL,'stream':False,'think':False,'keep_alive':'5m','format':schema,
     'options':{'temperature':0,'num_ctx':2048,'num_predict':1024},'messages':[{'role':'user','content':'Прочитай точно обе строки координат изображения. Не меняй числа. Верни text.','images':[base64.b64encode(stream.getvalue()).decode()]}]}
    from .app_paths import user_data_path
    cache=user_data_path()/'local_callout_cache'
    cache.mkdir(exist_ok=True)
    path=cache/(hashlib.sha256(stream.getvalue()+b'region-v2-'+MODEL.encode()).hexdigest()+'.json')
    try:
     try:answer=None if force and path not in prefetched else json.loads(path.read_text(encoding='utf-8'))
     except (OSError,ValueError):answer=None
     if answer is None:
      answer=request(payload,cancel_event)
      temporary=path.with_suffix('.tmp');temporary.write_text(json.dumps(answer,ensure_ascii=False),encoding='utf-8');temporary.replace(path)
    except LocalModelError:unresolved+=1;continue
    text=answer.get('text','')
    coordinate_lines=[line.strip() for line in text.splitlines() if '+' in line]
    if len(coordinate_lines)==2:text='\n'.join(coordinate_lines)
    point=normalize_point(text) if valid_point(text) else ''
    # Validate every numeric component against the independent regional OCR.
    original_items=[i for i in _items(page) if i.evidence.method=='scheme-callout-text-v1' and
       box[0]<=i.box[0] and i.box[2]<=box[2] and box[1]<=i.box[1] and i.box[3]<=box[3] and '+' in i.text]
    rows=[]
    for item in sorted(original_items,key=lambda i:i.box[1]):
     if rows and abs(item.box[1]-rows[-1][0].box[1])<4:rows[-1].append(item)
     else:rows.append([item])
    numeric=lambda s:(re.match(r'\s*(\d{2})',s).group(1) if re.match(r'\s*(\d{2})',s) else '',tuple(re.findall(r'\+\s*(\d+(?:[.,]\d+)?)',s.replace('.',','))))
    if any(len({numeric(i.text) for i in row})!=1 for row in rows):unresolved+=1;continue
    original=[row[0].text for row in rows]
    numbers=lambda s:re.findall(r'\+\s*(\d+(?:[.,]\d+)?)',s.replace('.',','))
    prefixes=[re.match(r'\s*(\d{2})',s).group(1) if re.match(r'\s*(\d{2})',s) else '' for s in original]
    valid=lambda value:bool(value and len(original)==2 and numbers(value)==numbers(' '.join(original)) and re.findall(r'(\d{2})[А-ЯЁ]\s*\+',value)==prefixes)
    if not valid(point):
     from .coordinate_schema import properties,text as coordinate_text
     fields=properties();retry=dict(payload)
     retry['format']={'type':'object','properties':fields,'required':list(fields),'additionalProperties':False}
     retry['messages']=[{'role':'user','content':'Прочитай две координатные оси. Каждая: ДВЕ цифры grid, РУССКАЯ БУКВА axis, плюс, дробное число offset. Верни grid1,axis1,offset1,grid2,axis2,offset2. Сохрани все цифры без округления.','images':payload['messages'][0]['images']}]
     try:
      reread=request(retry,cancel_event);reread_text=coordinate_text(reread)
      point=normalize_point(reread_text) if valid_point(reread_text) else ''
     except LocalModelError:point=''
     if not valid(point):
      path.unlink(missing_ok=True);unresolved+=1;continue
     tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps({'text':point},ensure_ascii=False),encoding='utf-8');tmp.replace(path)
    source_evidence=Evidence(document.id,page.number,region_evidence.bbox,point,'local-callout-read')
    labels=[i for i in _items(page) if i.evidence.method=='scheme-callout-text-v1' and
      box[0]<=i.box[0] and i.box[2]<=box[2] and box[1]<=i.box[1] and i.box[3]<=box[3] and
      _POINT.fullmatch(re.sub('[—–]','-',i.text))]
    label_values={re.sub(r'\s+','',re.sub('[—–]','-',i.text.upper().translate(str.maketrans('АВЕКМНОРСТХ','ABEKMHOPCTX')))) for i in labels}
    label=next(iter(label_values)) if len(label_values)==1 else ''
    points.append((point,source_evidence,label,box));reads+=1
   # Do not infer pipe ends or mix a main drawing with its detail. Each point
   # remains explicit when more than one projection exists on the sheet.
   segment=max([p[2] for c in result if (p:=split_field(c.field)) and p[1]==slot],default=0)+1
   clean=lambda s:re.sub(r'[^A-ZА-Я0-9]','',s.upper().translate(str.maketrans('АВЕКМНОРСТХ','ABEKMHOPCTX')))
   labels={clean(p[2]) for p in points if p[2]}
   orders=set()
   for c in candidates:
    if c.field!='section' or not any(e.page in {p.number for p in document.pages if p.kind=='rfi'} for e in c.evidence):continue
    positions=sorted((clean(c.value).find(label),label) for label in labels)
    if len(positions)==2 and all(pos>=0 for pos,_ in positions):orders.add(tuple(label for _,label in positions))
   if len(labels)==2 and len(orders)==1 and all(p[2] for p in points):
    order=next(iter(orders));groups={label:sorted([p for p in points if clean(p[2])==label],key=lambda p:p[3][1]) for label in order}
    if len(groups[order[0]])==len(groups[order[1]]):
     for a,b in zip(groups[order[0]],groups[order[1]]):
      for base,node in [('coordinates_from',a),('coordinates_to',b)]:
       result.append(Candidate(field_key(base,slot,segment),node[0],[node[1]],True,'Qwen: координаты парных выносок схемы; узлы сопоставлены по подписям. Порядок концов соответствует подписи участка RFI, числа взяты только со схемы. Требуется сверка.'))
      result.append(Candidate(field_key('segment_section',slot,segment),a[2]+' — '+b[2],[a[1],b[1]],True,'Узлы соответствующей пары выносок этой проекции схемы.'))
      segment+=1
     points=[]
   for point,evidence,label,box in points:
    result.append(Candidate(field_key('scheme_point',slot,segment),point,[evidence],True,
      'Координатная выноска схемы: Qwen прочитала обе оси; числовые значения совпали с отдельным OCR. Назначение начала/конца требует сверки.'))
    if label:result.append(Candidate(field_key('segment_section',slot,segment),label,[evidence],True,'Подпись узла рядом с этой координатной выноской схемы.'))
    segment+=1
 from .local_profile_reader import analyze_profiles
 result,profile_reads,profile_failed=analyze_profiles(document,result,cancel_event,progress,force)
 # Complex drawings still receive visual analysis. OCR's inability to isolate
 # a table/callout must never silently prevent the model from seeing a scheme.
 fallback_resolved=0
 if complex_pages:
  from dataclasses import replace
  from .cloud_vision import analyze_document,CloudError
  for page_number in sorted(complex_pages):
   subset=replace(document,pages=[p for p in document.pages if p.number==page_number])
   try:
    result=analyze_document(subset,result,cancel_event,progress,settings,force=force)
    fields={split_field(c.field)[0] for c in result if split_field(c.field) and any(e.page==page_number and e.method=='local-vision-verified' for e in c.evidence)}
    if {'coordinates_from','coordinates_to'}<=fields and 'material' in fields:
     fallback_resolved+=1
     material_reads+=len({c.field for c in result if (p:=split_field(c.field)) and p[0]=='material' and any(e.page==page_number and e.method=='local-vision-verified' for e in c.evidence)})
   except (LocalModelError,CloudError) as error:
    document.warnings.append('Разбор сложной схемы не завершён: '+str(error))
  unresolved=max(0,unresolved-fallback_resolved)
 document.analysis_note=f'Qwen: прочитано строк материалов {material_reads}, координатных точек {reads+profile_reads}; не завершено/неоднозначно {unresolved+material_failed+profile_failed}. Требуется сверка.'
 if unresolved or material_failed or profile_failed:document.status='partial'
 # New extraction results have no accepted UI values yet. Compact temporary
 # segment numbers after removing superseded projections, leaving no empty
 # leading coordinate rows in the requisites table.
 groups={}
 for c in result:
  p=split_field(c.field)
  if p and p[0] in {'coordinates_from','coordinates_to','scheme_point','segment_section'}:groups.setdefault(p[1],set()).add(p[2])
 mapping={(slot,segment):n for slot,segments in groups.items() for n,segment in enumerate(sorted(segments),1)}
 for c in result:
  p=split_field(c.field)
  if p and p[0] in {'coordinates_from','coordinates_to','scheme_point','segment_section'}:c.field=field_key(p[0],p[1],mapping[p[1:]])
 return merge_candidates(result)

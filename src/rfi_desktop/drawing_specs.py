"""Russian descriptions in numbered specification cells, independent of quantity OCR."""
import re
from .models import MaterialRow
from .form_parser import _items,_without_overlay_duplicates

RU_START=re.compile(r'(?<![А-Яа-яЁёA-Za-z])(?:предизолирован\w*|роликов\w*|опорно[—–-]?\s*направля\w*|труба|трубы|футляр|манжет\w*|кольцо|кольца|отвод|муфта|тройник|втулка|фланец|задвижка|клапан|переходник|кабель|песок|бетон|арматура)(?![А-Яа-яЁёA-Za-z])',re.I)
EN_START=re.compile(r'\b(?:pre[- ]insulated|pipe|trumpet|tumPet|support|roller|guide\s+rings?|cuff|electric\s+welded|welded|elbow|bend|coupling|casing|bushing|flange|valve)\b',re.I)


def is_spec_heading(text):
    if re.search(r'обозначени|элемент|по\s+спецификац|legend',text,re.I):return False
    latin=text.casefold().translate(str.maketrans('аеосртмнкв','aeocptmhkb'))
    return bool(re.search(r'fabrication\s+material',latin) or re.search(r'спецификац',text,re.I))


def russian_name(text):
    """Select printed Russian words; never translate English or repair OCR digits."""
    text=re.sub(r'\s+',' ',text).strip()
    if len(re.findall('[А-Яа-яЁё]',text))>=5:
        text=re.sub(r'(?<!\w)[ТT][рp][уy][б6][аaы](?![А-Яа-яЁёA-Za-z])','Труба',text,flags=re.I)
    match=RU_START.search(text)
    if not match:return ''
    # Preserve adjectives before a noun within its Russian paragraph.
    start=match.start()
    prefix=re.search(r'(?:[А-Яа-яЁё]+[ —–-]+){1,5}$',text[:start])
    if prefix:start=prefix.start()
    value=text[start:]
    following=EN_START.search(value)
    if following:value=value[:following.start()]
    for match in re.finditer(r'/\s*(?=[A-Za-zСс])',value):
        tail=value[match.end():]
        if not re.match(r'(?:PE|ПЭ|PN|SDR|ГОСТ|GOST)\b',tail,re.I) and not RU_START.search(tail):
            value=value[:match.start()];break
    value=re.sub(r'\bк[OО]\b\s*','',value)
    if re.match(r'Материал\w*\s+(?:манжет|хомут)',value,re.I):return ''
    return value.strip(' /|;—–-')


def russian_candidates(candidates):
    from .material_fields import split_field
    result=[]
    for candidate in candidates:
        if (p:=split_field(candidate.field)) and p[0]=='material':
            value=russian_name(candidate.value)
            if not value:continue
            candidate.value=value
        result.append(candidate)
    return result


def specification_rows(page,document_id,document_name=''):
    """Read full numbered description cells, including translation below English."""
    if page.method=='skipped' or page.kind!='diagram':return []
    items=_without_overlay_duplicates(_items(page))
    heads=[i for i in items if is_spec_heading(i.text)]
    heads=[h for h in heads if not any(o is not h and abs(o.box[1]-h.box[1])<12 and o.box[0]<h.box[0] for o in heads)]
    result=[]
    from .material_groups import family,amount,size
    for head in heads:
        left=head.box[0]-25
        bands=[i for i in items if i.box[0]>=left and head.box[1]-5<=i.box[1]<=head.box[3]+65]
        columns=[i for i in bands if re.search(r'^(?:CODE|SIZE|НАИМ\.?|РАЗМЕР|ДУ|Quantity|Количество)',i.text,re.I)]
        if not columns:continue
        boundary=min(i.box[0] for i in columns)
        if boundary<=left+35:continue
        top=max([head.box[3],*[i.box[3] for i in bands if re.search(r'описание\s+компонента|component\s+description',i.text,re.I)]])
        footer=min((i.box[1] for i in items if i.box[0]>=left and i.box[1]>top+35 and
                    re.search(r'супер\w*\s+по\s+монтаж|супервайзер|йзер\s+по\s+монтаж|руководитель|supervisor|^cynep$|номер\s+линии|line\s+number',i.text,re.I)),default=(page.height if not (page.rotation+page.ocr_rotation)%180 else page.width)*.9)
        body=[i for i in items if left<=i.box[0] and (i.box[0]+i.box[2])/2<boundary and top<i.box[1]<footer]
        anchors=[]
        for item in body:
            m=re.match(r'^\s*(\d{1,3})\s*[.)]?\s*(.*)',item.text)
            if not m or not 0<int(m[1])<200:continue
            if m[2] and not family(m[2]) and not re.match(r'(?:PE|ПЭ)\s*\d',m[2],re.I):continue
            if not m[2] and not any(other is not item and other.box[0]>item.box[2] and
                abs(other.box[1]-item.box[1])<12 and family(other.text) for other in body):continue
            if anchors and abs(anchors[-1][0].box[1]-item.box[1])<5:continue
            anchors.append((item,int(m[1])))
        anchors.sort(key=lambda a:a[0].box[1])
        # A dropped ordinal must not merge a different material into the
        # preceding description. Wrapped lines of the same family stay put.
        for item in sorted(body,key=lambda i:i.box[1]):
            text=re.sub(r'^\s*[.\d)]+\s*','',item.text)
            if not RU_START.match(text) or not family(text):continue
            previous=[a for a,_ in anchors if a.box[1]<item.box[1]-5]
            if not previous or item.box[0]>left+35:continue
            preceding=max(previous,key=lambda i:i.box[1])
            if family(preceding.text)!=family(text) and not any(abs(a.box[1]-item.box[1])<8 for a,_ in anchors):
                anchors.append((item,len(anchors)+1))
        anchors.sort(key=lambda a:a[0].box[1])
        qheaders=[i for i in columns if re.search(r'quantity|количество',i.text,re.I)]
        if qheaders:
            qx=(qheaders[0].box[0]+qheaders[0].box[2])/2
            for cell in items:
                if not top<cell.box[1]<footer or abs((cell.box[0]+cell.box[2])/2-qx)>25:continue
                if not amount(re.sub(r'(?<=\d)\.\s*(?=[mм])','',cell.text,flags=re.I)):continue
                names=[i for i in body if abs(i.box[1]-cell.box[1])<15 and
                       (family(i.text) or re.search(r'\b(?:trumpet\s+case|pre[- ]insulated)',i.text,re.I))]
                if not names:continue
                anchor=min(names,key=lambda i:i.box[1])
                if not any(abs(anchor.box[1]-old.box[1])<15 for old,_ in anchors):anchors.append((anchor,len(anchors)+1))
        anchors.sort(key=lambda a:a[0].box[1])
        for index,(anchor,position) in enumerate(anchors):
            bottom=anchors[index+1][0].box[1]-1 if index+1<len(anchors) else footer
            own=[i for i in body if anchor.box[1]-3<=i.box[1]<bottom]
            own.sort(key=lambda i:(round(i.box[1]/3),i.box[0]))
            name=russian_name(' '.join(i.text for i in own))
            if not name:continue
            right=[i for i in items if i.box[0]>=boundary and anchor.box[1]-5<=i.box[1]<bottom]
            quantity='';unit='';sources=[i.evidence for i in own]
            if qheaders:
                qx=(qheaders[0].box[0]+qheaders[0].box[2])/2
                values=[(i,amount(re.sub(r'(?<=\d)\.\s*(?=[mм])','',i.text,flags=re.I))) for i in right if abs((i.box[0]+i.box[2])/2-qx)<25]
                values=[(i,v) for i,v in values if v]
                if len(values)==1:
                    cell,(quantity,unit)=values[0];sources.append(cell.evidence)
                    if not unit:
                        units=[i.text.casefold().strip('.') for i in right if re.fullmatch(r'[мm]|шт\.?|pcs\.?',i.text,re.I) and abs((i.box[0]+i.box[2])/2-qx)<25]
                        if len(set(units))==1:unit={'m':'м','pcs':'шт'}.get(units[0],units[0])
            sizes=[i for i in right if re.fullmatch(r'[ØФф⌀0]?\d+(?:[.,]\d+)?\s*[xх×*]\s*\d+(?:[.,]\d+)?',i.text)]
            dimension=sizes[0].text if len({i.text for i in sizes})==1 else ''
            if dimension and not size(name):name+=' '+dimension;sources.extend(i.evidence for i in sizes)
            result.append(MaterialRow(document_id=document_id,source_page=page.number,material=name,diameter=dimension,
                quantity_detected=quantity,unit=unit,evidence=sources))
    return result

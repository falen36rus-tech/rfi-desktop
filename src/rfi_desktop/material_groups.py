"""Material-local proposals: preserve item, section, segment and quantity ownership."""
from dataclasses import dataclass, field
from decimal import Decimal
import re

from .models import Candidate
from .material_fields import VERSION, FIELDS, field_key, split_field, max_slot, shift_slots
from .supplied_fields import supplied_blocks, _lines, _materials, _ranges, _MATERIAL, _EN_MATERIAL, components
from .field_parser import merge_candidates
from .form_parser import _items,_without_overlay_duplicates

_NUM=r'\d+(?:[.,]\d+)?'
_UNIT=r'(?:шт\.?|[pр][cс][sсc]\.?|pc\.?|м[²³23]?|m[²³23]?|мм|mm|кг|kg|т|ton)'
_Q_LABEL=re.compile(r'(?:об[ъь]?е[мё]|объём|количество|кол-во)\s*(?:по\s*)?(РД|RFI|РФИ)|\b(design\s+quantity|rfi\s+quantity)\b',re.I)


def amount(text):
    match=re.fullmatch(r'\s*([+-]?'+_NUM+r')\s*('+_UNIT+r')?\s*',text,re.I)
    if not match:return None
    return match[1].replace('.',','),unit(match[2] or '')


def unit(value):
    value=value.casefold().rstrip('.').replace('²','2').replace('³','3')
    if re.fullmatch(r'[pр][cс][sсc]',value):return 'шт'
    return {'pcs':'шт','рсs':'шт','pc':'шт','m':'м','m2':'м2','m3':'м3','mm':'мм','kg':'кг','ton':'т'}.get(value,value)


def quantities(text,source):
    """Read labeled RD/RFI amounts independently; unlabeled values keep source type."""
    labels=list(_Q_LABEL.finditer(text))
    out=[]
    for index,label in enumerate(labels):
        end=labels[index+1].start() if index+1<len(labels) else len(text)
        rest=text[label.end():end].lstrip(' :=—')
        if match:=re.match(r'([+-]?'+_NUM+r')\s*('+_UNIT+r')?(?![\w])',rest,re.I):
            if re.match(r'\s+\d',rest[match.end():]):continue
            kind='quantity_design' if (label[1] or label[2]).casefold() in {'рд','design quantity'} else 'quantity_rfi'
            out.append((kind,match[1].replace('.',','),unit(match[2] or '')))
    if labels:return out
    # Diameter, wall thickness and GOST years are not installation quantities.
    if match:=re.search(r'(?:\bL\s*=|\bдлин[аы]\s*[:=–—-]?|\blength\s*[:=–—-]?)\s*('+_NUM+r')\s*('+_UNIT+r')(?!\w)',text,re.I):
        return [(source,match[1].replace('.',','),unit(match[2]))]
    matches=list(re.finditer(r'(?<![\d.])('+_NUM+r')\s*('+_UNIT+r')(?!\w)',text,re.I))
    matches=[m for m in matches if unit(m[2]) not in {'мм'} and not re.search(r'[xх×*/]\s*$',text[:m.start()],re.I)]
    matches=[m for m in matches if not (len(re.split('[.,]',m[1])[0])==3
             and re.search(r'(?<![\w.,Ø©@])\d+\s+$',text[:m.start()]))]
    if matches:
        m=matches[-1];return [(source,m[1].replace('.',','),unit(m[2]))]
    return []


def family(text):
    rules=[('cuff',r'манжет|\bcuff\b'),('ring',r'кольц|guide\s+rings?|roller\s+support'),
           ('elbow',r'отвод|\belbow\b|\bbend\b'),('tee',r'тро[йд]ник|\btee\b'),
           ('coupling',r'муфт|\bcoupling\b'),('bushing',r'втулк|\bbushing\b'),
           ('flange',r'фланец|\bflange\b'),('valve',r'задвиж|клапан|\bvalve\b'),
           ('pipe',r'труб[аы]|\b[ТT][рp][уy][б6][аaы](?![а-яa-z])|футляр|\bpipe\b|\bcasing\b|\bcase(?=\s*[:@Ø©D])'),('cable',r'кабел|\bcable\b'),
           ('sand',r'песок|\bsand\b'),('concrete',r'бетон|\bconcrete\b')]
    return next((name for name,pattern in rules if re.search(pattern,text,re.I)),None)


def is_case(text):
    return bool(re.search(r'футляр|\bcasing\b|\bcase\b',text,re.I))


def ring_code(text):
    match=re.search(r'(\d{1,4})\s*[-–]\s*(\d{1,4})\s*/\s*(\d{1,4})\s*[-–]\s*(\d{1,4})',text)
    return tuple(int(v) for v in match.groups()) if match else None


def size(text):
    # Positive dimensions, not material grade (PE100), SDR or standard number.
    patterns=[r'(?<![\w.])(\d{1,4})\s*[xх×*]\s*\d',
              r'(?:[DД]N?\s*[=:]?|[Ø⌀@О©])\s*(\d{1,4})(?:[.,]\d+)?\s*(?:[xх×*/]|\b)',
              r'(?<![\w.])(\d{1,4})\s*/\s*\d',r'(?:ОНК|OHK|ONK|SGR|РОНК|RONK|МГ|MG)[- ]*(\d{1,4})']
    return next((str(int(m[1])) for p in patterns if (m:=re.search(p,text,re.I))),None)


def name_key(text):
    text=re.split(r'/\s*(?:cuff|pipe|support|elbow)\b',text,flags=re.I)[0]
    text=re.sub(r'(?<!\d)'+_NUM+r'\s*'+_UNIT+r'\.?\s*$','',text,flags=re.I)
    return re.sub(r'[^a-zа-яё0-9]+','',text.casefold().replace('×','x').replace('х','x'))


def dimensions(text):
    match=re.search(r'('+_NUM+r')\s*[xх×*]\s*('+_NUM+r')',text,re.I)
    if not match:match=re.search(r'('+_NUM+r')\s*/\s*('+_NUM+r')',text,re.I)
    return tuple(Decimal(v.replace(',','.')) for v in match.groups()) if match else None


def russian(text):
    return len(re.findall('[А-Яа-яЁё]',text))>=5 and bool(_MATERIAL.search(text) or re.search(r'втулк',text,re.I))


def _role(text):
    if re.search(r'монтаж\s+футляр|mounting\s+(?:the\s+)?case|casing\s+installation',text,re.I):return 'case'
    if re.search(r'сварочно.{0,14}монтаж|welding\s+and\s+installation|укладк\w*\s+трубопровод|laying\s+(?:the\s+)?pipeline',text,re.I):return 'main'
    return None


def _language(text):
    return 'ru' if len(re.findall('[А-Яа-яЁё]',text))>len(re.findall('[a-zA-Z]',text)) else 'en'


@dataclass
class Mention:
    name: str
    evidence: list
    role: str
    language: str
    ranges: list=field(default_factory=list)
    amounts: list=field(default_factory=list)
    aliases: list=field(default_factory=list)
    translated: bool=False


def _sections(lines):
    sections=[];start=0;role='main';language='en'
    for i,(text,_) in enumerate(lines):
        if new:=_role(text):
            if i>start:sections.append((start,i,role,language))
            start,role,language=i,new,_language(text)
    if start<len(lines):sections.append((start,len(lines),role,language))
    return sections


def _mentions(page):
    mentions=[]
    for block in supplied_blocks(page):
        lines=_lines(page,block)
        for start,end,role,language in _sections(lines):
            section=lines[start:end]
            raw=_materials(section)
            raw.extend((text,ev) for text,ev in section if _EN_MATERIAL.search(text)
                       and not _role(text) and not components(text)
                       and not any(ev[0] in sources for _,sources in raw))
            # Bushing is a material too, including when OCR reads its whole line.
            raw.extend((text,ev) for text,ev in section if re.search(r'втулк',text,re.I)
                       and not any(ev[0] in sources for _,sources in raw))
            indexed=[]
            for text,ev in raw:
                if not family(text):continue
                index=next((i for i,(_,sources) in enumerate(section) if ev and ev[0] in sources),0)
                indexed.append((index,text,ev))
            indexed.sort(key=lambda v:v[0])
            ranges=[]
            for parts,ev in _ranges(section):
                index=next((i for i,(_,sources) in enumerate(section) if ev and ev[0] in sources),0)
                ranges.append((index,parts,ev))
            for n,(index,text,ev) in enumerate(indexed):
                boundary=indexed[n+1][0] if n+1<len(indexed) else len(section)
                # A coordinate block introduces the following material(s).
                preceding=[r for r in ranges if r[0]<=index]
                associated=[]
                if preceding:
                    last=preceding[-1][0]
                    previous=max((j for j,_,_ in indexed if j<last),default=-1)
                    associated=[(p,sources,'Диапазон перед описанием материала; связь требует сверки')
                                for i,p,sources in preceding if i>previous]
                # A section-wide pipeline range is not the location of a casing,
                # seal, or distributed support. They need their own range/detail.
                direct=bool(preceding and (n==0 or preceding[-1][0]>indexed[n-1][0]))
                if family(text) in {'cuff','ring'} and not direct:associated=[]
                if is_case(text) and role!='case' and not direct:associated=[]
                amounts=[]
                for j in range(index,boundary):
                    line,sources=section[j]
                    if _role(line) and j>index:break
                    if components(line) and j>index:break
                    value=line
                    labels=list(_Q_LABEL.finditer(line))
                    if labels and not re.search(r'\d',line[labels[-1].end():]) and j+1<boundary:
                        value+=' '+section[j+1][0]
                    for kind,q,u in quantities(value,'quantity_rfi'):
                        amounts.append((kind,q,u,sources))
                mentions.append(Mention(text,ev,'case' if is_case(text) else role,language,associated,amounts))
    return mentions


def _compatible(mention,entry):
    names=[entry.name,*[name for name,_ in entry.aliases]]
    if family(mention.name)==family(entry.name)=='ring' and ring_code(mention.name):
        return ring_code(mention.name)==ring_code(entry.name)
    return (mention.role==entry.role and family(mention.name)==family(entry.name)
            and size(mention.name) is not None and any(size(mention.name)==size(name) for name in names))


def _matches(mention,entries):
    found=[e for e in entries if _compatible(mention,e)]
    if not found and size(mention.name) is None:
        found=[e for e in entries if e.role==mention.role and family(e.name)==family(mention.name) and size(e.name) is None]
    exact=[e for e in found if dimensions(mention.name) and dimensions(mention.name)==dimensions(e.name)]
    return exact or found


def _tagged_ranges(mention):
    seen=set();out=[]
    for parts,ev,reason in mention.ranges:
        key=tuple((p.grid,p.axis,p.number) for p in parts)
        if key in seen:continue
        seen.add(key);out.append((parts,ev,reason,len(out)+1))
    return out


def _same_source(a,b):
    for x in a:
        for y in b:
            if x.document_id!=y.document_id or x.page!=y.page or not x.bbox or not y.bbox:continue
            area=max(.1,(x.bbox[2]-x.bbox[0])*(x.bbox[3]-x.bbox[1]))
            overlap=max(0,min(x.bbox[2],y.bbox[2])-max(x.bbox[0],y.bbox[0]))*max(0,min(x.bbox[3],y.bbox[3])-max(x.bbox[1],y.bbox[1]))
            if overlap/area>.5:return True
    return False


def parse_grouped_material_fields(document):
    all_mentions=[]
    for page in document.pages:
        if page.method!='skipped':all_mentions.extend(_mentions(page))
    # Russian product descriptions can be present only in the attached scheme's
    # specification. Replace a unique English counterpart, retaining its RFI
    # quantities and sources; never translate an unknown model by a fixed name.
    from .table_parser import extract_page_rows
    from .drawing_specs import specification_rows,russian_name
    for page in document.pages:
        if page.method=='skipped' or page.kind!='diagram':continue
        for row in (specification_rows(page,document.id,document.name) or extract_page_rows(page,document.id,document.name)):
            text=russian_name(row.material)
            start=re.search(r'роликов\w*\s+|манжета\s+',text,re.I)
            if start:text=text[start.start():]
            text=re.sub(r'\bк[OО]\b\s*','',text)
            if not russian(text):continue
            target_family=family(text)
            possible=[m for m in all_mentions if not russian(m.name) and family(m.name)==target_family
                      and (ring_code(text)==ring_code(m.name) if ring_code(text) and ring_code(m.name) else
                           size(text)==size(m.name) if size(text) and size(m.name) else True)]
            exact=[m for m in possible if dimensions(m.name) and dimensions(m.name)==dimensions(text)]
            possible=exact or possible
            if len(possible)==1:
                possible[0].name=text;possible[0].evidence.extend(row.evidence);possible[0].translated=True
            elif not possible and not any(family(m.name)==target_family and
                (dimensions(text)==dimensions(m.name) if dimensions(text) and dimensions(m.name) else
                 size(text)==size(m.name) if size(text) and size(m.name) else name_key(text)==name_key(m.name)) for m in all_mentions):
                all_mentions.append(Mention(text,list(row.evidence),'case' if is_case(text) else 'main','ru'))
    for mention in all_mentions:
        if name:=russian_name(mention.name):mention.name=name
    # Prefer the Russian paragraph; occasional Russian names in the English
    # paragraph remain usable when that product has no Russian counterpart.
    preferred=[m for m in all_mentions if russian(m.name) and m.language=='ru' and not m.translated]
    others=[m for m in all_mentions if russian(m.name) and m.language!='ru' and not m.translated]
    others.extend(m for m in all_mentions if m.translated)
    if not preferred:
        preferred=list(others)
    else:
        for m in others:
            if not _matches(m,preferred):preferred.append(m)
    # English remains an internal comparison source only, never a display name.
    entries=[];keys={}
    for m in preferred:
        ranges=tuple(dict.fromkeys(tuple((p.grid,p.axis,p.number) for p in parts) for parts,_,_ in m.ranges))
        quantities_key=tuple(dict.fromkeys((kind,q,u) for kind,q,u,_ in m.amounts)) if not ranges else ()
        key=(m.role,name_key(m.name),ranges,quantities_key)
        if key not in keys and m.translated:
            # The English paragraph, now carrying the printed Russian name
            # from this scheme, is an alternative of a unique bilingual RFI
            # mention with the same complete range. Do not create a new pipe.
            def same_facts(entry):
                old={tuple((p.grid,p.axis,p.number) for p in parts) for parts,*_ in entry.ranges}
                return bool(ranges) and old==set(ranges)
            matches=[i for i,e in enumerate(entries) if _compatible(m,e) and same_facts(e)]
            if len(matches)==1:keys[key]=matches[0]
        if key not in keys:
            same=next((i for i,e in enumerate(entries) if e.role==m.role and name_key(e.name)==name_key(m.name)
                       and _same_source(e.evidence,m.evidence)),None)
            if same is not None:keys[key]=same
        if key in keys:
            target=entries[keys[key]]
            target.evidence.extend(m.evidence);target.ranges.extend(_tagged_ranges(m));target.amounts.extend(m.amounts)
            target.aliases.append((m.name,m.evidence))
        else:
            keys[key]=len(entries)
            entries.append(Mention(m.name,list(m.evidence),m.role,m.language,_tagged_ranges(m),list(m.amounts),[(m.name,m.evidence)]))
    # Compare bilingual coordinates only when a counterpart is unique. A pipe
    # and its casing, or two equally sized products, cannot borrow each other's data.
    for m in all_mentions:
        if m in preferred:continue
        matches=_matches(m,entries)
        if len(matches)==1:
            e=matches[0];e.ranges.extend(_tagged_ranges(m));e.amounts.extend(m.amounts)
            if russian(m.name):e.aliases.append((m.name,m.evidence))
    out=[]
    for slot,entry in enumerate(entries,1):
        for name,ev in entry.aliases or [(entry.name,entry.evidence)]:
            out.append(Candidate(field_key('material',slot),name,ev,True,
                ('Назначение: футляр. ' if entry.role=='case' else '')+
                'Отдельный материал текущего документа; варианты чтения одного названия относятся к тому же номеру. Другие материалы принимаются независимо.'))
        # Repeated translations are alternatives for the same ordered segment.
        seen={};variants=[]
        for parts,ev,reason,segment in entry.ranges:
            value=(segment,tuple((p.grid,p.axis,p.number) for p in parts))
            if value in seen:
                variants[seen[value]][1].extend(ev);continue
            seen[value]=len(variants);variants.append([parts,list(ev),reason,segment])
        for parts,ev,reason,segment in variants:
            pair=' — '.join(p.value for p in parts[:2])+' → '+' — '.join(p.value for p in parts[2:])
            for base,point in [('coordinates_from',parts[:2]),('coordinates_to',parts[2:])]:
                out.append(Candidate(field_key(base,slot,segment),' — '.join(p.value for p in point),ev,True,
                    f'Материал {slot}. {reason}. Диапазон: {pair}. Дробные знаки сохранены без округления; требуется сверка.'))
        for kind,q,u,ev in entry.amounts:
            out.append(Candidate(field_key(kind,slot),q,ev,True,f'Материал {slot}: количество из блока RFI. РД и RFI распознаются раздельно, без приравнивания.'))
            if u:out.append(Candidate(field_key('material_unit',slot),u,ev,True,f'Единица количества материала {slot}; требуется сверка.'))
    out.extend(_design_fields(document,[(field_key('material',slot),name) for slot,entry in enumerate(entries,1)
                                       for name,_ in (entry.aliases or [(entry.name,entry.evidence)])]))
    if len(entries)==1:
        from .field_parser import parse_explicit_fields
        out.extend(c for c in parse_explicit_fields(document.pages) if c.field in {'quantity_design','quantity_rfi'})
    if not entries:
        from .supplied_fields import parse_supplied_fields
        out.extend(parse_supplied_fields(document.pages))
        out=[c for c in out if not (p:=split_field(c.field)) or p[0]!='material' or russian_name(c.value)]
    for c in out:
        if (p:=split_field(c.field)) and p[0]=='material':c.value=russian_name(c.value)
    from .rfi_lengths import prefer_scheme_lengths
    from .drawing_specs import russian_candidates
    return merge_candidates(russian_candidates(prefer_scheme_lengths([document],out)))


def _design_fields(document,materials):
    """Match a specification quantity only to a unique product/size, never by row order."""
    out=[]
    rfi_scope=any(list(supplied_blocks(p)) for p in document.pages if p.method!='skipped')
    for page in document.pages:
        if page.method=='skipped':continue
        if rfi_scope and page.kind!='diagram' and not re.search(r'(?:схема|смеха)\s+свароч|scheme\s+(?:of\s+)?weld|исполнительн\w*\s+схем|as[- ]built',page.text,re.I):continue
        if not re.search(r'спецификац|fabrication\s+material|bill\s+of\s+materials|ведомость\s+(?:материал|об[ъь]ем)|\bcomponent\b',page.text,re.I):continue
        from .table_parser import extract_page_rows
        from .drawing_specs import specification_rows
        for row in (specification_rows(page,document.id,document.name) or extract_page_rows(page,document.id,document.name)):
            if not row.quantity_detected or not family(row.material):continue
            identity=row.material
            if not size(identity) and row.diameter:identity+=' D'+row.diameter
            matches=[(key,name) for key,name in materials if family(name)==family(row.material)
                     and size(name) is not None and size(name)==size(identity)]
            exact=[(key,name) for key,name in matches if dimensions(identity) and dimensions(identity)==dimensions(name)]
            matches=exact or matches
            matches=list({key:(key,name) for key,name in matches}.values())
            if len(matches)!=1:continue
            slot=split_field(matches[0][0])[1]
            for kind,q,u,evidence in _table_amounts(page,row):
                out.append(Candidate(field_key(kind,slot),q,evidence,True,
                    f'Материал {slot}: количество из подписанной колонки таблицы; сопоставление названия и размера требует сверки.'))
                if u:out.append(Candidate(field_key('material_unit',slot),u,evidence,True,'Единица из таблицы; требуется сверка.'))
    return merge_candidates(out)


def _table_amounts(page,row):
    """Separate neighboring Quantity/RD and RFI cells using their physical columns."""
    items=_without_overlay_duplicates(_items(page))
    token={(e.page,e.bbox,e.text) for e in row.evidence}
    own=[i for i in items if (i.evidence.page,i.evidence.bbox,i.text) in token
         or any(i.evidence is e for e in row.evidence)]
    if not own:return []
    top=min(i.box[1] for i in own);bottom=max(i.box[3] for i in own)
    columns=[]
    for item in items:
        if item.box[1]>=top:continue
        text=re.sub(r'[\s\-–—]+','',item.text.casefold())
        kind=None
        if re.fullmatch(r'(?:rfi(?:quantity)?|quantityrfi|rf1|наэтотраз(?:rfi)?|thistime(?:rfi)?|(?:объем|объём|количество)(?:по)?(?:rfi|рфи))',text):kind='quantity_rfi'
        elif re.fullmatch(r'(?:quantity|qty|количество|колич\.?|кол-?во|(?:объем|объём|количество)(?:по)?рд|designquantity|quantitydesign|projectquantity)',text):kind='quantity_design'
        elif re.search(r'^(?:size|размер|диаметр|ду|dn|code|код|наим\.?|componentdescription|описание(?:компонента)?|материал)$',text):kind='other'
        if kind:
            center=(item.box[0]+item.box[2])/2
            columns.append((center,kind,item))
    quantities_headers=[c for c in columns if c[1]!='other']
    if not quantities_headers:return []
    # Use the nearest header band above this row, not headers of another table.
    last=max(c[2].box[1] for c in quantities_headers)
    columns=[c for c in columns if last-35<=c[2].box[1]<=last+20]
    unique=[]
    for column in sorted(columns,key=lambda c:c[0]):
        if not any(column[1]==c[1] and abs(column[0]-c[0])<25 for c in unique):unique.append(column)
    if not unique:return []
    out=[]
    for item in own:
        parsed=amount(item.text)
        if not parsed:continue
        x=(item.box[0]+item.box[2])/2
        center,kind,label=min(unique,key=lambda c:abs(x-c[0]))
        if kind=='other':continue
        # A numeric size/code far to the left is not a quantity even when its
        # own caption was not readable.
        if x<center-max(30,(item.box[2]-item.box[0])*1.5):continue
        q,u=parsed
        evidence=[*row.evidence,label.evidence,item.evidence]
        if not u:
            units=[i for i in items if top-3<=i.box[1]<=bottom+5 and re.fullmatch(_UNIT,i.text,re.I)
                   and abs((i.box[0]+i.box[2])/2-center)<30]
            if units:
                u=unit(units[0].text);evidence.append(units[0].evidence)
            elif row.unit:u=unit(row.unit)
        out.append((kind,q,u,evidence))
    return out


def project_design_fields(documents,candidates):
    materials=list(dict.fromkeys((c.field,c.value) for c in candidates if (p:=split_field(c.field)) and p[0]=='material'))
    return merge_candidates([c for document in documents for c in _design_fields(document,materials)])


def upgrade_material_fields(project):
    """Migrate old single-material sessions using saved OCR, preserving accepted edits."""
    if project.material_fields_version>=VERSION:return False
    previous_version=project.material_fields_version
    project.material_fields_version=VERSION
    from .form_parser import canonical_work_name
    from .rfi_rules import clean_comment
    if value:=project.header.get('work_name'):
        project.header['work_name']=canonical_work_name(value) or value
    if value:=project.header.get('comments'):
        cleaned=clean_comment(value)
        if cleaned:project.header['comments']=cleaned
        else:project.header.pop('comments',None);project.header_originals.pop('comments',None)
    if project.supplied_fields_initialized and not project.candidates and not project.header:
        return False  # An intentional empty workspace from 0.8.1 remains empty.
    proposed=[];unowned=[]
    for document in project.documents:
        found=parse_grouped_material_fields(document)
        if not any((p:=split_field(c.field)) and p[0]=='material' for c in found):
            unowned.extend(found);continue
        shift_slots(found,max_slot(proposed));proposed.extend(found)
    if not proposed:proposed=unowned
    proposed=merge_candidates([*proposed,*project_design_fields(project.documents,proposed)])
    if not proposed:
        if previous_version>=1:
            old_keys=[k for k in project.header if (p:=split_field(k)) and p[0].startswith('coordinates_')]
            old_candidates=[c for c in project.candidates if (p:=split_field(c.field)) and p[0].startswith('coordinates_')]
            if old_keys or old_candidates:
                for key in old_keys:project.header.pop(key,None);project.header_originals.pop(key,None)
                project.candidates=[c for c in project.candidates if c not in old_candidates]
                project.header_reviewed=False
                for doc in project.documents:
                    doc.warnings.append('Координаты из прежней версии сняты: для восстановления полной дробной части повторно обработайте исходный PDF.')
                return True
        return False
    accepted={k:v for k,v in project.header.items() if split_field(k)}
    originals={k:v for k,v in project.header_originals.items() if split_field(k)}
    from .scheme_coordinates import prefer_scheme_coordinates
    proposed=prefer_scheme_coordinates(project.documents,proposed)
    targets={};claimed=set();next_slot=max_slot(proposed)+1
    for slot in sorted({split_field(key)[1] for key in accepted}):
        old_material=accepted.get(field_key('material',slot),'')
        matches={split_field(c.field)[1] for c in proposed if split_field(c.field)[0]=='material'
                 and old_material and name_key(c.value)==name_key(old_material)}-claimed
        if not matches and old_material and not russian(old_material) and family(old_material)=='ring':
            matches={split_field(c.field)[1] for c in proposed if split_field(c.field)[0]=='material' and
                     family(c.value)=='ring' and ring_code(old_material) and ring_code(c.value)==ring_code(old_material)}-claimed
        if len(matches)==1:target=next(iter(matches))
        elif previous_version>=1 and slot in matches:target=slot
        elif not old_material and max_slot(proposed)==1:target=1
        else:target=next_slot;next_slot+=1
        targets[slot]=target;claimed.add(target)
    project.candidates=[c for c in project.candidates if not split_field(c.field)]+proposed
    for key in accepted:project.header.pop(key,None);project.header_originals.pop(key,None)
    for key,value in accepted.items():
        base,slot,segment=split_field(key)
        # The previous release associated some ranges with the preceding item.
        # Re-extract them under the corrected rule and request a fresh decision.
        if previous_version>=1 and base.startswith('coordinates_'):continue
        if base=='material' and not russian(value) and any(c.field==field_key('material',targets[slot]) and russian(c.value) for c in proposed):continue
        new=field_key(base,targets[slot],segment)
        project.header[new]=value
        if key in originals:project.header_originals[new]=originals[key]
        project.candidates.append(Candidate(new,value,[],True,'Значение из прежней сессии; проверьте связь с материалом.'))
    project.candidates=merge_candidates(project.candidates)
    from .rfi_rules import scoped_form_candidates
    project.candidates=scoped_form_candidates(project.documents,project.candidates)
    project.header_reviewed=False
    return True

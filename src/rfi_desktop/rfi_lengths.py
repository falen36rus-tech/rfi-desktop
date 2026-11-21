"""Presented pipe/casing lengths from explicit Russian labels on schemes."""
import re
from .models import Candidate,Evidence
from .material_fields import split_field,field_key
from .material_groups import family,is_case,size
from .form_parser import _items

LABEL=re.compile(r'\bдлин[аы]\s+(труб[аы]|футляра?)\b',re.I)
VALUE=re.compile(r'^\s*[:=—–]?\s*(\d+(?:[.,]\d+)?)\s*([мm])?\.?(?![\w.,])',re.I)


def prefer_scheme_lengths(documents,candidates):
    materials={}
    for c in candidates:
        if (p:=split_field(c.field)) and p[0]=='material':materials.setdefault(p[1],[]).append(c)
    proposed=[];fields=set();units=set()
    for doc in documents:
        for page in doc.pages:
            if page.method=='skipped' or page.kind in {'rfi','incoming_control','welding_journal'}:continue
            items=_items(page)
            for label in items:
                match=LABEL.search(label.text)
                if not match or re.search(r'проектн|по\s+РД',label.text[:match.end()],re.I):continue
                casing=match[1].casefold().startswith('футляр')
                raw=label.text[match.end():]
                sources=[label.evidence]
                amount=VALUE.match(raw)
                if not amount:
                    nearby=[i for i in items if i.box[0]>=label.box[2]-1 and
                            abs((i.box[1]+i.box[3]-label.box[1]-label.box[3])/2)<max(7,label.box[3]-label.box[1]) and
                            i.box[0]-label.box[2]<max(90,8*(label.box[3]-label.box[1])) and VALUE.match(i.text)]
                    nearby.sort(key=lambda i:i.box[0])
                    if not nearby:continue
                    amount=VALUE.match(nearby[0].text);sources.append(nearby[0].evidence)
                owners=[]
                for slot,names in materials.items():
                    own=[c for c in names if any(e.document_id==doc.id for e in c.evidence)]
                    if not own:continue
                    if any(family(c.value)=='pipe' and (is_case(c.value) or 'Назначение: футляр' in c.reason)==casing for c in own):owners.append(slot)
                if len(owners)>1:
                    # A diameter in a named material on this sheet can resolve
                    # multiple RFI products; otherwise do not assign by order.
                    hints={size(i.text) for i in items if family(i.text)=='pipe' and size(i.text)
                           and not LABEL.search(i.text) and is_case(i.text)==casing}
                    owners=[slot for slot in owners if any(size(c.value) in hints for c in materials[slot])]
                if len(owners)!=1:continue
                slot=owners[0];field=field_key('quantity_rfi',slot)
                box=(min(e.bbox[0] for e in sources),min(e.bbox[1] for e in sources),
                     max(e.bbox[2] for e in sources),max(e.bbox[3] for e in sources))
                source=Evidence(doc.id,page.number,box,' '.join(e.text for e in sources),'scheme-rfi-length')
                value=amount[1].replace('.',',')
                proposed.append(Candidate(field,value,[source,*sources],True,
                    'Объем по RFI из подписи «'+('Длина футляра' if casing else 'Длина трубы')+'» на схеме; по РД хранится отдельно.'))
                fields.add(field)
                if amount[2]:
                    unit_key=field_key('material_unit',slot);units.add(unit_key)
                    proposed.append(Candidate(unit_key,'м',[source,*sources],True,'Единица явно подписанной длины на схеме'))
    if not proposed:return candidates
    def keep(c):
        if c.field not in fields|units:return True
        return any(e.method=='scheme-rfi-length' for e in c.evidence)
    from .field_parser import merge_candidates
    return merge_candidates([*[c for c in candidates if keep(c)],*proposed])

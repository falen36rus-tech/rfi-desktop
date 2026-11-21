"""Coordinate labels in the drawing body, matched to the same sheet's material."""
import re
from .models import Candidate,Evidence
from .material_fields import split_field,field_key
from .supplied_fields import normalize_point,valid_point


def prefer_callout_coordinates(documents,candidates):
    from .drawing_specs import specification_rows,russian_name
    from .table_parser import extract_page_rows
    from .material_groups import family,is_case,size,dimensions
    from .spatial_materials import callout_nodes,reading_items
    from .scheme_coordinates import _caption
    from .field_parser import merge_candidates
    result=list(candidates)
    materials={}
    for c in candidates:
        if (p:=split_field(c.field)) and p[0]=='material':materials.setdefault(p[1],[]).append(c)
    from .section_groups import page_sections,choose_segment
    for doc in documents:
        views=[view for original in doc.pages for view in page_sections(original)]
        for page,caption in views:
            if page.method=='skipped' or page.kind!='diagram':continue
            items=reading_items(page)
            if any(_caption(i.text) for i in items):continue
            specs=specification_rows(page,doc.id,doc.name) or extract_page_rows(page,doc.id,doc.name)
            pipes=[r for r in specs if family(r.material)=='pipe' and not is_case(r.material)]
            owners={};main_rows=[]
            for row in pipes:
                identity=russian_name(row.material)
                if not identity:continue
                matched_slots=[slot for slot,names in materials.items() if any(family(c.value)=='pipe' and size(c.value)
                    and size(c.value)==size(identity) and (not dimensions(c.value) or not dimensions(identity) or dimensions(c.value)==dimensions(identity)) for c in names)]
                if matched_slots and all(any(is_case(c.value) or 'Назначение: футляр' in c.reason for c in materials[slot]) for slot in matched_slots):continue
                main_rows.append(row)
                own=[]
                for slot,names in materials.items():
                    if any(is_case(c.value) or 'Назначение: футляр' in c.reason for c in names):continue
                    matches=[c for c in names if family(c.value)=='pipe' and size(c.value) and size(c.value)==size(identity)
                             and (not c.evidence or any(e.document_id==doc.id for e in c.evidence))]
                    matches=[c for c in matches if not dimensions(c.value) or not dimensions(identity) or dimensions(c.value)==dimensions(identity)]
                    if matches:own.append(slot)
                if len(own)==1:owners.setdefault(own[0],[]).append(row)
            # Several pipe models on a sheet need an explicit position/leader
            # interpretation; never select whichever row happens to be first.
            if len(owners)!=1 or len(main_rows)!=1:continue
            slot=next(iter(owners));row=owners[slot][0]
            boxes=[i.box for i in items if any(i.evidence is e or i.evidence.bbox==e.bbox for e in row.evidence)]
            if not boxes:continue
            spec_left=min(b[0] for b in boxes)
            nodes=[n for n in callout_nodes(page) if n.box[2]<spec_left-5]
            # The same repeated print is one node, not a new endpoint.
            unique={}
            for node in nodes:unique.setdefault(node.value,node)
            nodes=list(unique.values())
            if not nodes or len(nodes)>2:continue
            segment_id=choose_segment(result,slot,nodes,caption)
            segments={segment_id}
            section=[]
            for node in nodes:
                labels=[i for i in items if i.box[3]<=node.box[1]+2 and node.box[1]-i.box[3]<28
                        and abs(i.box[0]-node.box[0])<20 and re.fullmatch(r'(?:[A-ZА-Я]{1,4}[-–]?\d+|[A-ZА-Я0-9]+(?:-[A-ZА-Я0-9]+){2,})',i.text,re.I)
                        and not any(e is i.evidence for e in node.evidence)]
                labels.sort(key=lambda i:node.box[1]-i.box[3])
                section.append(labels[0] if labels else None)
            for segment in segments:
                fk,tk=field_key('coordinates_from',slot,segment),field_key('coordinates_to',slot,segment)
                old=[c for c in result if c.field in {fk,tk}]
                if any(e.method in {'cloud-vision-verified','local-vision-verified'} for c in old for e in c.evidence):continue
                starts={normalize_point(c.value) for c in old if c.field==fk and valid_point(c.value)}
                ends={normalize_point(c.value) for c in old if c.field==tk and valid_point(c.value)}
                if len(nodes)==1:
                    # A lone point has no implied second endpoint or flow.
                    keys=[key for key,values in [(fk,starts),(tk,ends)] if nodes[0].value in values]
                    source=Evidence(doc.id,page.number,nodes[0].evidence[0].bbox,nodes[0].value,'scheme-single-callout')
                    key=keys[0] if len(keys)==1 else field_key('scheme_point',slot,segment)
                    result.append(Candidate(key,nodes[0].value,[source,*nodes[0].evidence,*row.evidence],True,
                        'Одна координатная выноска схемы. '+('Совпадает с той же точкой RFI.' if len(keys)==1 else
                        'Назначение «от» или «до» не установлено: точка показана отдельно, без замены диапазона RFI.')+' Второй конец не вычислялся.'))
                    if caption:
                        result.append(Candidate(field_key('segment_section',slot,segment),caption[0],[caption[1].evidence],True,'Участок этой схемы; относится только к данной координатной точке.'))
                    elif section and section[0]:
                        result.append(Candidate(field_key('segment_section',slot,segment),section[0].text,[section[0].evidence],True,'Подпись узла этой координатной точки.'))
                    if section and section[0]:
                        result.append(Candidate('section',section[0].text,[section[0].evidence],True,'Подпись узла/участка над одиночной координатной выноской; требуется сверка.'))
                    continue
                a,b=nodes
                forward=a.value in starts and b.value in ends
                reverse=b.value in starts and a.value in ends
                # A single matching endpoint fixes orientation of a complete
                # two-node scheme, but a multi-segment route needs both anchors.
                if len(segments)==1:
                    forward=forward or (a.value in starts or b.value in ends) and not (b.value in starts or a.value in ends)
                    reverse=reverse or (b.value in starts or a.value in ends) and not (a.value in starts or b.value in ends)
                if forward and reverse:continue
                pairs=[(a,b)] if forward else [(b,a)] if reverse else [(a,b),(b,a)] if len(segments)==1 else []
                if not pairs:continue
                result=[c for c in result if c.field not in {fk,tk}]
                for first,last in pairs:
                    for key,node in [(fk,first),(tk,last)]:
                        source=Evidence(doc.id,page.number,node.evidence[0].bbox,node.value,'scheme-material-callout')
                        reason='Приоритет схемы: координаты из двух выносок у трубопровода; материал сопоставлен со спецификацией этого листа.'
                        if len(pairs)>1:reason+=' Направление не определено: предложены оба варианта, выберите начало и конец по оригиналу.'
                        result.append(Candidate(key,node.value,[source,*node.evidence,*row.evidence],True,reason))
                if caption:
                    result.append(Candidate(field_key('segment_section',slot,segment),caption[0],[caption[1].evidence],True,'Название участка схемы: связано с данной парой координат, а не со всеми участками PDF.'))
                if len(nodes)==2 and all(section) and section[0].text!=section[1].text:
                    labels=section if pairs[0][0] is nodes[0] else section[::-1]
                    if not caption:result.append(Candidate(field_key('segment_section',slot,segment),' — '.join(i.text for i in labels),[i.evidence for i in labels],True,'Подписи узлов этой пары координат.'))
                    result.append(Candidate('section',' — '.join(i.text for i in labels),[i.evidence for i in labels],True,
                        'Подписи узлов/участков рядом с координатными выносками схемы; проверьте соответствие участку.'))
    named=[c for c in result if (p:=split_field(c.field)) and p[0]=='segment_section']
    if named:
        names=list(dict.fromkeys(c.value for c in named))
        result=[c for c in result if c.field!='section' or not c.reason.startswith(('Подписи узлов/участков','Подпись узла/участка','Участки схем текущего PDF'))]
        result.append(Candidate('section','; '.join(names),[e for c in named for e in c.evidence],True,
            'Участки схем текущего PDF. Координаты каждого участка хранятся в его отдельной группе.'))
    return merge_candidates(result)

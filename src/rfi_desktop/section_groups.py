"""Separate explicitly captioned drawing areas; never pair arbitrary nearby nodes."""
from dataclasses import replace
import re
from .material_fields import split_field,field_key
from .supplied_fields import valid_point,normalize_point


def page_sections(page):
    if page.kind!='diagram' or page.method=='skipped':return [(page,None)]
    from .spatial_materials import callout_nodes,reading_items
    from .drawing_specs import is_spec_heading
    items=reading_items(page)
    heads=[i for i in items if is_spec_heading(i.text)]
    left=min((i.box[0]-25 for i in heads),default=float('inf'))
    captions=[]
    for i in items:
        if i.box[0]>=left:continue
        m=re.fullmatch(r'(?:участок(?:\s*/\s*система)?|section)\s*[:№-]?\s+(.{1,100})',i.text,re.I)
        if m and '+' not in m[1] and not re.search(r'координат|трубопровод|предъявлен',m[1],re.I):
            captions.append((m[1].strip(),i))
    captions=list({(name,tuple(i.box)):(name,i) for name,i in captions}.values())
    if len(captions)<2:return [(page,captions[0] if captions else None)]
    nodes=[n for n in callout_nodes(page) if n.box[2]<left]
    buckets={index:[] for index in range(len(captions))}
    width=page.height if (page.rotation+page.ocr_rotation)%180 else page.width
    for node in nodes:
        options=[]
        for index,(_,caption) in enumerate(captions):
            dx=abs((node.box[0]+node.box[2]-caption.box[0]-caption.box[2])/2)
            dy=node.box[1]-caption.box[3]
            if dy>=-3 and dx<width*.35:options.append((max(0,dy)+dx*.7,index))
        options.sort()
        if not options or len(options)>1 and options[1][0]<options[0][0]*1.3+15:return [(page,None)]
        buckets[options[0][1]].append(node)
    if any(not 1<=len(group)<=2 for group in buckets.values()):return [(page,None)]
    out=[]
    for index,group in buckets.items():
        # Retain the complete specification, but only the callouts and labels
        # belonging to this explicitly captioned area of the drawing body.
        ev=[i.evidence for i in items if i.box[0]>=left]
        for node in group:
            ev.extend(node.evidence)
            ev.extend(i.evidence for i in items if abs(i.box[0]-node.box[0])<20 and 0<=node.box[1]-i.box[3]<28)
        ev.append(captions[index][1].evidence)
        out.append((replace(page,evidence=ev),captions[index]))
    return out


def choose_segment(candidates,slot,nodes,caption):
    groups={}
    for c in candidates:
        p=split_field(c.field)
        if p and p[1]==slot and p[0] in {'coordinates_from','coordinates_to','scheme_point','segment_section'}:
            groups.setdefault(p[2],[]).append(c)
    values={n.value for n in nodes};exact=[];partial=[]
    for segment,cs in groups.items():
        labels={c.value for c in cs if split_field(c.field)[0]=='segment_section'}
        if caption and labels and caption[0] not in labels:continue
        points={normalize_point(c.value) for c in cs if split_field(c.field)[0] in {'coordinates_from','coordinates_to','scheme_point'} and valid_point(c.value)}
        claimed_points={normalize_point(c.value) for c in cs if valid_point(c.value) and any(e.method in {'scheme-material-callout','scheme-single-callout','cloud-vision-verified','local-vision-verified'} for e in c.evidence)}
        if values and values==claimed_points:exact.append(segment);continue
        if values and values==points:exact.append(segment)
        claimed=any(e.method in {'scheme-material-callout','scheme-single-callout','cloud-vision-verified','local-vision-verified'} for c in cs for e in c.evidence)
        if not claimed and values&points:partial.append(segment)
    if len(exact)==1:return exact[0]
    if len(partial)==1:return partial[0]
    if not groups:return 1
    if len(groups)==1:
        segment,cs=next(iter(groups.items()))
        if not any(c.field.startswith('segment_section') or e.method in {'scheme-material-callout','scheme-single-callout','cloud-vision-verified','local-vision-verified'} for c in cs for e in c.evidence):return segment
    return max(groups)+1

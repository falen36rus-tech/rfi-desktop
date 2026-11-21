"""Document-local repeated requisites, with stable keys for saved/exported values."""
import re

FIELDS=('material','material_size','coordinates_from','coordinates_to','scheme_point','segment_section','quantity_design','quantity_rfi','material_unit')
VERSION=4


def split_field(key):
    match=re.fullmatch(r'('+'|'.join(FIELDS)+r')(?:__(\d+))?(?:__(\d+))?',key)
    if not match:return None
    base,slot,segment=match.groups()
    slot,segment=int(slot or 1),int(segment or 1)
    if slot<1 or segment<1 or (segment>1 and base not in {'coordinates_from','coordinates_to','scheme_point','segment_section'}):return None
    return base,slot,segment


def field_key(base,slot=1,segment=1):
    return base+(f'__{slot}' if slot>1 or segment>1 else '')+(f'__{segment}' if segment>1 else '')


def base_field(key):
    parts=split_field(key)
    return parts[0] if parts else key


def field_label(key,numbered=False):
    from .models import HEADER_FIELDS,OMITTED_HEADER_FIELDS
    parts=split_field(key)
    if not parts:return HEADER_FIELDS.get(key,key)
    base,slot,segment=parts
    label=HEADER_FIELDS[base]
    if numbered or slot>1 or segment>1:
        label+=f' {slot}'+(f'.{segment}' if segment>1 else '')
    return label


def layout(project):
    from .models import HEADER_FIELDS,OMITTED_HEADER_FIELDS
    known=[*project.header,*(c.field for c in project.candidates)]
    slots={1:{1}}
    for key in known:
        if parts:=split_field(key):
            slots.setdefault(parts[1],{1}).add(parts[2])
    numbered=len(slots)>1
    out=[];placed=False
    for key in HEADER_FIELDS:
        if key not in FIELDS:
            out.append((key,field_label(key)));continue
        if placed:continue
        placed=True
        for slot,segments in sorted(slots.items()):
            name=field_key('material',slot);out.append((name,field_label(name,numbered)))
            for segment in sorted(segments):
                section=field_key('segment_section',slot,segment)
                if section in known:
                    label=field_label(section,numbered or len(segments)>1)
                    if len(segments)>1 and segment==1:label+='.1'
                    out.append((section,label))
                for base in ('coordinates_from','coordinates_to'):
                    key=field_key(base,slot,segment)
                    label=field_label(key,numbered or len(segments)>1)
                    if len(segments)>1 and segment==1:label+='.1'
                    out.append((key,label))
                point=field_key('scheme_point',slot,segment)
                if point in known:out.append((point,field_label(point,numbered or len(segments)>1)))
            for base in ('material_size','quantity_design','quantity_rfi','material_unit'):
                key=field_key(base,slot);out.append((key,field_label(key,numbered)))
    out.extend((key,key) for key in project.header if key not in HEADER_FIELDS and key not in OMITTED_HEADER_FIELDS and not split_field(key))
    return out


def known_field(key):
    from .models import HEADER_FIELDS
    return key in HEADER_FIELDS or split_field(key) is not None


def shift_slots(candidates,offset):
    if not offset:return
    for candidate in candidates:
        if parts:=split_field(candidate.field):
            candidate.field=field_key(parts[0],parts[1]+offset,parts[2])


def max_slot(candidates):
    return max((p[1] for c in candidates if (p:=split_field(c.field))),default=0)

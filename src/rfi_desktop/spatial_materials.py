"""Material-owned coordinate callouts and hatched casing extents on schemes."""
from dataclasses import dataclass
import re

from .form_parser import _items,_without_overlay_duplicates
from .supplied_fields import components
from .scheme_coordinates import _strict_parts,_caption


@dataclass
class Node:
    value:str
    box:tuple
    evidence:list


@dataclass
class MaterialRange:
    kind:str
    name:str
    points:tuple
    evidence:list
    reason:str


def reading_items(page):
    items=_without_overlay_duplicates(_items(page))
    fine=[i for i in items if i.evidence.method=='scheme-coordinate-consensus-v1']
    return [i for i in items if i in fine or not any(i.evidence.bbox==f.evidence.bbox for f in fine)]


def callout_nodes(page):
    source_items=reading_items(page);items=[]
    source_items.sort(key=lambda i:('consensus' not in i.evidence.method,'callout-text' not in i.evidence.method,i.box[1],i.box[0]))
    for item in source_items:
        parts=_strict_parts(item.text)
        if parts and any(tuple(p.value for p in parts)==tuple(p.value for p in _strict_parts(other.text)) and
            abs(item.box[0]-other.box[0])<max(4,(item.box[3]-item.box[1])*.4) and
            abs(item.box[1]-other.box[1])<max(4,(item.box[3]-item.box[1])*.4) for other in items):continue
        items.append(item)
    items.sort(key=lambda i:(i.box[1],i.box[0]))
    out=[];used=set()
    for i,item in enumerate(items):
        if i in used:continue
        parts=_strict_parts(item.text)
        if len(parts)==2 and parts[0].axis!=parts[1].axis:
            out.append(Node(' — '.join(p.value for p in parts),item.box,[item.evidence]));used.add(i);continue
        if len(parts)!=1 or item.box[2]-item.box[0]<item.box[3]-item.box[1]:continue
        following=[]
        for j,other in enumerate(items):
            ps=_strict_parts(other.text)
            if j==i or j in used or len(ps)!=1 or ps[0].axis==parts[0].axis:continue
            gap=other.box[1]-item.box[3]
            if abs(item.box[0]-other.box[0])<12 and -2<=gap<=max(15,item.box[3]-item.box[1]):
                following.append((gap,j,other,ps[0]))
        if not following:continue
        following.sort(key=lambda v:v[0]);_,j,other,second=following[0]
        if len(following)>1 and abs(following[0][0]-following[1][0])<2:continue
        used.update((i,j));box=(min(item.box[0],other.box[0]),item.box[1],max(item.box[2],other.box[2]),other.box[3])
        out.append(Node(f'{parts[0].value} — {second.value}',box,[item.evidence,other.evidence]))
    return out


def cuff_ranges(document):
    """A two-seal detail must have its own specification and two callouts.

    Support rings distributed along the casing never inherit these point
    locations. Multiple seal models/callout sets remain unresolved.
    """
    from .table_parser import extract_page_rows
    from .material_groups import family
    result=[]
    for page in document.pages:
        if page.method=='skipped' or page.kind!='diagram':continue
        rows=[r for r in extract_page_rows(page,document.id,document.name) if family(r.material)=='cuff']
        if len(rows)!=1 or rows[0].quantity_detected.strip().replace(',','.') not in {'2','2.0','2.00'}:continue
        row=rows[0]
        # The specification occupies its own column; its incidental dimensions
        # are not callouts in the drawing body.
        boxes=[i.box for i in reading_items(page) if i.evidence in row.evidence]
        if not boxes:continue
        spec_left=min(b[0] for b in boxes)
        nodes=[n for n in callout_nodes(page) if n.box[2]<spec_left-5]
        if len(nodes)!=2:continue
        nodes.sort(key=lambda n:n.box[0])
        result.append(MaterialRange('cuff',row.material,tuple(n.value for n in nodes),
            [e for n in nodes for e in n.evidence]+list(row.evidence),
            'Две координатные выноски на деталировке манжет; позиция и количество проверены по спецификации этой схемы'))
    return result


def hatched_spans(image,scale):
    """Find intervals containing repeated diagonals in both directions."""
    import cv2,numpy as np
    mask=(np.asarray(image.convert('L'))<180).astype(np.uint8)*255
    positive=np.zeros(mask.shape[1],dtype=np.int32);negative=positive.copy()
    side=max(5,int(3*scale))|1
    for rise in [side//2,side-1]:
        for sign,target in [(1,positive),(-1,negative)]:
            kernel=np.zeros((side,side),np.uint8)
            first=(0,0 if sign>0 else rise);last=(side-1,rise if sign>0 else 0)
            cv2.line(kernel,first,last,1,1)
            opened=cv2.morphologyEx(mask,cv2.MORPH_OPEN,kernel)
            target+=np.sum(opened>0,axis=0).astype(np.int32)
    covered=((positive>0)&(negative>0)).astype(np.uint8)*255
    covered=cv2.morphologyEx(covered.reshape(1,-1),cv2.MORPH_CLOSE,np.ones((1,max(3,int(7*scale))),np.uint8))[0]
    indices=np.flatnonzero(covered)
    return [(g[0]/scale,g[-1]/scale) for g in np.split(indices,np.where(np.diff(indices)>1)[0]+1)
            if g.size and g[-1]-g[0]>=20*scale]


def case_ranges(document):
    from .rfi_rules import display_box
    from .models import Evidence
    import fitz
    from PIL import Image
    from pathlib import Path
    result=[]
    if not document.path or not Path(document.path).is_file():return result
    if not any(_caption(i.text) for p in document.pages for i in _items(p)):return result
    try:pdf=fitz.open(document.path)
    except (OSError,ValueError,RuntimeError):return result
    with pdf:
        for page in document.pages:
            if page.method=='skipped':continue
            items=reading_items(page)
            descriptions=[i for i in items if re.search(r'описан\w*\s+в\s+плане',i.text,re.I)]
            coordinates=[i for i in items if _caption(i.text)]
            designations=[i for i in items if re.search(r'обозн\w*\s+труб',i.text,re.I)]
            legends=[i for i in items if re.search(r'футляр',i.text,re.I) and not re.search(r'границ|транше',i.text,re.I)]
            if not descriptions or not coordinates or not designations or not legends:continue
            # Only complete factual nodes in the coordinate row can delimit a
            # casing; a good node is never paired with a guessed damaged one.
            coord=coordinates[0];top=coord.box[1]-18;bottom=coord.box[3]+18
            words=[i for i in items if i.box[0]>coord.box[2] and top<=(i.box[1]+i.box[3])/2<=bottom]
            words=[i for i in words if len(_strict_parts(i.text))==1 and '(' in i.text]
            words.sort(key=lambda i:i.box[0]);nodes=[]
            for n in range(len(words)-1):
                a,b=words[n:n+2];pa,pb=_strict_parts(a.text),_strict_parts(b.text)
                if not pa or not pb or pa[0].axis==pb[0].axis or b.box[0]-a.box[2]>7:continue
                nodes.append(Node(f'{pa[0].value} — {pb[0].value}',(a.box[0],min(a.box[1],b.box[1]),b.box[2],max(a.box[3],b.box[3])),[a.evidence,b.evidence]))
            if len(nodes)<2:continue
            desc=descriptions[0];designation=min(designations,key=lambda i:abs(i.box[1]-desc.box[1]))
            width=page.height if (page.rotation+page.ocr_rotation)%180 else page.width
            box=(max(desc.box[2],coord.box[2])+10,desc.box[1]-25,width*.77,designation.box[1]-3)
            if box[3]<=box[1] or box[2]<=box[0]:continue
            pix=pdf[page.number-1].get_pixmap(matrix=fitz.Matrix(3,3),clip=fitz.Rect(display_box(page,box)),alpha=False)
            picture=Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
            angle=(page.rotation+page.ocr_rotation)%360
            if angle:picture=picture.rotate(angle,expand=True)
            for left,right in hatched_spans(picture,3):
                left+=box[0];right+=box[0]
                starts=[n for n in nodes if abs((n.box[0]+n.box[2])/2-left)<12]
                ends=[n for n in nodes if abs((n.box[0]+n.box[2])/2-right)<12]
                if len(starts)!=1 or len(ends)!=1 or starts[0] is ends[0]:continue
                names=list(dict.fromkeys(i.text for i in legends))
                if len(names)!=1:continue
                evidence=[*starts[0].evidence,*ends[0].evidence,*[i.evidence for i in legends],
                    Evidence(document.id,page.number,display_box(page,(left,box[1],right,box[3])),
                             'Границы штрихованного футляра на виде в плане','scheme-casing-hatch')]
                result.append(MaterialRange('case',names[0],(starts[0].value,ends[0].value),evidence,
                    'Координатные колонки у двух границ штрихованного футляра на исполнительной схеме'))
    return result

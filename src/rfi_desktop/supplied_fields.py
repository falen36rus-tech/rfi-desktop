"""Runtime proposals from the supplied-material cell; no document-specific values."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import re

from .form_parser import _items, _without_overlay_duplicates
from .models import Candidate

# A construction grid component has a two-digit grid line and one axis letter.
# English B denotes the Russian grid axis Б, not the Cyrillic letter В.
_LATIN = str.maketrans('ABCEHKMOPTXY','АБСЕНКМОРТХУ')
_COMPONENT = re.compile(r'(?<![\d\w])(?P<grid>\d{2})\s*(?P<axis>[А-ЯЁABCEHKMOPTXY])\s*\+\s*(?P<number>\d+[.,]\d+)(?![\d\w])',re.I)
_CAPTION = re.compile(r'supplied\s+materia[li]|поставля[еёө]м\w*\s+мат[еёө]риал',re.I)
_LOCATION = re.compile(r'inspection\s+[li]ocation|место\s+проведения\s+инспекции',re.I)
_END = re.compile(r'result\s+of\s+inspection|результат\s+инспек|комментари|comments?|inspected\s*by|проверено|subcontractor.?s\s+qc|customer.?s\s+representative',re.I)
_MATERIAL = re.compile(r'\b(?:труба|трубы|труб[ау]\s*[:dд]|футляр|тройник|отвод|муфта|переходник|кольц\w*|манжет\w*|задвижк\w*|фланец|опор[аы]|клапан|кабель|песок|бетон|арматура)(?![А-Яа-яЁёA-Za-z])',re.I)
_EN_MATERIAL = re.compile(r'\b(?:pipe|tee|elbow|bend|coupling|cuff|support|valve|flange|cable|casing|bushing)\b|\bcase(?=\s*[:@Ø©D])',re.I)


@dataclass(frozen=True)
class GridPart:
    grid: str
    axis: str
    number: Decimal

    @property
    def value(self):
        # Decimal's fixed notation preserves every recognized fractional digit.
        # Pad shorter fractions for display; never quantize or round a value.
        value=format(self.number,'f')
        whole,_,fraction=value.partition('.')
        return f'{self.grid}{self.axis}+{whole},{fraction.ljust(2,"0")}'


def components(text):
    """Only restore separators/axis alphabet. Never substitute or invent digits."""
    return [GridPart(m['grid'],m['axis'].upper().translate(_LATIN),Decimal(m['number'].replace(',','.')))
            for m in _COMPONENT.finditer(text)]


def normalize_point(value):
    parts=components(value)
    if len(parts)!=2 or parts[0].axis==parts[1].axis:
        return None
    return ' — '.join(p.value for p in parts)


def valid_point(value):
    normalized=normalize_point(value)
    # Reject extra OCR debris or additional endpoints in an accepted value.
    residue=_COMPONENT.sub('',value)
    return normalized is not None and not re.sub(r'[\s—–;,/()\-]','',residue)


def supplied_blocks(page):
    """Locate by labels/geometry on any page, not by page number or filename."""
    items=_without_overlay_duplicates(_items(page))
    labels=[i for i in items if _CAPTION.search(i.text)]
    width=page.height if (page.rotation+page.ocr_rotation)%180 else page.width
    height=page.width if (page.rotation+page.ocr_rotation)%180 else page.height
    used=[]
    for anchor in sorted(labels,key=lambda i:i.box[1]):
        if any(abs(anchor.box[1]-top)<30 for top in used):continue
        used.append(anchor.box[1])
        # On some forms the left caption is vertically centred in a tall cell.
        # The supplied content begins directly below the inspection-location row.
        locations=[i for i in items if i.box[1]<anchor.box[1] and i.box[0]<width*.5 and _LOCATION.search(i.text)]
        top=max((i.box[3] for i in locations),default=anchor.box[1]-4)+1
        end=min((i.box[1] for i in items if i.box[1]>anchor.box[1]+10 and _END.search(i.text)),default=height*.965)
        # The field may be a left-hand table label or a full-width heading.
        label_only=len(_CAPTION.sub('',anchor.text).strip(' ,:/№tagTAGNo.noматериал'))<35
        left=anchor.box[2]+1 if label_only and anchor.box[2]<width*.58 else anchor.box[0]
        content=[i for i in items if i not in labels and i.box[0]>=left-4
                 and top<=i.box[1]<end-1 and not _END.search(i.text)]
        if not label_only:content.insert(0,anchor)
        if content:yield content


def _lines(page,items):
    from .extraction import _line_groups
    return [(" ".join(e.text for e in group),list(group)) for group in _line_groups(
        [i.evidence for i in items],angle=(page.rotation+page.ocr_rotation)%360,width=page.width,height=page.height)]


def _ranges(lines):
    """Two paired axes in textual order; never order endpoints numerically."""
    out=[]
    for index,(text,evidence) in enumerate(lines):
        parts=components(text)
        sources=list(evidence)
        # A range can wrap to the next printed line within the same cell.
        wrapped=(bool(re.search(r'(?:;|\bдо|\bto)\s*$',text,re.I)) or
                 (index+1<len(lines) and bool(re.match(r'^\s*(?:до|to)\b',lines[index+1][0],re.I))))
        if wrapped and len(parts)==2 and index+1<len(lines) and len(components(lines[index+1][0]))==2:
            parts+=components(lines[index+1][0]);sources+=lines[index+1][1]
        if len(parts)<4 or len(parts)%4:continue
        # Some descriptions list several separate segments on the same line.
        # Preserve each stated range, rather than inventing one overall extent.
        for offset in range(0,len(parts),4):
            pair=parts[offset:offset+4]
            if pair[0].axis==pair[1].axis or pair[2].axis==pair[3].axis:continue
            if (pair[0].axis,pair[1].axis)!=(pair[2].axis,pair[3].axis):continue
            out.append((pair,sources))
    return out


def _materials(lines):
    output=[]
    for index,(text,evidence) in enumerate(lines):
        # Prefer the actual Russian material name, not the work description,
        # document identifiers, coordinate lines, or the English translation.
        if components(text) or re.search(r'сварочно.{0,12}монтаж|укладк\w*\s+трубопровод|laying\s+the\s+pipeline|welding\s+and',text,re.I):continue
        russian=len(re.findall('[А-Яа-яЁё]',text))
        english=len(re.findall('[A-Za-z]',text))
        if russian<5 or not _MATERIAL.search(text):continue
        if english>russian*1.5 and re.search(r'\b(?:the|according|with|steel|pipe)\b',text,re.I):continue
        value=re.sub(r'^\s*(?:\d+[.)]\s*)?','',text).strip()
        # Remove labels preceding an actual material on the same line.
        if re.search(r'стыка|joint',value,re.I):
            start=_MATERIAL.search(value)
            if start:value=value[start.start():]
        sources=list(evidence)
        for following,extra in lines[index+1:index+3]:
            if components(following) or _MATERIAL.search(following):break
            if re.match(r'^(?:ГОСТ|ТУ|SDR|ст\s*\d|толщин|с\s+наруж|покрыти|в\s+комплекте|из\s+|с\s+хомут|[DДØ]?\s*\d+[.,]?\d*\s*[xх×])',following,re.I):
                value+=' '+following;sources+=extra
            else:break
        output.append((value,sources))
    if not output:
        output=[(text,evidence) for text,evidence in lines if _EN_MATERIAL.search(text)
                and not components(text) and not re.search(r'welding|laying\s+the',text,re.I)]
    return output


def parse_supplied_fields(pages):
    output=[];found_range=False;fallback=[]
    for page in pages:
        if page.method=='skipped':continue
        blocks=list(supplied_blocks(page))
        for block in blocks:
            lines=_lines(page,block)
            ranges=_ranges(lines)
            unique={tuple((p.grid,p.axis,p.number) for p in parts) for parts,_ in ranges}
            agreement=len(ranges)>1 and len(unique)==1
            for parts,evidence in ranges:
                found_range=True
                reason=('Координаты диапазона в порядке исходного описания. '+
                    ('Повторные записи координат в ячейке совпадают. ' if agreement else
                     'В ячейке несколько разных диапазонов или расхождение чтения; требуется выбор по оригиналу. ' if len(unique)>1 else
                     'Повторное чтение диапазона не подтверждено. ')+
                    'Все распознанные дробные знаки сохранены без округления; требуется сверка.')
                for field,pair in [('coordinates_from',parts[:2]),('coordinates_to',parts[2:])]:
                    output.append(Candidate(field,' — '.join(p.value for p in pair),evidence,True,reason))
            for material,evidence in _materials(lines):
                output.append(Candidate('material',material,evidence,True,'Материал из ячейки «Поставляемый материал»; требуется сверка полного названия.'))
        # A scheme without an explicit range can offer points, but cannot assign
        # start/end based on numerical sorting or on its position on the sheet.
        if page.kind=='diagram' or re.search(r'схем[аы]|scheme|diagram',page.text,re.I):
            for text,evidence in _lines(page,_without_overlay_duplicates(_items(page))):
                if point:=normalize_point(text):fallback.append((point,evidence))
    if not found_range:
        for point,evidence in fallback:
            for field in ('coordinates_from','coordinates_to'):
                output.append(Candidate(field,point,evidence,True,'Точка со схемы; направление от/до не определено. Выберите назначение по оригиналу.'))
    from .field_parser import merge_candidates
    return merge_candidates(output)


def add_missing_supplied_candidates(project):
    """Upgrade an old session from its existing page OCR, without running OCR."""
    if project.supplied_fields_initialized:
        return False
    project.supplied_fields_initialized=True
    missing={'coordinates_from','coordinates_to','material'}-{c.field for c in project.candidates}
    added=[]
    if missing:
        for document in project.documents:
            added.extend(c for c in parse_supplied_fields(document.pages) if c.field in missing)
    if added:
        from .field_parser import merge_candidates
        project.candidates=merge_candidates([*project.candidates,*added])
        project.header_reviewed=False
    return bool(added)

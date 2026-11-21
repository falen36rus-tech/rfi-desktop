"""Compare complete, material-owned scheme ranges with the RFI description.

Numbers and axis letters are never repaired by guessing. A damaged endpoint,
ambiguous material designation or ambiguous segment leaves the RFI pair in use.
"""
from dataclasses import dataclass, field
import re

from .models import Candidate, Evidence
from .form_parser import _items, _without_overlay_duplicates
from .material_fields import split_field, field_key
from .supplied_fields import components, valid_point, normalize_point, _COMPONENT


def scheme_only_candidates(document,candidates):
    pages={p.number for p in document.pages if p.kind=='diagram' and p.method!='skipped'}
    result=[]
    for candidate in candidates:
        parts=split_field(candidate.field)
        if parts and parts[0] in {'coordinates_from','coordinates_to','scheme_point'}:
            evidence=[e for e in candidate.evidence if e.page in pages and e.document_id==document.id]
            if not evidence:continue
            candidate.evidence=evidence
        result.append(candidate)
    return result


@dataclass
class SchemeTable:
    page: object
    caption: object
    cells: list
    materials: list = field(default_factory=list)
    points: list = field(default_factory=list)
    evidence: list = field(default_factory=list)
    readable: bool = False
    reason: str = ''


def _caption(text):
    text=re.sub(r'[^а-яёa-z0-9]+',' ',text.casefold()).strip()
    # Caption OCR can be imperfect; coordinate values below remain strict.
    return bool(re.search(r'координат\w*\s+(?:оси\s*труб|пред\w*\s+уч[а-я]+)',text))


def _coordinate_like(text):
    return bool('+' in text and re.search(r'\d',text))


def _strict_parts(text):
    parts=components(text)
    residue=_COMPONENT.sub('',text)
    return parts if parts and not re.sub(r'[\s()\[\],;/—–-]','',residue) else []


def _tables(page):
    items=_without_overlay_duplicates(_items(page))
    # A successful regional reread supersedes only its own original word.
    fine=[i for i in items if i.evidence.method in {'scheme-coordinate-axis-v1','scheme-coordinate-axis-v2','scheme-coordinate-consensus-v1'}]
    items=[i for i in items if i in fine or not any(i.evidence.bbox==f.evidence.bbox for f in fine)]
    anchors=[i for i in items if _caption(i.text)]
    # The factual subtitle can locate a row when its project caption failed OCR.
    # When both survived, use one anchor for that same physical row.
    anchors=[i for i in anchors if 'проектн' in i.text.casefold() or not any(
             'проектн' in j.text.casefold() and abs(j.box[1]-i.box[1])<30 for j in anchors)]
    for caption in anchors:
        subtitles=[i for i in items if i.box[0]<caption.box[2]+10
                   and caption.box[1]-2<=i.box[1]<=caption.box[3]+18
                   and re.search(r'координат',i.text,re.I)]
        top=min(i.box[1] for i in [caption,*subtitles])-10
        bottom=max(i.box[3] for i in [caption,*subtitles])+10
        cells=[i for i in items if i.box[0]>=caption.box[2]+3
               and top<=(i.box[1]+i.box[3])/2<=bottom
               and (_coordinate_like(i.text) or components(i.text))]
        if not cells:
            yield SchemeTable(page,caption,[],reason='Строка схемы найдена, координаты не прочитаны')
            continue
        # Both horizontal text and vertical coordinate words are ordered by
        # physical node columns, never by the numeric value of the coordinates.
        cells.sort(key=lambda i:(round(i.box[0]/3),i.box[1]))
        from .material_groups import family, size
        materials=list(dict.fromkeys(i.text for i in items if i.box[3]<top
                     and family(i.text) and size(i.text) and not components(i.text)))
        table=SchemeTable(page,caption,cells,materials)
        _read(table)
        yield table


def _read(table):
    actual=any('(' in c.text or '[' in c.text for c in table.cells)
    chosen=[c for c in table.cells if not actual or '(' in c.text or '[' in c.text]
    parts=[];evidence=[table.caption.evidence];bad=False
    for cell in chosen:
        found=_strict_parts(cell.text)
        if not found:bad=True
        parts.extend(found);evidence.append(cell.evidence)
    points=[]
    for n in range(0,len(parts)-1,2):
        a,b=parts[n:n+2]
        if a.axis==b.axis:bad=True;continue
        points.append(f'{a.value} — {b.value}')
    if len(parts)%2:bad=True
    if points and any(tuple(p.axis for p in components(v))!=tuple(p.axis for p in components(points[0])) for v in points):bad=True
    table.points=points
    table.evidence=evidence
    table.readable=not bad and len(points)>=2
    table.reason=('В строке схемы есть неполные или неразборчивые координаты' if not table.readable
                  else 'Фактические координаты в скобках' if actual else 'Координаты из строки схемы')


def probe_scheme_coordinates(document,engine,cancel_event=None):
    """Retry only damaged coordinate words, once per saved OCR page.

    Retain the original evidence; a valid reread gets its own source marker.
    A failed reread is cached too, avoiding repeated work on future imports.
    """
    if not document.path or not engine:return
    import fitz
    import io
    from PIL import Image
    from .rfi_rules import display_box
    from .page_cache import save_page
    pdf=None
    def check_cancelled():
        if cancel_event is not None and cancel_event.is_set():
            from .ocr import OCRCancelled
            raise OCRCancelled('Распознавание координат отменено')
    try:
        for page in document.pages:
            check_cancelled()
            if page.method=='skipped':continue
            # A callout is often a tiny block in the large drawing body. Read
            # both axes and its label together, rather than only a damaged word.
            if page.kind=='diagram' and hasattr(engine,'recognize'):
                from .drawing_specs import is_spec_heading
                items=_without_overlay_duplicates(_items(page))
                headings=[i for i in items if is_spec_heading(i.text)]
                markers=[e.bbox for e in page.evidence if e.method=='scheme-callout-region-v1']
                if headings and not any(_caption(i.text) for i in items):
                    left=min(i.box[0] for i in headings)
                    regions=[]
                    for item in items:
                        tag=bool(re.fullmatch(r'[A-ZА-Я0-9]+(?:-[A-ZА-Я0-9]+){2,}',item.text,re.I))
                        if not (_coordinate_like(item.text) or tag) or item.box[2]>=left-5:continue
                        box=(max(0,item.box[0]-22),max(0,item.box[1]-(5 if tag else 24)),min(left-5,item.box[2]+22),item.box[3]+(55 if tag else 30))
                        if any(abs(box[0]-other[0])<25 and abs(box[1]-other[1])<35 for other in regions):continue
                        proposed=display_box(page,box)
                        if any(abs((proposed[0]+proposed[2]-m[0]-m[2])/2)<16 and
                               abs((proposed[1]+proposed[3]-m[1]-m[3])/2)<16 for m in markers):continue
                        regions.append(box)
                    for box in regions:
                        check_cancelled()
                        if pdf is None:pdf=fitz.open(document.path)
                        pix=pdf[page.number-1].get_pixmap(matrix=fitz.Matrix(6,6),clip=fitz.Rect(display_box(page,box)),alpha=False)
                        if not pix.width or not pix.height:continue
                        picture=Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
                        angle=(page.rotation+page.ocr_rotation)%360
                        if angle:picture=picture.rotate(angle,expand=True)
                        stream=io.BytesIO();picture.save(stream,format='PNG')
                        reread=engine.recognize(stream.getvalue(),cancel_event=cancel_event)
                        for word in reread.words:
                            if not word.text.strip():continue
                            x0,y0,x1,y1=word.bbox
                            reading=(box[0]+x0/6,box[1]+y0/6,box[0]+x1/6,box[1]+y1/6)
                            # These words are ordinary OCR until independently
                            # checked; no numeric repair or confidence acceptance.
                            page.evidence.append(Evidence(document.id,page.number,display_box(page,reading),word.text,'scheme-callout-text-v1'))
                        page.evidence.append(Evidence(document.id,page.number,display_box(page,box),'Перечитана координатная выноска','scheme-callout-region-v1'))
            # Read the entire coordinate row at higher resolution. Original
            # whole-page OCR can merge two vertical axes into an unreadable '0'.
            if hasattr(engine,'recognize') and not any(e.method=='scheme-coordinate-region-v2' for e in page.evidence):
                items=_without_overlay_duplicates(_items(page))
                anchors=[i for i in items if _caption(i.text)]
                # One physical row, even when both captions were recognized.
                anchors=[a for n,a in enumerate(anchors) if not any(abs(a.box[1]-b.box[1])<30 for b in anchors[:n])]
                for anchor in anchors:
                    if pdf is None:pdf=fitz.open(document.path)
                    reading_width=page.height if (page.rotation+page.ocr_rotation)%180 else page.width
                    box=(anchor.box[2]+10,anchor.box[1]-18,reading_width*.97,anchor.box[3]+18)
                    if box[2]<=box[0]:continue
                    crop=display_box(page,box)
                    pix=pdf[page.number-1].get_pixmap(matrix=fitz.Matrix(6,6),clip=fitz.Rect(crop),alpha=False)
                    picture=Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
                    angle=(page.rotation+page.ocr_rotation)%360
                    if angle:picture=picture.rotate(angle,expand=True)
                    for turn in (90,270):
                        rotated=picture.rotate(turn,expand=True)
                        stream=io.BytesIO();rotated.save(stream,format='PNG')
                        result=engine.recognize(stream.getvalue(),cancel_event=cancel_event)
                        from types import SimpleNamespace
                        transform=SimpleNamespace(width=picture.width,height=picture.height,rotation=turn,ocr_rotation=0)
                        for word in result.words:
                            if not _coordinate_like(word.text):continue
                            x0,y0,x1,y1=display_box(transform,word.bbox)
                            reading=(box[0]+x0/6,box[1]+y0/6,box[0]+x1/6,box[1]+y1/6)
                            method='scheme-coordinate-axis-v2' if _strict_parts(word.text) else 'scheme-coordinate-regional-raw-v2'
                            page.evidence.append(Evidence(document.id,page.number,display_box(page,reading),word.text,method))
                    page.evidence.append(Evidence(document.id,page.number,display_box(page,box),'Coordinate row reread','scheme-coordinate-region-v2'))
            pending=[]
            attempted={tuple(e.bbox) for e in page.evidence if e.bbox and e.method in
                       {'scheme-coordinate-probe-v1','scheme-coordinate-axis-v1'}}
            for table in _tables(page):
                for cell in table.cells:
                    if not _strict_parts(cell.text) and tuple(cell.evidence.bbox) not in attempted:
                        pending.append(cell);attempted.add(tuple(cell.evidence.bbox))
            # Point callouts are also coordinates; they need not be inside a
            # profile table. Use the same strict verification on scheme pages.
            if page.kind=='diagram':
                for item in _items(page):
                    if _coordinate_like(item.text) and not _strict_parts(item.text) and tuple(item.evidence.bbox) not in attempted:
                        pending.append(item);attempted.add(tuple(item.evidence.bbox))
            if not pending:
                save_page(document.sha256,page)
                continue
            if pdf is None:pdf=fitz.open(document.path)
            native_jobs=[];native_sources=[]
            for cell in pending:
                check_cancelled()
                box=cell.box
                # Crop in the displayed page coordinates, then restore the
                # reading orientation before rotating vertical text.
                crop=display_box(page,(box[0]-1,box[1]-1,box[2]+1,box[3]+1))
                pix=pdf[page.number-1].get_pixmap(matrix=fitz.Matrix(6,6),clip=fitz.Rect(crop),alpha=False)
                picture=Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
                angle=(page.rotation+page.ocr_rotation)%360
                if angle:picture=picture.rotate(angle,expand=True)
                variants=[]
                for turn in ([90,270] if picture.height>picture.width*1.5 else [0]):
                    stream=io.BytesIO();picture.rotate(turn,expand=True).save(stream,format='PNG')
                    result=engine.recognize_line(stream.getvalue(),cancel_event=cancel_event)
                    text=' '.join(word.text for word in result.words)
                    if _strict_parts(text):variants.append(text)
                unique={tuple(p.value for p in _strict_parts(t)):t for t in variants}
                if len(unique)==1:
                    page.evidence.append(Evidence(document.id,page.number,cell.evidence.bbox,
                        next(iter(unique.values())),'scheme-coordinate-axis-v1'))
                else:
                    page.evidence.append(Evidence(document.id,page.number,cell.evidence.bbox,
                        cell.text,'scheme-coordinate-probe-v1'))
                    # Preserve RapidOCR's digits. Only an independently read
                    # axis letter may complete a failed single-axis word.
                    source=cell.text
                    # The natural orientation is normally 90 degrees for a
                    # vertical word; native OCR verifies the whole crop too.
                    image=picture.rotate(90,expand=True) if picture.height>picture.width*1.5 else picture
                    native_jobs.append(image);native_sources.append((cell,source))
            # A previous local retry must not prevent the new independent pass.
            native_done={tuple(e.bbox) for e in page.evidence if e.bbox and e.method in {'scheme-coordinate-native-attempt-v1','scheme-coordinate-consensus-v1'}}
            if native_jobs:
                from .native_ocr import recognize_images,verified_axis
                lines=recognize_images(native_jobs,cancel_event)
                check_cancelled()
                for (cell,source),readings in zip(native_sources,lines):
                    if tuple(cell.evidence.bbox) in native_done:continue
                    values={v for line in readings if (v:=verified_axis(source,line['text']))}
                    if len(values)==1:
                        text=next(iter(values))
                        page.evidence.append(Evidence(document.id,page.number,cell.evidence.bbox,text,'scheme-coordinate-consensus-v1'))
                    page.evidence.append(Evidence(document.id,page.number,cell.evidence.bbox,
                        'Independent Russian axis verification','scheme-coordinate-native-attempt-v1'))
            save_page(document.sha256,page)
    finally:
        if pdf is not None:pdf.close()


def _same_product(name,other):
    from .material_groups import family,size,dimensions
    if not family(name) or family(name)!=family(other) or not size(name) or size(name)!=size(other):return False
    a,b=dimensions(name),dimensions(other)
    return not (a and b and a!=b)


def prefer_scheme_coordinates(documents,candidates):
    """Return proposals with one entire source per pair, after correction memory."""
    tables=[(doc,table) for doc in documents for p in doc.pages if p.method!='skipped' for table in _tables(p)]
    from .spatial_materials import cuff_ranges,case_ranges
    spatial=[(doc,source) for doc in documents for source in [*cuff_ranges(doc),*case_ranges(doc)]]
    if not tables and not spatial:
        from .drawing_callouts import prefer_callout_coordinates
        return prefer_callout_coordinates(documents,candidates)
    materials={}
    for c in candidates:
        key=split_field(c.field)
        if key and key[0]=='material':materials.setdefault(key[1],[]).append(c)
    result=list(candidates)
    for slot,names in materials.items():
        from .material_groups import family,is_case,size
        owner_ids={e.document_id for c in names for e in c.evidence}
        def belongs(source,values):
            if source.kind=='case':return any((is_case(c.value) or 'Назначение: футляр' in c.reason) and _same_product(c.value,source.name) for c in values)
            return any(family(c.value)=='cuff' and (not size(c.value)
                         or _same_product(c.value,source.name)) for c in values)
        specific=[]
        for doc,source in spatial:
            if owner_ids and doc.id not in owner_ids:continue
            owners=[number for number,values in materials.items() if belongs(source,values)
                    and (not owner_ids or any(e.document_id==doc.id for c in values for e in c.evidence))]
            if owners==[slot]:specific.append(source)
        relevant=[]
        for doc,table in tables:
            if owner_ids and doc.id not in owner_ids:
                # Separate drawings are allowed, another RFI is not.
                from .supplied_fields import supplied_blocks
                if any(list(supplied_blocks(p)) for p in doc.pages):continue
            owner_case=any(is_case(c.value) or 'Назначение: футляр' in c.reason for c in names)
            matches=[m for m in table.materials if is_case(m)==owner_case and any(_same_product(c.value,m) for c in names)]
            if matches and all(any(_same_product(m,other) and is_case(m)==is_case(other) for m in matches) for other in table.materials):
                relevant.append(table)
        segments={p[2] for c in result if (p:=split_field(c.field)) and p[1]==slot and p[0].startswith('coordinates_')}
        if not segments and (relevant or specific):segments={1}
        for segment in sorted(segments):
            fk,tk=field_key('coordinates_from',slot,segment),field_key('coordinates_to',slot,segment)
            old=[c for c in result if c.field in {fk,tk}]
            if {c.field for c in old if any(e.method in {'cloud-vision-verified','local-vision-verified'} for e in c.evidence)}=={fk,tk}:continue
            starts={normalize_point(c.value) for c in old if c.field==fk and valid_point(c.value)}
            ends={normalize_point(c.value) for c in old if c.field==tk and valid_point(c.value)}
            options=[]
            for source in specific:
                pair=source.points
                if pair[1] in starts and pair[0] in ends:pair=pair[::-1]
                if len(segments)==1 or pair[0] in starts and pair[1] in ends:options.append((pair,source))
            for table in ([] if options else relevant):
                if not table.readable:continue
                owners={other_slot for other_slot,other_names in materials.items()
                        if any(_same_product(c.value,m) for c in other_names for m in table.materials)}
                # Multiple nodes/segments require both description endpoints to
                # identify the presented interval unambiguously. Two-node tables
                # can correct a mismatch, if the material has only one interval.
                if len(table.points)==2 and len(segments)==1 and len(owners)==1:
                    pair=tuple(table.points)
                    if pair[1] in starts and pair[0] in ends:pair=pair[::-1]
                    options.append((pair,table))
                else:
                    for a in starts:
                        for b in ends:
                            if a!=b and table.points.count(a)==table.points.count(b)==1:
                                options.append(((a,b),table))
            pairs={pair for pair,_ in options}
            if len(pairs)==1:
                pair=next(iter(pairs));sources=[]
                for option,table in options:
                    if option==pair:sources.extend(table.evidence)
                comparison=('Совпадает с описанием RFI' if pair[0] in starts and pair[1] in ends else
                            'Расходится с описанием RFI; проверьте обе записи' if starts or ends else
                            'В описании RFI полный диапазон не найден')
                if len(starts)==len(ends)==1:
                    comparison+=f'. RFI: {next(iter(starts))} → {next(iter(ends))}'
                previous=next((c.reason for c in old if c.reason.startswith('Приоритет схемы:')),None)
                origin=next(source.reason for option,source in options if option==pair)
                result=[c for c in result if c.field not in {fk,tk}]
                for key,value in zip((fk,tk),pair):
                    result.append(Candidate(key,value,list(sources),True,
                        previous or f'Приоритет схемы: {origin}. {comparison}. Требуется сверка с оригиналом.'))
            else:
                reason=('Обнаружены разные диапазоны схем; однозначное сопоставление не выполнено' if len(pairs)>1 else
                        'Схема неразборчива либо связь строки с материалом/участком неоднозначна')
                for c in old:
                    # Idempotent across per-document and batch passes.
                    c.reason=c.reason.split(' Резервный источник:')[0]+f' Резервный источник: «Поставляемый материал». {reason}; цифры и буквы не подменялись.'
    from .drawing_callouts import prefer_callout_coordinates
    return prefer_callout_coordinates(documents,result)

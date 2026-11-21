"""Find QC/sign-off blocks on any page; keep ownership of participant dates."""
import io
import re
from datetime import datetime

import numpy as np
from PIL import Image

from .models import Candidate, Evidence
from .form_parser import _items, russian_work_name


def printed_russian_work(pdf_page, record, engine, cancel_event):
    """Recognize only the bilingual ITP cell, retaining Russian source lines."""
    saved = [e for e in record.evidence if e.method == "rfi-russian-work"]
    if saved:
        return Candidate("work_name", saved[0].text, saved, True, "Русское наименование из ячейки пункта ПИИ")
    items = _items(record)
    labels = [i for i in items if re.search(r"itp\s+activity|пункта\s+пии",i.text,re.I)]
    if not labels or not engine.available or not hasattr(engine,"recognize_line"):
        return None
    top, bottom = min(i.box[1] for i in labels), max(i.box[3] for i in labels)
    left = max(i.box[2] for i in labels)
    values = [i for i in items if i.box[0]>left and top-12 <= i.box[1] <= bottom and re.match(r"^\d+(?:\.\d+)+\s",i.text)]
    if not values:
        return None
    width = record.height if (record.rotation+record.ocr_rotation)%180 else record.width
    box = (min(i.box[0] for i in values)-3,min(i.box[1] for i in values)-3,width*.96,bottom)
    import fitz, cv2
    pixels = pdf_page.get_pixmap(matrix=fitz.Matrix(6,6),clip=fitz.Rect(display_box(record,box)),alpha=False)
    image = Image.open(io.BytesIO(pixels.tobytes("png"))).convert("RGB")
    angle=(record.rotation+record.ocr_rotation)%360
    if angle:
        image=image.rotate(angle,expand=True)
    mask=(np.asarray(image.convert("L"))<190).astype(np.uint8)*255
    for kernel in [(max(30,int(image.width*.7)),1),(1,max(15,int(image.height*.75)))]:
        mask=cv2.subtract(mask,cv2.morphologyEx(mask,cv2.MORPH_OPEN,np.ones((kernel[1],kernel[0]),np.uint8)))
    ys=np.flatnonzero(np.sum(mask>0,axis=1)>max(3,image.width*.004))
    groups=np.split(ys,np.where(np.diff(ys)>3)[0]+1)
    names=[]
    for group in groups:
        if not group.size or group[-1]-group[0]<5:
            continue
        y0,y1=max(0,int(group[0])-3),min(image.height,int(group[-1])+4)
        xs=np.flatnonzero(np.any(mask[y0:y1]>0,axis=0))
        if not xs.size:
            continue
        x0,x1=max(0,int(xs[0])-3),min(image.width,int(xs[-1])+4)
        stream=io.BytesIO();image.crop((x0,y0,x1,y1)).save(stream,format="PNG")
        result=engine.recognize_line(stream.getvalue(),cancel_event=cancel_event)
        for word in result.words:
            name=russian_work_name(word.text)
            if name:
                names.append(name)
    if names:
        text=" ".join(dict.fromkeys(names))
        source=Evidence(record.evidence[0].document_id,record.number,display_box(record,box),text,"rfi-russian-work")
        record.evidence.append(source)
        return Candidate("work_name",text,[source],True,"Русское наименование из ячейки пункта ПИИ; английский текст не подставляется")
    record.warnings.append("Русское наименование работы не распознано; требуется сверка ячейки пункта ПИИ.")
    return None


def date_value(text):
    text = text.strip()
    # Restore separators only, never repair digits or copy another participant's date.
    if not re.fullmatch(r"[0-9 .,/\-]+", text):
        return None
    digits = re.sub(r"\D", "", text)
    if len(digits) != 8:
        return None
    value = f"{digits[:2]}.{digits[2:4]}.{digits[4:]}"
    try:
        datetime.strptime(value, "%d.%m.%Y")
    except ValueError:
        return None
    return value


def short_date_value(text):
    """Keep a legible two-digit year as a proposal; never invent its century."""
    text = text.strip()
    if not re.fullmatch(r'[0-9 .,/\-]+',text):
        return None
    digits = re.sub(r'\D','',text)
    if len(digits) != 6:
        return None
    day,month,year = int(digits[:2]),int(digits[2:4]),int(digits[4:])
    try:
        datetime(2000+year,month,day)
    except ValueError:
        return None
    return f'{day:02}.{month:02}.{year:02}'


def display_box(page, box):
    a = (page.rotation + page.ocr_rotation) % 360
    x0, y0, x1, y1 = box
    if a == 90:
        return (page.width-y1, x0, page.width-y0, x1)
    if a == 180:
        return (page.width-x1, page.height-y1, page.width-x0, page.height-y0)
    if a == 270:
        return (y0, page.height-x1, y1, page.height-x0)
    return box


def detect_checkboxes(image, region, scale, min_side=4.5):
    """Return outer square boxes with interior ink scores; ignore printed labels."""
    import cv2
    x0, y0, x1, y1 = region
    gray = np.asarray(image.convert("L"))
    left, top = max(0, int(x0*scale)), max(0, int(y0*scale))
    right, bottom = min(gray.shape[1], int(x1*scale)), min(gray.shape[0], int(y1*scale))
    crop = gray[top:bottom, left:right]
    if not crop.size:
        return []
    rgb=np.asarray(image.convert('RGB'))[top:bottom,left:right]
    # A pale blue pen mark can be lighter than the grayscale threshold while
    # still being clearly colored. Include colored ink without darkening paper.
    colored=(rgb.max(axis=2)-rgb.min(axis=2)>24)&(rgb.min(axis=2)<235)
    binary = ((crop < 180)|colored).astype(np.uint8)*255
    contours, _ = cv2.findContours(binary, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if not (min_side*scale <= w <= 11*scale and min_side*scale <= h <= 11*scale and .65 <= w/h <= 1.5):
            continue
        patch = binary[y:y+h, x:x+w] > 0
        edge = max(2, int(min(w, h)*.16))
        border = [np.mean(np.any(patch[:edge, :], axis=0)),
                  np.mean(np.any(patch[-edge:, :], axis=0)),
                  np.mean(np.any(patch[:, :edge], axis=1)),
                  np.mean(np.any(patch[:, -edge:], axis=1))]
        if min(border) < .72:
            continue
        margin = max(2, int(min(w, h)*.27))
        interior = binary[y+margin:y+h-margin, x+margin:x+w-margin]
        if not interior.size:
            continue
        score = float(np.mean(interior > 0))
        box = ((left+x)/scale, (top+y)/scale, (left+x+w)/scale, (top+y+h)/scale)
        boxes.append((box, score, w*h))
    # The outer border and its inner contour are one checkbox, not two votes.
    result = []
    for box, score, area in sorted(boxes, key=lambda item: -item[2]):
        cx, cy = (box[0]+box[2])/2, (box[1]+box[3])/2
        if any(abs(cx-(b[0]+b[2])/2)<3 and abs(cy-(b[1]+b[3])/2)<3 for b, _ in result):
            continue
        result.append((box, score))
    return result


def selected_option(image, region, scale, labels, *, vertical=False, min_side=4.5):
    boxes = detect_checkboxes(image, region, scale, min_side)
    boxes.sort(key=lambda b: (b[0][1] if vertical else b[0][0]))
    if len(boxes) != len(labels):
        return None
    marked = [(label, box, score) for label, (box, score) in zip(labels, boxes) if score >= .17]
    if len(marked) != 1 or any(.06 < score < .17 for _, score in boxes):
        return None
    return marked[0]


def option_checkboxes(image,region,scale,items,min_side=4.5):
    """Exclude closed letter contours inside a printed option caption.

    A real checkbox is at/before the caption's start. An 'o' halfway through
    'Laboratory' must not become a second marked checkbox.
    """
    boxes=detect_checkboxes(image,region,scale,min_side)
    def inside_letter(box):
        cy=(box[1]+box[3])/2
        if any(abs(box[0]-item.box[0])<=12 and item.box[1]-1<=cy<=item.box[3]+1 for item in items):
            return False
        return any(box[0]>item.box[0]+12 and box[2]<=item.box[2]+1
                   and item.box[1]-1<=cy<=item.box[3]+1
                   for item in items if len(item.text.strip())>3)
    return [(box,score) for box,score in boxes if not inside_letter(box)]


def form_captions(items,field):
    """Find bilingual form rows, including captions split across OCR lines."""
    from .field_parser import LABELS
    pattern=LABELS[field]
    result=[]
    for item in items:
        text=re.sub(r'\s+',' ',item.text)
        if re.search(pattern,text,re.I):result.append(item);continue
        following=[other for other in items if other is not item and
                   abs(other.box[0]-item.box[0])<25 and item.box[3]-2<=other.box[1]<=item.box[3]+12]
        for other in following:
            match=re.search(pattern,text+' '+other.text,re.I)
            if match and match.start()<len(text) and match.end()>len(text)+1:
                result.extend((item,other));break
    return list({id(i):i for i in result}.values())


def semantic_option(image, region, scale, items, field, *, min_side=4.5, all_marked=False):
    """Associate the marked square with its caption, even if option order changes."""
    boxes = option_checkboxes(image,region,scale,items,min_side)
    marked = [(box,score) for box,score in boxes if score >= .17]
    if not marked or (not all_marked and len(marked) != 1) or any(.06 < score < .17 for _, score in boxes):
        return [] if all_marked else None
    patterns = {
        'control_point': [(r'^H$','H'),(r'^W$','W'),(r'^S$','S'),(r'^R$','R')],
        'inspection_location': [(r'\bshop\b|склад','Склад'),(r'\bsite\b|площадка','Площадка'),
                                (r'laboratory|лаборатория','Лаборатория'),(r'\bother\b|другое','Другое')],
        'inspection_status': [(r'with\s+comments|с\s+комментариями','Принять с комментариями'),
                              (r'принять|принято|\baccept\b','Принять'),(r'отклон|\breject\b','Отклонено'),
                              (r'приостанов|\bhold\b','Приостановлено'),(r'отмен|\bcancel\b','Отменено')],
    }[field]
    captions = []
    for item in items:
        text = item.text.strip(' □☐☑☒✓✔:/.')
        if field=='control_point':
            text=text.strip(' xхXХ×').upper().translate(str.maketrans({'Н':'H','Ѕ':'S'}))
        values = [value for pattern,value in patterns if re.search(pattern,text,re.I)]
        if 'Принять с комментариями' in values:
            values = [value for value in values if value != 'Принять']
        if len(set(values)) != 1:
            continue
        captions.append((item,values[0]))
    mapped = {}
    for index,(square,_) in enumerate(boxes):
        options = []
        for item,value in captions:
            cy = (item.box[1]+item.box[3])/2
            by = (square[1]+square[3])/2
            if square[0]-12 <= item.box[0] <= square[2]+30 and abs(cy-by) < max(8,(item.box[3]-item.box[1])*.8):
                options.append((abs(cy-by)*4+max(0,item.box[0]-square[2]),value))
        options.sort()
        if options and (len(options) == 1 or options[0][0]+1 < options[1][0] or options[0][1] == options[1][1]):
            mapped[index] = options[0][1]
    resolved = [(mapped.get(index), box, score) for index, (box, score) in enumerate(boxes) if score >= .17]
    if all_marked:
        return resolved
    value, box, score = resolved[0]
    return (value, box, score) if value else None


def optional_ocr_text(engine,pixels,cancel_event=None,*,line=True):
    """An unreadable crop must not stop extraction of the other form fields."""
    try:
        recognize=(getattr(engine,'recognize_line',None) or engine.recognize) if line else engine.recognize
        return ' '.join(w.text for w in recognize(pixels,cancel_event=cancel_event).words)
    except Exception as exc:
        from .ocr import OCRCancelled
        if isinstance(exc,OCRCancelled):raise
        return ''


def read_marked_caption(image, region, scale, items, field, engine, cancel_event=None, *, min_side=4.5):
    selected = semantic_option(image, region, scale, items, field, min_side=min_side)
    if selected or not engine.available:
        return selected
    boxes = option_checkboxes(image,region,scale,items,min_side)
    marked = [(box,score) for box,score in boxes if score >= .17]
    if len(marked) != 1 or any(.06 < score < .17 for _,score in boxes):
        return None
    box, score = marked[0]
    value = _read_option_crop(image, region, scale, boxes, box, field, engine, cancel_event)
    return (value, box, score) if value else None


def _read_option_crop(image, region, scale, boxes, box, field, engine, cancel_event):
    right = min((other[0] for other,_ in boxes if other[0] > box[2]+3 and abs(other[1]-box[1]) < 10), default=region[2])-2
    if right <= box[2]+2:
        return None
    crop = image.crop(tuple(int(v*scale) for v in (box[2]+1, box[1]-3, right, box[3]+3)))
    crop = crop.resize((crop.width*2,crop.height*2))
    stream = io.BytesIO(); crop.save(stream,format='PNG')
    raw = optional_ocr_text(engine,stream.getvalue(),cancel_event).strip()
    if field == 'control_point':
        raw = raw.upper().translate(str.maketrans({'Н':'H','Р':'P','С':'C'}))
    from .field_parser import field_value
    return field_value(field, raw)


def read_marked_captions(image, region, scale, items, field, engine, cancel_event=None):
    selected = semantic_option(image, region, scale, items, field, all_marked=True)
    if not selected:
        return []
    boxes = option_checkboxes(image, region, scale, items) if any(not value for value, _, _ in selected) else []
    allowed = {'H', 'W', 'S', 'R'} if field == 'control_point' else {'Склад', 'Площадка', 'Лаборатория', 'Другое'}
    resolved = []
    for value, box, score in selected:
        if not value and engine.available:
            value = _read_option_crop(image, region, scale, boxes, box, field, engine, cancel_event)
        if value not in allowed:
            return []
        resolved.append((value, box, score))
    if len({value for value, _, _ in resolved}) != len(resolved):
        return []
    return resolved


def signature_column(image, scale, header, bottom, width):
    """Use visible vertical cell borders; fall back to the caption's own extent."""
    import cv2
    top = max(0,int((header.box[1]-3)*scale))
    end = min(image.height,int((bottom+3)*scale))
    mask = (np.asarray(image.convert('L'))[top:end,:] < 185).astype(np.uint8)*255
    if mask.size and mask.shape[0] > 12:
        kernel = np.ones((max(12,int(mask.shape[0]*.35)),1),np.uint8)
        vertical = cv2.morphologyEx(mask,cv2.MORPH_OPEN,kernel)
        columns = np.flatnonzero(np.mean(vertical>0,axis=0) > .3)
        groups = np.split(columns,np.where(np.diff(columns)>3)[0]+1)
        borders = [float(np.mean(group))/scale for group in groups if group.size]
        center = (header.box[0]+header.box[2])/2
        left = max((x for x in borders if x < center-10), default=None)
        right = min((x for x in borders if x > center+10), default=None)
        if left is not None and right is not None and 35 < right-left < width*.5:
            return left+1,right-1
    return max(0,header.box[0]-5),min(width,header.box[2]+5)


def is_result_option(text):
    from .field_parser import field_value
    stripped=text.strip(' □☐☑☒✓✔:.')
    if field_value('inspection_status',stripped.rsplit('/',1)[-1]):return True
    latin=stripped.casefold().translate(str.maketrans('асероху','acepoxy'))
    latin=re.sub(r'\s+','',latin)
    return bool(re.match(r'^(?:cancel|reject|hold|accept(?:withcomments)?)(?:/|[^a-z]|$)',latin))


def comment_cell(image,scale,items,width,height,polygon_out=None):
    """Locate the right cell of the Comments row, using visible table borders."""
    import cv2
    def bounds(x0,yt0,yt1,x1,yb0,yb1):
        if polygon_out is not None:polygon_out.extend([(x0,yt0),(x1,yt1),(x1,yb1),(x0,yb0)])
        return (x0,min(yt0,yt1),x1,max(yb0,yb1))
    status_labels=form_captions(items,'inspection_status')
    limit=max((i.box[2] for i in status_labels),default=width*.45)+5
    captions=[i for i in items if i.box[0]<=limit and re.fullmatch(
        r'(?:[A-Za-zА-Яа-яЁё]{3,14}\s*[/ ]+\s*)?(?:комментарии|комментарий)|comments?',i.text.strip(' :'),re.I)]
    if not captions:return None
    anchor=min(captions,key=lambda i:i.box[1])
    group=[i for i in captions if abs(i.box[0]-anchor.box[0])<30 and abs(i.box[1]-anchor.box[1])<30]
    top=min(i.box[1] for i in group);bottom=max(i.box[3] for i in group)
    left=max(i.box[2] for i in group)+3
    near=max(100,12*max(i.box[3]-i.box[1] for i in group))
    option_items=[i for i in items if i.box[0]>left and top-near<i.box[1]<bottom and is_result_option(i.text)]
    if not option_items and not status_labels:return None
    option_bottom=max((i.box[3] for i in option_items),default=0)+.5
    fallback_end=min((i.box[1] for i in items if i.box[1]>bottom and
        re.search(r'inspected|subcontractor|contractor|customer|representative|aqc|проверено|инспектор|представител',i.text,re.I)),default=min(height,bottom+100))-2
    mask=(np.asarray(image.convert('L'))<185).astype(np.uint8)*255
    y0=max(0,int((top-8)*scale));y1=min(image.height,int((bottom+12)*scale))
    strip=mask[y0:y1]
    vertical=cv2.morphologyEx(strip,cv2.MORPH_OPEN,np.ones((max(8,int(8*scale)),1),np.uint8))
    columns=np.flatnonzero(np.mean(vertical>0,axis=0)>.45)
    borders=[float(np.mean(g))/scale for g in np.split(columns,np.where(np.diff(columns)>3)[0]+1) if g.size]
    separator=min((x for x in borders if x>left),default=None)
    if separator is None:return bounds(left,max(option_bottom,top-2),max(option_bottom,top-2),width*.98,fallback_end,fallback_end)
    outer=min((x for x in borders if x>separator+30),default=width*.98)
    caption_left=max((x for x in borders if x<anchor.box[0]),default=max(0,anchor.box[0]-5))
    xs,xe=int((caption_left+1)*scale),int((separator-1)*scale)
    if xe<=xs:return bounds(separator+1,max(option_bottom,top-2),max(option_bottom,top-2),outer-1,fallback_end,fallback_end)
    horizontal=cv2.morphologyEx(mask[:,xs:xe],cv2.MORPH_OPEN,
                               np.ones((1,max(12,int((xe-xs)*.6))),np.uint8))
    rows=np.flatnonzero(np.mean(horizontal>0,axis=1)>.55)
    lines=[float(np.mean(g))/scale for g in np.split(rows,np.where(np.diff(rows)>3)[0]+1) if g.size]
    cell_top=max((y for y in lines if y<=top+2),default=top-2)
    cell_bottom=min((y for y in lines if y>=bottom-2),default=fallback_end)
    # Scans can be skewed: a horizontal-only opening misses the actual border
    # and finds the previous result row. Trace near-horizontal lines in the
    # left caption cell, then project them across the right-hand cell.
    segments=cv2.HoughLinesP(mask[:,xs:xe].copy(),1,np.pi/360,
        threshold=max(12,int((xe-xs)*.25)),minLineLength=max(12,int((xe-xs)*.65)),maxLineGap=max(2,int(3*scale)))
    candidates=[]
    if segments is not None:
        for sx,sy,ex,ey in segments[:,0]:
            dx=ex-sx
            if not dx or abs((ey-sy)/dx)>.08:continue
            slope=(ey-sy)/dx
            def at(x):return (sy+slope*(x*scale-xs-sx))/scale
            candidates.append((at(anchor.box[0]),at(separator),at(outer)))
    above=[c for c in candidates if c[0]<=top+2]
    below=[c for c in candidates if c[0]>=bottom-2]
    top_left=top_right=cell_top
    bottom_left=bottom_right=cell_bottom
    if above:_,top_left,top_right=max(above,key=lambda c:c[0])
    if below:_,bottom_left,bottom_right=min(below,key=lambda c:c[0])
    return bounds(separator+1,max(option_bottom,top_left+1),max(option_bottom,top_right+1),outer-1,
                  min(fallback_end,bottom_left-1),min(fallback_end,bottom_right-1))


def clean_comment(text):
    # Old cached recognitions may contain the option immediately above the cell.
    return '\n'.join(line.strip() for line in text.splitlines() if line.strip() and
        line.rsplit('/',1)[-1].strip(' □☐☑☒✓✔.').casefold()!='отменить' and not re.fullmatch(
        r'[□☐☑☒✓✔\s]*(?:cancel\s*[/ ]*\s*)?отменить[\s.]*|[□☐☑☒✓✔\s]*cancel[\s.]*',line.strip(),re.I))


def scoped_form_candidates(documents,candidates):
    cells={(d.id,p.number):[e.bbox for e in p.evidence if e.method=='rfi-comment-cell-v2' and e.bbox]
           for d in documents for p in d.pages}
    def token(e):return (e.document_id,e.page,tuple(e.bbox) if e.bbox else None,e.text,e.method)
    current={token(e) for d in documents for p in d.pages for e in p.evidence
             if e.method in {'rfi-comment-cell-text-v2','rfi-comments-v2'}}
    result=[]
    from .form_parser import canonical_work_name
    for candidate in candidates:
        if candidate.field=='work_name':candidate.value=canonical_work_name(candidate.value) or candidate.value
        if candidate.field=='comments':
            candidate.value=clean_comment(candidate.value)
            if not candidate.value:continue
            if not any(token(e) in current or e.method in {'local-memory-comment-v3','cloud-comment-verified','local-comment-verified'} for e in candidate.evidence):continue
            cloud=[e for e in candidate.evidence if e.method in {'cloud-comment-verified','local-comment-verified'}]
            if cloud:
                def inside_cell(e):
                    known=cells.get((e.document_id,e.page),[])
                    if not known:return True
                    if not e.bbox:return False
                    x0,y0,x1,y1=e.bbox
                    return any(x0>=b[0]-2 and y0>=b[1]-2 and x1<=b[2]+2 and y1<=b[3]+2 for b in known)
                if not any(inside_cell(e) for e in cloud):continue
        result.append(candidate)
    return result


def extract_rfi_fields(document, engine, cancel_event=None):
    """Find form blocks by their captions on every page, regardless of order."""
    import fitz
    output = []

    def add(field, value, sources, reason):
        if value:
            output.append(Candidate(field, value, sources, True, reason))

    with fitz.open(document.path) as pdf:
        for record in document.pages:
            if record.method == 'skipped':
                continue
            if cancel_event is not None and cancel_event.is_set():
                from .ocr import OCRCancelled
                raise OCRCancelled("Распознавание реквизитов отменено")
            # Rebuild only derived comment-cell evidence. Older broad crops can
            # contain the result options above it and must not influence bounds.
            record.evidence=[e for e in record.evidence if not e.method.startswith('rfi-comment')]
            items = _items(record)
            relevant = r'itp\s+activity|пункта\s+пии|quality\s+control\s+point|точка\s+контроля\s+качества|inspection\s+location|место\s+проведения\s+инспекции|qc\s*inspector|инспектор\s+по\s+качеству|качества\s+субподрядчика|представитель\s+заказчика|customer.{0,5}s?\s*representative|result\s+of\s+inspection|результат\s+инспекции|принять|accept\s+with\s+comments'
            if not items or not any(re.search(relevant+r'|\bcomments?\b|комментарии', i.text, re.I) for i in items):
                continue
            if not 0 < record.number <= len(pdf):
                continue
            page = pdf[record.number-1]
            try:
                try:
                    work = printed_russian_work(page, record, engine, cancel_event)
                except Exception as exc:
                    from .ocr import OCRCancelled
                    if isinstance(exc,OCRCancelled):raise
                    work=None
                    warning='Русское наименование работы в отдельной области не прочитано; остальные реквизиты обработаны независимо.'
                    if warning not in record.warnings:record.warnings.append(warning)
                if work:
                    output.append(work)
                # Drawing pages without form captions never allocate a full raster.
                # A relevant large sheet is bounded; full-resolution text OCR was tiled.
                scale = min(3, 4000 / max(page.rect.width, page.rect.height))
                pixels = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
                image = Image.open(io.BytesIO(pixels.tobytes('png'))).convert('RGB')
                angle = (record.rotation + record.ocr_rotation) % 360
                if angle:
                    image = image.rotate(angle, expand=True)
                width, height = image.width/scale, image.height/scale

                def evidence(box, text, method):
                    return Evidence(document.id, record.number, display_box(record, box), text, method)

                for field in ('control_point','inspection_location'):
                    labels = form_captions(items,field)
                    if not labels:
                        continue
                    used = set()
                    for anchor in labels:
                        if id(anchor) in used:
                            continue
                        group = [i for i in labels if abs(i.box[0]-anchor.box[0]) < 30 and abs(i.box[1]-anchor.box[1]) < 25]
                        used.update(id(i) for i in group)
                        y0, y1 = min(i.box[1] for i in group), max(i.box[3] for i in group)
                        left = max(i.box[2] for i in group)
                        region = (left+2, y0-5, width*.99, y1+5)
                        for value, box, score in read_marked_captions(image, region, scale, items, field, engine, cancel_event):
                            add(field, value, [evidence(box, f'Отмечено: {value}; заполненность {score:.2f}', 'checkbox-image'),
                                               *[i.evidence for i in group]], 'Выбранная отметка в строке «'+
                                ('Точка контроля качества Подрядчика' if field=='control_point' else 'Место проведения инспекции')+'»')

                inspectors = [i for i in items if re.search(r'subcontractor|субподрядчика', i.text, re.I)]
                if not inspectors:
                    inspectors = [i for i in items if re.search(r'qc\s*inspector|quality\s+inspector|инспектор\s+по\s+качеству', i.text, re.I)]
                def row_caption(item, words):
                    text = re.sub(r'[\s./:]+','',item.text).casefold()
                    if not any(word in text for word in words):
                        return False
                    for word in words:
                        text = text.replace(word,'')
                    return not text
                names = [i for i in items if row_caption(i,('name','фио'))]
                positions = [i for i in items if row_caption(i,('position','должность'))]
                dates = [i for i in items if row_caption(i,('date','дата'))]
                if inspectors:
                    name_top = min((i.box[1] for i in names),default=height)
                    plausible = [i for i in inspectors if 0 < name_top-i.box[1] < 150]
                    header = max(plausible or inspectors, key=lambda i: i.box[1])
                    table_bottom = max((i.box[3] for i in dates),default=name_top+80)
                    left, right = signature_column(image,scale,header,table_bottom,width)
                    for field, labels in [('inspector', names), ('inspector_position', positions)]:
                        labels = [i for i in labels if i.box[1] > header.box[1]]
                        if not labels:
                            continue
                        y0 = min(i.box[1] for i in labels)
                        y1 = max(i.box[3] for i in labels if i.box[1] < y0+25)
                        values = [i for i in items if left <= (i.box[0]+i.box[2])/2 <= right and y0 <= (i.box[1]+i.box[3])/2 <= y1]
                        if values:
                            add(field, ' '.join(i.text for i in sorted(values, key=lambda i:(i.box[1], i.box[0]))), [i.evidence for i in values], 'ФИО/должность в столбце инспектора QC')
                customers = [i for i in items if re.search(r'customer.{0,5}s?\s*representative|представитель\s+заказчика', i.text, re.I)
                             or re.fullmatch(r"Customer(?:['’′]s)?",i.text.strip(),re.I)]
                for customer in customers:
                    date_labels = [i for i in dates if i.box[1] > customer.box[1]]
                    if not date_labels:
                        continue
                    y0 = min(i.box[1] for i in date_labels)-2
                    y1 = max(i.box[3] for i in date_labels if i.box[1] < y0+25)+3
                    x0,x1 = signature_column(image,scale,customer,y1,width)
                    box = (x0, y0, x1, y1)
                    saved = [e for e in record.evidence if e.method == 'rfi-customer-date']
                    raw = saved[0].text if saved else ''
                    if not raw:
                        raw = ' '.join(i.text for i in items if box[0] <= (i.box[0]+i.box[2])/2 <= box[2] and y0 <= (i.box[1]+i.box[3])/2 <= y1)
                    if not (date_value(raw) or short_date_value(raw)) and engine.available:
                        crop = image.crop(tuple(int(v*scale) for v in box))
                        stream = io.BytesIO(); crop.save(stream, format='PNG')
                        raw = optional_ocr_text(engine,stream.getvalue(),cancel_event)
                    value = date_value(raw) or short_date_value(raw)
                    partial_date = False
                    if not value and re.fullmatch(r'[0-9 .,/\-]{4,24}',raw.strip()) and len(re.sub(r'\D','',raw)) >= 4:
                        value = raw.strip()
                        partial_date = True
                    if value:
                        source = evidence(box, raw, 'rfi-customer-date')
                        if not saved:
                            record.evidence.append(source)
                        reason = 'Дата из ячейки представителя заказчика; цифры не заменялись'
                        if partial_date:
                            reason += '. Дата прочитана частично: полностью уточните её по оригиналу'
                        elif len(value) == 8:
                            reason += '. Двузначный год: уточните полный год перед проверенной выгрузкой'
                        add('inspection_date', value, [source], reason)
                    else:
                        record.warnings.append('Дата представителя заказчика не читается однозначно; требуется сверка.')

                option_rows = [i for i in items if re.search(r'принять|отклонить|приостановить|отменить|\baccept\b|\breject\b|\bhold\b|\bcancel\b', i.text, re.I)]
                status = None
                if option_rows:
                    y0, y1 = min(i.box[1] for i in option_rows)-5, max(i.box[3] for i in option_rows)+3
                    x = min(i.box[0] for i in option_rows)
                    # OCR sometimes includes the checkbox in the caption box.
                    # The old x+8 boundary clipped the checkbox's right border.
                    region = (max(0,x-18), y0, min(width,x+30), y1)
                    selected = read_marked_caption(image, region, scale, items, 'inspection_status', engine, cancel_event, min_side=3)
                    if selected:
                        status, box, score = selected
                        add('inspection_status', status, [evidence(box, f'Отмечено: {status}; заполненность {score:.2f}', 'checkbox-image'),
                            *[i.evidence for i in form_captions(items,'inspection_status')]],
                            'Статус проверки: выбранная отметка в строке «Результат инспекции / испытания»')
                    else:
                        record.warnings.append('Результат инспекции не определён однозначно; требуется сверка отметок.')
                polygon=[]
                cell=comment_cell(image,scale,items,width,height,polygon)
                if cell:
                    x0,y0,x1,y1=cell
                    marker=evidence(cell,'','rfi-comment-cell-v2')
                    if not any(e.method==marker.method and e.bbox==marker.bbox for e in record.evidence):record.evidence.append(marker)
                    def inside(item):
                        cx=(item.box[0]+item.box[2])/2;cy=(item.box[1]+item.box[3])/2
                        fraction=(cx-x0)/max(1,x1-x0)
                        top_line=polygon[0][1]+fraction*(polygon[1][1]-polygon[0][1])
                        bottom_line=polygon[3][1]+fraction*(polygon[2][1]-polygon[3][1])
                        return item.box[0]>=x0 and item.box[2]<=x1 and top_line<cy<bottom_line
                    values = [i for i in items if inside(i)]
                    text = clean_comment('\n'.join(i.text for i in sorted(values, key=lambda i:(i.box[1],i.box[0]))))
                    sources = [i.evidence for i in values]
                    if len(text.strip()) < 12 and engine.available and y1 > y0:
                        box = cell
                        crop = image.crop(tuple(int(v*scale) for v in box))
                        # Whiten the area above/below slanted borders before OCR.
                        from PIL import ImageDraw
                        mask=Image.new('L',crop.size,0)
                        ImageDraw.Draw(mask).polygon([((x-x0)*scale,(y-y0)*scale) for x,y in polygon],fill=255)
                        clean=Image.new('RGB',crop.size,'white');clean.paste(crop,(0,0),mask);crop=clean
                        stream = io.BytesIO(); crop.save(stream, format='PNG')
                        recognized = clean_comment(optional_ocr_text(engine,stream.getvalue(),cancel_event,line=False))
                        if len(recognized.strip()) > len(text.strip()):
                            text = recognized
                            sources = [evidence(box, text, 'rfi-comments-v2')]
                            record.evidence.extend(sources)
                    if text:
                        value_source=evidence(cell,text,'rfi-comment-cell-text-v2')
                        record.evidence.append(value_source)
                        add('comments', text, [value_source,*sources], 'Только правая ячейка строки «Комментарии»; рукописный текст требует сверки')
                    elif status == 'Принять с комментариями':
                        record.warnings.append('Отмечено принятие с комментариями, но комментарий не прочитан; требуется сверка.')
            except Exception as exc:
                from .ocr import OCRCancelled
                if isinstance(exc, OCRCancelled):
                    raise
                record.warnings.append(f'Реквизиты страницы {record.number}: {type(exc).__name__}: {exc}')
    return output

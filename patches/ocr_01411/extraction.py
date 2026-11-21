"""Find the ITP activity code in its own form cell, with a short OCR retry."""

from io import BytesIO
import fitz
from PIL import Image, ImageOps
from .ocr import LocalOCREngine
from .form_parser import _items, _label
from .rfi_rules import display_box

_WORK_CAPTION = re.compile(
    r'^\W*(?:план\w*\s+(?:контроля\s+качества|качества|инс[пн]екц\w*\s*(?:и|/)\s*ис[пн]ытан\w*)'
    r'|inspection\s+and\s+test\s+plan(?:\s+no)?|критерии\s+при[её]мки|acceptance\s+criteria)\W*$', re.I,
)
_ITP_MARKER = re.compile(
    r'\bITP\s+activit\w*(?:\s+no\b\.?)?|\bпункт\w*\s+[ПP][ИI][ИI]', re.I,
)


def _is_work_caption(value):
    return bool(_WORK_CAPTION.fullmatch(str(value or '').strip()))


def _activity_lines(page, items, label):
    x0, y0, x1, y1 = label.box
    height = max(4, y1 - y0)
    top, bottom = y0 - height, y1 + height
    for item in items:
        a, b, c, d = item.box
        if item is label or abs(a - x0) > 14 or not _label(item.text) or _ITP_MARKER.search(item.text):
            continue
        if d <= y0:
            top = max(top, d)
        elif b >= y1:
            bottom = min(bottom, b)
    return sorted(
        (item for item in items if x1 - 1 <= item.box[0] <= x1 + page.width * .4
         and top <= (item.box[1] + item.box[3]) / 2 < bottom
         and not _label(item.text) and not _is_work_caption(item.text)),
        key=lambda item: (item.box[1], item.box[0]),
    )


def _catalog_activity(text, titles):
    code = _work_code(text)
    if code in titles:
        return code
    if code == '3.2.1' and '3.2' in titles:
        return '3.2'
    return None


@lru_cache(maxsize=1)
def _activity_ocr():
    return LocalOCREngine()


def _reread_activity_line(path, page, item):
    x0, y0, x1, y1 = item.box
    region = display_box(page, (max(0, x0 - 3), y0, min(x1 + 3, x0 + 44), y1))
    ocr = _activity_ocr()
    if not ocr.available:
        return None
    with fitz.open(path) as pdf:
        original = pdf[page.number - 1]
        rect = fitz.Rect(region) & original.rect
        if rect.is_empty:
            return None
        angle = (page.rotation + page.ocr_rotation) % 360
        pix = original.get_pixmap(matrix=fitz.Matrix(8, 8).prerotate(angle),
                                  clip=rect, colorspace=fitz.csRGB, alpha=False)
    image = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
    buffer = BytesIO()
    ImageOps.expand(image, border=10, fill='white').save(buffer, format='PNG')
    reading = ocr.recognize_line(buffer.getvalue())
    if reading.words:
        return Evidence(item.evidence.document_id, page.number, tuple(rect), reading.words[0].text, 'itp-ocr')


def _activity_evidence(document, titles):
    for page in document.pages:
        if page.method in {'skipped', 'error'} or page.kind == 'diagram':
            continue
        items = _items(page)
        values = {}
        found = {}
        for item in items:
            if marker := _ITP_MARKER.search(item.text):
                if code := _catalog_activity(item.text[marker.end():], titles):
                    found.setdefault(code, item.evidence)
                values.update((line.box, line) for line in _activity_lines(page, items, item))
        for item in values.values():
            if code := _catalog_activity(item.text, titles):
                found.setdefault(code, item.evidence)
        if found:
            for code, evidence in found.items():
                if not any(other.startswith(code + '.') for other in found):
                    yield code, evidence
            continue
        if 'ocr' not in page.method or not document.path:
            continue
        # Prefer the damaged numeric prefix and the bilingual value's next line.
        lines = sorted(values.values(), key=lambda item: not bool(re.match(r'^[.\s]*\d', item.text)))
        for item in lines[:2]:
            try:
                evidence = _reread_activity_line(document.path, page, item)
            except (OSError, ValueError, RuntimeError):
                break
            if evidence and (code := _catalog_activity(evidence.text, titles)):
                yield code, evidence
                break


def _apply_work_catalog(result, path):
    result.candidates = [
        c for c in result.candidates
        if c.field != 'work_name' or (not _is_work_caption(c.value) and
           any(e.method == 'rfi-russian-work' for e in c.evidence))
    ]
    stat = path.stat()
    titles = _work_index(str(path.resolve()), stat.st_size, stat.st_mtime_ns)
    matches = {}
    for code, evidence in _activity_evidence(result.document, titles):
        title = ' '.join(titles[code].split())
        matches.setdefault(title, evidence)
    if matches:
        result.candidates = [
            Candidate('work_name', title, [evidence], needs_review=True, reason=_ITP_CATALOG_REASON)
            for title, evidence in matches.items()
        ] + [c for c in result.candidates if c.field != 'work_name']

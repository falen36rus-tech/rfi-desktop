"""Read identifiers printed on the RFI form."""

_FORM_RD_CODE = re.compile(r'\bGCC(?:\s*[-‐‑–—−]\s*[A-Z0-9]+){5}\s*[-‐‑–—−]\s*NVK\b')
_FORM_BRIGADE = re.compile(r'(?:\bбригад[аы]\b|\bbrigade\b)\s*[№:#–—-]?\s*([A-ZА-Я]?\s*\d{1,5}[A-ZА-Я]?)\b', re.I)


def _pdf_rd_code(text):
    text = text.upper().translate(str.maketrans('АВСЕНКМОРТХ', 'ABCEHKMOPTX'))
    match = _FORM_RD_CODE.search(text)
    if match:
        return re.sub(r'\s+', '', re.sub('[‐‑–—−]', '-', match[0]))
    return ''


def _pdf_brigade(text, *, allow_bare=False):
    match = _FORM_BRIGADE.search(text)
    code = match[1].strip() if match else text.strip() if allow_bare else ''
    if re.fullmatch(r'[A-ZА-Я]?\s*\d{1,5}[A-ZА-Я]?', code, re.I):
        return re.sub(r'\s+', '', code).upper().replace('С', 'C')
    return ''


def _pdf_form_identifiers(pages):
    from .form_parser import _items

    results = {}
    for page in pages:
        if page.number > 2 or page.method == 'skipped':
            continue
        items = _items(page)
        for item in items:
            if code := _pdf_brigade(item.text):
                results.setdefault(('brigade', code), [item.evidence])
            caption = re.search(r'acceptance\s+criteria|критерии\s+при[её]мки', item.text, re.I)
            if not caption:
                continue
            left, top, right, bottom = item.box
            for source in items:
                # The value starts beside the caption in the same table row.
                inline = source is item
                if not inline and not (source.box[0] >= right - 4 and top - 14 <= source.box[1] <= bottom + 24):
                    continue
                text = source.text[caption.end():] if inline else source.text
                if code := _pdf_rd_code(text):
                    evidence = [item.evidence] if inline else [source.evidence, item.evidence]
                    results.setdefault(('rd_code', code), evidence)
    return [Candidate(field, value, evidence, needs_review=True, reason='Реквизит прочитан на бланке PDF')
            for (field, value), evidence in results.items()]


_extract_before_pdf_identifiers = extract_document


def extract_document(*args, **kwargs):
    result = _extract_before_pdf_identifiers(*args, **kwargs)
    if not result.cancelled:
        result.candidates.extend(_pdf_form_identifiers(result.document.pages))
    return result

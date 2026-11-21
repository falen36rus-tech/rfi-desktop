"""Search the complete supplied-material cell, including continuation pages."""

_NETWORK_RESULT_CAPTION = re.compile(r'result\s+of\s+inspection|результат\s+инспек', re.I)
_NETWORK_MARKER = r'[сc][еe][тtmм][ьb]'
_NETWORK_CODE_IN_CELL = re.compile(
    rf'\b(?:{_NETWORK_MARKER}\s*[:№]?\s*(FW|OD|UW|PW)\b|'
    r'(FW|OD|UW|PW)\s+network\b|'
    r'NVK\s*[-–—]\s*(FW|OD|UW|PW)\s*[-–—]\s*\d+\b)', re.I)
_NETWORK_CODE_ON_DRAWING = re.compile(rf'\b{_NETWORK_MARKER}\s*[:№]?\s*(FW|OD|UW|PW)\b', re.I)


def _network_cell_lines(pages):
    continuing = False
    for page in pages:
        if page.method == 'skipped':
            continuing = False
            continue
        items = _without_overlay_duplicates(_items(page))
        captions = [item.box[1] for item in items if _CAPTION.search(item.text)]
        result_rows = [item.box[1] for item in items if _NETWORK_RESULT_CAPTION.search(item.text)]
        if captions:
            for block in supplied_blocks(page):
                yield _lines(page, block)
            continuing = not any(y >= min(captions) for y in result_rows)
        elif continuing and page.kind == 'rfi':
            bottom = min(result_rows, default=float('inf'))
            yield _lines(page, [item for item in items if item.box[1] < bottom])
            continuing = not result_rows
        else:
            continuing = False


def supplied_network_candidates(pages):
    names, codes = {}, {}
    for lines in _network_cell_lines(pages):
        text = '\n'.join(value for value, _ in lines)

        def evidence_for(match):
            start = text.count('\n', 0, match.start())
            end = text.count('\n', 0, match.end())
            return [item for _, evidence in lines[start:end + 1] for item in evidence]

        for code, pattern in _NETWORK_PATTERNS.items():
            if (match := pattern.search(text)) and code not in names:
                names[code] = evidence_for(match)
        for match in _NETWORK_CODE_IN_CELL.finditer(text):
            code = next(value.upper() for value in match.groups() if value)
            if code not in codes:
                codes[code] = evidence_for(match)

    drawing_codes = {}
    if not (names or codes):
        for page in pages:
            if page.kind == 'diagram' and page.method != 'skipped':
                for item in page.evidence:
                    for match in _NETWORK_CODE_ON_DRAWING.finditer(item.text):
                        drawing_codes.setdefault(match[1].upper(), [item])

    code_sources = names or codes or drawing_codes
    code_reason = ('Обозначение «сеть …» на исполнительной схеме' if drawing_codes else
                   'Сеть из блока «Поставляемый материал, № тэга»')
    return [Candidate(field=field, value=value, evidence=list(evidence), reason=reason)
            for code, evidence in code_sources.items()
            for field, value, reason in (('network_name', NETWORK_NAMES[code], 'Наименование по сети из документа'),
                                         ('network', code, code_reason))]

"""Identify the network at the end of the supplied-material cell."""

NETWORK_NAMES = {
    'FW': 'Противопожарный водопровод',
    'OD': 'Производственно-дождевая канализация',
    'UW': 'Техническая вода',
    'PW': 'Питьевая вода',
}

_NETWORK_PATTERNS = {
    code: re.compile(r'(?<!\w)' + re.escape(name).replace(r'\ ', r'\s+').replace(
        r'\-', r'\s*[-‐‑‒–—−]\s*') + r'(?!\w)', re.I)
    for code, name in NETWORK_NAMES.items()
}


def supplied_network_candidates(pages):
    sources = {}
    for page in pages:
        if page.method == 'skipped':
            continue
        for block in supplied_blocks(page):
            lines = _lines(page, block)[-3:]
            text = '\n'.join(value for value, _ in lines)
            for code, pattern in _NETWORK_PATTERNS.items():
                match = pattern.search(text)
                if match is None or code in sources:
                    continue
                start = text.count('\n', 0, match.start())
                end = text.count('\n', 0, match.end())
                sources[code] = [item for _, evidence in lines[start:end + 1] for item in evidence]

    return [Candidate(field=field, value=value, evidence=list(evidence),
                      reason='Наименование в конце блока «Поставляемый материал, № тэга»')
            for code, evidence in sources.items()
            for field, value in (('network_name', NETWORK_NAMES[code]), ('network', code))]

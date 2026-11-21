# The longest caption wins when a base name is part of a specific network.
for _network_code, _network_name in NETWORK_NAMES.items():
    if _network_code == 'PW':
        _name_pattern = r'(?:хозяйственно\s*[-‐‑‒–—−]\s*)?питьевой\s+водопровод|питьевая\s+вода'
    else:
        _name_pattern = re.escape(_network_name).replace(r'\ ', r'\s+').replace(r'\-', r'\s*[-‐‑‒–—−]\s*')
    _NETWORK_PATTERNS[_network_code] = re.compile(r'(?<!\w)(?:' + _name_pattern + r')(?!\w)', re.I)

_network_aliases = {code: code for code in NETWORK_NAMES}
_network_aliases['HPFW'] = 'НРFW'
_network_codes = '|'.join(re.escape(code).replace(r'\ ', r'\s+')
                          for code in sorted(_network_aliases, key=len, reverse=True))
_NETWORK_CODE_IN_CELL = re.compile(
    rf'\b(?:{_NETWORK_MARKER}\s*[:№]?\s*({_network_codes})(?!\w)|'
    rf'({_network_codes})\s+network\b|'
    rf'NVK\s*[-–—]\s*({_network_codes})\s*[-–—]\s*\d+\b|'
    rf'\(\s*({_network_codes})\s*\))', re.I)
_NETWORK_CODE_ON_DRAWING = re.compile(
    rf'\b{_NETWORK_MARKER}\s*[:№]?\s*({_network_codes})(?!\w)', re.I)


def _registered_network_code(value):
    return _network_aliases[' '.join(value.upper().split())]


def _network_name_matches(text):
    matches = [(code, match) for code, pattern in _NETWORK_PATTERNS.items() for match in pattern.finditer(text)]
    return [(code, match) for code, match in matches if not any(
        other.start() <= match.start() and other.end() >= match.end() and other.span() != match.span()
        for _, other in matches)]


def supplied_network_candidates(pages):
    sources = {}
    for lines in _network_cell_lines(pages):
        text = '\n'.join(value for value, _ in lines)
        matches = _network_name_matches(text)
        explicit = [(_registered_network_code(next(v for v in m.groups() if v)), m)
                    for m in _NETWORK_CODE_IN_CELL.finditer(text)]
        # A shorter code printed inside a registered compound title is part
        # of that title, not a second network.
        matches.extend((code, match) for code, match in explicit if not any(
            other_code != code and other.start() <= match.start() and match.end() <= other.end()
            for other_code, other in matches))
        for code, match in matches:
            first = text.count('\n', 0, match.start())
            last = text.count('\n', 0, match.end())
            evidence = [item for _, items in lines[first:last + 1] for item in items]
            sources.setdefault(code, evidence)

    if not sources:
        for page in pages:
            if page.kind != 'diagram' or page.method == 'skipped':
                continue
            for item in page.evidence:
                matches = [(_registered_network_code(m[1]), m) for m in _NETWORK_CODE_ON_DRAWING.finditer(item.text)]
                for code, _ in matches or _network_name_matches(item.text):
                    sources.setdefault(code, [item])

    return [Candidate(field, value, list(evidence), reason='Сеть определена по обозначению или наименованию из PDF')
            for code, evidence in sources.items()
            for field, value in (('network_name', NETWORK_NAMES[code]), ('network', code))]


# Grid identifiers in the reference and in PDFs can have one digit.
_COMPONENT = re.compile(_COMPONENT.pattern.replace(r'(?P<grid>\d{2})', r'(?P<grid>\d{1,2})'), _COMPONENT.flags)

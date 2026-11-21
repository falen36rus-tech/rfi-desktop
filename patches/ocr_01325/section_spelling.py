"""Normalize 1C spellings of OD section endpoints."""

_sump_code = r'SU[MМ][PР]'
_sump_node = rf'(?:{_sump_code}\s*-?\s*(?:\(\s*\d+\s*\)|\d+)|\d+\s*(?:\(\s*{_sump_code}\s*\)|-?\s*{_sump_code}))'
_od_section_node = r'((?:\d+\s*-\s*)*)(V\s*[-/]?\s*[PР]|[MМ][HН])\s*-?\s*([OО]?\d+)'
_node = rf'(?:{_sump_node}|{_node}|{_od_section_node})'
_pair = rf'(?P<start>{_node})\s*(?:-|\bдо\b|\bto\b)\s*(?P<end>{_node})'
_section_phrase = re.compile(
    rf'(?P<label>\b(?:на\s+участке|участок|участке|section)\s*[:№]?\s*(?:от\s+|from\s+)?){_pair}(?![\w+])',
    re.I,
)

_section_spelling_before_1c = _section_node


def _section_node(value):
    text = _section_text(value).strip().upper()
    if re.fullmatch(_sump_node, text):
        return re.search(r'\d+', text)[0].zfill(2) + ' (SUMP)'
    if match := re.fullmatch(_od_section_node, text):
        prefix, family, number = match.groups()
        code = 'VP' if family.startswith('V') else 'MH'
        return re.sub(r'\s+', '', prefix) + code + '-' + number.replace('O', '0').replace('О', '0').zfill(3)
    return _section_spelling_before_1c(value)

"""Common endpoint spellings seen in the combined 1C reference."""

_named_section_node = r'(?:наружный\s+водосток|outfall\s*/\s*выпуск)'
_dotted_section_node = r'(?:(?:[TТ]|УП)\s*\.\s*\d+|ТИТ\s*\.\s*\d+\s*-\s*\d+)'
_numeric_section_node = r'\d{5}\s*-\s*\d{2}'
_node = rf'(?:{_named_section_node}|{_dotted_section_node}|{_numeric_section_node}|{_node})'
_pair = rf'(?P<start>{_node})\s*(?:-|\bдо\b|\bto\b)\s*(?P<end>{_node})'
_section_phrase = re.compile(
    rf'(?P<label>\b(?:на\s+участке|участок|участке|section)\s*[:№]?\s*(?:от\s+|from\s+)?){_pair}(?![\w+])',
    re.I,
)

_section_node_before_combined_reference = _section_node


def _section_node(value):
    text = _section_text(value).strip()
    if re.fullmatch(r'наружный\s+водосток', text, re.I):
        return 'Наружный водосток'
    if re.fullmatch(r'outfall\s*/\s*выпуск', text, re.I):
        return 'Outfall/Выпуск'
    value = _section_node_before_combined_reference(value)
    return re.sub(r'^Т(?=\.\d+$)', 'T', value)

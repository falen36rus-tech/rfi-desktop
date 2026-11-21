import re
import unicodedata

# A node can carry a numeric project prefix, e.g. 034-0000-VP-004.
_node = r'(?:\d+-)*(?:[A-ZА-ЯЁ]+[-/])*[A-ZА-ЯЁ]+(?:\s*-\s*|\s*)\d+[A-ZА-ЯЁ]?'
_pair = rf'(?P<start>{_node})\s*(?:-|\bдо\b|\bto\b)\s*(?P<end>{_node})'
_section_phrase = re.compile(
    rf'(?P<label>\b(?:на\s+участке|участок|участке|section)\s*[:№]?\s*(?:от\s+|from\s+)?){_pair}(?![\w+])',
    re.I,
)


def _section_text(value):
    return unicodedata.normalize('NFKC', str(value)).translate(str.maketrans('‐‑–—−', '-----'))


def _section_node(value):
    value = re.sub(r'\s+', '', _section_text(value)).upper()
    value = re.sub(r'(?<![A-ZА-ЯЁ])V[-/]?[PР]-?(?=\d)', 'VP-', value)
    # In the MH node code the character after MH is a leading zero.
    value = re.sub(r'(?<![A-ZА-ЯЁ])MH[OО]-?(?=\d)', 'MH-0', value)
    # OCR can read the A in the established AR/УП code as Cyrillic.
    # Also repair separators inserted into that code by older versions.
    value = re.sub(r'(?<![A-ZА-ЯЁ])[AА]/?R/?(?=УП-?\d)', 'AR/', value)
    value = re.sub(r'(?<=[A-Z])(?=[А-ЯЁ])|(?<=[А-ЯЁ])(?=[A-Z])', '/', value)
    return re.sub(r'(?<=[A-ZА-ЯЁ])(?=\d)', '-', value)


def _section_nodes(match):
    return _section_node(match['start']), _section_node(match['end'])


def _section_pair(value):
    match = re.fullmatch(_pair, _section_text(value).strip(), re.I)
    return _section_nodes(match) if match else None


def _section_lines(text):
    for match in _section_phrase.finditer(_section_text(text)):
        yield _section_nodes(match), bool(re.search('[а-яё]', match['label'], re.I))

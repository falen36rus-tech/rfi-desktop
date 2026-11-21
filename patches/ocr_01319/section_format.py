"""Recognize section identifiers without imposing one punctuation style."""

_number_first_section = r'\d+\s*\(\s*[A-ZА-ЯЁ]{2,8}\s*\)'
_compound_section = r'[A-ZА-ЯЁ]+-\d+(?:-[A-ZА-ЯЁ]+)+-\d+[A-ZА-ЯЁ]?'
_node = rf'(?:{_number_first_section}|{_compound_section}|{_node})'
_pair = rf'(?P<start>{_node})\s*(?:-|\bдо\b|\bto\b)\s*(?P<end>{_node})'
_section_phrase = re.compile(
    rf'(?P<label>\b(?:на\s+участке|участок|участке|section)\s*[:№]?\s*(?:от\s+|from\s+)?){_pair}(?![\w+])',
    re.I,
)


def _section_node(value):
    value = _section_text(value).strip().upper()
    if re.fullmatch(_number_first_section, value, re.I):
        return re.sub(r'\s*\(\s*([A-ZА-ЯЁ]+)\s*\)', r' (\1)', value)

    value = re.sub(r'\s+', '', value)
    value = re.sub(r'(?<![A-ZА-ЯЁ])V[-/]?[PР]-?(?=\d)', 'VP-', value)
    value = re.sub(r'(?<![A-ZА-ЯЁ])MH[OО]-?(?=\d)', 'MH-0', value)
    value = re.sub(r'(?<![A-ZА-ЯЁ])[AА]/?R/?(?=УП-?\d)', 'AR/', value)
    value = re.sub(r'(?<=[A-Z])(?=[А-ЯЁ])|(?<=[А-ЯЁ])(?=[A-Z])', '/', value)
    value = re.sub(r'(?<![A-ZА-ЯЁ])(?:T|Т|УП)-(?=\d)', lambda match: match[0][:-1], value)
    return re.sub(r'(?<![A-ZА-ЯЁ])(?:VP|PG|FWM|CB|DP|MH|SUMP)(?=\d)', r'\g<0>-', value)



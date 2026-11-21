"""Use Latin T in numbered T section markers."""

_previous_section_node = _section_node


def _section_node(value):
    return re.sub(r'(?<![A-ZА-ЯЁ])Т(?=\d)', 'T', _previous_section_node(value))

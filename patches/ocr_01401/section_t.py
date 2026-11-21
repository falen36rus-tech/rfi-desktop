"""Use Cyrillic Т in numbered section markers."""

_section_node_before_cyrillic_t = _section_node
_numbered_t = re.compile(r'(?<![^\W\d_])T(?=\s*[.\-]?\s*\d)')


def _cyrillic_section_t(value):
    return _numbered_t.sub('Т', value)


def _section_node(value):
    return _cyrillic_section_t(_section_node_before_cyrillic_t(value))

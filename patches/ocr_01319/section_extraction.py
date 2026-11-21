_fallback_node = rf'(?:{_node}|\d+\s*-?\s*[A-ZА-ЯЁ]+)'
_english_supplied_section = re.compile(
    rf'\bsection\s*[:№]?\s*(?:from\s+)?(?P<start>{_fallback_node})'
    rf'\s*(?:-|\bto\b)\s*(?P<end>{_fallback_node})\s+in\s+coordinates?\s*[:.]?', re.I)

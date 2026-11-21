_classify_before_as_built_priority = classify_page
_AS_BUILT_TITLE = re.compile(
    r'^\s*(?:исполнительн\w*\s+(?:геодезическ\w*\s+)?схем\w*|'
    r'(?:as[ -]?built|executive)\s+(?:drawing|diagram|scheme))\b', re.I | re.M)


def classify_page(record, previous_kind='unknown', previous_group='', incoming_groups=(), required_groups=()):
    decision = _classify_before_as_built_priority(
        record, previous_kind, previous_group, incoming_groups, required_groups)
    text = record.text or '\n'.join(e.text for e in record.evidence)
    if decision.kind != 'rfi' and (_AS_BUILT_TITLE.search(_cyr(text)) or _AS_BUILT_TITLE.search(_latin(text))):
        return Decision('diagram', 'Исполнительная схема сохранена для распознавания и сверки', decision.group)
    return decision


ROUTING_VERSION += '-as-built-priority'

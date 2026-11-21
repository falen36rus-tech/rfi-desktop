"""Normalize a complete coordinate pair read from a manual PDF selection."""

_manual_coordinate_pair = re.compile(
    r'(?P<first>[0-9]{1,2})\s*[AА]\s*\+\s*(?P<x>[0-9]+\s*[.,]\s*[0-9]{2,3})'
    r'(?:\s*[-–—−/]\s*|\s+)'
    r'(?P<second>[0-9]{1,2})\s*[БBВ5]\s*\+\s*(?P<y>[0-9]+\s*[.,]\s*[0-9]{2,3})',
    re.I,
)


def _normalize_manual_coordinate(text):
    match = _manual_coordinate_pair.fullmatch(text.strip())
    if match is None:
        return text
    x, y = (re.sub(r'\s+', '', match[key]).replace('.', ',') for key in ('x', 'y'))
    return f"{match['first']}A+{x}-{match['second']}Б+{y}"


_apply_before_manual_coordinate_format = _RequisiteRegionResult.apply


def _apply_region_with_coordinate_format(self, result):
    document, number, bbox, field, previous, raw, error = result
    if error or not _card_coordinate(field):
        return _apply_before_manual_coordinate_format(self, result)
    value = _normalize_manual_coordinate(raw)
    if value == raw:
        return _apply_before_manual_coordinate_format(self, result)

    existing = {id(candidate) for candidate in self.window.project.candidates}
    _apply_before_manual_coordinate_format(self, (document, number, bbox, field, previous, value, error))
    for candidate in self.window.project.candidates:
        if id(candidate) not in existing and candidate.field == field and candidate.selected:
            candidate.evidence[0].text = raw
            break


_RequisiteRegionResult.apply = _apply_region_with_coordinate_format

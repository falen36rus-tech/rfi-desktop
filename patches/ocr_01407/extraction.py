"""Resolve the work basis from the numbered ITP field."""

_ITP_CODE = re.compile(r'^\s*[:№-]?\s*(\d+(?:\s*[.,]\s*\d+)+)(?!\d|[.,]\s*\d)')
_ITP_CATALOG_REASON = 'Наименование из справочника по номеру пункта ПИИ'


def _is_work_caption(value):
    return bool(re.fullmatch(
        r'\W*(?:план\w*\s+(?:(?:контроля\s+)?качества|инспекци\w*\s*(?:и|/)\s*испытан\w*)'
        r'|inspection\s+and\s+test\s+plan(?:\s+no)?|критерии\s+при[её]мки|acceptance\s+criteria)\W*',
        value.strip(), re.I))


_apply_before_itp_basis = _apply_work_catalog


def _apply_work_catalog(result, path):
    result.candidates = [c for c in result.candidates if c.field != 'work_name' or not _is_work_caption(c.value)]
    stat = path.stat()
    titles = _work_index(str(path.resolve()), stat.st_size, stat.st_mtime_ns)
    readings = dict(_itp_codes(result.document.pages))
    matches = {}
    for code, evidence in readings.items():
        if code == '3.2' and '3.2.1' in readings and '3.2.1' in titles:
            continue
        title = titles.get(code)
        if title is None and code == '3.2.1':
            title = titles.get('3.2')
        if title:
            matches.setdefault(title, evidence)
    if not matches:
        return _apply_before_itp_basis(result, path)
    result.candidates = [
        Candidate('work_name', title, evidence, needs_review=True, reason=_ITP_CATALOG_REASON)
        for title, evidence in matches.items()
    ] + [c for c in result.candidates if c.field != 'work_name']

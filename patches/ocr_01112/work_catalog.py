_ITP_LABEL = re.compile(r'(?:№\s*)?пункт\w*\s+ПИИ|\bITP\s+activit\w*(?:\s+no\.?)?', re.I)
_ITP_CODE = re.compile(r'^\s*[:№-]?\s*(\d+(?:\s*[.,]\s*\d+)+)(?![\d.,])')


def _work_code(text):
    match = _ITP_CODE.match(text)
    return re.sub(r'\s+', '', match[1]).replace(',', '.') if match else None


@lru_cache(maxsize=2)
def _work_index(path, size, modified):
    titles = defaultdict(set)
    for row in _nv_rows(path):
        code = row.get('A', '').strip().replace(',', '.')
        title = row.get('B', '').strip()
        if re.fullmatch(r'\d+(?:\.\d+)+', code) and title:
            titles[code].add(title)
    return {code: next(iter(names)) for code, names in titles.items() if len(names) == 1}


def _work_catalog_path():
    settings = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'RFI Desktop' / 'nvk_settings.json'
    try:
        path = json.loads(settings.read_text(encoding='utf-8')).get('works')
    except (OSError, ValueError, AttributeError):
        path = None
    root = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path.cwd() / 'release_01112/RFI_Desktop'
    return Path(path) if path else root / 'reference' / 'NVK_Works.xlsx'


def _itp_codes(pages):
    from .form_parser import _items, _label

    for page in pages:
        if page.method == 'skipped' or page.kind == 'diagram':
            continue
        items = list(_items(page))
        for label in items:
            marker = _ITP_LABEL.search(label.text)
            if not marker and _label(label.text) != 'work_code':
                continue
            if marker and (code := _work_code(label.text[marker.end():])):
                yield code, [label.evidence]
                continue
            x0, y0, x1, y1 = label.box
            margin = max(3, (y1 - y0) * .6)
            nearby = [item for item in items if item is not label and item.box[0] >= x1 - 1
                      and item.box[0] - x1 <= max(60, page.width * .35)
                      and y0 - margin <= (item.box[1] + item.box[3]) / 2 <= y1 + margin]
            for item in sorted(nearby, key=lambda item: item.box[0]):
                if _label(item.text):
                    break
                if code := _work_code(item.text):
                    yield code, [item.evidence]
                    break
        for evidence in page.evidence:
            if marker := _ITP_LABEL.search(evidence.text):
                if code := _work_code(evidence.text[marker.end():]):
                    yield code, [evidence]


def _work_title_match(value, titles):
    text = _catalog_name(_catalog_ocr_text(value))
    if len(text) < 16:
        return None
    scores = []
    for title in set(titles):
        key = _catalog_name(title)
        similarity = SequenceMatcher(None, text, key, autojunk=False).ratio()
        if text in key:
            similarity = max(similarity, .93)
        scores.append((similarity, title))
    scores.sort(reverse=True)
    if scores and scores[0][0] >= .90 and (len(scores) == 1 or scores[0][0] - scores[1][0] >= .08):
        return scores[0][1]
    return None


def _apply_work_catalog(result, path):
    from .models import Candidate

    stat = path.stat()
    titles = _work_index(str(path.resolve()), stat.st_size, stat.st_mtime_ns)
    matches = {}
    for code, evidence in _itp_codes(result.document.pages):
        if code in titles:
            matches.setdefault(titles[code], evidence)
    old = [c for c in result.candidates if c.field == 'work_name']
    if not matches:
        for c in old:
            if title := _work_title_match(c.value, titles.values()):
                matches.setdefault(title, c.evidence)
    if matches:
        result.candidates = [Candidate('work_name', title, evidence, True)
                             for title, evidence in matches.items()] + [
                                 c for c in result.candidates if c.field != 'work_name']


_extract_before_work_catalog = extract_document


def extract_document(*args, **kwargs):
    result = _extract_before_work_catalog(*args, **kwargs)
    if not result.cancelled:
        try:
            _apply_work_catalog(result, _work_catalog_path())
        except (OSError, ValueError, _nv_zip.BadZipFile, _nv_xml.ParseError) as error:
            result.document.warnings.append(f'Справочник видов работ NVK: {error}')
    return result

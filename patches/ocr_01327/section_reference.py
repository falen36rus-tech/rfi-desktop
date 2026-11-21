"""Match section ranges against the bundled workbook by network and direction."""

from .coordinate_format import format_coordinate as _reference_format_coordinate
from .supplied_fields import valid_point as _reference_valid_point
from functools import lru_cache

_SECTION_REFERENCE_FILE = 'Объединённые участки и координаты.xlsx'
_SECTION_REFERENCE_SHEET = 'Участки и координаты'


def _section_reference_path():
    folder = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path.cwd() / 'release_01327' / 'RFI_Desktop'
    return folder / 'reference' / _SECTION_REFERENCE_FILE


@lru_cache(maxsize=2)
def _index_section_reference(path, size, modified):
    rows = iter(_nv_rows(path, sheet=_SECTION_REFERENCE_SHEET))
    header = next(rows, {})
    if tuple(header.get(column) for column in 'BCDEF') != ('Система', 'Участок от', 'Участок до', 'Координаты от', 'Координаты до'):
        raise ValueError('В справочнике участков отсутствуют ожидаемые колонки')
    index = defaultdict(list)
    for row, record in enumerate(rows, 2):
        network, left, right = (record.get(column, '').strip() for column in 'BCD')
        if not all((network, left, right)):
            continue
        pair = tuple(map(_section_node, (left, right)))
        values = tuple(_reference_format_coordinate(record.get(column, '')) for column in 'EF')
        points = tuple(_catalog_point(value) if _reference_valid_point(value) else None for value in values)
        if not any(points):
            continue
        index[pair].append((network, points, values, 'EF', row))
        if pair[0] != pair[1]:
            index[pair[::-1]].append((network, points[::-1], values[::-1], 'FE', row))
    return index


def _suggest_od_section_points(candidates):
    # The caller is shared with the earlier OD-only reference.
    networks = {c.value for c in candidates if c.field == 'network' and c.value}
    if len(networks) > 1:
        return
    by_field = defaultdict(list)
    suffixes = set()
    for candidate in candidates:
        by_field[candidate.field].append(candidate.value)
        if match := re.fullmatch(r'section_(?:from|to)(__\d+)?', candidate.field):
            suffixes.add(match[1] or '')
    if not suffixes:
        return
    try:
        path = _section_reference_path()
        stat = path.stat()
        index = _index_section_reference(path, stat.st_size, stat.st_mtime_ns)
    except (OSError, ValueError, _nv_zip.BadZipFile, _nv_xml.ParseError):
        return

    for suffix in sorted(suffixes):
        labels = [{_section_node(value) for value in by_field['section_' + direction + suffix] if value}
                  for direction in ('from', 'to')]
        if any(len(side) != 1 for side in labels):
            continue
        pair = tuple(next(iter(side)) for side in labels)
        fields = ['section_coordinate_' + direction + suffix for direction in ('from', 'to')]
        known = [{point for value in by_field[field] if (point := _catalog_point(value))} for field in fields]
        if not networks and not any(known):
            continue
        matches = [match for match in index.get(pair, ())
                   if (not networks or match[0] in networks)
                   and all(not readings or readings == {match[1][side]} for side, readings in enumerate(known))]
        for side, field in enumerate(fields):
            if known[side] or not matches or len({match[1][side] for match in matches}) != 1:
                continue
            _, points, values, columns, row = matches[0]
            if points[side] is not None:
                reason = f'{_OD_SECTION_SOURCE}, {_SECTION_REFERENCE_SHEET}!{columns[side]}{row}. Совпала пара участков: {pair[0]} → {pair[1]}.'
                candidates.append(Candidate(field, values[side], needs_review=True, reason=reason))

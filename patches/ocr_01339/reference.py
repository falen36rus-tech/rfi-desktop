"""Use the registered 1C endpoint spelling when preparing clipboard rows."""

from collections import defaultdict
from functools import lru_cache
from . import __version__
from .extraction import _catalog_point, _section_label_key, _section_labels_agree, _section_text

_NV_1C_SECTIONS_FILE = 'ВсеУчасткиТрубопроводовNVK1C.xlsx'
_NV_1C_SECTIONS_KEY = 'sections_1c'


def _nv_1c_sections_path(self):
    configured = self._nv_config.get(_NV_1C_SECTIONS_KEY)
    if configured and Path(configured).is_file():
        return Path(configured)
    if getattr(sys, 'frozen', False):
        app_dir = Path(sys.executable).parent
        root = app_dir.parent.parent
    else:
        root = Path.cwd()
        app_dir = root / ('release_' + __version__.replace('.', '')) / 'RFI_Desktop'
    shared = root / 'reference' / _NV_1C_SECTIONS_FILE
    return shared if shared.is_file() else app_dir / 'reference' / _NV_1C_SECTIONS_FILE


@lru_cache(maxsize=2)
def _index_1c_sections(path, size, modified):
    rows = iter(_nv_rows(path))
    header = next(rows, {})
    expected = ('МастерДокумент', 'НаименованиеСети', 'УчастокОт', 'УчастокДо', 'КоординатыОт', 'КоординатыДо')
    if tuple(header.get(column) for column in 'ACDEFG') != expected:
        raise ValueError('В выгрузке 1С отсутствуют ожидаемые столбцы участков.')
    index = defaultdict(set)
    for row in rows:
        names = tuple(row.get(column, '').strip() for column in 'DE')
        points = tuple(_catalog_point(row.get(column, '')) for column in 'FG')
        network = re.search(r'\(([^()]+)\)\s*$', row.get('C', ''))
        codes = _card_rd_codes(row.get('A', ''))
        if not network or not codes:
            continue
        network_code = network[1].strip().upper()
        for name, point in zip(names, points):
            if name and name != '-':
                key, _ = _section_label_key(name)
                scope = codes[0].removesuffix('-NVK'), network_code
                index[(*scope, key)].add((name, point))
                # Some 1C labels carry the network code as their prefix.
                if _section_text(name).upper().startswith(network_code + '-'):
                    short_key, _ = _section_label_key(_section_text(name)[len(network_code) + 1:])
                    index[(*scope, short_key)].add((name, point))
    return index


def _load_1c_sections(path):
    stat = path.stat()
    return _index_1c_sections(path, stat.st_size, stat.st_mtime_ns)


def _clipboard_registered_section(index, codes, network, name, coordinate):
    if not name:
        return name
    key, prefix = _section_label_key(name)
    matches = {entry for code in codes
               for entry in index.get((code.removesuffix('-NVK'), network, key), ())
               if not prefix or _section_labels_agree(name, entry[0])}
    if point := _catalog_point(coordinate):
        matches = {(label, registered) for label, registered in matches if registered == point}
    elif coordinate.strip() not in {'', '-'}:
        return name
    labels = {label for label, _ in matches}
    return next(iter(labels)) if len(labels) == 1 else name


def _clipboard_with_registered_sections(self):
    titles, values, unmapped = _clipboard_before_registered_sections(self)
    codes = _card_rd_codes(values[titles.index('Шифр РД')])
    network = values[titles.index('Сеть')].strip().upper()
    if not codes or not network:
        return titles, values, unmapped
    try:
        index = _load_1c_sections(_nv_1c_sections_path(self))
    except (OSError, ValueError, KeyError, _nv_zip.BadZipFile, _nv_xml.ParseError):
        return titles, values, unmapped

    for _, section_title, point_title in (
        ('from', 'Участок от', 'Координаты от'),
        ('to', 'Участок до', 'Координаты до'),
    ):
        section_column = titles.index(section_title)
        sections = values[section_column].split('\n')
        points = values[titles.index(point_title)].split('\n')
        values[section_column] = '\n'.join(
            _clipboard_registered_section(index, codes, network, name, points[i] if i < len(points) else '')
            for i, name in enumerate(sections)
        )
    return titles, values, unmapped


_clipboard_before_registered_sections = MainWindow._nv_payload
MainWindow._nv_payload = _clipboard_with_registered_sections



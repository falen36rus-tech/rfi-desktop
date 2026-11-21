"""Allow explicitly imported Windows network sources for the current session."""

_selected_network_sources = set()
_previous_local_source_path = local_source_path


def _is_network_pdf_path(value):
    return isinstance(value, str) and value.startswith(('\\\\', '//'))


def select_pdf_source(value):
    path = Path(value)
    if path.suffix.lower() != '.pdf':
        raise ValueError('Выберите файл PDF')
    if not _is_network_pdf_path(value):
        if re.match(r'^[A-Za-z][A-Za-z0-9+.-]*:', value) and not re.match(r'^[A-Za-z]:[\\/]', value):
            raise ValueError('Выберите PDF в Проводнике')
    resolved = path.resolve(strict=True)
    if not resolved.is_file():
        raise ValueError('Выбранный путь не является файлом PDF')
    if _is_network_pdf_path(str(resolved)):
        _selected_network_sources.add(str(resolved).casefold())
    return local_source_path(str(resolved))


def local_source_path(value):
    if _is_network_pdf_path(value):
        path = Path(value)
        if path.is_absolute() and str(path).casefold() in _selected_network_sources:
            return path
        raise ValueError('Сетевой PDF не выбран в этом сеансе. Добавьте его через «Добавить PDF».')
    return _previous_local_source_path(value)

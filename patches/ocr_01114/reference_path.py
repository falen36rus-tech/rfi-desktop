def _reference_file(filename):
    if getattr(sys, 'frozen', False):
        app_folder = Path(sys.executable).resolve().parent
        root = app_folder.parent.parent
    else:
        root = Path.cwd()
        app_folder = root / 'release_01114' / 'RFI_Desktop'
    shared = root / 'reference' / filename
    bundled = app_folder / 'reference' / filename
    return bundled if not shared.is_file() and bundled.is_file() else shared

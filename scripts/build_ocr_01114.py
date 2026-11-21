from pathlib import Path


release = Path('release_01114')
if release.exists():
    raise SystemExit('release_01114 already exists. Use a new version for the next release.')

previous = Path('scripts/build_ocr_0104_layout.py').read_text(encoding='utf-8')
previous = previous.replace('release_0104_layout', str(release))
previous = previous.replace('rollback_0104_layout', 'rollback_01114')
previous = previous.replace(".replace('0.10.3.12', '0.10.4')", ".replace('0.10.3.12', '0.11.14')")
previous = previous.replace(
    "Path('C:/Users/User/Downloads/Все материалы NVK.xlsx')",
    "Path('release_01113/RFI_Desktop/reference/NVK_Materials.xlsx')",
)
previous = previous.replace(
    "Path('C:/Users/User/Downloads/png-clipart-china-national-chemical-engineering-business-architectural-engineering-limited-company-chemical-engineering-text-logo.png')",
    "Path('release_01113/RFI_Desktop/assets/cc7_logo.png')",
)
previous = previous.replace(
    "replace('release_010313','release_01114')",
    "replace('release_010313','release_01114') + chr(10) + Path('patches/ocr_0115/coordinate_sources.py').read_text(encoding='utf-8') + chr(10) + Path('patches/ocr_01112/work_catalog.py').read_text(encoding='utf-8').replace('release_01112','release_01114')",
)
previous = previous.replace(
    "reader = ui[",
    "ui += chr(10) + Path('patches/ocr_0117/accepted_navigation.py').read_text(encoding='utf-8')\nreader = ui[",
)
previous = previous.replace(
    "reader = ui[",
    "ui += chr(10) + Path('patches/ocr_0118/date_editor.py').read_text(encoding='utf-8')\nreader = ui[",
)
previous = previous.replace(
    "reader = ui[",
    "ui += chr(10) + Path('patches/ocr_0119/candidate_validation.py').read_text(encoding='utf-8')\nreader = ui[",
)
menu = """ui = ui.replace("('template','Выбрать шаблон буфера…')", "('works','Выбрать справочник видов работ NVK…'),('template','Выбрать шаблон буфера…')")
ui = ui.replace("'NVK_Buffer.xlsx')", "'NVK_Works.xlsx' if key=='works' else 'NVK_Buffer.xlsx')")
"""
previous = previous.replace("reader = ui[", menu + "reader = ui[")
reference_code = Path('patches/ocr_01114/reference_path.py').read_text(encoding='utf-8')
resolver = """
_nv_reference_names = {
    'register': 'RFI_Register.xlsx',
    'materials': 'NVK_Materials.xlsx',
    'works': 'NVK_Works.xlsx',
    'template': 'NVK_Buffer.xlsx',
}

def _nv_shared_data_path(self, key):
    configured = self._nv_config.get(key)
    if configured and Path(configured).is_file():
        return Path(configured)
    return _reference_file(_nv_reference_names[key])

MainWindow._nv_data_path = _nv_shared_data_path
"""
ui_code = reference_code + chr(10) + resolver
previous = previous.replace("reader = ui[", "ui += chr(10) + ui_code\nreader = ui[")
shared_extraction = """
def _shared_catalog_path(filename, key):
    settings = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'RFI Desktop' / 'nvk_settings.json'
    try:
        configured = json.loads(settings.read_text(encoding='utf-8')).get(key)
    except (OSError, ValueError, AttributeError):
        configured = None
    return Path(configured) if configured and Path(configured).is_file() else _reference_file(filename)

def _material_catalog_path():
    return _shared_catalog_path('NVK_Materials.xlsx', 'materials')

def _work_catalog_path():
    return _shared_catalog_path('NVK_Works.xlsx', 'works')
"""
previous = previous.replace(
    ".replace('release_01112','release_01114')",
    ".replace('release_01112','release_01114') + chr(10) + reference_code + chr(10) + shared_extraction",
)
exec(compile(previous, __file__, 'exec'))

for filename in ('RFI_Register.xlsx', 'NVK_Buffer.xlsx'):
    shutil.copy2(Path('release_01113/RFI_Desktop/reference') / filename, destination / filename)

shutil.copy2(Path('release_01113/RFI_Desktop/reference/NVK_Works.xlsx'), destination / 'NVK_Works.xlsx')

shared = Path('reference')
shared.mkdir(exist_ok=True)
for filename in ('RFI_Register.xlsx', 'NVK_Buffer.xlsx', 'NVK_Materials.xlsx', 'NVK_Works.xlsx'):
    source = destination / filename
    target = shared / filename
    if not target.exists():
        shutil.copy2(source, target)
    if not target.is_file():
        raise RuntimeError(f'Shared reference is unavailable: {target}')
    source.unlink()
destination.rmdir()

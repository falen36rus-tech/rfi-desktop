from pathlib import Path


release = Path('release_0118')
if release.exists():
    raise SystemExit('release_0118 already exists. Use a new version for the next release.')

previous = Path('scripts/build_ocr_0104_layout.py').read_text(encoding='utf-8')
previous = previous.replace('release_0104_layout', str(release))
previous = previous.replace('rollback_0104_layout', 'rollback_0118')
previous = previous.replace(".replace('0.10.3.12', '0.10.4')", ".replace('0.10.3.12', '0.11.8')")
previous = previous.replace(
    "Path('C:/Users/User/Downloads/Все материалы NVK.xlsx')",
    "Path('release_0117/RFI_Desktop/reference/NVK_Materials.xlsx')",
)
previous = previous.replace(
    "Path('C:/Users/User/Downloads/png-clipart-china-national-chemical-engineering-business-architectural-engineering-limited-company-chemical-engineering-text-logo.png')",
    "Path('release_0117/RFI_Desktop/assets/cc7_logo.png')",
)
previous = previous.replace(
    "replace('release_010313','release_0118')",
    "replace('release_010313','release_0118') + chr(10) + Path('patches/ocr_0115/coordinate_sources.py').read_text(encoding='utf-8')",
)
previous = previous.replace(
    "reader = ui[",
    "ui += chr(10) + Path('patches/ocr_0117/accepted_navigation.py').read_text(encoding='utf-8')\nreader = ui[",
)
previous = previous.replace(
    "reader = ui[",
    "ui += chr(10) + Path('patches/ocr_0118/date_editor.py').read_text(encoding='utf-8')\nreader = ui[",
)
exec(compile(previous, __file__, 'exec'))

for filename in ('RFI_Register.xlsx', 'NVK_Buffer.xlsx'):
    shutil.copy2(Path('release_0117/RFI_Desktop/reference') / filename, destination / filename)

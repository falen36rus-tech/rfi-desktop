from pathlib import Path


release = Path('release_01113')
if release.exists():
    raise SystemExit('release_01113 already exists. Use a new version for the next release.')

previous = Path('scripts/build_ocr_0104_layout.py').read_text(encoding='utf-8')
previous = previous.replace('release_0104_layout', str(release))
previous = previous.replace('rollback_0104_layout', 'rollback_01113')
previous = previous.replace(".replace('0.10.3.12', '0.10.4')", ".replace('0.10.3.12', '0.11.13')")
previous = previous.replace(
    "Path('C:/Users/User/Downloads/Все материалы NVK.xlsx')",
    "Path('release_01112/RFI_Desktop/reference/NVK_Materials.xlsx')",
)
previous = previous.replace(
    "Path('C:/Users/User/Downloads/png-clipart-china-national-chemical-engineering-business-architectural-engineering-limited-company-chemical-engineering-text-logo.png')",
    "Path('release_01112/RFI_Desktop/assets/cc7_logo.png')",
)
previous = previous.replace(
    "replace('release_010313','release_01113')",
    "replace('release_010313','release_01113') + chr(10) + Path('patches/ocr_0115/coordinate_sources.py').read_text(encoding='utf-8') + chr(10) + Path('patches/ocr_01112/work_catalog.py').read_text(encoding='utf-8').replace('release_01112','release_01113')",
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
exec(compile(previous, __file__, 'exec'))

for filename in ('RFI_Register.xlsx', 'NVK_Buffer.xlsx'):
    shutil.copy2(Path('release_01112/RFI_Desktop/reference') / filename, destination / filename)

shutil.copy2(Path('release_01112/RFI_Desktop/reference/NVK_Works.xlsx'), destination / 'NVK_Works.xlsx')

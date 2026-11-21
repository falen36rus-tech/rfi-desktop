from pathlib import Path

previous = Path('scripts/build_ocr_010312.py').read_text(encoding='utf-8')
previous = previous.replace('release_010312/RFI_Desktop', 'release_0104_current/RFI_Desktop')
previous = previous.replace('rollback_010312', 'rollback_0104_current').replace('0.10.3.12', '0.10.4')
changes = '''
ui = ui.replace('Справочник и шаблон NVK', 'Справочники и шаблон буфера')
ui = ui.replace(
    "('template','Выбрать шаблон буфера…')",
    "('materials','Выбрать справочник материалов NVK…'),('template','Выбрать шаблон буфера…')",
)
ui = ui.replace("'NVK_Buffer.xlsx')", "'NVK_Materials.xlsx' if key=='materials' else 'NVK_Buffer.xlsx')")
ui = ui.replace(
    "if key=='template' and len(rows)<2:",
    "if key=='materials' and (not rows or rows[0].get('F')!='НаименованиеМатериала'):"
    "raise ValueError('В столбце F должен быть заголовок «НаименованиеМатериала»')\\n        "
    "if key=='template' and len(rows)<2:",
)
ui += '\\n' + Path('patches/ocr_010317/source_navigation.py').read_text(encoding='utf-8')
ui += '\\n' + Path('patches/ocr_010320/candidate_order.py').read_text(encoding='utf-8')
ui += '\\n' + Path('patches/ocr_010321/branding.py').read_text(encoding='utf-8')
ui += '\\n' + Path('patches/ocr_0104_current/status.py').read_text(encoding='utf-8')
ui = ui.replace('release_010321/RFI_Desktop', 'release_0104_current/RFI_Desktop')
reader = ui[ui.index('_NV_NS='):ui.index('def _nv_rfi')]
catalog = (
    Path('patches/ocr_010319/material_list.py').read_text(encoding='utf-8') + '\\n' +
    'import zipfile as _nv_zip\\nimport xml.etree.ElementTree as _nv_xml\\n'
    + reader + '\\n' + Path('patches/ocr_010313/catalog.py').read_text(encoding='utf-8').replace('release_010313','release_0104_current')
)
'''
previous = previous.replace(
    'previous = previous.replace("builder = (root", changes + "\\nbuilder = (root", 1)',
    'changes += ' + repr(changes) + '\n'
    'previous = previous.replace("builder = (root", changes + "\\nbuilder = (root", 1)\n'
    'previous = previous.replace("repr(\'\\\\n\' + extraction)", "repr(\'\\\\n\' + extraction + \'\\\\n\' + catalog)")',
)
exec(compile(previous, __file__, 'exec'))

import shutil
destination = Path('release_0104_current/RFI_Desktop/reference')
shutil.copy2(Path('C:/Users/User/Downloads/Все материалы NVK.xlsx'), destination / 'NVK_Materials.xlsx')

assets = destination.parent / 'assets'
assets.mkdir(exist_ok=True)
shutil.copy2(Path('C:/Users/User/Downloads/png-clipart-china-national-chemical-engineering-business-architectural-engineering-limited-company-chemical-engineering-text-logo.png'), assets / 'cc7_logo.png')

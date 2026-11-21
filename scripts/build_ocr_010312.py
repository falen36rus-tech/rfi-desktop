from pathlib import Path

previous = Path('scripts/build_ocr_010311.py').read_text(encoding='utf-8')
previous = previous.replace('rollback_010311', 'rollback_010312')
previous = previous.replace('release_010311/RFI_Desktop', 'release_010312/RFI_Desktop')
previous = previous.replace('0.10.3.11', '0.10.3.12')
previous = previous.replace("Path('release_01039/RFI_Desktop/reference/", "Path('release_010311/RFI_Desktop/reference/")
changes = '''
ui = ui.replace(
    'labels={_nv_section(label):key for key,label in layout}',
    'labels={_nv_section(label):key for key,label in _all_requisite_rows(self.project)}',
)
ui = ui.replace(
    'fields.append(key);titles.append(rows[0].get(col,',
    "if key in _requisite_settings(self.project).get('hidden', []):continue\\n    "
    '    fields.append(key);titles.append(rows[0].get(col,',
)
ui += '\\n' + Path('patches/ocr_010312/requisites.py').read_text(encoding='utf-8')
'''
previous = previous.replace("builder = (root", changes + "\nbuilder = (root", 1)
exec(compile(previous, __file__, 'exec'))

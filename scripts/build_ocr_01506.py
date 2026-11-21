from pathlib import Path
import json
import marshal
import shutil
import sys
from PyInstaller.archive.readers import CArchiveReader
from PyInstaller.archive.writers import CArchiveWriter, ZlibArchiveWriter

source = Path('release_01505/RFI_Desktop')
destination = Path('release_01506/RFI_Desktop')
if destination.parent.exists():
    if '--refresh-unpublished-candidate' not in sys.argv:
        raise SystemExit('Release 0.15.06 already exists')
    existing = json.loads((destination / 'BUILD_INFO.json').read_text(encoding='utf-8'))
    if existing.get('version') != '0.15.06' or existing.get('base') != '0.15.05':
        raise SystemExit('Unrecognized candidate')
qa = Path('output/qa/rollback_01506')
qa.mkdir(parents=True, exist_ok=True)
exe = source / 'RFI_Desktop.exe'
archive = CArchiveReader(str(exe))
modules = archive.open_embedded_archive('PYZ.pyz')
patches = Path('patches/ocr_01506')
def patch_text(*files):
    return '\n'.join((patches / file).read_text(encoding='utf-8-sig') for file in files)


extensions = {
    'rfi_desktop.civil': patch_text('civil.py'),
    'rfi_desktop.extraction': patch_text('extraction.py'),
    'rfi_desktop.ui': patch_text('ui.py'),
    'rfi_desktop': "__version__ = '0.15.06'",
}
entries, code = [], {}
for name, (kind, *_) in modules.toc.items():
    if kind == 3:
        entries.append((name, None, 'PYMODULE'))
        continue
    original = modules.extract(name)
    if name in extensions:
        original = compile('import marshal\nexec(marshal.loads(' + repr(marshal.dumps(original)) + '))\n' +
                           extensions[name], original.co_filename, 'exec', optimize=1)
    code[name] = original
    entries.append((name, '__init__.py' if kind == 1 else name + '.py', 'PYMODULE'))
common_module = 'rfi_desktop.common_work'
entries.append((common_module, 'common_work.py', 'PYMODULE'))
code[common_module] = compile(patch_text('common_work.py'), 'rfi_desktop/common_work.py', 'exec', optimize=1)
extra_modules = {common_module}
for path in Path('output/qa/xls_reader/xlrd').rglob('*.py'):
    relative = path.relative_to('output/qa/xls_reader').with_suffix('')
    is_package = path.name == '__init__.py'
    name = '.'.join(relative.parts[:-1] if is_package else relative.parts)
    entries.append((name, '__init__.py' if is_package else name + '.py', 'PYMODULE'))
    code[name] = compile(path.read_text(encoding='utf-8-sig'), str(path), 'exec', optimize=1)
    extra_modules.add(name)
pyz = qa / 'PYZ.pyz'
ZlibArchiveWriter(str(pyz), entries, code)

class PackageWriter(CArchiveWriter):
    def _write_entry(self, fp, entry):
        name, path, compress, kind = entry
        if kind == 'o':
            return self._write_blob(fp, b'', name, kind)
        if name == 'PYZ.pyz':
            return self._write_file(fp, path, name, kind, compress=compress)
        return self._write_blob(fp, archive.extract(name), name, kind, compress=compress)

package = qa / 'package.pkg'
entries = [(name, str(pyz), info[3], info[4]) for name, info in archive.toc.items()]
entries.extend((option, '', 0, 'o') for option in archive.options)
PackageWriter(str(package), entries, 'python312.dll')
if not destination.exists():
    shutil.copytree(source, destination)
output = destination / 'RFI_Desktop.exe'
output.write_bytes(exe.read_bytes()[:archive._start_offset] + package.read_bytes())
assert set(CArchiveReader(str(output)).open_embedded_archive('PYZ.pyz').toc) == set(modules.toc) | extra_modules
info_path = destination / 'BUILD_INFO.json'
info = json.loads(info_path.read_text(encoding='utf-8'))
info.update(version='0.15.06', base='0.15.05')
info['changes'] = list(dict.fromkeys([*info['changes'], 'Ctrl+Z отменяет добавление и удаление реквизитов. Общий справочник оснований работ подбирается по плану контроля и коду пункта для всех дисциплин.']))
info_path.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding='utf-8')
for filename in ('Виды работ общие.xls',):
    shutil.copy2(Path('reference') / filename, destination / 'reference' / filename)
print('Built 0.15.06 from 0.15.05')

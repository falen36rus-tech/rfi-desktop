from pathlib import Path
import json
import marshal
import shutil
import sys
from PyInstaller.archive.readers import CArchiveReader
from PyInstaller.archive.writers import CArchiveWriter, ZlibArchiveWriter

source = Path('release_01320/RFI_Desktop')
destination = Path('release_01321/RFI_Desktop')
if destination.parent.exists():
    if '--refresh-unpublished-candidate' not in sys.argv:
        raise SystemExit('Release 0.13.21 already exists')
    existing = json.loads((destination / 'BUILD_INFO.json').read_text(encoding='utf-8'))
    if existing.get('version') != '0.13.21' or existing.get('base') != '0.13.20':
        raise SystemExit('Unrecognized candidate')
qa = Path('output/qa/rollback_01321')
qa.mkdir(parents=True, exist_ok=True)
exe = source / 'RFI_Desktop.exe'
archive = CArchiveReader(str(exe))
modules = archive.open_embedded_archive('PYZ.pyz')
patches = Path('patches/ocr_01321')
extensions = {
    'rfi_desktop.ui': '\n'.join((patches / name).read_text(encoding='utf-8-sig')
                              for name in ('network_import.py', 'document_status.py')),
    'rfi_desktop.validation': (patches / 'network_source.py').read_text(encoding='utf-8-sig'),
    'rfi_desktop': "__version__ = '0.13.21'",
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
assert set(CArchiveReader(str(output)).open_embedded_archive('PYZ.pyz').toc) == set(modules.toc)
info_path = destination / 'BUILD_INFO.json'
info = json.loads(info_path.read_text(encoding='utf-8'))
info.update(version='0.13.21', base='0.13.20')
info['changes'] = list(dict.fromkeys(info['changes']))
info['changes'].append('Исправлен предпросмотр PDF, добавленных с подключённых сетевых дисков и по UNC-пути.')
info['changes'].append('Добавлена цветовая подсветка обработки, готовности и просмотра PDF.')
info_path.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding='utf-8')
print('Built 0.13.21 from 0.13.20')





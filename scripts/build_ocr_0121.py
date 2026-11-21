from pathlib import Path
import json
import marshal
import shutil
from PyInstaller.archive.readers import CArchiveReader
from PyInstaller.archive.writers import CArchiveWriter, ZlibArchiveWriter

source = Path('release_01120/RFI_Desktop')
destination = Path('release_0121/RFI_Desktop')
if destination.parent.exists():
    raise SystemExit('Release 0.12.1 already exists')
qa = Path('output/qa/rollback_0121')
qa.mkdir(parents=True, exist_ok=True)
exe = source / 'RFI_Desktop.exe'
archive = CArchiveReader(str(exe))
modules = archive.open_embedded_archive('PYZ.pyz')
extensions = {
    'rfi_desktop.ui': Path('patches/ocr_0121/common_file.py').read_text(encoding='utf-8'),
    'rfi_desktop': "__version__ = '0.12.1'",
}
entries = []
code = {}
for name, (kind, *_) in modules.toc.items():
    if kind == 3:
        entries.append((name, None, 'PYMODULE'))
        continue
    original = modules.extract(name)
    if name in extensions:
        original = compile('import marshal' + chr(10)
                           + 'exec(marshal.loads(' + repr(marshal.dumps(original)) + '))' + chr(10)
                           + extensions[name], original.co_filename, 'exec', optimize=1)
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
shutil.copytree(source, destination)
output = destination / 'RFI_Desktop.exe'
output.write_bytes(exe.read_bytes()[:archive._start_offset] + package.read_bytes())
assert set(CArchiveReader(str(output)).open_embedded_archive('PYZ.pyz').toc) == set(modules.toc)
info_path = destination / 'BUILD_INFO.json'
info = json.loads(info_path.read_text(encoding='utf-8'))
info.update(version='0.12.1', base='0.11.20')
info['changes'].extend(['Автозаполнение реквизитов по принятому RFI из общего файла; кандидаты PDF заменяют значения'])
info_path.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding='utf-8')
print('Built 0.12.1 from 0.11.20')

common_source = Path('C:/Users/User/Downloads/НВК_RFI_v3 03.11 09-29 доводка 4.xlsx')
common_target = Path('reference/NVK_RFI_Common.xlsx')
if not common_target.exists():
    shutil.copy2(common_source, common_target)

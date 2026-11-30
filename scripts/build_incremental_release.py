"""Build a new release using a restored executable and explicit module patches."""
import argparse
import json
import marshal
import shutil
from pathlib import Path
from PyInstaller.archive.readers import CArchiveReader
from PyInstaller.archive.writers import CArchiveWriter, ZlibArchiveWriter

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, help="Base version, for example 0.15.08")
    parser.add_argument("--version", required=True, help="New version, for example 0.15.09")
    parser.add_argument("--base-directory", help="Explicit complete base bundle directory")
    parser.add_argument("--patch", action="append", required=True, metavar="MODULE=FILE")
    parser.add_argument("--change", action="append", default=[], help="Release note")
    parser.add_argument("--refresh-unpublished-candidate", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    base = root / ("release_" + args.base.replace(".", "")) / "RFI_Desktop"
    if args.base_directory:
        base = Path(args.base_directory).resolve()
    base_info = json.loads((base / 'BUILD_INFO.json').read_text(encoding='utf-8'))
    if base_info.get('version') != args.base:
        raise SystemExit('Base metadata version differs from --base')
    target = root / ("release_" + args.version.replace(".", "")) / "RFI_Desktop"
    if target.parent.exists():
        if not args.refresh_unpublished_candidate:
            raise SystemExit("The target release already exists. Choose a new version.")
        existing = json.loads((target / 'BUILD_INFO.json').read_text(encoding='utf-8'))
        if existing.get('version') != args.version or existing.get('base') != args.base:
            raise SystemExit('Unrecognized unpublished candidate')
    patches = {}
    for value in args.patch:
        module, filename = value.split("=", 1)
        patches[module] = Path(filename).read_text(encoding="utf-8-sig")
    patches["rfi_desktop"] = "__version__ = " + repr(args.version)
    archive = CArchiveReader(str(base / "RFI_Desktop.exe"))
    modules = archive.open_embedded_archive("PYZ.pyz")
    missing = patches.keys() - modules.toc.keys()
    if missing:
        raise SystemExit("Unknown modules: " + ", ".join(sorted(missing)))
    output = root / "output" / ("build_" + args.version)
    output.mkdir(parents=True, exist_ok=True)
    entries, code = [], {}
    for name, (kind, *_) in modules.toc.items():
        if kind == 3:
            entries.append((name, None, "PYMODULE"))
            continue
        original = modules.extract(name)
        if name in patches:
            text = "import marshal\nexec(marshal.loads(" + repr(marshal.dumps(original)) + "))\n" + patches[name]
            original = compile(text, original.co_filename, "exec", optimize=1)
        code[name] = original
        entries.append((name, "__init__.py" if kind == 1 else name + ".py", "PYMODULE"))
    pyz = output / "PYZ.pyz"
    ZlibArchiveWriter(str(pyz), entries, code)

    class Writer(CArchiveWriter):
        def _write_entry(self, stream, entry):
            name, path, compress, kind = entry
            if kind == "o":
                return self._write_blob(stream, b"", name, kind)
            if name == "PYZ.pyz":
                return self._write_file(stream, path, name, kind, compress=compress)
            return self._write_blob(stream, archive.extract(name), name, kind, compress=compress)

    package = output / "package.pkg"
    entries = [(name, str(pyz), info[3], info[4]) for name, info in archive.toc.items()]
    entries.extend((option, "", 0, "o") for option in archive.options)
    Writer(str(package), entries, "python312.dll")
    if not target.exists():
        shutil.copytree(base, target)
    original = (base / "RFI_Desktop.exe").read_bytes()
    (target / "RFI_Desktop.exe").write_bytes(original[:archive._start_offset] + package.read_bytes())
    info = json.loads((target / "BUILD_INFO.json").read_text(encoding="utf-8"))
    info.update(version=args.version, base=args.base)
    info['changes'] = list(dict.fromkeys([*info.get('changes', []), *args.change]))
    (target / "BUILD_INFO.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    print(target)

if __name__ == "__main__":
    main()

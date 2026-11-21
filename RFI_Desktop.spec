# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

root = Path(SPECPATH)
model_dir = root / 'models' / 'ocr'
if not model_dir.exists() or not list(model_dir.rglob('*.onnx')):
    raise RuntimeError('OCR models are missing. Run scripts/setup_ocr_models.py first.')

datas = [(str(model_dir), 'models/ocr')]
datas += [(str(root / 'assets'), 'assets')]
datas += collect_data_files('rapidocr')
binaries = collect_dynamic_libs('onnxruntime')

a = Analysis(
    ['run_app.py'],
    pathex=[str(root / 'src')],
    binaries=binaries,
    datas=datas,
    hiddenimports=collect_submodules('rapidocr') + ['onnxruntime', 'cv2'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter', 'pytest', 'PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets', 'PySide6.QtQml', 'PySide6.QtQuick', 'matplotlib', 'scipy', 'torch', 'paddle', 'tensorflow', 'pandas'],
    noarchive=False,
    optimize=1,
)
# Qt 6.10 uses Windows' ICU API (unversioned ucnv_* exports). A Poppler
# installation on PATH can incorrectly supply its private ICU 78 DLL here.
# Windows provides the correct system library; do not shadow it in the bundle.
a.binaries = [entry for entry in a.binaries
              if Path(entry[0]).name.lower() not in {'icuuc.dll', 'icudt78.dll'}]
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='RFI_Desktop',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(root / 'assets' / 'app_icon.ico'),
    version=str(root / 'assets' / 'windows_version.txt'),
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='RFI_Desktop')


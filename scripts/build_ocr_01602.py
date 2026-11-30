"""Build 0.16.02 from the local verified 0.16.01 bundle."""
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
command = [sys.executable, str(root / 'scripts/build_incremental_release.py'),
           '--base', '0.16.01', '--version', '0.16.02']
for module, name in (('page_routing','routing'),('extraction','extraction'),('ui','ui')):
    command.extend(('--patch', f'rfi_desktop.{module}={root / "patches/ocr_01602" / (name + ".py")}'))
command.extend(('--change', 'Исполнительные профили сохраняются для OCR; двойной щелчок по названию реквизита показывает источник; труба и футляр считаются по фактическим длинам при отсутствии готового итога.'))
subprocess.run(command, check=True, cwd=root)

"""Apply the section changes to an existing Windows 0.15.10 release."""

import json
from pathlib import Path
import subprocess
import sys


if __name__ == '__main__':
    scripts = Path(__file__).resolve().parent
    root = scripts.parent
    patches = root / 'patches' / 'ocr_01509'
    command = [sys.executable, str(scripts / 'build_incremental_release.py'),
               '--base', '0.15.10', '--version', '0.15.11']
    for module in ('scheme_coordinates', 'extraction', 'ui'):
        command.extend(('--patch', f'rfi_desktop.{module}={patches / (module + ".py")}'))
    subprocess.run(command, check=True)
    info_path = root / 'release_01511' / 'RFI_Desktop' / 'BUILD_INFO.json'
    info = json.loads(info_path.read_text(encoding='utf-8'))
    info['changes'].extend([
        'Участки из монтажных и геодезических схем сверяются со справочником Excel.',
        'Координаты исключены из сканирования, реквизитов, кандидатов и буфера 1С.',
        'Реквизит оставляет текущий лист открытым, кандидат показывает источник в PDF.',
    ])
    info_path.write_text(json.dumps(info, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

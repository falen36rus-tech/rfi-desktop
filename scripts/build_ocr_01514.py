"""Build the Windows 0.15.14 update from the existing 0.15.13 release."""

import json
from pathlib import Path
import subprocess
import sys


if __name__ == '__main__':
    scripts = Path(__file__).resolve().parent
    root = scripts.parent
    patches = root / 'patches' / 'ocr_01514'
    command = [sys.executable, str(scripts / 'build_incremental_release.py'),
               '--base', '0.15.13', '--version', '0.15.14']
    for module in ('ui', 'widgets'):
        command.extend(('--patch', f'rfi_desktop.{module}={patches / (module + ".py")}'))
    subprocess.run(command, check=True)
    info_path = root / 'release_01514' / 'RFI_Desktop' / 'BUILD_INFO.json'
    info = json.loads(info_path.read_text(encoding='utf-8'))
    info['changes'].extend([
        'В инженерных сетях точка контроля и место осмотра скрыты. Буфер 1С содержит H и Site/Площадка.',
        'Колесо мыши сразу меняет масштаб вокруг курсора. PDF перерисовывается после паузы.',
    ])
    info_path.write_text(json.dumps(info, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

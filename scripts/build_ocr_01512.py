"""Build 0.15.12 on the verified 0.15.10 Windows executable."""

import json
from pathlib import Path
import subprocess
import sys


if __name__ == '__main__':
    scripts = Path(__file__).resolve().parent
    root = scripts.parent
    patches = root / 'patches' / 'ocr_01509'
    command = [sys.executable, str(scripts / 'build_incremental_release.py'),
               '--base', '0.15.10', '--version', '0.15.12']
    for module in ('scheme_coordinates', 'extraction', 'ui'):
        command.extend(('--patch', f'rfi_desktop.{module}={patches / (module + ".py")}'))
    subprocess.run(command, check=True)
    info_path = root / 'release_01512' / 'RFI_Desktop' / 'BUILD_INFO.json'
    info = json.loads(info_path.read_text(encoding='utf-8'))
    info['changes'].extend([
        'Сохранены правки 0.15.11. Координаты исключены; реквизит оставляет текущий лист открытым, кандидат показывает источник.',
        'Границы участка читаются со схемы. Написание и направление берутся из совпавшей строки справочника Excel.',
        'Материалы и величины из блока «К предъявлению» копируются в отдельный столбец «Объёмы по RFI».',
        'Общий объём нескольких последовательных участков переносится один раз с указанием всех участков.',
    ])
    info_path.write_text(json.dumps(info, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

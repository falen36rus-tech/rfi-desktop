"""Build the Windows 0.15.09 update from the restored 0.15.08 release."""

from pathlib import Path
import subprocess
import sys


if __name__ == '__main__':
    scripts = Path(__file__).resolve().parent
    patches = scripts.parent / 'patches' / 'ocr_01509'
    command = [sys.executable, str(scripts / 'build_incremental_release.py'),
               '--base', '0.15.08', '--version', '0.15.09']
    for module in ('scheme_coordinates', 'extraction', 'ui'):
        command.extend(('--patch', f'rfi_desktop.{module}={patches / (module + ".py")}'))
    subprocess.run(command, check=True)

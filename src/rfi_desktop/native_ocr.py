"""Optional local Windows Russian OCR for independent axis-letter verification."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time


def recognize_images(images,cancel_event=None):
    if os.name!='nt' or not images:return [[] for _ in images]
    root=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parents[2]))
    script=root/'assets'/'windows_ocr.ps1'
    executable=Path(os.environ.get('SystemRoot','C:/Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
    if not script.is_file() or not executable.is_file():return [[] for _ in images]
    try:
        with tempfile.TemporaryDirectory(prefix='rfi-axis-') as directory:
            paths=[]
            for n,image in enumerate(images):
                path=Path(directory)/f'{n}.png';image.save(path);paths.append(str(path))
            request=Path(directory)/'request.json';request.write_text(json.dumps(paths),encoding='utf-8')
            process=subprocess.Popen([str(executable),'-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass',
                '-File',str(script),'-RequestPath',str(request)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                creationflags=subprocess.CREATE_NO_WINDOW)
            deadline=time.monotonic()+45
            try:
                while True:
                    if (cancel_event is not None and cancel_event.is_set()) or time.monotonic()>deadline:
                        process.kill();process.communicate()
                        return [[] for _ in images]
                    try:
                        stdout,_=process.communicate(timeout=.15);break
                    except subprocess.TimeoutExpired:continue
            finally:
                if process.poll() is None:process.kill();process.communicate()
            if process.returncode:return [[] for _ in images]
            data=json.loads(stdout.decode('utf-8-sig'))
            if not isinstance(data,list) or len(data)!=len(images):return [[] for _ in images]
            return [r.get('lines',[]) for r in data]
    except (OSError,ValueError,TypeError):
        return [[] for _ in images]


def verified_axis(rapid,native):
    """Take digits only from RapidOCR and a missing letter from independent OCR.

    Native OCR's numeric lookalikes must agree with every RapidOCR digit. A
    valid conflicting letter, missing digit, or changed decimal is rejected.
    """
    compact=lambda t:re.sub(r'[\s()\[\]]','',t).replace(',','.')
    raw=compact(rapid)
    first=re.fullmatch(r'(\d{2})([0-9A-ZА-ЯЁ])\+(\d+\.\d+)',raw,re.I)
    second=re.fullmatch(r'([0-9ОOЗ]{2})([А-ЯЁ])\+([0-9ОOЗ]+\.[0-9ОOЗ]+)',compact(native).upper())
    if not first or not second or not first[2].isdigit():return None
    numeric=lambda t:t.translate(str.maketrans({'О':'0','O':'0','З':'3'}))
    if first[1]!=numeric(second[1]) or first[3]!=numeric(second[3]):return None
    value=f'{first[1]}{second[2]}+{first[3]}'
    if '(' in rapid:value='('+value+')'
    return value

"""Local OCR cache. Keys include PDF bytes and OCR pipeline version, never approvals."""
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import tempfile
import os

from .app_paths import user_data_path
from .models import Project

PIPELINE = "ocr-v3-axis-probe-cyrillic5-200dpi"


def _path(sha, page):
    key = hashlib.sha256(f"{PIPELINE}:{sha}:{page}".encode()).hexdigest()
    directory = user_data_path() / "ocr_cache"
    directory.mkdir(parents=True, exist_ok=True)
    return directory / (key + ".json")


def load_page(sha, number, document_id):
    try:
        data = json.loads(_path(sha, number).read_text(encoding="utf-8"))
        record = Project.from_dict({"documents": [{"pages": [data]}]}).documents[0].pages[0]
        if record.number != number or record.method in {"partial", "error"}:
            return None
        for evidence in record.evidence:
            evidence.document_id = document_id
        return record
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save_page(sha, page):
    if page.method not in {"ocr", "pdf-text+ocr"}:
        return
    destination = _path(sha, page.number)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=destination.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(asdict(page), stream, ensure_ascii=False, allow_nan=False)
        os.replace(temporary, destination)
        temporary = None
    except OSError:
        pass  # A full/unwritable cache must not prevent extraction.
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


def _screen_path(sha, number):
    from .page_routing import ROUTING_VERSION
    key = hashlib.sha256(f'screen:{ROUTING_VERSION}:{PIPELINE}:{sha}:{number}'.encode()).hexdigest()
    directory = user_data_path() / 'ocr_cache'
    directory.mkdir(parents=True,exist_ok=True)
    return directory/(key+'.json')


def load_screen(sha, number, document_id):
    try:
        data=json.loads(_screen_path(sha,number).read_text(encoding='utf-8'))
        record=Project.from_dict({'documents':[{'pages':[data]}]}).documents[0].pages[0]
        from .page_routing import EXCLUDED
        if record.number != number or record.method != 'skipped' or record.kind not in EXCLUDED:
            return None
        for evidence in record.evidence:
            evidence.document_id=document_id
        return record
    except (OSError,ValueError,KeyError,TypeError):
        return None


def save_screen(sha, record):
    target=_screen_path(sha,record.number)
    temporary=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=target.parent,delete=False) as stream:
            temporary=Path(stream.name)
            json.dump(asdict(record),stream,ensure_ascii=False,allow_nan=False)
        os.replace(temporary,target)
        temporary=None
    except OSError:
        pass
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)

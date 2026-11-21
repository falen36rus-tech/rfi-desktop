"""Select the RFI parser without sharing a discipline between worker threads."""

from contextvars import ContextVar
from .civil import CIVIL, NETWORKS, apply_civil_form, selected_profile

_rfi_profile_preferences = ContextVar('rfi_profile_preferences', default=None)


def _rfi_profile_key(path):
    return os.path.normcase(os.path.abspath(os.fspath(path)))


def _extraction_profile(document):
    preferences = _rfi_profile_preferences.get() or {}
    return selected_profile(document, preferences.get(_rfi_profile_key(document.path), preferences.get(None, NETWORKS)))


_apply_network_work_catalog = _apply_work_catalog


def _apply_work_catalog(result, path):
    if _extraction_profile(result.document) != CIVIL:
        return _apply_network_work_catalog(result, path)


_extract_before_civil = extract_document


def extract_document(*args, **kwargs):
    result = _extract_before_civil(*args, **kwargs)
    document = result.document
    document.discipline_profile = _extraction_profile(document)
    if document.discipline_profile == CIVIL:
        engine = None if result.cancelled else kwargs.get('ocr') or _activity_ocr()
        result.candidates = apply_civil_form(result, engine, kwargs.get('cancel_event'))
    return result

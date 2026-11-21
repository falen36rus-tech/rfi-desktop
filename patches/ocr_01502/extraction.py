"""Keep the same discipline on a PDF across imports and OCR retries."""


def _extraction_profile(document):
    preferences = _rfi_profile_preferences.get() or {}
    requested = preferences.get(_rfi_profile_key(document.path), preferences.get(None))
    return requested or selected_profile(document)

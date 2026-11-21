from .common_work import resolve as _resolve_common_work


def _apply_work_catalog(result, path):
    # The civil parser applies the same catalogue when it builds its own fields.
    if _extraction_profile(result.document) != CIVIL:
        _resolve_common_work(result, _activity_ocr())

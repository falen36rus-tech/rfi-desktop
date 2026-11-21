_manual_original_skip_tables=_skip_material_tables
def _skip_material_tables(page):
    from .page_routing import _manual_page_scope
    if getattr(_manual_page_scope,'enabled',False):return False
    return _manual_original_skip_tables(page)

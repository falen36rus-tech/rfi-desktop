_manual_original_settings=load_settings
def load_settings():
    settings=_manual_original_settings()
    from .page_routing import _manual_page_scope
    if getattr(_manual_page_scope,'enabled',False):settings=dict(settings,enabled=False)
    return settings

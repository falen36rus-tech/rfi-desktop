"""Lightweight local availability checks; never load a model or generate text."""
from .ollama_local import get_json,MODEL


def read_status(settings):
    if not settings.get('enabled'):return {'state':'disabled','text':'Анализ моделью выключен'}
    if settings.get('provider')!='ollama':return {'state':'cloud','text':'Выбран облачный анализ'}
    try:get_json('/api/version')
    except (OSError,ValueError) as error:return {'state':'offline','text':'Ollama не запущена / недоступна','detail':f'{type(error).__name__}: {error}'}
    try:
        tags=get_json('/api/tags').get('models',[])
        if not any(m.get('name')==MODEL or m.get('model')==MODEL for m in tags):
            return {'state':'missing','text':'Ollama запущена · Qwen не установлена'}
        models=get_json('/api/ps').get('models',[])
        item=next((m for m in models if m.get('name')==MODEL or m.get('model')==MODEL),None)
    except (OSError,ValueError,AttributeError,TypeError):
        return {'state':'unknown','text':'Ollama отвечает · состояние Qwen неизвестно'}
    if item is None:return {'state':'waiting','text':'Ollama запущена · Qwen ожидает запроса'}
    vram=item.get('size_vram',0);size=item.get('size',0)
    device='CPU' if not vram else 'CPU/GPU' if size and vram<size else 'GPU'
    return {'state':'loaded','device':device,'text':f'Qwen загружена · {device}'}

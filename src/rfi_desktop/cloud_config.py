"""Cloud preferences; the API key is protected for the current Windows user."""
import base64
import ctypes
import json
import os
from pathlib import Path
from .app_paths import user_data_path

DEFAULT_MODEL='gpt-6-astra'


def _protect(data,decode=False):
    if os.name!='nt':raise OSError('Защищённое хранение ключа доступно в Windows')
    from ctypes import wintypes
    class Blob(ctypes.Structure):
        _fields_=[('size',wintypes.DWORD),('data',ctypes.POINTER(ctypes.c_ubyte))]
    buffer=ctypes.create_string_buffer(data)
    source=Blob(len(data),ctypes.cast(buffer,ctypes.POINTER(ctypes.c_ubyte)));target=Blob()
    crypt=ctypes.windll.crypt32
    if decode:
        ok=crypt.CryptUnprotectData(ctypes.byref(source),None,None,None,None,1,ctypes.byref(target))
    else:ok=crypt.CryptProtectData(ctypes.byref(source),None,None,None,None,1,ctypes.byref(target))
    if not ok:raise OSError('Windows не удалось защитить или прочитать ключ API')
    try:return ctypes.string_at(target.data,target.size)
    finally:ctypes.windll.kernel32.LocalFree(target.data)


def load_settings():
    path=user_data_path()/'cloud_settings.json'
    try:data=json.loads(path.read_text(encoding='utf-8'))
    except (OSError,ValueError):data={}
    key=os.environ.get('OPENAI_API_KEY','').strip()
    if not key and data.get('protected_key'):
        try:key=_protect(base64.b64decode(data['protected_key']),True).decode('utf-8')
        except (OSError,ValueError,UnicodeError):key=''
    provider=data.get('provider','openai' if data else 'ollama')
    from .ollama_local import MODEL
    model=data.get('model',MODEL if provider=='ollama' else DEFAULT_MODEL)
    if provider=='ollama' and model=='qwen3-vl:4b':model=MODEL
    return {'enabled':bool(data.get('enabled',False)) and os.environ.get('RFI_DISABLE_CLOUD')!='1',
            'model':model,'key':key,
            'provider':provider}


def save_settings(enabled,model,key=None,clear=False,provider=None):
    path=user_data_path()/'cloud_settings.json';path.parent.mkdir(parents=True,exist_ok=True)
    try:old=json.loads(path.read_text(encoding='utf-8'))
    except (OSError,ValueError):old={}
    protected='' if clear else old.get('protected_key','')
    if key:protected=base64.b64encode(_protect(key.strip().encode('utf-8'))).decode('ascii')
    data={'enabled':bool(enabled),'model':model,'protected_key':protected,'provider':provider or old.get('provider','openai')}
    temporary=path.with_suffix('.tmp');temporary.write_text(json.dumps(data),encoding='utf-8');temporary.replace(path)

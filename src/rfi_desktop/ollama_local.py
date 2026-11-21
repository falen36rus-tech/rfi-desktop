"""Local-only Ollama transport, hidden server startup, cancellable CPU inference."""
import http.client
import json
import os
from pathlib import Path
import queue
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
from .app_paths import user_data_path

MODEL='qwen3-vl:4b-instruct'
BASE='http://127.0.0.1:11434'


class LocalModelError(RuntimeError):pass


def check_cancel(event):
    if event is not None and event.is_set():
        from .ocr import OCRCancelled
        raise OCRCancelled('Локальный анализ отменён')


def get_json(route):
    connection=http.client.HTTPConnection('127.0.0.1',11434,timeout=3)
    try:
        connection.request('GET',route)
        response=connection.getresponse()
        if response.status!=200:raise OSError(f'Ollama HTTP {response.status}')
        return json.loads(response.read(2*1024*1024))
    finally:connection.close()


def find_executable():
    found=shutil.which('ollama')
    if found:return Path(found)
    path=Path(os.environ.get('LOCALAPPDATA',''))/'Programs'/'Ollama'/'ollama.exe'
    return path if path.is_file() else None


def server_environment():
    env=dict(os.environ)
    # Read Windows user settings even when the parent application's environment
    # predates installation. Do not move/download any existing model files.
    if os.name=='nt':
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,'Environment') as key:
                value=winreg.QueryValueEx(key,'OLLAMA_MODELS')[0]
            if value:env['OLLAMA_MODELS']=os.path.expandvars(value)
        except OSError:pass
    env.update(OLLAMA_HOST='127.0.0.1:11434',OLLAMA_NO_CLOUD='1',OLLAMA_NUM_PARALLEL='1',
               OLLAMA_MAX_LOADED_MODELS='1',OLLAMA_CONTEXT_LENGTH='8192')
    return env


def ensure_server(model=MODEL,cancel_event=None,progress=None):
    if model!=MODEL:raise LocalModelError('Для локального режима выберите Qwen3-VL 4B')
    check_cancel(cancel_event)
    try:get_json('/api/version')
    except (OSError,ValueError):
        executable=find_executable()
        if not executable:raise LocalModelError('Ollama не найдена. Установите Ollama для Windows.') from None
        if progress:progress('Запускается локальный сервер Ollama…')
        log=user_data_path()/'ollama-startup.log'
        with log.open('ab') as stream:
            subprocess.Popen([str(executable),'serve'],env=server_environment(),stdin=subprocess.DEVNULL,
                stdout=stream,stderr=stream,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        deadline=time.monotonic()+45
        while True:
            check_cancel(cancel_event)
            try:get_json('/api/version');break
            except (OSError,ValueError):
                if time.monotonic()>=deadline:raise LocalModelError('Ollama не запустилась. Проверьте журнал ollama-startup.log.') from None
                if cancel_event is not None:cancel_event.wait(.3)
                else:time.sleep(.3)
    try:models=get_json('/api/tags').get('models',[])
    except (OSError,ValueError,AttributeError):raise LocalModelError('Не удалось получить список моделей Ollama') from None
    item=next((m for m in models if m.get('name')==model or m.get('model')==model),None)
    if not item:raise LocalModelError('Qwen3-VL 4B не найдена. Выполните в PowerShell: ollama pull qwen3-vl:4b-instruct')
    if item.get('remote_host') or item.get('remote_model'):raise LocalModelError('Для этого режима нужна скачанная локальная модель, а не облачная ссылка')
    if 'vision' not in item.get('capabilities',['vision']):raise LocalModelError('Выбранная модель не поддерживает изображения')
    return item.get('digest','')


def request(payload,cancel_event=None):
    payload=dict(payload)
    deadline=payload.pop('_deadline',None)
    if payload.get('model')!=MODEL:raise LocalModelError('Разрешена только локальная qwen3-vl:4b-instruct')
    check_cancel(cancel_event)
    result=queue.Queue();connection=http.client.HTTPConnection('127.0.0.1',11434,timeout=5)
    def worker():
        try:
            connection.connect();connection.sock.settimeout(1800)
            connection.request('POST','/api/chat',json.dumps(payload,ensure_ascii=False).encode('utf-8'),{'Content-Type':'application/json'})
            response=connection.getresponse();raw=response.read(8*1024*1024)
            if response.status!=200:
                try:detail=json.loads(raw).get('error','')
                except (ValueError,AttributeError):detail=''
                if 'memory' in detail.casefold():raise LocalModelError('Недостаточно свободной памяти для Qwen. Закройте лишние программы и повторите.')
                raise LocalModelError(f'Ollama вернула ошибку ({response.status}). Локальное OCR сохранено.')
            data=json.loads(raw)
            if data.get('done') is not True or data.get('done_reason')=='length':raise LocalModelError('Qwen не завершила ответ. Неполные значения не приняты.')
            value=json.loads(data['message']['content'])
            if not isinstance(value,dict):raise ValueError('Expected object')
            result.put((value,None))
        except Exception as error:result.put((None,error))
        finally:connection.close()
    thread=threading.Thread(target=worker,daemon=True);thread.start()
    while True:
        try:
            check_cancel(cancel_event)
            if deadline is not None and time.monotonic()>=deadline:
                raise LocalModelError('Лимит анализа схем (2 минуты на PDF) исчерпан. Результаты OCR сохранены; очередь продолжается.')
        except Exception:
            sock=connection.sock
            if sock is not None:
                try:sock.shutdown(socket.SHUT_RDWR)
                except OSError:pass
            connection.close();raise
        try:value,error=result.get(timeout=.15)
        except queue.Empty:continue
        if error:
            if isinstance(error,LocalModelError):raise error
            raise LocalModelError('Не удалось прочитать ответ локальной Qwen. OCR-результаты сохранены.') from None
        return value


def ask(images,text,schema,instructions,settings,cancel_event=None):
    """One image per call, one worker, capped context; no OpenAI/network fallback."""
    findings={'findings':[],'unresolved':[]}
    first='findings' in schema['properties']
    if first:
        import copy
        schema=copy.deepcopy(schema)
        schema['properties']['findings']['items']['properties']['field']['enum']=[
            'material','material_size','material_unit','quantity_design','quantity_rfi',
            'coordinates_from','coordinates_to','scheme_point','segment_section','section']
    if not first and len(images)!=1:raise LocalModelError('Повторное чтение выполняется по одному фрагменту')
    for index,source in enumerate(images):
        check_cancel(cancel_event)
        if settings.get('_progress'):settings['_progress'](f'Qwen на этом ПК: '+(f'фрагмент {index+1}/{len(images)}' if first else 'повторное чтение увеличенного фрагмента'))
        import io,base64
        image=source.copy();image.thumbnail((1600,1600))
        stream=io.BytesIO();image.save(stream,format='PNG')
        prompt=text+'\n'+('На этом изображении image_index=0. Возвращай только видимые значения.' if first else '')
        payload={'model':MODEL,'stream':False,'think':False,'keep_alive':'2m','format':schema,
            'options':{'temperature':0,'num_ctx':8192,'num_predict':4096,'num_batch':128},
            'messages':[{'role':'system','content':instructions},
                        {'role':'user','content':prompt,'images':[base64.b64encode(stream.getvalue()).decode('ascii')]}]}
        if settings.get('_deadline') is not None:payload['_deadline']=settings['_deadline']
        answer=request(payload,cancel_event)
        if not first:return answer
        found=answer.get('findings',[])
        if not isinstance(found,list):raise LocalModelError('Неверная структура ответа Qwen')
        for finding in found:
            if not isinstance(finding,dict):continue
            import re
            ref=finding.get('material_ref','')
            if re.fullmatch(r'new_\d+',ref):finding['material_ref']='new_'+str(index*10000+int(ref[4:]))
            if type(finding.get('segment')) is int:finding['segment']=index*10000+finding['segment']
            finding['image_index']=index;findings['findings'].append(finding)
        unresolved=answer.get('unresolved',[])
        if isinstance(unresolved,list):findings['unresolved'].extend(unresolved)
    return findings

import hashlib
import json
import urllib.error
import pytest
import fitz
from rfi_desktop import cloud_vision as cv,cloud_config
from rfi_desktop.models import Candidate,DocumentRecord,PageRecord,Evidence


@pytest.fixture
def scheme(tmp_path,monkeypatch):
    monkeypatch.setattr(cv,'user_data_path',lambda:tmp_path/'data')
    path=tmp_path/'scheme.pdf'
    with fitz.open() as pdf:
        p=pdf.new_page(width=600,height=800);p.insert_text((40,60),'Diagnostic scheme');pdf.save(path)
    return DocumentRecord(id='one',path=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        pages=[PageRecord(number=1,width=600,height=800,kind='diagram',method='ocr')])


SETTINGS={'enabled':True,'model':'gpt-6-astra','key':'dummy-not-a-real-key'}


def finding(field,value,**kwargs):
    return dict(field=field,value=value,material_ref='material',material_name='Труба D110x10',role='pipe',
        segment=1,source_kind='diagram_callout',source_text=value,image_index=0,box=[10,20,300,80],**kwargs)


def fake_service(monkeypatch,findings,readings=None):
    calls=[]
    def request(payload,key):
        calls.append(payload)
        if payload['text']['format']['schema']==cv.SCHEMA:
            return {'findings':findings,'unresolved':[]}
        return {'readings':[{'index':i,'value':f['value'] if readings is None else readings.get(i),
                             'visible':readings is None or i in readings} for i,f in enumerate(findings)]}
    monkeypatch.setattr(cv,'request',request)
    return calls


def test_cloud_two_pass_pair_priority_cache_and_no_rounding(scheme,monkeypatch):
    fs=[finding('coordinates_from','37А+1.257 — 42Б+2.509'),
        finding('coordinates_to','37А+3.751 — 42Б+4.001')]
    calls=fake_service(monkeypatch,fs)
    local=[Candidate('material','Труба D110x10',[Evidence('one',1)]),Candidate('coordinates_from','37А+9,99 — 42Б+9,99')]
    result=cv.analyze_document(scheme,local,settings=SETTINGS)
    assert next(c.value for c in result if c.field=='coordinates_from')=='37А+1,257 — 42Б+2,509'
    assert len([c for c in result if c.field.startswith('coordinates_')])==2
    assert all(c.needs_review and not c.selected for c in result if c.field.startswith('coordinates_'))
    assert len(calls)==2 and calls[0]['store'] is False
    independent_text=calls[1]['input'][1]['content'][0]['text']
    assert '1.257' not in independent_text and 'D110' not in independent_text
    cv.analyze_document(scheme,local,settings=SETTINGS);assert len(calls)==2
    scheme.sha256='b'*64;cv.analyze_document(scheme,local,settings=SETTINGS);assert len(calls)==4


def test_mismatched_endpoint_never_replaces_local_pair(scheme,monkeypatch):
    fs=[finding('coordinates_from','37А+1.257 — 42Б+2.509'),finding('coordinates_to','37А+3.751 — 42Б+4.001')]
    fake_service(monkeypatch,fs,{0:fs[0]['value'],1:'37А+3.751 — 42Б+4.009'})
    local=[Candidate('material','Труба D110x10',[Evidence('one',1)]),
        Candidate('coordinates_from','37А+9,99 — 42Б+9,99'),Candidate('coordinates_to','37А+8,88 — 42Б+8,88')]
    result=cv.analyze_document(scheme,local,settings=SETTINGS)
    assert [(c.field,c.value) for c in result]==[(c.field,c.value) for c in local]


def test_cloud_rejects_unknown_material_comment_caption_and_wrong_length_role(scheme,monkeypatch):
    fs=[finding('coordinates_from','37А+1,257 — 42Б+2,509'),
        finding('coordinates_to','37А+3,751 — 42Б+4,001'),finding('comments','Cancel / Отменить'),
        finding('quantity_rfi','19,625')]
    fs[0]['material_ref']=fs[1]['material_ref']='unknown'
    fs[2]['material_ref']='';fs[2]['source_kind']='comments_cell'
    fs[3]['source_kind']='scheme_length_label';fs[3]['source_text']='Длина футляра 19,625 м'
    fake_service(monkeypatch,fs)
    local=[Candidate('material','Труба D110x10',[Evidence('one',1)])]
    assert cv.analyze_document(scheme,local,settings=SETTINGS)==local


def test_cloud_keeps_design_separate_and_named_length_wins(scheme,monkeypatch):
    fs=[finding('quantity_rfi','27.375'),finding('quantity_design','30')]
    fs[0]['source_kind']='scheme_length_label';fs[0]['source_text']='Длина трубы = 27.375 м'
    fs[1]['source_kind']='project_spec'
    fake_service(monkeypatch,fs)
    local=[Candidate('material','Труба D110x10',[Evidence('one',1)]),Candidate('quantity_rfi','12')]
    result=cv.analyze_document(scheme,local,settings=SETTINGS)
    assert [c.value for c in result if c.field=='quantity_rfi']==['27,375']
    assert [c.value for c in result if c.field=='quantity_design']==['30']


def test_cloud_new_casing_keeps_role_without_inventing_pipe_coordinates(scheme,monkeypatch):
    fs=[finding('material','Труба стальная D355x12')]
    fs[0].update(material_ref='new_1',role='casing',source_kind='material_label')
    fake_service(monkeypatch,fs)
    result=cv.analyze_document(scheme,[],settings=SETTINGS)
    assert len(result)==1 and 'Назначение: футляр' in result[0].reason


def test_cloud_disabled_or_missing_key_does_not_send(scheme,monkeypatch):
    monkeypatch.setattr(cv,'request',lambda *args:pytest.fail('Unexpected API request'))
    assert cv.analyze_document(scheme,[],settings={'enabled':False})==[]
    with pytest.raises(cv.CloudError,match='ключ API'):cv.analyze_document(scheme,[],settings={'enabled':True})


def test_http_error_does_not_expose_key_or_remote_body(monkeypatch):
    def fail(*args,**kwargs):raise urllib.error.HTTPError('https://api.openai.com',401,'private body',None,None)
    monkeypatch.setattr(cv.urllib.request,'urlopen',fail)
    with pytest.raises(cv.CloudError,match='Ключ API не принят') as caught:cv.request({},SETTINGS['key'])
    assert SETTINGS['key'] not in str(caught.value) and 'private body' not in str(caught.value)


def test_settings_protect_key_and_preserve_it_on_model_change(tmp_path,monkeypatch):
    monkeypatch.setattr(cloud_config,'user_data_path',lambda:tmp_path)
    monkeypatch.delenv('OPENAI_API_KEY',raising=False);monkeypatch.delenv('RFI_DISABLE_CLOUD',raising=False)
    cloud_config.save_settings(True,'gpt-6-astra',SETTINGS['key'])
    assert SETTINGS['key'] not in (tmp_path/'cloud_settings.json').read_text()
    assert cloud_config.load_settings()['key']==SETTINGS['key']
    cloud_config.save_settings(True,'gpt-6.1-sol')
    assert cloud_config.load_settings()['key']==SETTINGS['key']
    cloud_config.save_settings(False,'gpt-6-astra',clear=True)
    assert not cloud_config.load_settings()['key'] and not cloud_config.load_settings()['enabled']


def test_cloud_comment_must_stay_inside_known_comment_cell():
    from rfi_desktop.rfi_rules import scoped_form_candidates
    page=PageRecord(number=1,evidence=[Evidence('a',1,(200,400,550,450),'','rfi-comment-cell-v2')])
    doc=DocumentRecord(id='a',pages=[page])
    wrong=Candidate('comments','Отметка на соседней строке',[Evidence('a',1,(200,370,550,395),'','cloud-comment-verified')])
    correct=Candidate('comments','Исправить замечание',[Evidence('a',1,(210,410,500,430),'','cloud-comment-verified')])
    assert scoped_form_candidates([doc],[wrong,correct])==[correct]


def test_readable_scheme_priority_is_enforced_even_if_model_returns_form_coordinates(scheme,monkeypatch):
    fs=[finding('coordinates_from','37А+1.257 — 42Б+2.509'),finding('coordinates_to','37А+3.751 — 42Б+4.001'),
        finding('quantity_rfi','12')]
    for f in fs:f['source_kind']='form_value'
    fake_service(monkeypatch,fs)
    local=[Candidate('material','Труба D110x10',[Evidence('one',1)]),
        Candidate('coordinates_from','37А+9,99 — 42Б+9,99',reason='Приоритет схемы: проверенные выноски'),
        Candidate('coordinates_to','37А+8,88 — 42Б+8,88',reason='Приоритет схемы: проверенные выноски'),
        Candidate('quantity_rfi','27,375',[Evidence('one',1,method='scheme-rfi-length')])]
    assert cv.analyze_document(scheme,local,settings=SETTINGS)==local


def test_pair_cannot_combine_one_scheme_endpoint_with_one_form_endpoint(scheme,monkeypatch):
    fs=[finding('coordinates_from','37А+1.257 — 42Б+2.509'),finding('coordinates_to','37А+3.751 — 42Б+4.001')]
    fs[1]['source_kind']='form_value'
    fake_service(monkeypatch,fs)
    local=[Candidate('material','Труба D110x10',[Evidence('one',1)])]
    assert cv.analyze_document(scheme,local,settings=SETTINGS)==local


def test_cloud_page_local_segment_one_does_not_merge_two_named_sections(scheme,monkeypatch):
    from rfi_desktop.material_fields import field_key
    with fitz.open(scheme.path) as pdf:
        pdf.new_page(width=600,height=800);data=pdf.tobytes()
    __import__('pathlib').Path(scheme.path).write_bytes(data)
    scheme.pages.append(PageRecord(number=2,width=600,height=800,kind='diagram',method='ocr'))
    latest=[]
    def request(payload,key):
        if payload['text']['format']['schema']==cv.SCHEMA:
            second='Страница 2.' in payload['input'][1]['content'][0]['text']
            offset='17' if second else '7'
            latest[:]=[finding('segment_section','Б' if second else 'А'),
                finding('coordinates_from',f'31А+{offset},125 — 42Б+9,625'),
                finding('coordinates_to',f'31А+{offset},375 — 42Б+10,875')]
            return {'findings':latest,'unresolved':[]}
        return {'readings':[{'index':i,'value':f['value'],'visible':True} for i,f in enumerate(latest)]}
    monkeypatch.setattr(cv,'request',request)
    result=cv.analyze_document(scheme,[Candidate('material','Труба D110x10',[Evidence('one',1)])],settings=SETTINGS)
    assert [c.value for c in result if c.field=='segment_section']==['А']
    assert [c.value for c in result if c.field==field_key('segment_section',1,2)]==['Б']
    assert [c.value for c in result if c.field=='coordinates_from']==['31А+7,125 — 42Б+9,625']
    assert [c.value for c in result if c.field==field_key('coordinates_from',1,2)]==['31А+17,125 — 42Б+9,625']

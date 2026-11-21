import fitz
import pytest

from rfi_desktop.models import PageRecord, Evidence
from rfi_desktop.page_routing import classify_page, RoutingContext
from rfi_desktop.extraction import extract_document
from rfi_desktop.ocr import LocalOCREngine, OCRResult, OCRWord


def page(*lines):
    return PageRecord(width=600,height=800,evidence=[
        Evidence('doc',1,(20,30+n*30,570,45+n*30),text,'pdf-text') for n,text in enumerate(lines)])


@pytest.mark.parametrize('text,kind',[
    ('ЖУРНАЛ СВАРОЧНЫХ РАБОТ','welding_log'),
    ('АКТ ВК № 123','incoming_control'),
    ('Лист с комментариями к АКТУ АВК № 123','incoming_control'),
    ('Сведения об изделиях, предъявленных входному контролю','incoming_control'),
    ('REQUEST FOR INSPECTION','rfi'),
    ('Исполнительная схема сварных стыков','diagram')])
def test_content_not_file_name_determines_page_kind(text,kind):
    assert classify_page(page(text)).kind == kind


def test_rfi_references_to_incoming_acts_do_not_exclude_the_request():
    d=classify_page(page('REQUEST FOR INSPECTION','7. Акт входного контроля материалов'))
    assert d.kind=='rfi' and not d.excluded


def test_incoming_request_and_continuation_are_not_main_work_rfi():
    context=RoutingContext()
    p=page('REQUEST FOR INSPECTION','GCC-CC7-UIO-ADD3-WS-RFI-26305','2.1 Входной контроль поставляемых материалов')
    d=context.classify(p);context.remember(d)
    assert d.kind=='incoming_control'
    p=page('GCC-CC7-PM-00000-CT-PRO-00703',"Subcontractor's QC Inspector",'GCC-CC7-UIO-ADD3-WS-RFI-26305')
    assert context.classify(p).kind=='incoming_control'


def test_main_signoff_is_preserved_even_with_an_act_reference():
    context=RoutingContext()
    d=context.classify(page('REQUEST FOR INSPECTION','GCC-CC7-UIO-ADD3-WS-RFI-75262'))
    context.remember(d)
    signoff=page('GCC-CC7-PM-00000-CT-PRO-00703',"Subcontractor's QC Inspector",'См. акт ВК № 555',
                 'GCC-CC7-UIO-ADD3-WS-RFI-75262')
    assert context.classify(signoff).kind=='rfi'


def test_scheme_inside_log_or_act_is_kept_and_unknown_pages_are_kept():
    for title in ('Журнал сварочных работ','АКТ ВК № 456'):
        decision=classify_page(page(title,'Схема расположения стыков'))
        assert decision.kind=='diagram' and not decision.excluded
    assert not classify_page(page('Неизвестный новый макет')).excluded


def test_weld_table_is_excluded_without_cover_title_or_previous_page():
    record=page('Клеймо сварщиков','Атмосферные условия','Марка применяемого оборудования',
                'Отметка о сдаче и приемке узла под сварку','Подписи сварщиков')
    assert classify_page(record).kind=='welding_log'
    assert classify_page(page('Список сварщиков','Номер личного клейма')).excluded


def test_incoming_list_continues_without_repeated_cover_title():
    context=RoutingContext()
    d=context.classify(page('REQUEST FOR INSPECTION','GCC-CC7-UIO-ADD3-WS-RFI-26305',
                            '2.1 Входной контроль поставляемых материалов'))
    context.remember(d)
    assert context.classify(page('Продолжение списка материалов','Result of inspection / test')).excluded
    continued=page('GCC-CC7-PM-00000-CT-PR0-00703','GCC-CC7-UIO-ADD3-WS-RF1-26305',
                   "Subcontractor's QC Inspector")
    assert context.classify(continued).excluded
    signed=page('Опорно направляющие кольца, сертификат качества','Составил: Менеджер по качеству')
    assert context.classify(signed).excluded
    assert classify_page(page('Таблица материалов','3. Товар принят на склад: 17.03.2025')).excluded


def test_header_screen_skips_dense_act_before_full_ocr_and_is_cached(tmp_path,monkeypatch):
    import rfi_desktop.page_cache as cache
    monkeypatch.setattr(cache,'user_data_path',lambda:tmp_path)
    source=tmp_path/'arbitrary.pdf'
    with fitz.open() as pdf:
        for _ in range(3):
            pdf.new_page(width=200,height=200)
        pdf.save(source)
    class ScreeningOCR(LocalOCREngine):
        @property
        def available(self): return True
        def __init__(self): self.calls=0
        def recognize(self,data,**kwargs):
            self.calls+=1
            return OCRResult([OCRWord('Акт входного контроля',(10,10,280,35),.99)])
        def detect_rotation(self,*args,**kwargs):
            raise AssertionError('Excluded table entered full OCR')
    engine=ScreeningOCR()
    result=extract_document(source,ocr=engine)
    assert engine.calls==6  # Header + footer check, no full-page tiles.
    assert len(result.document.pages)==3
    assert all(p.method=='skipped' for p in result.document.pages)
    assert result.rows==[] and result.candidates==[] and result.document.status=='ready'
    second=ScreeningOCR()
    repeated=extract_document(source,ocr=second)
    assert second.calls==0 and all(p.method=='skipped' for p in repeated.document.pages)


def test_excluded_searchable_pages_add_no_candidates_or_rows(tmp_path):
    source=tmp_path/'unseen.pdf'
    with fitz.open() as pdf:
        p=pdf.new_page(width=600,height=800)
        p.insert_text((20,40),'WELDING WORK LOG',fontsize=16)
        p.insert_text((20,70),'RFI No.: OTHER-OLD-RFI-54321',fontsize=12)
        p.insert_text((20,100),'QC Inspector name: Old Inspector',fontsize=12)
        pdf.save(source)
    class NoOCR:
        available=False
        status='not needed'
    result=extract_document(source,ocr=NoOCR())
    assert result.document.pages[0].method=='skipped'
    assert not result.candidates and not result.rows

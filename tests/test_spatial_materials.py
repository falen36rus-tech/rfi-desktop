from pathlib import Path
import pytest
from rfi_desktop.models import Candidate,DocumentRecord,Evidence,PageRecord
from rfi_desktop.spatial_materials import callout_nodes,cuff_ranges,case_ranges,hatched_spans
from rfi_desktop.scheme_coordinates import prefer_scheme_coordinates
from rfi_desktop.native_ocr import verified_axis
from rfi_desktop.material_groups import parse_grouped_material_fields
from rfi_desktop.form_parser import russian_work_name


def test_axis_letter_requires_independent_reading_and_matching_every_digit():
    assert verified_axis('105+63.501','1 ОБ+6З.5О1')=='10Б+63.501'
    assert verified_axis('(245+0.00100)','24Б+О.ОО1ОО')=='(24Б+0.00100)'
    assert verified_axis('105+63.501','10Б+63.502') is None
    assert verified_axis('10А+63.501','10Б+63.501') is None
    assert verified_axis('105+63.501','105+63.501') is None
    assert verified_axis('10?+63.501','10Б+63.501') is None


def cuff_detail():
    page=PageRecord(number=7,width=800,height=600,kind='diagram',method='ocr')
    def e(t,x,y,w=120):page.evidence.append(Evidence('doc',7,(x,y,x+w,y+12),t,'ocr'))
    e('31А+1.257',60,150);e('42Б+2.509',60,165)
    e('31А+3.751',350,160);e('42Б+4.001',350,175)
    for text,x,y,w in [('Спецификация',550,40,120),('Материал',550,70,100),('Количество',710,70,80),
                       ('Манжета D110/355',550,110,140),('2',710,110,25)]:e(text,x,y,w)
    return page


def test_seal_detail_callouts_belong_to_seals_not_rings_or_pipeline():
    page=cuff_detail();doc=DocumentRecord(id='doc',pages=[page])
    sources=cuff_ranges(doc)
    assert len(sources)==1 and sources[0].points==('31А+1,257 — 42Б+2,509','31А+3,751 — 42Б+4,001')
    candidates=[Candidate('material','Труба D110x10',[Evidence('doc',1)]),
                Candidate('material__2','Манжета D110/355',[Evidence('doc',1)]),
                Candidate('material__3','Роликовое опорно-направляющее кольцо D110/355',[Evidence('doc',1)])]
    result=prefer_scheme_coordinates([doc],candidates)
    assert [c.field for c in result if c.field.startswith('coordinates_')]==['coordinates_from__2','coordinates_to__2']
    assert all(c.evidence[0].page==7 for c in result if c.field.startswith('coordinates_'))
    page.evidence[1].text='425+2.509'
    assert cuff_ranges(doc)==[]


def test_multiple_cuff_models_on_one_detail_are_not_assigned_by_order():
    page=cuff_detail()
    page.evidence += [Evidence('doc',7,(550,150,690,162),'Манжета D225/500','ocr'),
                      Evidence('doc',7,(710,150,735,162),'2','ocr')]
    assert cuff_ranges(DocumentRecord(id='doc',pages=[page]))==[]


def test_casing_ends_follow_hatching_and_coordinate_columns(tmp_path):
    import fitz
    path=tmp_path/'case.pdf'
    with fitz.open() as pdf:
        page=pdf.new_page(width=800,height=600)
        for x in range(250,445,6):
            page.draw_line((x,300),(x+15,315),color=(0,0,0),width=.5)
            page.draw_line((x,315),(x+15,300),color=(0,0,0),width=.5)
        pdf.save(path)
    page=PageRecord(number=1,width=800,height=600,method='ocr',kind='diagram')
    entries=[(10,210,150,222,'Проектные координаты оси трубопровода'),
             (10,300,110,312,'Описание в плане'),(10,350,150,362,'Обозначение трубы и типа изоляции'),
             (500,80,650,92,'Футляр D315x10')]
    for x,a,b in [(245,'(31А+1.257)','(42Б+2.509)'),(445,'(31А+3.751)','(42Б+4.001)')]:
        entries.extend([(x,205,x+6,235,a),(x+7,205,x+13,235,b)])
    page.evidence=[Evidence('doc',1,(x,y,r,b),t,'ocr') for x,y,r,b,t in entries]
    doc=DocumentRecord(id='doc',path=str(path),pages=[page])
    sources=case_ranges(doc)
    assert len(sources)==1
    assert sources[0].points==('31А+1,257 — 42Б+2,509','31А+3,751 — 42Б+4,001')
    page.evidence[-1].text='(425+4.001)'
    assert not case_ranges(doc)


def test_user_approved_work_wording_is_specific_and_idempotent():
    original=('1. Сварочно-монтажные работы;— |2. Укладка трубопроводов, футляров в траншею, '
              'протаскивание трубопровода в футляры |3. Укладка трубопровода бестраншейным методом, методом ГНБ.')
    expected=('3.2.1. Сварочно-монтажные работы;\n'
              '2. Укладка трубопроводов, футляров в траншею, протаскивание трубопровода в футляры.\n'
              '3. Укладка трубопровода бестраншейным методом, методом ГНБ.')
    assert russian_work_name(original)==expected
    assert russian_work_name(expected)==expected
    assert russian_work_name('1. Сварочно-монтажные работы')=='Сварочно-монтажные работы'

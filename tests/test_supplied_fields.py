from decimal import Decimal
import pytest
from openpyxl import load_workbook

from rfi_desktop.models import Candidate, DocumentRecord, Evidence, PageRecord, Project
from rfi_desktop.supplied_fields import components, normalize_point, parse_supplied_fields, valid_point
from rfi_desktop.export import export_project
from rfi_desktop.validation import validate_project


def fixture_page(english, russian, material='Стальная бесшовная труба ст20 219х6 по ГОСТ 8732-78',number=27):
    page=PageRecord(number=number,width=600,height=800,kind='rfi',method='ocr')
    for text,x,y,w in [('Supplied material, tag No.',15,90,180),
                       ('Поставляемый материал, № тэга',15,105,180),
                       ('Welding and installation works; coordinates:',205,90,380),
                       (english,205,110,380),('Сварочно-монтажные работы в координатах:',205,160,380),
                       (russian,205,180,380),(material,205,210,380),
                       ('Result of inspection / test',15,245,180),
                       ('Труба из другого блока — не материал поставки',205,280,380)]:
        page.evidence.append(Evidence('doc',number,(x,y,x+w,y+10),text,'ocr'))
    return page


def values(candidates,field):
    return [c.value for c in candidates if c.field==field]


def test_runtime_bilingual_range_and_russian_material_on_any_page():
    page=fixture_page('31A+120.126-42B+9.995;31A+100.001-42B+2.5',
                      '31А+120,126-42Б+9,995;31А+100,001-42Б+2,5')
    candidates=parse_supplied_fields([page])
    assert values(candidates,'coordinates_from')==['31А+120,126 — 42Б+9,995']
    assert values(candidates,'coordinates_to')==['31А+100,001 — 42Б+2,50']
    assert values(candidates,'material')==['Стальная бесшовная труба ст20 219х6 по ГОСТ 8732-78']
    assert all(c.needs_review and not c.selected and c.evidence[0].page==27 for c in candidates)
    assert 'совпадают' in candidates[0].reason
    assert not Project(candidates=candidates).header  # No implicit acceptance.


def test_different_documents_have_different_values_not_demo_constants():
    a=parse_supplied_fields([fixture_page('','','Труба ПЭ100 SDR11 160х14,6')])
    b=parse_supplied_fields([fixture_page('10A+1.1-20B+2.2;10A+3.3-20B+4.4',
                                         '10А+1,1-20Б+2,2;10А+3,3-20Б+4,4')])
    assert values(a,'coordinates_from')==[]
    assert values(a,'material')==['Труба ПЭ100 SDR11 160х14,6']
    assert values(b,'coordinates_from')==['10А+1,10 — 20Б+2,20']


def test_different_language_readings_keep_all_fractional_digits():
    page=fixture_page('31A+5.591-42B+6.2;31A+7.1-42B+8.2',
                      '31А+5,594-42Б+6,2;31А+7,1-42Б+8,2')
    candidates=parse_supplied_fields([page])
    assert values(candidates,'coordinates_from')==['31А+5,591 — 42Б+6,20','31А+5,594 — 42Б+6,20']
    assert 'расхождение' in candidates[0].reason
    page=fixture_page('31A+5.59-42B+6.2;31A+7.1-42B+8.2',
                      '31А+5,69-42Б+6,2;31А+7,1-42Б+8,2')
    assert len(values(parse_supplied_fields([page]),'coordinates_from'))==2


def test_skipped_incoming_control_produces_no_new_fields():
    page=fixture_page('31A+1-42B+2;31A+3-42B+4','31А+1-42Б+2;31А+3-42Б+4')
    page.method='skipped'
    assert parse_supplied_fields([page])==[]


@pytest.mark.parametrize('bad',['1А+1,20 — 20Б+2,30','100А+1,20 — 20Б+2,30',
                              '10А+I,20 — 20Б+2,30','10А+1,20','10А+1,20 — 20А+2,30',
                              '10А+120 — 20Б+230'])
def test_uncertain_digits_or_missing_second_axis_are_not_invented(bad):
    assert not valid_point(bad)


def test_other_russian_axes_and_decimal_precision():
    assert normalize_point('07Ж+099.995 - 23Л+0.004')=='07Ж+99,995 — 23Л+0,004'
    assert components('07Ж+099.995')[0].number==Decimal('99.995')


def test_all_fractional_digits_survive_candidates_storage_and_excel(tmp_path):
    from rfi_desktop.storage import save_project,load_project
    page=fixture_page('31A+120.12600/42B+9.99501;31A+100.001/42B+2.500',
                      '31А+120,12600/42Б+9,99501;31А+100,001/42Б+2,500')
    candidates=parse_supplied_fields([page])
    project=Project(candidates=candidates)
    for c in candidates:project.header[c.field]=c.value
    restored=load_project(save_project(project,tmp_path/'session.json'))
    assert restored.header['coordinates_from']=='31А+120,12600 — 42Б+9,99501'
    assert restored.header['coordinates_to']=='31А+100,001 — 42Б+2,500'
    book=load_workbook(export_project(restored,tmp_path/'precision.xlsx'))
    assert dict(book['RFI'].values)['Координата от']==restored.header['coordinates_from']
    book.close()


def test_repeated_single_point_in_two_languages_is_not_an_endpoint_range():
    page=fixture_page('10A+1.2-20B+3.4','10А+1,2-20Б+3,4')
    assert not values(parse_supplied_fields([page]),'coordinates_from')
    assert not values(parse_supplied_fields([page]),'coordinates_to')


def test_explicit_range_can_wrap_after_semicolon_and_material_size_can_wrap():
    page=fixture_page('10A+1.2-20B+3.4;','до 10А+5,6-20Б+7,8','Тройник сварной ПЭ100 SDR11')
    next(e for e in page.evidence if e.text.startswith('до ')).bbox=(205,125,580,135)
    page.evidence.append(Evidence('doc',27,(205,225,580,235),'D400x160x400, 1 pcs','ocr'))
    proposed=parse_supplied_fields([page])
    assert values(proposed,'coordinates_to')==['10А+5,60 — 20Б+7,80']
    assert values(proposed,'material')==['Тройник сварной ПЭ100 SDR11 D400x160x400, 1 pcs']


def test_content_above_vertically_centered_caption_and_ocr_label_variant():
    page=fixture_page('16A+12.3-29B+45.6;16A+78.9-29B+10.1',
                      '16А+12,3-29Б+45,6;16А+78,9-29Б+10,1')
    for e in page.evidence:
        if 'Supplied' in e.text:e.text='Поставляөмый матөриал, № тэга';e.bbox=(15,195,190,205)
        if e.text.startswith('Поставляемый'):e.text=''
    page.evidence.append(Evidence('doc',27,(15,65,190,75),'Место проведения инспекции','ocr'))
    candidates=parse_supplied_fields([page])
    assert values(candidates,'coordinates_from')==['16А+12,30 — 29Б+45,60']
    assert len(values(candidates,'material'))==1


def test_several_segments_on_one_line_remain_separate_ranges():
    page=fixture_page('10A+1.2/20B+3.4-10A+5.6/20B+7.8 10A+5.6/20B+7.8-11A+9.1/20B+2.3',
                      '10А+1,2/20Б+3,4-10А+5,6/20Б+7,8 10А+5,6/20Б+7,8-11А+9,1/20Б+2,3')
    candidates=parse_supplied_fields([page])
    assert values(candidates,'coordinates_from')==['10А+1,20 — 20Б+3,40','10А+5,60 — 20Б+7,80']
    assert values(candidates,'coordinates_to')==['10А+5,60 — 20Б+7,80','11А+9,10 — 20Б+2,30']


def test_previous_session_gains_missing_proposals_without_ocr_or_default_values():
    from rfi_desktop.supplied_fields import add_missing_supplied_candidates
    page=fixture_page('10A+1.2-20B+3.4;10A+5.6-20B+7.8','10А+1,2-20Б+3,4;10А+5,6-20Б+7,8')
    old=Project(documents=[DocumentRecord(id='doc',pages=[page])],header_reviewed=True)
    assert add_missing_supplied_candidates(old)
    assert not old.header_reviewed and not old.header
    assert values(old.candidates,'coordinates_from')==['10А+1,20 — 20Б+3,40']
    old.candidates[0].needs_review=False
    assert not add_missing_supplied_candidates(old)
    assert not old.candidates[0].needs_review


def test_excel_keeps_work_sheet_and_new_header_candidates_only_after_acceptance(tmp_path):
    import hashlib
    candidates=parse_supplied_fields([fixture_page('11A+1.2-12B+3.4;11A+5.6-12B+7.8',
                                                 '11А+1,2-12Б+3,4;11А+5,6-12Б+7,8')])
    source=tmp_path/'source.pdf';source.write_bytes(b'%PDF-1.4 fixture')
    doc=DocumentRecord(id='doc',path=str(source),sha256=hashlib.sha256(source.read_bytes()).hexdigest(),page_count=27,status='ready')
    project=Project(header={'rfi_number':'TEST-RFI-12345'},candidates=candidates,documents=[doc])
    book=load_workbook(export_project(project,tmp_path/'draft.xlsx'))
    assert book.sheetnames==['RFI','Состав работ']
    assert dict(book['RFI'].values)['Координата от'] is None
    book.close()
    for c in candidates:
        project.header[c.field]=c.value;c.selected=True;c.needs_review=False
    project.header_reviewed=True
    assert not any(i.blocking for i in validate_project(project,final=True))
    book=load_workbook(export_project(project,tmp_path/'accepted.xlsx',draft=False))
    assert dict(book['RFI'].values)['Координата от']=='11А+1,20 — 12Б+3,40'
    book.close()

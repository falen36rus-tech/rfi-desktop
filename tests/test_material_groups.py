from decimal import Decimal
import pytest
from openpyxl import load_workbook

from rfi_desktop.models import Candidate,DocumentRecord,Evidence,PageRecord,Project
from rfi_desktop.material_groups import parse_grouped_material_fields,quantities,upgrade_material_fields
from rfi_desktop.material_fields import layout,split_field,field_key,shift_slots
from rfi_desktop.validation import validate_project
from rfi_desktop.export import export_project


def document(lines):
    page=PageRecord(number=1,width=700,height=1800,kind='rfi',method='ocr')
    page.evidence=[Evidence('doc',1,(10,20,180,30),'Поставляемый материал, № тэга','ocr')]
    for i,text in enumerate(lines):
        page.evidence.append(Evidence('doc',1,(210,20+i*23,680,30+i*23),text,'ocr'))
    page.evidence.append(Evidence('doc',1,(10,50+len(lines)*23,180,60+len(lines)*23),'Result of inspection / test','ocr'))
    page.text='\n'.join(e.text for e in page.evidence)
    return DocumentRecord(id='doc',name='different-layout.pdf',page_count=1,pages=[page],status='ready')


def values(candidates,key):return [c.value for c in candidates if c.field==key]


def test_coordinates_before_each_material_and_independent_volumes():
    doc=document(['31А+1,25/42Б+2,50;31А+3,75/42Б+4,00',
        'Труба стальная D110x10',
        'Объем по РД: 12,50 м; Объем по RFI: 10,25 м',
        '51А+5,10/62Б+6,20;51А+7,30/62Б+8,40',
        'Труба ПЭ100 D225x20',
        'Объем по RFI: 20,75 м'])
    cs=parse_grouped_material_fields(doc)
    assert values(cs,'material')==['Труба стальная D110x10']
    assert values(cs,'material__2')==['Труба ПЭ100 D225x20']
    assert values(cs,'coordinates_from')==['31А+1,25 — 42Б+2,50']
    assert values(cs,'coordinates_from__2')==['51А+5,10 — 62Б+6,20']
    assert values(cs,'quantity_design')==['12,50']
    assert values(cs,'quantity_rfi')==['10,25']
    assert values(cs,'quantity_rfi__2')==['20,75']
    assert values(cs,'quantity_design__2')==[]  # No copying RFI into RD.
    assert all(not c.selected and c.needs_review for c in cs)


def test_common_ranges_before_materials_are_kept_as_separate_segments():
    doc=document(['Сварочно-монтажные работы в координатах:',
        '31А+1,25/42Б+2,50-31А+3,75/42Б+4,00 31А+3,75/42Б+4,00-32А+9,10/42Б+8,20',
        'Труба D110x10', 'Отвод90° литой D110 1 pcs',
        'Монтаж футляра в координатах:',
        '51А+5,10/62Б+6,20-51А+7,30/62Б+8,40',
        'Труба D355x32', 'Манжета МГ 110/355 2 шт.'])
    cs=parse_grouped_material_fields(doc)
    assert len([c for c in cs if split_field(c.field)[0]=='material'])==4
    assert values(cs,'coordinates_from__1__2')==['31А+3,75 — 42Б+4,00']
    assert values(cs,'coordinates_from__3')==['51А+5,10 — 62Б+6,20']
    assert values(cs,'coordinates_from__3__2')==[]
    assert values(cs,'quantity_rfi')==[]  # The elbow's count is not the pipe's count.
    assert values(cs,'quantity_rfi__2')==['1']
    assert values(cs,'quantity_rfi__4')==['2']


def test_lost_space_in_product_dimension_does_not_become_a_quantity():
    assert quantities('Опорные кольца ОНК-89/35518 шт.','quantity_rfi')==[]
    assert quantities('Опорные кольца ОНК-400 ,10 рсs','quantity_rfi')==[('quantity_rfi','10','шт')]
    assert quantities('Труба D108x5.0 mm ГОСТ 8732-78','quantity_rfi')==[]
    assert quantities('Труба D108x5.0 mm L=13.44m','quantity_rfi')==[('quantity_rfi','13,44','м')]
    assert quantities('Объем по РД: -1 м; Объем по RFI: 0 м','quantity_rfi')==[
        ('quantity_design','-1','м'),('quantity_rfi','0','м')]
    assert quantities('Объем по РД: 1 375,50 м','quantity_rfi')==[]
    assert quantities('Труба, длина 1 375,50 м','quantity_rfi')==[]


def test_russian_ring_description_from_scheme_replaces_english_and_retains_quantity():
    doc=document(['31А+1,25/42Б+2,50-31А+3,75/42Б+4,00','Труба D110x10',
                  'Roller support and guide rings RONK S 61-75/40-4 - 11 pcs.'])
    page=PageRecord(number=2,width=700,height=800,kind='diagram',method='ocr')
    data=[('Спецификация',20,20,250),('Материал',20,70,250),('Количество',450,70,100),
          ('Роликовое опорно-направляющее кольцо S 061-75/40-4 ТЕК',20,110,400),('11',450,110,40)]
    page.evidence=[Evidence('doc',2,(x,y,x+w,y+12),t,'ocr') for t,x,y,w in data]
    doc.pages.append(page)
    cs=parse_grouped_material_fields(doc)
    assert values(cs,'material__2')==['Роликовое опорно-направляющее кольцо S 061-75/40-4 ТЕК']
    assert values(cs,'quantity_rfi__2')==['11']
    assert values(cs,'coordinates_from__2')==[]
    assert not any('Roller' in c.value for c in cs)


def test_casing_and_cuffs_do_not_inherit_the_main_pipeline_range():
    doc=document(['31А+1,25/42Б+2,50-31А+3,75/42Б+4,00','Труба D110x10',
                  'Футляр D355x32','Манжета 110/355 2 шт.'])
    cs=parse_grouped_material_fields(doc)
    assert values(cs,'coordinates_from')==['31А+1,25 — 42Б+2,50']
    assert values(cs,'coordinates_from__2')==[] and values(cs,'coordinates_from__3')==[]


def test_rd_specification_and_rfi_quantity_can_differ_without_overwriting():
    doc=document(['Труба стальная D110x10 L=10.25m'])
    spec=PageRecord(number=2,width=700,height=800,kind='diagram',method='ocr')
    data=[('Спецификация',20,20,220),('Материал',20,70,220),('Количество',430,70,80),('Ед.',570,70,40),
          ('Труба стальная D110x10',20,110,250),('12,50',430,110,70),('м',570,110,25)]
    spec.evidence=[Evidence('doc',2,(x,y,x+w,y+12),t,'ocr') for t,x,y,w in data]
    spec.text='\n'.join(e.text for e in spec.evidence)
    doc.pages.append(spec);doc.page_count=2
    cs=parse_grouped_material_fields(doc)
    assert values(cs,'quantity_rfi')==['10,25']
    assert values(cs,'quantity_design')==['12,50']
    assert next(c for c in cs if c.field=='quantity_design').evidence[0].page==2
    project=Project(header={'rfi_number':'RFI-12345','quantity_design':'12,50','quantity_rfi':'10,25'})
    assert 'quantity_difference' in {i.code for i in validate_project(project)}
    assert not any(i.blocking for i in validate_project(project))


def test_many_materials_make_temporary_header_blocks_without_a_fixed_cap():
    cs=[Candidate(field_key('material',i),f'Материал {i}') for i in range(1,101)]
    fields=dict(layout(Project(candidates=cs)))
    assert fields['material__100']=='Материал 100'
    assert fields['quantity_design__100']=='Объем по РД 100'
    assert fields['quantity_rfi__100']=='Объем по RFI 100'
    assert fields['coordinates_from__100']=='Координата от 100'
    assert 'material__100' not in dict(layout(Project()))


def test_old_single_selection_moves_to_its_material_not_first_material():
    doc=document(['Труба D110x10','Труба D225x20'])
    project=Project(documents=[doc],header={'material':'Труба D225x20','coordinates_from':'31А+1,25 — 42Б+2,50'},
                    candidates=[Candidate('material','Труба D225x20')],header_reviewed=True)
    assert upgrade_material_fields(project)
    assert project.header['material__2']=='Труба D225x20'
    assert 'material' not in project.header
    assert project.header['coordinates_from__2']=='31А+1,25 — 42Б+2,50'
    assert not project.header_reviewed
    assert not upgrade_material_fields(project)


def test_excel_preserves_every_accepted_material_without_internal_field_keys(tmp_path):
    project=Project(header={'rfi_number':'RFI-12345','material':'Труба 1','material__2':'Труба 2',
        'quantity_design':'12,50','quantity_rfi':'10,25','quantity_design__2':'5','quantity_rfi__2':'5',
        'coordinates_from__2':'31А+1,25 — 42Б+2,50'})
    book=load_workbook(export_project(project,tmp_path/'materials.xlsx'))
    data=dict(book['RFI'].values)
    assert data['Материал 1']=='Труба 1' and data['Материал 2']=='Труба 2'
    assert data['Объем по РД 1']=='12,50' and data['Объем по RFI 1']=='10,25'
    assert data['Объем по РД 2']=='5' and data['Объем по RFI 2']=='5'
    assert not any('__' in str(k) for k in data)
    book.close()


def test_dynamic_candidates_are_validated_and_slots_do_not_collide():
    c=Candidate('material__2','Второй материал')
    project=Project(header={'rfi_number':'RFI-12345'},candidates=[c])
    assert any(i.code=='candidate_unreviewed' and i.field=='material__2' for i in validate_project(project,final=True))
    shift_slots([c],3)
    assert c.field=='material__5'
    project.header['coordinates_from__2']='Плохие координаты'
    project.header['quantity_rfi__2']='10 метров'
    assert {'invalid_grid_coordinate','invalid_header_quantity'}<= {i.code for i in validate_project(project)}


def test_specification_in_a_separate_document_can_supply_rd_for_a_unique_material():
    from rfi_desktop.material_groups import project_design_fields
    doc=document(['Труба стальная D110x10 L=10.25m'])
    spec=PageRecord(number=1,width=700,height=800,kind='diagram',method='ocr')
    data=[('Спецификация',20,20,220),('Материал',20,70,220),('Количество',430,70,80),('Ед.',570,70,40),
          ('Труба стальная D110x10',20,110,250),('12,50',430,110,70),('м',570,110,25)]
    spec.evidence=[Evidence('design',1,(x,y,x+w,y+12),t,'ocr') for t,x,y,w in data]
    spec.text='\n'.join(e.text for e in spec.evidence)
    design=DocumentRecord(id='design',pages=[spec],page_count=1,status='ready')
    candidates=parse_grouped_material_fields(doc)
    rd=project_design_fields([design],candidates)
    assert values(rd,'quantity_design')==['12,50']
    assert values(rd,'quantity_rfi')==[]
    assert next(c for c in rd if c.field=='quantity_design').evidence[0].document_id=='design'


def test_old_intentionally_cleared_session_is_not_refilled_by_new_material_parser():
    doc=document(['Труба D110x10'])
    old=Project(documents=[doc],supplied_fields_initialized=True)
    assert not upgrade_material_fields(old)
    assert old.candidates==[] and old.header=={}


def test_equal_rd_and_rfi_are_independent_labeled_proposals():
    doc=document(['Труба D110x10','Объем по РД: 10 м; Объем по RFI: 10 м'])
    candidates=parse_grouped_material_fields(doc)
    assert values(candidates,'quantity_design')==['10']
    assert values(candidates,'quantity_rfi')==['10']
    project=Project(header={'rfi_number':'RFI-12345','quantity_design':'10','quantity_rfi':'10'})
    assert not any(i.code=='quantity_difference' for i in validate_project(project))


def test_same_outer_diameter_with_different_wall_thickness_is_two_materials():
    doc=document(['Труба стальная D110x6 L=4.5m','Труба стальная D110x10 L=9.5m'])
    cs=parse_grouped_material_fields(doc)
    assert values(cs,'material')==['Труба стальная D110x6 L=4.5m']
    assert values(cs,'material__2')==['Труба стальная D110x10 L=9.5m']
    assert values(cs,'quantity_rfi')==['4,5']
    assert values(cs,'quantity_rfi__2')==['9,5']


def test_identical_products_at_different_explicit_locations_remain_separate():
    doc=document(['31А+1,25/42Б+2,50-31А+3,75/42Б+4,00','Труба D110x10','Объем по RFI: 5 м',
                  '51А+5,10/62Б+6,20-51А+7,30/62Б+8,40','Труба D110x10','Объем по RFI: 7 м'])
    cs=parse_grouped_material_fields(doc)
    assert values(cs,'material')==['Труба D110x10']
    assert values(cs,'material__2')==['Труба D110x10']
    assert values(cs,'quantity_rfi')==['5'] and values(cs,'quantity_rfi__2')==['7']
    assert values(cs,'coordinates_from__2')==['51А+5,10 — 62Б+6,20']


def test_neighboring_rd_and_rfi_columns_are_read_independently():
    from rfi_desktop.material_groups import _table_amounts
    from rfi_desktop.models import MaterialRow
    page=PageRecord(number=1,width=700,height=800,method='ocr')
    data=[('Материал',20,40,230),('Quantity',400,40,70),('RFI',530,40,50),
          ('Труба D110x10',20,90,230),('12,50 м',400,90,70),('10,25 м',530,90,70)]
    page.evidence=[Evidence('doc',1,(x,y,x+w,y+12),t,'ocr') for t,x,y,w in data]
    row=MaterialRow(material='Труба D110x10',quantity_detected='12,50 / 10,25',evidence=page.evidence[3:])
    got=_table_amounts(page,row)
    assert [(k,q,u) for k,q,u,_ in got]==[('quantity_design','12,50','м'),('quantity_rfi','10,25','м')]
    page.evidence[-1].text=''
    assert [(k,q) for k,q,_,_ in _table_amounts(page,row)]==[('quantity_design','12,50')]


def test_nominal_dn_does_not_replace_outer_pipe_diameter_when_matching():
    from rfi_desktop.material_groups import size,dimensions
    assert size('Pipe st20 108x5.0 in VUS DN100')=='108'
    assert dimensions('Pipe st20 108x5.0 in VUS DN100')==(Decimal('108'),Decimal('5.0'))


def test_old_unowned_coordinates_are_not_silently_assigned_to_first_material():
    doc=document(['Труба D110x10','Труба D225x20'])
    project=Project(documents=[doc],header={'coordinates_from':'31А+1,25 — 42Б+2,50'})
    assert upgrade_material_fields(project)
    assert 'coordinates_from' not in project.header
    assert project.header['coordinates_from__3']=='31А+1,25 — 42Б+2,50'
    assert 'missing_material_name' in {i.code for i in validate_project(project)}


def test_quantity_memory_is_bound_to_material_identity_not_just_its_number(tmp_path):
    import hashlib
    from rfi_desktop.learning import CorrectionMemory,apply_memory
    source=tmp_path/'rfi.pdf';source.write_bytes(b'%PDF-1.4 test')
    doc=DocumentRecord(id='doc',path=str(source),sha256=hashlib.sha256(source.read_bytes()).hexdigest(),page_count=1,status='ready')
    memory=CorrectionMemory()
    project=Project(documents=[doc],header_reviewed=True,
        header={'material__2':'Труба D225x20','quantity_rfi__2':'11'},
        header_originals={'quantity_rfi__2':'10'},
        candidates=[Candidate('quantity_rfi__2','10',[Evidence('doc',1)])])
    memory.learn_header(project)
    wrong=[Candidate('material__2','Труба D110x6',[Evidence('doc',1)]),Candidate('quantity_rfi__2','10',[Evidence('doc',1)])]
    apply_memory(doc,wrong,[])
    assert values(wrong,'quantity_rfi__2')==['10']
    correct=[Candidate('material__2','Труба D225x20',[Evidence('doc',1)]),Candidate('quantity_rfi__2','10',[Evidence('doc',1)])]
    apply_memory(doc,correct,[])
    assert '11' in values(correct,'quantity_rfi__2')


@pytest.mark.parametrize('reverse',[False,True])
def test_unowned_plan_coordinates_do_not_become_first_material_coordinates(tmp_path,monkeypatch,reverse):
    import fitz
    import rfi_desktop.extraction as extraction
    paths=[]
    for name in ['plan','rfi']:
        path=tmp_path/(name+'.pdf')
        with fitz.open() as pdf:pdf.new_page();pdf.save(path)
        paths.append(path)
    def fake(path,**kwargs):
        if path.stem=='plan':
            candidates=[Candidate('coordinates_from','71А+1,25 — 82Б+2,50',[Evidence('plan',1)])]
        else:
            candidates=[Candidate('material','Труба D110x10',[Evidence('rfi',1)]),
                        Candidate('coordinates_from','31А+1,25 — 42Б+2,50',[Evidence('rfi',1)])]
        return extraction.DocumentExtraction(DocumentRecord(id=path.stem,path=str(path),page_count=1,status='ready'),candidates)
    monkeypatch.setattr(extraction,'extract_document',fake)
    class NoOCR:available=False
    project=extraction.extract_documents(list(reversed(paths)) if reverse else paths,ocr=NoOCR())
    assert values(project.candidates,'material')==['Труба D110x10']
    assert values(project.candidates,'coordinates_from')==['31А+1,25 — 42Б+2,50']
    assert not values(project.candidates,'material__2')

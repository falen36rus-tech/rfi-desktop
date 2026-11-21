import pytest
from rfi_desktop.models import Candidate,DocumentRecord,Evidence,PageRecord,Project
from rfi_desktop.material_groups import upgrade_material_fields,parse_grouped_material_fields
from rfi_desktop.scheme_coordinates import prefer_scheme_coordinates,_tables,probe_scheme_coordinates


A='31А+1,25 — 42Б+2,50'
B='31А+3,75 — 42Б+4,00'
C='31А+8,50 — 42Б+9,25'


def scheme(points=(A,B),materials=('Труба D110x10',),angle=0):
    page=PageRecord(number=2,width=800,height=600,method='ocr',kind='unknown',rotation=angle)
    entries=[(10,200,240,212,'Проектные координаты оси трубопровода'),
             (10,214,240,226,'(Фактические координаты предъявленного участка)')]
    entries += [(10,60+i*20,240,72+i*20,t) for i,t in enumerate(materials)]
    entries += [(300+i*150,200,440+i*150,226,t) for i,t in enumerate(points)]
    for x,y,r,b,t in entries:
        box=(x,y,r,b) if not angle else (page.width-b,x,page.width-y,r)
        page.evidence.append(Evidence('doc',2,box,t,'ocr'))
    return DocumentRecord(id='doc',pages=[page],page_count=2)


def proposals():
    return [Candidate('material','Труба стальная D110x10',[Evidence('doc',1)]),
            Candidate('coordinates_from',A,[Evidence('doc',1)]),
            Candidate('coordinates_to',C,[Evidence('doc',1)])]


def value(cs,key):return [c.value for c in cs if c.field==key]


@pytest.mark.parametrize('angle',[0,90])
def test_readable_scheme_wins_as_a_complete_pair_and_keeps_its_source(angle):
    result=prefer_scheme_coordinates([scheme(angle=angle)],proposals())
    assert value(result,'coordinates_from')==[A]
    assert value(result,'coordinates_to')==[B]
    c=next(c for c in result if c.field=='coordinates_to')
    assert c.needs_review and not c.selected
    assert all(e.page==2 for e in c.evidence)
    assert 'Расходится' in c.reason and 'Приоритет схемы' in c.reason
    again=prefer_scheme_coordinates([scheme(angle=angle)],result)
    assert value(again,'coordinates_to')==[B]


@pytest.mark.parametrize('broken',[B.replace('Б','5'),B.replace('4,00','?'),B.split(' — ')[0]])
def test_illegible_scheme_never_replaces_one_endpoint_only(broken):
    result=prefer_scheme_coordinates([scheme((A,broken))],proposals())
    assert value(result,'coordinates_from')==[A] and value(result,'coordinates_to')==[C]
    assert all('Резервный источник' in c.reason for c in result if c.field.startswith('coordinates'))


def test_actual_parentheses_have_priority_over_project_values():
    doc=scheme((A,'('+B+')','('+C+')'))
    result=prefer_scheme_coordinates([doc],proposals())
    assert value(result,'coordinates_from')==[B]
    assert value(result,'coordinates_to')==[C]
    doc=scheme((A,B,'('+C.replace('Б','6')+')'))
    result=prefer_scheme_coordinates([doc],proposals())
    assert value(result,'coordinates_from')==[A] and value(result,'coordinates_to')==[C]


def test_factual_subtitle_locates_table_when_project_caption_failed_ocr():
    doc=scheme()
    doc.pages[0].evidence=[e for e in doc.pages[0].evidence if not e.text.startswith('Проектные')]
    tables=list(_tables(doc.pages[0]))
    assert len(tables)==1 and tables[0].readable
    result=prefer_scheme_coordinates([doc],proposals())
    assert value(result,'coordinates_to')==[B]


def test_two_caption_lines_are_one_table_and_vertical_axis_words_form_points():
    doc=scheme()
    page=doc.pages[0]
    page.evidence=[e for e in page.evidence if '+' not in e.text]
    texts=['31А+1,25','42Б+2,50','31А+3,75','42Б+4,00']
    for x,t in zip([300,312,500,512],texts):
        page.evidence.append(Evidence('doc',2,(x,190,x+10,236),t,'ocr'))
    tables=list(_tables(page))
    assert len(tables)==1 and tables[0].points==[A,B] and tables[0].readable


def test_other_diameter_and_ambiguous_pipe_case_table_do_not_supply_coordinates():
    for materials in [('Труба D225x20',),('Труба D110x10','Футляр D355x32')]:
        result=prefer_scheme_coordinates([scheme(materials=materials)],proposals())
        assert value(result,'coordinates_to')==[C]


def test_multi_node_table_requires_explicit_interval_identification():
    result=prefer_scheme_coordinates([scheme((A,B,C))],proposals())
    assert value(result,'coordinates_from')==[A] and value(result,'coordinates_to')==[C]
    assert 'Приоритет схемы' in next(c.reason for c in result if c.field=='coordinates_to')
    result=prefer_scheme_coordinates([scheme((A,B,'31А+5,50 — 42Б+6,25'))],proposals())
    assert value(result,'coordinates_to')==[C]
    assert 'Резервный источник' in next(c.reason for c in result if c.field=='coordinates_to')


def test_reverse_description_direction_is_preserved_when_both_endpoints_match():
    cs=proposals();cs[1].value=B;cs[2].value=A
    result=prefer_scheme_coordinates([scheme()],cs)
    assert value(result,'coordinates_from')==[B] and value(result,'coordinates_to')==[A]


def test_two_different_readable_schemes_require_review_instead_of_first_match():
    result=prefer_scheme_coordinates([scheme(),scheme((A,C))],proposals())
    assert value(result,'coordinates_to')==[C]
    assert 'разные диапазоны' in next(c.reason for c in result if c.field=='coordinates_to')


def test_same_size_products_at_different_locations_do_not_share_a_mismatching_scheme():
    cs=proposals()+[Candidate('material__2','Труба D110x10',[Evidence('doc',1)]),
                   Candidate('coordinates_from__2',B),Candidate('coordinates_to__2',C)]
    result=prefer_scheme_coordinates([scheme()],cs)
    assert value(result,'coordinates_to')==[C] and value(result,'coordinates_to__2')==[C]
    assert not any('Приоритет схемы' in c.reason for c in result)


def test_coordinate_memory_from_previous_binding_rules_is_not_reintroduced(tmp_path):
    import hashlib,json
    from rfi_desktop.learning import CorrectionMemory,apply_memory
    path=tmp_path/'source.pdf';path.write_bytes(b'original')
    doc=DocumentRecord(id='doc',path=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),page_count=1)
    memory=CorrectionMemory()
    old='confirmed-header:'+json.dumps({'page':1,'bbox':None,'material':'Труба стальная D110x10'})
    memory.learn('coordinates_to','Ранее подтвержденное поле',B,doc.sha256,old)
    result=proposals();apply_memory(doc,result,[])
    assert value(result,'coordinates_to')==[C]
    project=Project(documents=[doc],header={'material':'Труба стальная D110x10','coordinates_to':B},
                    header_reviewed=True,candidates=[Candidate('coordinates_to',B,[Evidence('doc',1)],selected=True)])
    memory.learn_header(project)
    result=proposals();apply_memory(doc,result,[])
    assert B in value(result,'coordinates_to')


def supplied(lines):
    page=PageRecord(number=1,width=700,height=900,kind='rfi',method='ocr')
    page.evidence=[Evidence('doc',1,(10,20,180,30),'Поставляемый материал','ocr')]
    page.evidence += [Evidence('doc',1,(210,20+i*25,680,32+i*25),t,'ocr') for i,t in enumerate(lines)]
    return DocumentRecord(id='doc',pages=[page],page_count=1)


def test_range_between_two_materials_belongs_to_following_not_previous():
    doc=supplied(['Труба D110x10',A+';'+B,'Труба D225x20'])
    cs=parse_grouped_material_fields(doc)
    assert value(cs,'coordinates_from')==[]
    assert value(cs,'coordinates_from__2')==[A]
    assert value(cs,'coordinates_to__2')==[B]


def test_version_one_migration_preserves_each_material_and_volumes_but_reopens_coordinates():
    doc=supplied([A+';'+B,'Труба D110x10',B+';'+C,'Труба D225x20'])
    project=Project(documents=[doc],material_fields_version=1,
        header={'material':'Труба D110x10','material__2':'Труба D225x20',
                'quantity_rfi':'12','quantity_rfi__2':'27','coordinates_from':C,'coordinates_from__2':A})
    assert upgrade_material_fields(project)
    assert project.header['material']=='Труба D110x10' and project.header['material__2']=='Труба D225x20'
    assert project.header['quantity_rfi']=='12' and project.header['quantity_rfi__2']=='27'
    assert not any(k.startswith('coordinates') for k in project.header)
    assert value(project.candidates,'coordinates_from')==[A]
    assert value(project.candidates,'coordinates_from__2')==[B]
    assert not upgrade_material_fields(project)


def test_rounded_coordinates_are_not_reconfirmed_when_old_ocr_is_unavailable():
    project=Project(material_fields_version=2,header_reviewed=True,
                    header={'material':'Труба','coordinates_from':A},candidates=[Candidate('coordinates_from',A)])
    assert upgrade_material_fields(project)
    assert project.header=={'material':'Труба'} and not project.candidates
    assert not project.header_reviewed


def test_regional_retry_uses_image_bytes_and_caches_failure(tmp_path,monkeypatch):
    import fitz
    from rfi_desktop.ocr import OCRResult,OCRWord
    doc=scheme((A,B.replace('Б','5')))
    path=tmp_path/'scheme.pdf'
    with fitz.open() as pdf:
        pdf.new_page(width=800,height=600);pdf.new_page(width=800,height=600);pdf.save(path)
    doc.path=str(path);saved=[]
    monkeypatch.setattr('rfi_desktop.page_cache.save_page',lambda *args:saved.append(args))
    class Reader:
        calls=0
        def recognize_line(self,image,**kwargs):
            assert image.startswith(b'\x89PNG')
            self.calls+=1
            return OCRResult([OCRWord(B,(0,0,100,30),.99)])
    reader=Reader()
    probe_scheme_coordinates(doc,reader)
    assert reader.calls==1 and saved
    assert list(_tables(doc.pages[0]))[0].readable
    probe_scheme_coordinates(doc,reader)
    assert reader.calls==1

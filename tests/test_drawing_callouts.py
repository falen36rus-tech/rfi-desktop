import pytest
from rfi_desktop.models import Candidate,DocumentRecord,PageRecord,Evidence
from rfi_desktop.drawing_specs import russian_name,specification_rows,russian_candidates
from rfi_desktop.drawing_callouts import prefer_callout_coordinates
from rfi_desktop.spatial_materials import callout_nodes

A='31А+7,125 — 42Б+9,625'
B='31А+8,375 — 42Б+10,875'
C='31А+99,999 — 42Б+88,888'


def drawing(two=True,second_pipe=False,casing=False):
    p=PageRecord(number=2,width=1000,height=700,kind='diagram',method='ocr')
    def add(text,x,y,w=130,h=12):p.evidence.append(Evidence('a',2,(x,y,x+w,y+h),text,'ocr'))
    add('FABRICATION MATERIAL / СПЕЦИФИКАЦИЯ',600,10,390)
    add('COMPONENT DESCRIPTION',610,30,150);add('CODE',780,30,30);add('SIZE',850,30,30);add('Quantity',930,30,50)
    add('1. Pipe PE100 SDR11 D110x10 technical',610,75,150);add('2.375 m',930,75,50)
    add('ГОСТ 18599-2001',780,75,65);add('110x10',850,75,50)
    add('Труба ПЭ100 SDR11 D110x10',620,110,150);add('техническая ГОСТ 18599-2001',620,125,150)
    if second_pipe or casing:
        add('2. Pipe PE100 D355x12',610,170,150);add('4 m',930,170,50)
        add(('Футляр ' if casing else '')+'Труба D355x12',620,190,150)
    add('Супервайзер по монтажу',610,500,150)
    add('T7',40,280,25);add('31А+7.125',40,300,90);add('42Б+9.625',40,316,90)
    if two:
        add('T8',350,250,25);add('31А+8.375',350,270,90);add('42Б+10.875',350,286,90)
    p.text='\n'.join(e.text for e in p.evidence)
    return DocumentRecord(id='a',pages=[p])


def local():
    return [Candidate('material','Труба D110x10',[Evidence('a',1)]),
        Candidate('coordinates_from',A,[Evidence('a',1)]),Candidate('coordinates_to',C,[Evidence('a',1)])]


@pytest.mark.parametrize('text,expected',[
    ('Pipe PE100 SDR11 D110x10 technical / Труба ПЭ100 SDR11 D110x10 техническая','Труба ПЭ100 SDR11 D110x10 техническая'),
    ('Труба ПЭ100 SDR11 D110x10 / Pipe PE100 SDR11 D110x10','Труба ПЭ100 SDR11 D110x10'),
    ('Pre-insulated pipe / Предизолированная стальная бесшовная труба 108x5,0','Предизолированная стальная бесшовная Труба 108x5,0'),
    ('Roller support and guide rings',''),
    ('Труба ПЭ100 SDR11 ГОСТ 18599-2001','Труба ПЭ100 SDR11 ГОСТ 18599-2001'),
])
def test_only_printed_russian_material_is_used(text,expected):assert russian_name(text)==expected


def test_full_description_continues_below_quantity_line_and_stops_at_next_position():
    rows=specification_rows(drawing(second_pipe=True).pages[0],'a')
    assert len(rows)==2
    assert rows[0].material=='Труба ПЭ100 SDR11 D110x10 техническая ГОСТ 18599-2001'
    assert rows[0].quantity_detected=='2,375'
    assert '355' not in rows[0].material and 'супервайзер' not in rows[1].material.casefold()


def test_two_material_owned_callouts_override_rfi_as_pair_with_original_precision():
    result=prefer_callout_coordinates([drawing()],local())
    assert [c.value for c in result if c.field=='coordinates_from']==[A]
    assert [c.value for c in result if c.field=='coordinates_to']==[B]
    assert next(c for c in result if c.field=='coordinates_to').evidence[0].page==2
    assert [c.value for c in result if c.field=='section']==['T7 — T8']


def test_unresolved_direction_is_offered_for_review_without_choosing_by_screen_position():
    cs=prefer_callout_coordinates([drawing()],local()[:1])
    assert set(c.value for c in cs if c.field=='coordinates_from')=={A,B}
    assert set(c.value for c in cs if c.field=='coordinates_to')=={A,B}
    assert all(c.needs_review and not c.selected for c in cs)


def test_single_callout_does_not_invent_a_second_point():
    result=prefer_callout_coordinates([drawing(two=False)],local())
    assert [c.value for c in result if c.field=='coordinates_to']==[C]
    assert any(e.method=='scheme-single-callout' for c in result if c.field=='coordinates_from' for e in c.evidence)
    unknown=prefer_callout_coordinates([drawing(two=False)],local()[:1])
    assert not any(c.field.startswith('coordinates_') for c in unknown)
    assert [c.value for c in unknown if c.field=='scheme_point']==[A]


def test_multiple_pipe_models_are_not_assigned_by_table_order():
    cs=local()+[Candidate('material__2','Труба D355x12',[Evidence('a',1)])]
    result=prefer_callout_coordinates([drawing(second_pipe=True)],cs)
    assert [c.value for c in result if c.field=='coordinates_to']==[C]


def test_casing_and_fittings_do_not_inherit_main_pipeline_callouts():
    cs=local()+[Candidate('material__2','Футляр D355x12',[Evidence('a',1)]),
        Candidate('material__3','Отвод D110',[Evidence('a',1)])]
    result=prefer_callout_coordinates([drawing(casing=True)],cs)
    assert [c.value for c in result if c.field=='coordinates_to']==[B]
    assert not any(c.field.startswith('coordinates_') and '__' in c.field for c in result)


def test_overlapping_regional_ocr_does_not_remove_a_valid_two_axis_callout():
    d=drawing();p=d.pages[0]
    original=next(e for e in p.evidence if e.text=='31А+7.125')
    p.evidence.append(Evidence('a',2,(41,301,131,313),'31A+7,125','scheme-callout-text-v1'))
    assert len(callout_nodes(p))==2


def test_english_candidate_cannot_return_through_correction_memory():
    cs=[Candidate('material','Pipe DN110'),Candidate('material','Труба DN110')]
    assert [c.value for c in russian_candidates(cs)]==['Труба DN110']


def test_cloud_material_normalizer_does_not_accept_english_with_a_russian_standard_label():
    from rfi_desktop.cloud_vision import normalize
    assert normalize('material','Pipe D110 ГОСТ 18599-2001') is None


@pytest.mark.parametrize('old,new',[('Принято','Принять'),('Принято с комментариями','Принять с комментариями')])
def test_old_status_is_displayed_in_document_wording_without_changing_approval(old,new):
    from rfi_desktop.models import Project
    from rfi_desktop.field_parser import field_value
    p=Project(header={'inspection_status':old},header_reviewed=True)
    assert p.header['inspection_status']==new and p.header_reviewed
    assert Candidate('inspection_status',old).value==new
    assert field_value('inspection_status',old)==new


def test_single_scheme_point_requisite_is_only_present_when_found():
    from rfi_desktop.models import Project
    from rfi_desktop.material_fields import layout
    assert not any(key=='scheme_point' for key,_ in layout(Project()))
    assert any(key=='scheme_point' for key,_ in layout(Project(candidates=[Candidate('scheme_point',A)])))

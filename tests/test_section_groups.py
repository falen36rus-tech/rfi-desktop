import copy
from rfi_desktop.models import Candidate,Evidence,Project
from rfi_desktop.drawing_callouts import prefer_callout_coordinates
from rfi_desktop.material_fields import field_key,layout
from test_drawing_callouts import drawing,local,A,B,C

def with_caption(d,name):
 d.pages[0].evidence.append(Evidence('a',d.pages[0].number,(100,200,240,212),'Участок '+name,'ocr'))
 return d

def test_different_pages_keep_each_named_section_and_coordinates():
 d=with_caption(drawing(),'А')
 second=copy.deepcopy(d.pages[0]);second.number=3
 for e in second.evidence:
  e.page=3;e.text=e.text.replace('Участок А','Участок Б').replace('31А+7.125','31А+17.125').replace('31А+8.375','31А+18.375')
 d.pages.append(second)
 cs=prefer_callout_coordinates([d],local())
 assert [c.value for c in cs if c.field=='segment_section']==['А']
 assert [c.value for c in cs if c.field==field_key('segment_section',1,2)]==['Б']
 assert [c.value for c in cs if c.field=='coordinates_to']==[B]
 assert {c.value for c in cs if c.field==field_key('coordinates_to',1,2)}=={'31А+17,125 — 42Б+9,625','31А+18,375 — 42Б+10,875'}
 again=prefer_callout_coordinates([d],cs)
 assert {(c.field,c.value) for c in cs}=={(c.field,c.value) for c in again}
 assert any(k==field_key('segment_section',1,2) for k,_ in layout(Project(candidates=cs)))

def test_two_explicit_areas_on_same_page_never_pair_endpoints_across_sections():
 d=drawing();p=d.pages[0]
 p.evidence.append(Evidence('a',2,(100,200,240,212),'Участок А','ocr'))
 original=[e for e in p.evidence if e.bbox[0]<600 and e.bbox[1]>=250]
 for e in original:
  x,y,r,b=e.bbox
  p.evidence.append(Evidence('a',2,(x,y+180,r,b+180),e.text.replace('31А+7.125','31А+17.125').replace('31А+8.375','31А+18.375'),'ocr'))
 p.evidence.append(Evidence('a',2,(100,380,240,392),'Участок Б','ocr'))
 cs=prefer_callout_coordinates([d],local())
 first=[c for c in cs if c.field in {'coordinates_from','coordinates_to'}]
 second=[c for c in cs if c.field in {field_key('coordinates_from',1,2),field_key('coordinates_to',1,2)}]
 assert first and second
 assert all('17,125' not in c.value and '18,375' not in c.value for c in first)
 assert all('7,125' not in c.value.replace('17,125','') for c in second)
 assert {c.value for c in cs if c.field.startswith('segment_section')}=={'А','Б'}
 assert [c.value for c in cs if c.field=='section']==['А; Б']

def test_same_section_name_on_different_sheets_can_have_distinct_ranges():
 from rfi_desktop.section_groups import choose_segment
 from types import SimpleNamespace
 cs=[Candidate('segment_section','А'),Candidate('coordinates_from',A,[Evidence('a',2,method='scheme-material-callout')]),Candidate('coordinates_to',B,[Evidence('a',2,method='scheme-material-callout')])]
 assert choose_segment(cs,1,[SimpleNamespace(value=C)],('А',None))==2
 assert choose_segment(cs,1,[SimpleNamespace(value=A),SimpleNamespace(value=B)],('А',None))==1

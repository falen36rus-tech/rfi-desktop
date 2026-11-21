from PIL import Image, ImageDraw
import pytest

from rfi_desktop.rfi_rules import selected_option, date_value
from rfi_desktop.models import HEADER_FIELDS, Candidate, Project, PageRecord, Evidence
from rfi_desktop.page_cache import load_page, save_page
from rfi_desktop.validation import validate_project


def checks(marked):
    image = Image.new("RGB", (500, 350), "white")
    draw = ImageDraw.Draw(image)
    for i in range(5):
        x, y = 30, 15+i*60
        draw.rectangle((x,y,x+18,y+18),outline="black",width=2)
        if i in marked:
            draw.line((x+3,y+3,x+15,y+15),fill="blue",width=3)
            draw.line((x+3,y+15,x+15,y+3),fill="blue",width=3)
    return image


def test_checkbox_result_uses_marks_not_printed_options():
    labels = ["Принять", "Принять с комментариями", "Отклонено", "Приостановлено", "Отменено"]
    for index in (0,1,2,3,4):
        selected = selected_option(checks({index}), (0,0,160,115),3,labels,vertical=True,min_side=3)
        assert selected and selected[0] == labels[index]
    assert selected_option(checks(set()),(0,0,160,115),3,labels,vertical=True,min_side=3) is None
    assert selected_option(checks({0,1}),(0,0,160,115),3,labels,vertical=True,min_side=3) is None


def test_checkbox_is_associated_with_its_caption_when_order_changes():
    from rfi_desktop.rfi_rules import semantic_option
    from rfi_desktop.form_parser import _items
    # The fourth option says Accept. A fixed index would incorrectly say Hold.
    labels = ['Reject', 'Accept with comments', 'Hold', 'Accept', 'Cancel']
    page = PageRecord(width=600, height=800, evidence=[
        Evidence('doc',25,(18,5+i*20,100,13+i*20),label,'ocr') for i,label in enumerate(labels)])
    result = semantic_option(checks({3}), (0,0,160,115),3,_items(page),'inspection_status',min_side=3)
    assert result and result[0] == 'Принять'


@pytest.mark.parametrize('field,labels', [
    ('control_point',['R','H','S','W']),
    ('inspection_location',['Other','Laboratory','Site','Shop'])])
def test_each_quality_point_and_location_can_be_selected(field,labels):
    from rfi_desktop.rfi_rules import semantic_option
    from rfi_desktop.form_parser import _items
    values = {'R':'R','H':'H','S':'S','W':'W','Other':'Другое','Laboratory':'Лаборатория','Site':'Площадка','Shop':'Склад'}
    image = Image.new('RGB',(900,90),'white')
    def fixture(marked):
        copy = image.copy()
        draw = ImageDraw.Draw(copy)
        for index in range(4):
            x = 15+index*210
            draw.rectangle((x,15,x+18,33),outline='black',width=2)
            if index in marked:
                draw.line((x+3,18,x+15,30),fill='blue',width=3)
                draw.line((x+3,30,x+15,18),fill='blue',width=3)
        return copy
    page = PageRecord(width=300,height=30,evidence=[
        Evidence('doc',13,(13+i*70,4,60+i*70,12),label,'ocr') for i,label in enumerate(labels)])
    for index,label in enumerate(labels):
        selected = semantic_option(fixture({index}),(0,0,300,30),3,_items(page),field)
        assert selected and selected[0] == values[label]
    assert semantic_option(fixture(set()),(0,0,300,30),3,_items(page),field) is None
    assert semantic_option(fixture({0,2}),(0,0,300,30),3,_items(page),field) is None


def test_unreadable_marked_caption_does_not_pick_a_neighbor():
    from rfi_desktop.rfi_rules import semantic_option
    from rfi_desktop.form_parser import _items
    image = Image.new('RGB',(900,90),'white')
    draw = ImageDraw.Draw(image)
    for index in range(4):
        x = 15+index*210
        draw.rectangle((x,15,x+18,33),outline='black',width=2)
    draw.line((18,18,30,30),fill='blue',width=3)
    draw.line((18,30,30,18),fill='blue',width=3)
    page = PageRecord(width=300,height=30,evidence=[
        Evidence('doc',1,(13+i*70,4,60+i*70,12),label,'ocr') for i,label in enumerate(['???','W','S','R'])])
    assert semantic_option(image,(0,0,300,30),3,_items(page),'control_point') is None
    page.evidence[2].text = '???'
    assert semantic_option(image,(0,0,300,30),3,_items(page),'control_point') is None


@pytest.mark.parametrize('status_index',range(5))
@pytest.mark.parametrize('ink',[(0,0,1),(.72,.72,1)])
def test_real_form_regions_read_checked_values_and_ignore_letter_contours(tmp_path,status_index,ink,monkeypatch):
    import fitz
    from rfi_desktop.models import DocumentRecord
    from rfi_desktop.rfi_rules import extract_rfi_fields
    source=tmp_path/'form.pdf'
    record=PageRecord(number=1,width=600,height=800,method='ocr')
    def e(text,x,y,w=150):
        record.evidence.append(Evidence('doc',1,(x,y,x+w,y+10),text,'ocr'))
    with fitz.open() as pdf:
        page=pdf.new_page(width=600,height=800)
        def square(x,y,marked):
            page.draw_rect(fitz.Rect(x,y,x+6,y+6),color=(0,0,0),width=.7)
            if marked:
                page.draw_line((x+1,y+1),(x+5,y+5),color=ink,width=.9)
                page.draw_line((x+1,y+5),(x+5,y+1),color=ink,width=.9)
        e('Точка контроля качества Подрядчика',20,200)
        for n,(x,label) in enumerate(zip([220,300,380,480],['хн','W','S','R'])):
            square(x,205,n==0);e(label,x-1,203,20)
        e('Место проведения инспекции',20,230)
        for n,(x,label) in enumerate(zip([220,300,380,480],['Shop / Склад','Site / Площадка','Laboratory / Лаборатория','Other / Другое'])):
            square(x,235,n==1);e(label,x-1,233,95)
        # A closed letter inside the laboratory caption resembles a marked box.
        square(410,235,True)
        e('Результат инспекции/испытания',20,300)
        for n,label in enumerate(['Принять','Принять с комментариями','Отклонить','Приостановить','Отменить']):
            square(220,320+n*15,n==status_index);e(label,219,318+n*15,170)
        pdf.save(source)
    class NoOCR:available=False
    if status_index==4:
        def broken_work(*args,**kwargs):raise RuntimeError('Unreadable crop')
        monkeypatch.setattr('rfi_desktop.rfi_rules.printed_russian_work',broken_work)
    candidates=extract_rfi_fields(DocumentRecord(id='doc',path=str(source),pages=[record]),NoOCR())
    values={c.field:c.value for c in candidates}
    assert values['control_point']=='H'
    assert values['inspection_location']=='Площадка'
    assert values['inspection_status']==['Принять','Принять с комментариями','Отклонено','Приостановлено','Отменено'][status_index]
    assert all(c.needs_review and not c.selected for c in candidates)


def test_split_caption_matching_does_not_include_the_previous_form_row():
    from rfi_desktop.rfi_rules import form_captions
    from rfi_desktop.form_parser import _items
    page=PageRecord(evidence=[Evidence('doc',1,(20,200,190,210),'Точка контроля качества Подрядчика'),
        Evidence('doc',1,(20,215,120,225),'Inspection location'),
        Evidence('doc',1,(20,225,160,235),'Место проведения инспекции')])
    assert [i.text for i in form_captions(_items(page),'inspection_location')]==['Inspection location','Место проведения инспекции']
    page.evidence=[Evidence('doc',1,(20,200,120,210),'Место проведения'),
                   Evidence('doc',1,(20,211,100,221),'инспекции')]
    assert len(form_captions(_items(page),'inspection_location'))==2


def test_optional_crop_failure_is_isolated_but_cancellation_is_preserved():
    from rfi_desktop.rfi_rules import optional_ocr_text
    from rfi_desktop.ocr import OCRCancelled
    class Broken:
        def recognize_line(self,*args,**kwargs):raise RuntimeError('Unreadable image')
    assert optional_ocr_text(Broken(),b'')==''
    class Cancelled:
        def recognize_line(self,*args,**kwargs):raise OCRCancelled('Cancelled')
    with pytest.raises(OCRCancelled):optional_ocr_text(Cancelled(),b'')


@pytest.mark.parametrize('content',['Устранить замечание 7',''])
@pytest.mark.parametrize('skew',[0,.015])
def test_comments_only_use_the_right_cell_below_cancel(tmp_path,content,skew):
    import fitz
    from rfi_desktop.models import DocumentRecord
    from rfi_desktop.rfi_rules import extract_rfi_fields,scoped_form_candidates
    path=tmp_path/'comments.pdf'
    with fitz.open() as pdf:
        page=pdf.new_page(width=600,height=800)
        for y in [380,400,450,500]:page.draw_line((20,y),(580,y+560*skew),color=(0,0,0),width=.8)
        for x in [20,200,580]:page.draw_line((x,380),(x,500),color=(0,0,0),width=.8)
        pdf.save(path)
    page=PageRecord(number=1,width=600,height=800,method='ocr',evidence=[
        Evidence('doc',1,(20,405,110,415),'Comments','ocr'),
        Evidence('doc',1,(20,422,130,432),'Комментарии','ocr'),
        Evidence('doc',1,(210,385,350,395),'Cancel / Отменить','ocr'),
        Evidence('doc',1,(360,385,410,395),'comments','ocr'),
        Evidence('doc',1,(20,460,100,470),'Inspected by','ocr')])
    if content:page.evidence.append(Evidence('doc',1,(210,410,450,425),content,'ocr'))
    doc=DocumentRecord(id='doc',path=str(path),pages=[page])
    class NoOCR:available=False
    result=extract_rfi_fields(doc,NoOCR())
    assert [c.value for c in result if c.field=='comments']==([content] if content else [])
    stale=Candidate('comments','Cancel / Отменить',[page.evidence[2]])
    assert not any(c.value=='Cancel / Отменить' for c in scoped_form_candidates([doc],[*result,stale]))


def test_unrelated_approval_options_far_above_are_not_an_inspection_comment_row():
    from rfi_desktop.rfi_rules import comment_cell
    from rfi_desktop.form_parser import _items
    page=PageRecord(width=600,height=800,evidence=[
        Evidence('doc',1,(370,290,400,300),'Отклонено'),
        Evidence('doc',1,(214,680,280,690),'Comments / Комментарии')])
    assert comment_cell(Image.new('RGB',(1800,2400),'white'),3,_items(page),600,800) is None


def test_comment_is_required_for_acceptance_with_comments():
    project = Project(header={"inspection_status":"Принять с комментариями"})
    assert any(i.code == "inspection_comment_missing" for i in validate_project(project))
    project.header["comments"] = "Исправить замечание 1"
    assert not any(i.code == "inspection_comment_missing" for i in validate_project(project))
    project.header = {"inspection_status":"Принять"}
    assert not any(i.code == "inspection_comment_missing" for i in validate_project(project))


def test_date_separators_can_be_restored_but_digits_are_never_guessed():
    assert date_value("1002.2026") == "10.02.2026"
    assert date_value("10.02.2026") == "10.02.2026"
    assert date_value("1P.02.2026") is None
    assert date_value("31.02.2026") is None
    assert date_value("10.02.26") is None


def test_removed_fields_are_not_restored_from_old_projects():
    removed = {"revision", "installation", "subcontractor"}
    project = Project(header={k:"old" for k in removed}, candidates=[Candidate(field=k,value="old") for k in removed])
    assert not removed.intersection(HEADER_FIELDS)
    assert project.header == {} and project.candidates == []


def test_cache_is_bound_to_pdf_bytes_and_never_reuses_document_id(tmp_path,monkeypatch):
    import rfi_desktop.page_cache as cache
    monkeypatch.setattr(cache,"user_data_path",lambda:tmp_path)
    page=PageRecord(number=2,method="ocr",text="Source",evidence=[Evidence("old",2,(1,2,3,4),"Original","ocr")])
    save_page("sha-old",page)
    reused=load_page("sha-old",2,"new-id")
    assert reused.text == "Source" and reused.evidence[0].document_id == "new-id"
    assert page.evidence[0].document_id == "old"
    assert load_page("sha-changed",2,"new-id") is None
    assert load_page("sha-old",1,"new-id") is None


def test_short_customer_date_remains_literal_until_century_is_confirmed():
    from rfi_desktop.rfi_rules import short_date_value
    assert short_date_value('13.10.25') == '13.10.25'
    assert short_date_value('131025') == '13.10.25'
    assert short_date_value('1З.10.25') is None
    assert short_date_value('31.02.25') is None
    project = Project(header={'inspection_date':'13.10.25'})
    assert any(issue.code == 'invalid_date' for issue in validate_project(project,final=True))


@pytest.mark.parametrize('form_page', [2, 5, 25, 100])
def test_qc_column_customer_date_and_comment_ownership(tmp_path,monkeypatch,form_page):
    import fitz
    from rfi_desktop.models import DocumentRecord
    from rfi_desktop.ocr import OCRResult, OCRWord
    import rfi_desktop.rfi_rules as rules
    source=tmp_path/"form.pdf"
    with fitz.open() as pdf:
        for _ in range(form_page):
            pdf.new_page(width=600,height=800)
        pdf.save(source)
    def e(text,x,y,w=90):
        return Evidence("doc",form_page,(x,y,x+w,y+10),text,"ocr")
    page=PageRecord(number=form_page,width=600,height=800,evidence=[
        e("Subcontractor's QC Inspector",100,400,140),e("Customer's representative",450,400,130),
        e("Name",20,500,40),e("QC PERSON",120,500),e("OTHER PERSON",300,500),
        e("Position",20,530,60),e("QC POSITION",120,530),e("OTHER POSITION",300,530),
        e("Date",20,700,40),e("01.01.2020",120,700),e("02.02.2021",300,700),
        e("Comments Комментарии",20,350,100),e("Исправить замечание",250,350,200),
        *[e(text,250,250+i*15,200) for i,text in enumerate(["Принять","Принять с комментариями","Отклонить","Приостановить","Отменить"])],
    ])
    class Engine:
        available=True
        def recognize(self,image,**kwargs):
            return OCRResult([OCRWord("2304.2026",(0,0,50,10),.9)])
    monkeypatch.setattr(rules,"selected_option",lambda *a,**kw:("Принять с комментариями",(240,265,247,272),.5))
    monkeypatch.setattr(rules,"semantic_option",lambda *a,**kw:("Принять с комментариями",(240,265,247,272),.5))
    doc=DocumentRecord(id="doc",path=str(source),pages=[PageRecord(number=1,width=600,height=800),page])
    proposals=rules.extract_rfi_fields(doc,Engine())
    values={c.field:c.value for c in proposals}
    assert values["inspector"]=="QC PERSON"
    assert values["inspector_position"]=="QC POSITION"
    assert values["inspection_date"]=="23.04.2026"
    date=next(c for c in proposals if c.field=="inspection_date")
    assert date.evidence[0].bbox[0] >= 445 and date.evidence[0].page==form_page
    assert values["inspection_status"]=="Принять с комментариями"
    assert values["comments"]=="Исправить замечание"

"""Different page counts, field layouts and table orders; no demo filenames."""
import fitz
from openpyxl import load_workbook
import pytest

from rfi_desktop.extraction import extract_document
from rfi_desktop.export import export_project
from rfi_desktop.field_parser import parse_explicit_fields
from rfi_desktop.form_parser import apply_page_sections
from rfi_desktop.models import Candidate, DocumentRecord, Evidence, MaterialRow, PageRecord, Project
from rfi_desktop.table_parser import spatial_rows


class NoOCR:
    available = False
    status = 'Native fixture needs no OCR'


def evidence(text, x, y, width=170, page=97):
    return Evidence('doc', page, (x, y, x+width, y+10), text, 'ocr')


def test_all_twelve_fields_inline_or_below_captions_on_late_page():
    values = {
        'rfi_number': ('Номер RFI', 'NEW-OTHER-RFI-12345'),
        'inspection_date': ('Дата проверки', '27.10.2026'),
        'inspector': ('Инспектор по качеству — ФИО', 'Иванов И. И.'),
        'inspector_position': ('Должность инспектора по качеству', 'Инженер по качеству'),
        'contractor': ('Подрядчик', 'Другая организация'),
        'section': ('Участок / система', 'T20 — T21'),
        'work_name': ('Наименование работ', 'Монтаж трубопровода'),
        'quality_plan': ('План качества', 'QC-PLN-98765'),
        'control_point': ('Точка контроля качества', 'W'),
        'inspection_location': ('Место проведения инспекции', 'Площадка'),
        'inspection_status': ('Статус проверки', 'Принять с комментариями'),
        'comments': ('Комментарии', 'Заменить крепление опоры'),
    }
    for below in (False, True):
        items = []
        for n, (field, (label, value)) in enumerate(values.items()):
            if below:
                items.extend([evidence(label, 20, 30+n*50, 240), evidence(value, 20, 45+n*50, 240)])
            else:
                items.append(evidence(label+': '+value, 20, 30+n*50, 550))
        page = PageRecord(number=97, width=700, height=900, evidence=items)
        candidates = parse_explicit_fields([page])
        assert {c.field:c.value for c in candidates} == {field:value for field, (_, value) in values.items()}
        assert all(c.needs_review and c.evidence[0].page == 97 for c in candidates)


def test_choices_printed_without_marks_are_not_selected():
    page = PageRecord(width=600, height=800, evidence=[
        evidence('Статус проверки: Accept / Reject / Hold', 20, 20, 400),
        evidence('Точка контроля качества: □ H □ W □ S □ R', 20, 60, 400),
        evidence('Точка контроля качества: H/W/S/R',20,80,400),
        evidence('Место проведения инспекции: Shop Site Laboratory', 20, 100, 500)])
    assert parse_explicit_fields([page]) == []


@pytest.mark.parametrize('count', [5, 25, 100])
def test_every_page_in_arbitrary_pdf_produces_rows_and_last_page_fields(tmp_path, count):
    path = tmp_path / f'unseen-package-{count}.pdf'
    with fitz.open() as pdf:
        for number in range(1, count+1):
            page = pdf.new_page(width=700, height=500)
            # Qty precedes name. Caption lies after more than five introductory lines.
            for y in range(20, 100, 10):
                page.insert_text((20, y), f'Attachment details, sheet {number}.', fontsize=8)
            xs, ys = [20, 80, 330, 390, 460, 560, 680], [120, 150, 185]
            for x in xs:
                page.draw_line((x, ys[0]), (x, ys[-1]))
            for y in ys:
                page.draw_line((xs[0], y), (xs[-1], y))
            data = [['Qty', 'Material name', 'Unit', 'DN', 'Section', 'Start coordinates'],
                    [str(number), 'Pipe PE100', 'm', '160', f'T{number}-T{number+1}', f'X={number}.25; Y=20.75']]
            for r, cells in enumerate(data):
                for c, text in enumerate(cells):
                    page.insert_text((xs[c]+3, ys[r]+20), text, fontsize=7)
            if number == count:
                page.insert_text((20, 250), 'RFI No.: NEW-OTHER-RFI-12345', fontsize=10)
                page.insert_text((20, 275), 'QC Inspector name: Ivanov I.I.', fontsize=10)
                page.insert_text((20, 300), 'Inspector position: Quality engineer', fontsize=10)
                page.insert_text((20, 325), 'Inspection date: 27.10.2026', fontsize=10)
        pdf.save(path)
    result = extract_document(path, ocr=NoOCR())
    assert len(result.document.pages) == count
    assert result.document.status == 'ready', result.warnings
    assert {r.source_page for r in result.rows} == set(range(1, count+1))
    assert len(result.rows) == count
    assert all(r.material == 'Pipe PE100' and r.unit == 'м' and r.diameter == '160' for r in result.rows)
    assert [r.quantity_detected for r in result.rows] == [str(n) for n in range(1, count+1)]
    assert result.rows[-1].section == f'T{count}-T{count+1}'
    assert result.rows[-1].coordinates_from == f'X={count}.25; Y=20.75'
    for field in ('rfi_number', 'inspector', 'inspector_position', 'inspection_date'):
        assert any(c.field == field and any(e.page == count for e in c.evidence) for c in result.candidates)


@pytest.mark.parametrize('captions', [
    ['Qty','Unit','Material name','DN','Section','End coordinates'],
    ['Кол.','Ед.','Материал','Диаметр','Участок','Координаты до']])
def test_ocr_table_with_reversed_column_order_and_explicit_dimensions(captions):
    data = [(captions[n], value, x) for n,(value,x) in enumerate([
        ('12.50',20),('m',80),('Pipe PE100',160),('315',330),('T3-T4',400),('X=30.25; Y=40.75',500)])]
    items = []
    for label, value, x in data:
        items.extend([evidence(label, x, 100, 55), evidence(value, x, 150, 70)])
    page = PageRecord(number=97, width=700, height=800, evidence=items)
    rows = spatial_rows(page, 'doc', 'random.pdf')
    assert len(rows) == 1
    row = rows[0]
    assert (row.material, row.quantity_detected, row.unit, row.diameter, row.section, row.coordinates_to) == (
        'Pipe PE100', '12.50', 'м', '315', 'T3-T4', 'X=30.25; Y=40.75')


def test_explicit_section_fills_rows_and_reaches_rfi_sheet(tmp_path):
    page = PageRecord(number=97, width=700, height=800,
                      evidence=[evidence('Участок: T20 — T21', 20, 20, 250)])
    row = MaterialRow(document_id='doc', source_page=97, material='Труба', quantity_detected='12', unit='м')
    document = DocumentRecord(id='doc', pages=[page])
    apply_page_sections(document, [row])
    assert row.section == 'T20 — T21'
    project = Project(rows=[row, MaterialRow(section='T22 — T23'), MaterialRow(section='T20 — T21')])
    book = load_workbook(export_project(project, tmp_path/'sections.xlsx'))
    try:
        values = dict(book['RFI'].values)
        assert values['Участок / система'] == 'T20 — T21; T22 — T23'
    finally:
        book.close()


def test_more_than_120_tiles_are_processed_without_silent_truncation():
    from types import SimpleNamespace
    from rfi_desktop.extraction import _ocr_page
    from rfi_desktop.ocr import OCRResult, OCRWord
    class Page:
        rect = fitz.Rect(0, 0, 11000, 20)
        def get_pixmap(self, *, clip, **kwargs):
            return SimpleNamespace(x=int(clip.x0), y=0, width=100, height=20, tobytes=lambda _:b'image')
    class Engine:
        calls = 0
        def recognize(self, data, **kwargs):
            self.calls += 1
            return OCRResult([OCRWord('marker', (1, 1, 40, 10), .99)])
    engine = Engine()
    found, warnings, failed = _ocr_page(Page(), engine, 'doc', 1, fitz.Matrix(1,1), None, None, 0, 1,
                                       dpi=72, tile_pixels=100, overlap_pixels=10)
    assert engine.calls > 120 and len(found) == engine.calls
    assert not failed and not warnings


def test_one_candidate_retains_every_page_where_its_number_occurs():
    from rfi_desktop.extraction import candidates_from_pages
    pages = [PageRecord(number=n, width=600, height=800,
                        evidence=[evidence('NEW-OTHER-RFI-12345', 20, 20, 300, page=n)]) for n in (1, 25, 100)]
    candidates = candidates_from_pages(pages)
    assert len(candidates) == 1
    assert {e.page for e in candidates[0].evidence} == {1,25,100}


def test_scan_ocr_is_called_on_all_100_pages(tmp_path, monkeypatch):
    import rfi_desktop.extraction as extraction
    from rfi_desktop.ocr import OCRResult, OCRWord
    monkeypatch.setattr(extraction, 'save_page', lambda *a:None)
    source = tmp_path/'hundred-scanned-sheets.pdf'
    with fitz.open() as pdf:
        for _ in range(100):
            pdf.new_page(width=200, height=200)
        pdf.save(source)
    class Engine:
        available = True
        calls = 0
        def recognize(self, data, **kwargs):
            self.calls += 1
            title = 'Исполнительная схема сварных стыков'
            return OCRResult([OCRWord(title, (30,5,450,25), .99),
                              OCRWord(f'Участок: T{self.calls}-T{self.calls+1}', (30,30,420,60), .99),
                              OCRWord('Material name', (30,100,270,130), .99),
                              OCRWord('Unit', (345,100,380,130), .99),
                              OCRWord('Quantity', (410,100,480,130), .99),
                              OCRWord('Pipe DN160', (30,150,270,180), .99),
                              OCRWord('m', (345,150,380,180), .99),
                              OCRWord('12.5', (410,150,480,180), .99)])
    engine = Engine()
    result = extract_document(source, ocr=engine, force_ocr=True)
    assert engine.calls == 100
    assert len(result.document.pages) == 100
    sections = [c for c in result.candidates if c.field == 'section']
    assert len([c for c in sections if ';' not in c.value]) == 100
    assert any(len(c.value.split('; ')) == 100 for c in sections)
    assert {e.page for c in sections for e in c.evidence} == set(range(1,101))
    assert len(result.rows) == 100
    assert all(row.quantity_detected == '12.5' and row.unit == 'м' for row in result.rows)


def test_multiple_explicit_sections_and_xy_points_are_linked_to_their_own_rows():
    items = []
    for n in range(1,5):
        x = 60 if n%2 else 360
        y = 80 if n<=2 else 300
        items.extend([evidence(f'T{n}', x, y, 20, page=97),
                      evidence(f'X={n}00.25', x-20, y+14, 80, page=97),
                      evidence(f'Y={n}00.75', x-20, y+26, 80, page=97)])
    page = PageRecord(number=97, width=700, height=800,
                      text='Участки от T2 до T1; от T3 до T4', evidence=items)
    rows = [MaterialRow(document_id='doc', source_page=97, section='T2 — T1'),
            MaterialRow(document_id='doc', source_page=97, section='T3 — T4'),
            MaterialRow(document_id='doc', source_page=97)]
    apply_page_sections(DocumentRecord(id='doc', pages=[page]), rows)
    assert rows[0].coordinates_from == 'X=200.25; Y=200.75'
    assert rows[0].coordinates_to == 'X=100.25; Y=100.75'
    assert rows[1].coordinates_from == 'X=300.25; Y=300.75'
    assert rows[1].coordinates_to == 'X=400.25; Y=400.75'
    assert not rows[2].coordinates_from  # Ambiguous ownership must not be guessed.


def test_bilingual_caption_is_not_used_as_a_work_name():
    page = PageRecord(number=97, width=600, height=800, evidence=[
        evidence('Description of inspection / test', 20, 100, 180),
        evidence('Описание инспекции испытания', 20, 112, 180)])
    assert not parse_explicit_fields([page])


def test_explicit_coordinate_pairs_in_range_description_fill_work_rows():
    source = evidence('На участке T5-T4 в координатах: 13А+92.30/10Б+89.76;13А+92.30/11Б+03.20', 20, 100, 500)
    page = PageRecord(number=97, width=700, height=800, evidence=[source])
    row = MaterialRow(document_id='doc', source_page=97)
    apply_page_sections(DocumentRecord(id='doc', pages=[page]), [row])
    assert row.section == 'T5 — T4'
    assert row.coordinates_from == '13А+92.30/10Б+89.76'
    assert row.coordinates_to == '13А+92.30/11Б+03.20'
    assert source in row.evidence


def test_quantified_list_does_not_treat_dimensions_as_a_quantity():
    from rfi_desktop.table_parser import quantified_lines
    items = [evidence('Тройник сварной ПЭ 100 SDR11', 20, 20, 220),
             evidence('D400×160×400,1 pcs', 20, 34, 160),
             evidence('Футляр:D630x8mm,L=11.04m', 20, 60, 240),
             evidence('Опорно-направляющее кольцо ОНК-400, 10 pcs', 20, 85, 300)]
    page = PageRecord(number=97, width=700, height=800, evidence=items)
    rows = quantified_lines(page, 'doc')
    assert [(r.quantity_detected,r.unit) for r in rows] == [('1','шт'),('11.04','м'),('10','шт')]
    assert rows[0].diameter == '400' and rows[1].diameter == '630'


def test_arbitrary_point_labels_and_explicit_section_caption():
    from rfi_desktop.form_parser import parse_coordinate_points
    items = [evidence('Монтаж на участке F03-F02',20,20,300)]
    for label,x in [('F02',100),('F03',400)]:
        items.extend([evidence(label,x,100,30),evidence('22А+99.70',x-20,114,80),
                      evidence('17Б+87.30',x-20,126,80)])
    page = PageRecord(number=97,width=700,height=800,text='Монтаж на участке F03-F02',evidence=items)
    assert {p.label for p in parse_coordinate_points(page)} == {'F02','F03'}
    assert any(c.field=='section' and c.value=='F03 — F02' for c in parse_explicit_fields([page]))
    row = MaterialRow(document_id='doc',source_page=97)
    apply_page_sections(DocumentRecord(id='doc',pages=[page]),[row])
    assert row.section=='F03 — F02' and row.coordinates_from and row.coordinates_to


def test_accepted_header_updates_page_defaults_but_keeps_individual_work_names():
    page = PageRecord(number=97,width=700,height=800,evidence=[evidence('Наименование работ: Монтаж трубы',20,20,400)])
    rows = [MaterialRow(document_id='doc',source_page=97),
            MaterialRow(document_id='doc',source_page=97,work_name='Монтаж опоры')]
    apply_page_sections(DocumentRecord(id='doc',pages=[page]),rows)
    project = Project(rows=rows)
    assert rows[0].work_name == 'Монтаж трубы'
    assert not project.sync_work_names()
    assert rows[0].work_name == 'Монтаж трубы'
    project.header['work_name'] = 'Монтаж трубопровода'
    project.sync_work_names()
    assert [row.work_name for row in rows] == ['Монтаж трубопровода','Монтаж опоры']


def test_numeric_section_is_extracted_from_description_not_installation():
    page = PageRecord(number=97,width=700,height=800,evidence=[
        evidence('Подземные сети водоснабжения. Участок 11. Магистральные сети',20,20,600)])
    assert [(c.field,c.value) for c in parse_explicit_fields([page])] == [('section','11')]
    row = MaterialRow(document_id='doc',source_page=97)
    apply_page_sections(DocumentRecord(id='doc',pages=[page]),[row])
    assert row.section == '11'

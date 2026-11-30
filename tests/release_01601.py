"""Windows regression checks against the modules inside the delivered EXE."""
import os
os.environ['RFI_TEST_VERSION'] = '01601'
from pathlib import Path
exec(Path('tests/release_document_removal.py').read_text(encoding='utf-8').split("with TemporaryDirectory(dir='output/qa') as folder:")[0])
from rfi_desktop import extraction as ex, __version__
from rfi_desktop.models import PageRecord
from PySide6.QtCore import QPoint, QPointF
from PySide6.QtGui import QWheelEvent, QIcon
assert __version__ == '0.16.01'

def evidence_page(lines):
    evidence = [Evidence('doc', 2, box, text, 'ocr') for text, box in lines]
    return PageRecord(number=2, width=800, height=600, method='ocr', kind='diagram',
                      text='\n'.join(item.text for item in evidence), evidence=evidence)

page = evidence_page([
    ('Монтажная схема', (20,20,250,35)),
    ('на участке VP-408 - VP-407', (30,60,350,80)),
    ('Условные обозначения', (20,100,300,115)),
    ('Труба 400x36.3', (20,125,300,140)),
    ('Футляр 630x8.0', (20,150,300,165)),
    ('К предъявлению:', (500,200,720,215)),
    ('Труба - 20,00 м', (500,220,720,235)),
    ('Труба - 27,85 м', (500,240,720,255)),
    ('Футляр - 45,50 м', (500,260,720,275)),
])
quantities = ex._presented_materials(page)
assert quantities and '47,85 м' in quantities[0] and '45,50 м' in quantities[0], quantities
assert '400' in quantities[0] and '630' in quantities[0], quantities
pairs = ex._drawing_section_pairs([page], {('VP-407','VP-408')}, True)
assert ('VP-407','VP-408') in pairs, pairs
assert not ex._drawing_section_pairs([page], {('VP-407','VP-408'),('VP-408','VP-407')}, True)
assert ex._section_key('УП1') == ex._section_key('UP1') == ex._section_key('УP1')
registry, _ = ex._section_registry([Candidate('rd_code','GCC-DLM-DDD-12600-04-3306-NVK'), Candidate('network','OD')])
assert registry, 'Actual shared section reference is not available'

with TemporaryDirectory(dir='output/qa') as folder:
    path = (Path(folder)/'drawing.pdf').resolve()
    with fitz.open() as pdf:
        pdf.new_page()
        pdf.new_page()
        pdf.save(path)
    doc = DocumentRecord(id='doc', path=str(path), name=path.name, status='ready', page_count=2, discipline_profile='networks')
    source = Evidence('doc', 2, (50,50,200,80), 'VP-407', 'ocr')
    candidates = [Candidate('section_from','VP-407',[source]), Candidate('section_to','VP-408',[source]),
        Candidate('rfi_volume',quantities[0],[source]), Candidate('control_point','W',[source]),
        Candidate('inspection_location','Склад',[source])]
    header = {'rfi_number':'GCC-CC7-PEL-ADD3-WS-RFI-134893', 'rd_code':'GCC-DLM-DDD-12600-04-3306-NVK',
        'section_from':'VP-407','section_to':'VP-408','rfi_volume':quantities[0],
        'section_from__2':'VP-409','section_to__2':'VP-410','rfi_volume__2':'Отвод — 2 шт',
        'inspection_status':'Принять','inspection_location':'Склад','control_point':'W'}
    state = DocumentState(header=header,candidates=candidates,supplied_fields_initialized=True,material_fields_version=ui.MATERIAL_FIELDS_VERSION)
    w = ui.MainWindow(Project(documents=[doc],document_states={'doc':state}))
    w.resize(1400,900);w.show();w._show_document('doc',1);app.processEvents()
    try:
        layout = dict(ui.header_layout(w.project))
        assert 'control_point' not in layout and 'inspection_location' not in layout, layout
        assert not any(c.field in ('control_point','inspection_location') for c in w.project.candidates)
        titles, values, unmapped = w._nv_payload()
        assert not unmapped,unmapped
        assert not any(t in ('Координаты от','Координаты до','Координаты от и до') for t in titles)
        assert 'Объёмы по RFI' in titles
        for title, expected in ui._NETWORK_CLIPBOARD_FLAGS.items():
            assert values[titles.index(title)] == expected, (title, values[titles.index(title)])
        rows = list(ui._nv_section_rows(titles,values))
        assert len(rows)==2,rows
        assert rows[0][titles.index('Объёмы по RFI')]==quantities[0]
        assert rows[1][titles.index('Объёмы по RFI')]=='Отвод — 2 шт'
        assert w.copy_nvk_buffer()
        copied=app.clipboard().text().splitlines()
        assert len(copied)==2 and all(len(row.split('\t'))==len(titles) for row in copied)
        row = next(i for i,c in enumerate(w.project.candidates) if c.field=='section_from')
        w.candidates_table.selectRow(row);app.processEvents()
        assert w.viewer.page_number==2
        w.viewer.set_page(1);app.processEvents()
        header_row=next(i for i in range(w.header_table.rowCount()) if w.header_table.item(i,0).text()=='Участок от')
        w.header_table.selectRow(header_row)
        w.header_table.cellClicked.emit(header_row,0);app.processEvents()
        assert w.viewer.page_number==1, 'Selecting a requisite navigated away'
        w.viewer._zoom=1.;w.viewer._fit=False;w.viewer.render_page()
        position=QPointF(w.viewer.viewport().rect().center())
        for _ in range(2):
            event=QWheelEvent(position,position,QPoint(0,0),QPoint(0,120),Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,Qt.ScrollPhase.ScrollUpdate,False)
            w.viewer.wheelEvent(event)
        QTest.qWait(120);app.processEvents()
        assert abs(w.viewer._zoom-1.5)<.01,w.viewer._zoom
        # The source artwork remains the same icon after all delayed callbacks.
        expected=QIcon('assets/app_icon.ico')
        assert w.windowIcon().pixmap(32,32).toImage()==expected.pixmap(32,32).toImage()
        doc.discipline_profile='civil'
        civil_layout=dict(ui.header_layout(w.project))
        assert 'control_point' in civil_layout and 'inspection_location' in civil_layout
    finally:
        app.clipboard().clear();w._dirty=False;w.viewer.close_document();w.close();app.processEvents()
assert not errors,errors
print('PASS 0.16.01: material totals, Excel direction and ambiguity, real reference, network/civil flags, section buffer rows, navigation, zoom and icon')

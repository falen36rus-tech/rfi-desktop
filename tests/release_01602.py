"""Regression checks for retained drawings, factual volumes and source lookup."""
import os
os.environ['RFI_TEST_VERSION']='01602'
from pathlib import Path
exec(Path('tests/release_document_removal.py').read_text(encoding='utf-8').split("with TemporaryDirectory(dir='output/qa') as folder:")[0])
from rfi_desktop import extraction as ex, page_routing as routing
from rfi_desktop.models import PageRecord
from dataclasses import replace

for prior in ('incoming_control','certificate','welding_log'):
    blank=PageRecord()
    assert not routing.classify_page(blank,prior).excluded
    text='Продольный профиль FW\nФактическая длина, м\nОбозначение трубы\nНомер колодца, точки, угла поворота'
    assert routing.classify_page(PageRecord(text=text),prior).kind=='diagram'
assert routing.classify_page(PageRecord(text='АКТ ВК\nТаблица результатов входного контроля')).excluded
assert routing.classify_page(PageRecord(text='Сертификат качества\nТруба стальная')).excluded
assert routing.classify_page(PageRecord(text='Список приложений\nПродольный профиль')).kind!='diagram'

with TemporaryDirectory(dir='output/qa') as folder:
    path=(Path(folder)/'profile.pdf').resolve()
    with fitz.open() as pdf:
        p=pdf.new_page(width=800,height=600)
        for x in (220,300,600,700):p.draw_line((x,420),(x,460),width=1)
        p.draw_line((20,426),(700,426),width=1)
        p.draw_line((20,449),(700,449),width=1)
        pdf.new_page(width=800,height=600)
        pdf.save(path)
    entries=[('Продольный профиль FW',(20,10,250,22)),('Условные обозначения',(20,25,200,37)),
        ('A',(15,50,25,62)),('–Трyбо$400x36.3',(35,50,210,62)),
        ('B',(15,75,25,87)),('Футляр 630x8.0',(35,75,210,87)),
        ('Фактическая длина, м',(20,300,180,312)),
        ('1.20',(275,300,295,312)),('11.04',(573,300,595,312)),('1.20',(675,300,695,312)),
        ('Обозначение трубы',(20,430,180,445)),('A',(250,432,260,443)),
        ('Б',(450,432,460,443)),('А',(650,432,660,443)),
        ('Номер колодца, точки, угла поворота',(20,490,180,510)),
        ('MH-001',(215,490,225,560)),('MH-002',(695,490,705,560)),
        ('99.99',(400,275,430,287))]
    evidence=[Evidence('doc',1,bbox,text,'ocr') for text,bbox in entries]
    page=PageRecord(number=1,width=800,height=600,kind='diagram',method='ocr',
                    text='\n'.join(e.text for e in evidence),evidence=evidence)
    token=ex._profile_source_path.set(str(path))
    try:
        value=ex._presented_materials(page)
        assert value and value[0]=='Труба Ø400×36,3 — 13,44 м; Футляр Ø630×8,0 — 11,04 м',value
        assert any(e.text=='Фактическая длина, м' for e in value[1])
        # Printed quantity may cover a narrower presented portion of the profile.
        explicit=[Evidence('doc',1,(550,100,740,112),'К предъявлению:','ocr'),
                  Evidence('doc',1,(550,118,740,130),'Длина трубы - 5,00 м','ocr')]
        limited=replace(page,evidence=evidence+explicit)
        assert '5,00 м' in ex._presented_materials(limited)[0]
        unread=replace(page,evidence=[e for e in evidence if e.text!='Б'])
        assert ex._presented_materials(unread) is None
    finally:ex._profile_source_path.reset(token)
    source=Evidence('doc',2,(50,50,180,75),'Fu Chong','ocr')
    doc=DocumentRecord(id='doc',path=str(path),name=path.name,status='ready',page_count=2,discipline_profile='networks')
    state=DocumentState(header={'inspector':'Fu Chong'},candidates=[Candidate('inspector','Fu Chong',[source],selected=True)],
        supplied_fields_initialized=True,material_fields_version=ui.MATERIAL_FIELDS_VERSION)
    w=ui.MainWindow(Project(documents=[doc],document_states={'doc':state}))
    w.resize(1300,850);w.show();w._show_document('doc',1);app.processEvents()
    try:
        row=next(i for i in range(w.header_table.rowCount()) if w.header_table.item(i,0).data(Qt.ItemDataRole.UserRole)=='inspector')
        pos=w.header_table.visualItemRect(w.header_table.item(row,0)).center()
        QTest.mouseClick(w.header_table.viewport(),Qt.MouseButton.LeftButton,pos=pos)
        app.processEvents();assert w.viewer.page_number==1
        QTest.mouseDClick(w.header_table.viewport(),Qt.MouseButton.LeftButton,pos=pos)
        app.processEvents();assert w.viewer.page_number==2
        w.viewer.set_page(1)
        w.project.header['inspector']='Edited value';w._refresh_document_fields();app.processEvents()
        row=next(i for i in range(w.header_table.rowCount()) if w.header_table.item(i,0).data(Qt.ItemDataRole.UserRole)=='inspector')
        w.header_table.cellDoubleClicked.emit(row,0);app.processEvents()
        assert w.viewer.page_number==1,'Unrelated candidate shown as a manual value source'
    finally:
        w._dirty=False;w.viewer.close_document();w.close();app.processEvents()
assert not errors,errors
print('PASS: exclusion recovery, negative document types, factual pipe total including casing, separate casing length, legend variants, printed scope, unread marker refusal and actual double-click source navigation')

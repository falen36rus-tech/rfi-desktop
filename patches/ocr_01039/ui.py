# NVK buffer and document-local register lookup. No model or Excel export.
import zipfile as _nv_zip
import xml.etree.ElementTree as _nv_xml
import unicodedata as _nv_unicode
import html as _nv_html
import csv as _nv_csv
import io as _nv_io
import json, sys, os
from PySide6.QtCore import QMimeData, QPoint
from PySide6.QtWidgets import QToolBar, QInputDialog, QTabBar

_NV_NS={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
def _nv_rows(path,sheet=None,limit=None):
    """Read values only. Clear completed rows to keep the large register bounded."""
    with _nv_zip.ZipFile(path) as z:
        strings=[]
        if 'xl/sharedStrings.xml' in z.namelist():
            with z.open('xl/sharedStrings.xml') as stream:
                for _,e in _nv_xml.iterparse(stream,events=('end',)):
                    if e.tag.endswith('}si'):
                        strings.append(''.join(t.text or '' for t in e.iter() if t.tag.endswith('}t')));e.clear()
        book=_nv_xml.fromstring(z.read('xl/workbook.xml'))
        sheets=book.find('s:sheets',_NV_NS)
        chosen=next((s for s in sheets if sheet is None or s.get('name','').casefold()==sheet.casefold()),None)
        if chosen is None:raise ValueError('В справочнике отсутствует лист «all»')
        rid=chosen.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
        rels=_nv_xml.fromstring(z.read('xl/_rels/workbook.xml.rels'))
        target=next(r.get('Target') for r in rels if r.get('Id')==rid)
        target=target.lstrip('/') if target.startswith('/') else 'xl/'+target
        with z.open(target) as stream:
            count=0
            for _,e in _nv_xml.iterparse(stream,events=('end',)):
                if not e.tag.endswith('}row'):continue
                row={}
                for cell in e:
                    ref=re.sub(r'\d','',cell.get('r',''))
                    v=cell.find('s:v',_NV_NS);value=v.text if v is not None else ''
                    if cell.get('t')=='s':value=strings[int(value)] if value else ''
                    elif cell.get('t')=='inlineStr':value=''.join(t.text or '' for t in cell.iter() if t.tag.endswith('}t'))
                    row[ref]=value or ''
                yield row
                e.clear();count+=1
                if limit and count>=limit:return

def _nv_rfi(value):
    return re.sub(r'\s+','',str(value).upper()).replace('—','-').replace('–','-')

def _nv_section(value):
    # Only typographical equivalence; never fuzzy-merge different area numbers.
    value=_nv_unicode.normalize('NFKC',str(value)).casefold().replace('ё','е')
    value=re.sub(r'[‐‑–—−]','-',value)
    return re.sub(r'\s+','',value)

def _nv_prepare_sections(project):
    seen={};kept=[]
    section_fields={}
    used={k for k in project.header if k=='section' or k.startswith('section__')}
    for c in project.candidates:
        if c.field!='section' and not c.field.startswith('section__'):
            kept.append(c);continue
        normalized=_nv_section(c.value)
        if not normalized:continue
        if normalized in seen:
            original=seen[normalized]
            for e in c.evidence:
                if e not in original.evidence:original.evidence.append(e)
            if c.selected:original.selected=True
            continue
        # An already assigned field is stable. Different section values get own fields.
        field=c.field
        if field in section_fields and section_fields[field]!=normalized:
            n=2
            while 'section__'+str(n) in used:n+=1
            field='section__'+str(n)
        used.add(field);section_fields[field]=normalized;c.field=field
        seen[normalized]=c;kept.append(c)
    project.candidates=kept

_nv_old_layout=header_layout
def header_layout(project):
    _nv_prepare_sections(project)
    result=_nv_old_layout(project)
    extra=sorted({c.field for c in project.candidates if c.field.startswith('section__')}|{k for k in project.header if k.startswith('section__')},key=lambda k:int(k.split('__')[1]))
    result=[(k,v) for k,v in result if not k.startswith('section__')]
    pos=next((i+1 for i,(k,_) in enumerate(result) if k=='section'),len(result))
    result[pos:pos]=[(k,'Участок / система '+k.split('__')[1]) for k in extra]
    return [(key,('Участок / система '+key.split('__')[1]) if key.startswith('section__') else label) for key,label in result]

_nv_init_previous=MainWindow.__init__
def _nv_init(self,*args,**kwargs):
    self._nv_index={};self._nv_index_error='';self._nv_index_ready=False;self._nv_generation=0
    self._nv_config_path=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'RFI Desktop'/'nvk_settings.json'
    try:self._nv_config=json.loads(self._nv_config_path.read_text(encoding='utf-8'))
    except (OSError,ValueError):self._nv_config={}
    _nv_init_previous(self,*args,**kwargs)
    self.export_action.setVisible(False);self.export_action.setShortcut(QKeySequence())
    for toolbar in self.findChildren(QToolBar):toolbar.removeAction(self.export_action)
    self._nv_copy_button=QPushButton('Копировать в буфер',self)
    self._nv_copy_button.clicked.connect(lambda:self.copy_nvk_buffer())
    self.tabs.tabBar().setTabButton(0,QTabBar.ButtonPosition.RightSide,self._nv_copy_button)
    toolbar=self.findChildren(QToolBar)[0]
    self._nv_files_action=QAction('Справочник и шаблон NVK',self)
    self._nv_files_action.triggered.connect(lambda:self._nv_files_menu())
    toolbar.addAction(self._nv_files_action)
    self._nv_start_index()
MainWindow.__init__=_nv_init

def _nv_data_path(self,key):
    configured=self._nv_config.get(key)
    if configured:return Path(configured)
    base=Path(sys.executable).parent if getattr(sys,'frozen',False) else Path.cwd()/'release_01039/RFI_Desktop'
    return base/'reference'/('RFI_Register.xlsx' if key=='register' else 'NVK_Buffer.xlsx')
MainWindow._nv_data_path=_nv_data_path

def _nv_files_menu(self):
    menu=QMenu(self)
    for key,label in [('register','Выбрать справочник RFI…'),('template','Выбрать шаблон буфера…')]:
        action=menu.addAction(label)
        action.triggered.connect(lambda checked=False,k=key:self._nv_choose_file(k))
    menu.exec(self._nv_files_action.associatedObjects()[0].mapToGlobal(QPoint(10,40)))
MainWindow._nv_files_menu=_nv_files_menu

def _nv_choose_file(self,key):
    path,_=QFileDialog.getOpenFileName(self,'Выберите Excel-файл',str(self._nv_data_path(key)), 'Excel (*.xlsx)')
    if not path:return
    try:
        rows=list(_nv_rows(path,'all' if key=='register' else None,limit=2))
        if key=='register' and (not rows or not rows[0].get('AI','').strip()):raise ValueError('В AI первой строки листа all должен быть заголовок')
        if key=='template' and len(rows)<2:raise ValueError('В шаблоне нужны две строки заголовков')
    except Exception as error:self._show_problem(str(error));return
    self._nv_config[key]=path;self._nv_config_path.parent.mkdir(parents=True,exist_ok=True)
    self._nv_config_path.write_text(json.dumps(self._nv_config,ensure_ascii=False),encoding='utf-8')
    if key=='register':self._nv_start_index()
MainWindow._nv_choose_file=_nv_choose_file

def _nv_start_index(self):
    self._nv_generation+=1;generation=self._nv_generation
    self._nv_index_ready=False;self._nv_index={};self._nv_index_error=''
    path=self._nv_data_path('register')
    def run():
        index={};error=''
        try:
            stat=path.stat();signature=[str(path.resolve()),stat.st_size,stat.st_mtime_ns,'brigade-column-AI-v1']
            cache=self._nv_config_path.with_name('rfi_register_index.json')
            try:
                saved=json.loads(cache.read_text(encoding='utf-8'))
                if saved.get('signature')==signature:
                    if generation==self._nv_generation:
                        self._nv_index=saved['index'];self._nv_index_error='';self._nv_index_ready=True
                    return
            except (OSError,ValueError,KeyError):pass
            rows=iter(_nv_rows(path,'all'));head=next(rows,{})
            if not head.get('AI','').strip():raise ValueError('В столбце AI отсутствует заголовок')
            for row in rows:
                number=_nv_rfi(row.get('B',''));brigade=row.get('AI','').strip()
                if number:
                    values=index.setdefault(number,[])
                    if brigade and brigade not in values:values.append(brigade)
            try:
                cache.parent.mkdir(parents=True,exist_ok=True)
                # Cache is optional; a concurrent launch must not affect the index.
                temporary=cache.with_name('rfi_register_index.'+str(os.getpid())+'.tmp')
                temporary.write_text(json.dumps({'signature':signature,'index':index},ensure_ascii=False),encoding='utf-8')
                temporary.replace(cache)
            except OSError:pass
        except Exception as exc:error=str(exc)
        # Background thread writes data only; all Qt calls remain on the GUI thread.
        if generation==self._nv_generation:
            self._nv_index=index;self._nv_index_error=error;self._nv_index_ready=True
    threading.Thread(target=run,daemon=True).start()
MainWindow._nv_start_index=_nv_start_index

def _nv_lookup(self,document_id,number,attempt=0):
    if document_id not in self.project.document_states:return
    scoped=workspace.view(self.project,document_id)
    if scoped.header.get('rfi_number')!=number:return
    active=self.project.active_document_id==document_id
    scoped.header.pop('brigade',None);workspace.put(self.project,document_id,scoped)
    if not self._nv_index_ready:
        if active:self.statusBar().showMessage('Поиск бригады: читается справочник RFI…')
        QTimer.singleShot(250,lambda:self._nv_lookup(document_id,number,attempt+1));return
    values=self._nv_index.get(_nv_rfi(number),[])
    if self._nv_index_error:message='Бригада не заполнена: '+self._nv_index_error
    elif len(values)==1:
        scoped.header['brigade']=values[0];message='Бригада из справочника: '+values[0]
    elif len(values)>1:
        if not active:
            QTimer.singleShot(500,lambda:self._nv_lookup(document_id,number,attempt+1));return
        chosen,ok=QInputDialog.getItem(self,'Бригада по RFI','В справочнике несколько бригад. Выберите:',values,0,False)
        if ok:scoped.header['brigade']=chosen
        message='Бригада выбрана' if ok else 'Бригада не выбрана: в справочнике несколько значений'
    elif _nv_rfi(number) in self._nv_index:message='RFI найден, но бригада в столбце AI не указана: '+number
    else:message='Номер RFI не найден в справочнике: '+number
    workspace.put(self.project,document_id,scoped)
    if active:
        self._loading=True
        try:self._populate_header()
        finally:self._loading=False
        self.statusBar().showMessage(message,15000)
    self._mark_dirty()
MainWindow._nv_lookup=_nv_lookup

_nv_accept_previous=MainWindow.accept_candidate
def _nv_accept(self):
    index=self.candidates_table.currentRow()
    field=self.project.candidates[index].field if 0<=index<len(self.project.candidates) else ''
    _nv_accept_previous(self)
    if field=='rfi_number':self._nv_lookup(self.project.active_document_id,self.project.header.get('rfi_number',''))
MainWindow.accept_candidate=_nv_accept

_nv_header_previous=MainWindow._header_changed
def _nv_header_changed(self,item):
    lookup=not self._loading and item.column()==1 and self.header_table.item(item.row(),0).data(Qt.ItemDataRole.UserRole)=='rfi_number'
    _nv_header_previous(self,item)
    if lookup:self._nv_lookup(self.project.active_document_id,self.project.header.get('rfi_number',''))
MainWindow._header_changed=_nv_header_changed

def _nv_payload(self):
    rows=list(_nv_rows(self._nv_data_path('template'),limit=2))
    if len(rows)<2:raise ValueError('В шаблоне отсутствует строка «в программе»')
    layout=header_layout(self.project);labels={_nv_section(label):key for key,label in layout}
    labels.update({_nv_section('RFI'):'rfi_number',_nv_section('Инспектор по качеству — ФИО'):'inspector'})
    def colnum(col):
        result=0
        for char in col:result=result*26+ord(char)-64
        return result
    columns=sorted(set(rows[0])|set(rows[1]),key=colnum)
    fields=[];titles=[];unmapped=[]
    for col in columns:
        if col=='A':continue
        label=rows[1].get(col,'').strip()
        if not label and not rows[0].get(col,'').strip():continue
        key=labels.get(_nv_section(label))
        fields.append(key);titles.append(rows[0].get(col,'') or label)
        if key is None:unmapped.append(label or col)
    for key,label in layout:
        if key not in fields:fields.append(key);titles.append(label)
    values=[str(self.project.header.get(key,'') or '') if key else '' for key in fields]
    return titles,values,unmapped
MainWindow._nv_payload=_nv_payload

def _nv_copy(self):
    if not self._doc():self.statusBar().showMessage('Сначала выберите обработанный документ',5000);return False
    try:titles,values,unmapped=self._nv_payload()
    except Exception as error:self._show_problem('Не удалось прочитать шаблон буфера: '+str(error));return False
    if unmapped:
        self._show_problem('Неизвестные реквизиты в строке 2 шаблона: '+', '.join(unmapped)+'. Укажите названия из формы программы.');return False
    stream=_nv_io.StringIO();_nv_csv.writer(stream,delimiter='\t',lineterminator='\r\n').writerow(values)
    mime=QMimeData();mime.setText(stream.getvalue().rstrip('\r\n'))
    mime.setHtml('<html><body><table><tr>'+''.join('<td style="mso-number-format:\'\\@\'">'+_nv_html.escape(v).replace('\n','<br>')+'</td>' for v in values)+'</tr></table></body></html>')
    QApplication.clipboard().setMimeData(mime)
    self.statusBar().showMessage('Скопированы реквизиты выбранного RFI: '+str(len(values))+' полей',8000);return True
MainWindow.copy_nvk_buffer=_nv_copy

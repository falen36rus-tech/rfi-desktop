from PySide6.QtCore import QObject,QThread,Signal,Slot,Qt
from PySide6.QtWidgets import QMenu

class _ManualPageWorker(QObject):
    progress=Signal(int,int,str)
    completed=Signal(object)
    failed=Signal(str)
    def __init__(self,path,document_id,page_number,cancel_event):
        super().__init__();self.path=path;self.document_id=document_id;self.number=page_number;self.cancel_event=cancel_event
    @Slot()
    def run(self):
        from .page_routing import _manual_page_scope
        import tempfile
        previous=getattr(_manual_page_scope,'enabled',False)
        try:
            from .extraction import extract_document
            _manual_page_scope.enabled=True
            with tempfile.TemporaryDirectory(prefix='rfi-page-') as folder:
                single=Path(folder)/'selected_page.pdf'
                with fitz.open(self.path) as source,fitz.open() as selected:
                    selected.insert_pdf(source,from_page=self.number-1,to_page=self.number-1);selected.save(single)
                def report(done,total,message):
                    if message.startswith('Обработана страница'):stage='распознавание завершено'
                    elif message.startswith('Страница 1:'):stage=message.split(':',1)[1].strip()
                    else:stage=message
                    self.progress.emit(done,total,f'Лист {self.number}: '+stage)
                result=extract_document(single,document_id=self.document_id,force_ocr=True,cancel_event=self.cancel_event,
                    progress=report)
                for page in result.document.pages:page.number=self.number;page.skip_reason=''
                for candidate in result.candidates:
                    for evidence in candidate.evidence:evidence.document_id=self.document_id;evidence.page=self.number
                for row in result.rows:
                    row.document_id=self.document_id;row.source_page=self.number
                    for evidence in row.evidence:evidence.document_id=self.document_id;evidence.page=self.number
                self.completed.emit(result)
        except Exception as error:self.failed.emit(str(error))
        finally:_manual_page_scope.enabled=previous

_manual_original_init=MainWindow.__init__
def _manual_init(self,*args,**kwargs):
    _manual_original_init(self,*args,**kwargs)
    self.documents_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    self.documents_tree.customContextMenuRequested.connect(self._manual_page_menu)
MainWindow.__init__=_manual_init

def _manual_page_menu(self,position):
    item=self.documents_tree.itemAt(position)
    if item is None or item.parent() is None:return
    data=item.data(0,Qt.ItemDataRole.UserRole)
    if not data:return
    self.documents_tree.setCurrentItem(item)
    menu=QMenu(self);action=menu.addAction('Сканировать лист')
    action.setEnabled(self._thread is None)
    if menu.exec(self.documents_tree.viewport().mapToGlobal(position))==action:self.scan_page(data[0],data[1])
MainWindow._manual_page_menu=_manual_page_menu

def _manual_scan_page(self,document_id,page_number):
    if self._thread is not None:return False
    doc=self._doc(document_id)
    if not doc:return False
    from .validation import local_source_path
    try:
        path=local_source_path(doc.path)
        with fitz.open(path) as pdf:
            if not 1<=page_number<=len(pdf):raise ValueError('Страница не найдена')
    except Exception as error:self._show_problem(str(error));return False
    self._manual_scan_target=(document_id,page_number,doc.status)
    self._cancel_event=threading.Event();self._pending_paths=[doc.path];self._reprocess_document_id=None
    self._thread=QThread(self);self._worker=_ManualPageWorker(str(path),doc.id,page_number,self._cancel_event)
    self._worker.moveToThread(self._thread);self._thread.started.connect(self._worker.run)
    self._worker.progress.connect(self._extraction_progress)
    self._worker.completed.connect(self._manual_page_done);self._worker.failed.connect(self._manual_page_failed)
    self._worker.completed.connect(self._thread.quit);self._worker.failed.connect(self._thread.quit)
    self._worker.completed.connect(self._worker.deleteLater);self._worker.failed.connect(self._worker.deleteLater)
    self._thread.finished.connect(self._thread_finished);self._thread.finished.connect(self._thread.deleteLater)
    doc.status='processing';self._set_busy(True);self._refresh_document_tree();self._thread.start();return True
MainWindow.scan_page=_manual_scan_page

def _manual_page_failed(self,message):
    doc_id,number,old_status=self._manual_scan_target;doc=self._doc(doc_id)
    if doc:doc.status=old_status
    self._refresh_document_tree();self.progress_label.setText(f'Не удалось отсканировать страницу {number}')
    self._show_problem(message)
MainWindow._manual_page_failed=_manual_page_failed

def _manual_page_done(self,result):
    doc_id,number,old_status=self._manual_scan_target;doc=self._doc(doc_id)
    if doc is None:return
    if result.cancelled or not result.document.pages:
        doc.status=old_status;self._refresh_document_tree();self.progress_label.setText('Сканирование листа отменено. Прежние данные сохранены.');return
    from .field_parser import merge_candidates
    from .material_fields import split_field,field_key,max_slot
    from .section_groups import choose_segment
    from .supplied_fields import valid_point
    from types import SimpleNamespace
    scoped=workspace.view(self.project,doc_id)
    kept=[]
    for c in scoped.candidates:
        own=[e for e in c.evidence if e.document_id==doc_id and e.page==number]
        if not own or c.selected or any(e.method.startswith('manual') for e in c.evidence):
            if own:c.needs_review=True
            kept.append(c);continue
        other=[e for e in c.evidence if e not in own]
        if other:c.evidence=other;kept.append(c)
    normalize=lambda value:re.sub(r'[^а-яa-z0-9]','',value.casefold())
    old_names={}
    for c in kept:
        p=split_field(c.field)
        if p and p[0]=='material':old_names.setdefault(p[1],set()).add(normalize(c.value))
    slots={};next_slot=max_slot(kept)+1
    for c in result.candidates:
        p=split_field(c.field)
        if p and p[0]=='material':
            matches=[slot for slot,names in old_names.items() if normalize(c.value) in names]
            slots[p[1]]=matches[0] if len(matches)==1 else next_slot
            if len(matches)!=1:next_slot+=1
    for c in result.candidates:
        p=split_field(c.field)
        if p and p[1] not in slots:slots[p[1]]=next_slot;next_slot+=1
    coord={'coordinates_from','coordinates_to','scheme_point','segment_section'}
    segments={}
    for c in result.candidates:
        p=split_field(c.field)
        if not p or p[0] not in coord:continue
        key=p[1:]
        if key in segments:continue
        group=[v for v in result.candidates if (vp:=split_field(v.field)) and vp[1:]==key and vp[0] in coord]
        nodes=[SimpleNamespace(value=v.value) for v in group if valid_point(v.value)]
        labels=[v.value for v in group if split_field(v.field)[0]=='segment_section']
        segments[key]=choose_segment(kept,slots[p[1]],nodes,(labels[0],None) if len(labels)==1 else None)
    for c in result.candidates:
        p=split_field(c.field)
        if p:c.field=field_key(p[0],slots[p[1]],segments.get(p[1:],p[2]))
    scoped.candidates=merge_candidates([*kept,*result.candidates]);scoped.header_reviewed=False
    scoped.rows=[r for r in scoped.rows if r.source_page!=number]+result.rows
    page=result.document.pages[0]
    doc.pages=[page if p.number==number else p for p in doc.pages]
    if not any(p.number==number for p in doc.pages):doc.pages.append(page);doc.pages.sort(key=lambda p:p.number)
    doc.status='partial' if len(doc.pages)<doc.page_count or any(p.method in {'partial','error'} for p in doc.pages) else 'ready'
    doc.analysis_note=f'Страница {number}: принудительно распознана пользователем.'
    workspace.put(self.project,doc_id,scoped)
    self._mark_dirty();self.refresh_all();self._show_document(doc_id,number)
    self.progress_label.setText(f'Страница {number} отсканирована. Новые кандидаты добавлены; данные остальных страниц сохранены.')
MainWindow._manual_page_done=_manual_page_done

# GUI_SIGNAL_BRIDGE
# All callbacks connected to worker signals have a real QObject receiver in the
# GUI thread. A dynamically assigned Python method is not a safe Qt receiver.
_unsafe_progress_handler=MainWindow._extraction_progress
_manual_done_handler=MainWindow._manual_page_done
_manual_failed_handler=MainWindow._manual_page_failed
class _GuiSignalBridge(QObject):
    def __init__(self,owner):
        super().__init__(owner);self.owner=owner
    def check(self):
        if QThread.currentThread()!=self.owner.thread():raise RuntimeError('GUI callback outside main thread')
    @Slot(int,int,str)
    def progress(self,done,total,message):
        self.check();_unsafe_progress_handler(self.owner,done,total,message)
    @Slot(object)
    def page_done(self,result):
        self.check();_manual_done_handler(self.owner,result)
    @Slot(str)
    def page_failed(self,message):
        self.check();_manual_failed_handler(self.owner,message)
_bridge_original_init=MainWindow.__init__
def _bridge_init(self,*args,**kwargs):
    _bridge_original_init(self,*args,**kwargs);self._gui_signal_bridge=_GuiSignalBridge(self)
MainWindow.__init__=_bridge_init
MainWindow._extraction_progress=property(lambda self:self._gui_signal_bridge.progress)
MainWindow._manual_page_done=property(lambda self:self._gui_signal_bridge.page_done)
MainWindow._manual_page_failed=property(lambda self:self._gui_signal_bridge.page_failed)

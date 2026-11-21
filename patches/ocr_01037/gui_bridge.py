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

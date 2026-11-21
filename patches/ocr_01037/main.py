_previous_main=main
def main():
    if len(sys.argv)!=4 or sys.argv[1]!='--self-test-import':return _previous_main()
    import json,time
    from PySide6.QtCore import QTimer
    from .ui import MainWindow
    os.environ['QT_QPA_PLATFORM']='offscreen';os.environ['RFI_DISABLE_CLOUD']='1'
    target=Path(sys.argv[2]).resolve();source=sys.argv[3];started=time.monotonic();errors=[]
    app=QApplication([]);window=MainWindow();window._show_problem=errors.append
    sys.excepthook=lambda kind,value,tb:errors.append(str(value))
    window.show();window.import_paths([source]);timer=QTimer(window)
    def check():
        if window._thread is not None:
            if time.monotonic()-started>180:window.cancel_extraction()
            return
        timer.stop()
        report={'ok':bool(window.project.documents) and not errors,'version':__version__,
            'seconds':round(time.monotonic()-started,1),'errors':errors,
            'documents':len(window.project.documents),'pages':sum(len(d.pages) for d in window.project.documents),
            'candidates':len(window.project.candidates),'statuses':[d.status for d in window.project.documents]}
        target.parent.mkdir(parents=True,exist_ok=True);target.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        window._dirty=False;window.close();app.quit()
    timer.timeout.connect(check);timer.start(100);app.exec()
    return 0 if not errors else 1

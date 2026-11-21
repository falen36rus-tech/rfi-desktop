"""Application entry point, including a useful error log in packaged builds."""

from logging.handlers import RotatingFileHandler
import logging
import os
from pathlib import Path
import sys
import traceback

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication, QMessageBox

from . import __version__
from .app_paths import user_data_path


def main() -> int:
    if len(sys.argv)==3 and sys.argv[1]=='--model-status-report':
        import json
        from .cloud_config import load_settings
        from .model_status import read_status
        target=Path(sys.argv[2]).resolve();target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text(json.dumps(read_status(load_settings()),ensure_ascii=False,indent=2),encoding='utf-8')
        return 0
    if len(sys.argv)==3 and sys.argv[1]=='--self-test-core':
        os.environ['QT_QPA_PLATFORM']='offscreen'
        from .diagnostics import run_core_self_test
        return run_core_self_test(sys.argv[2])
    if len(sys.argv) == 3 and sys.argv[1] == "--self-test":
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from .diagnostics import run_self_test
        return run_self_test(sys.argv[2])
    log_dir = user_data_path() / "logs"
    log_dir.mkdir(exist_ok=True)
    log_file = log_dir / "rfi-desktop.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[RotatingFileHandler(log_file, maxBytes=2_000_000, backupCount=3, encoding="utf-8")],
    )
    QCoreApplication.setOrganizationName("RFI Desktop")
    QCoreApplication.setApplicationName("RFI Desktop")
    QCoreApplication.setApplicationVersion(__version__)
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    def exception_handler(exc_type, exc_value, exc_traceback):
        logging.getLogger("rfi_desktop").error("Unhandled application error", exc_info=(exc_type, exc_value, exc_traceback))
        detail = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
        dialog = QMessageBox(QMessageBox.Icon.Critical, "Ошибка приложения", "Не удалось выполнить действие. Рабочие данные остаются в приложении; повторите попытку.")
        dialog.setInformativeText(f"Подробности записаны в {log_file}")
        dialog.setDetailedText(detail)
        dialog.exec()

    sys.excepthook = exception_handler
    from .ui import MainWindow
    from PySide6.QtGui import QIcon
    from .app_paths import resource_path

    window = MainWindow()
    window.setWindowIcon(QIcon(str(resource_path("assets/app_icon.ico"))))
    window.show()
    # Opening a project or PDFs from Explorer/command line is optional for the UI.
    if len(sys.argv) > 1 and hasattr(window, "open_paths"):
        window.open_paths([str(Path(arg).resolve()) for arg in sys.argv[1:]])
    else:
        window.restore_last_session()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())


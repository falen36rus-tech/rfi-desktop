"""Capture the real Qt workspace for local visual QA without opening a window."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from rfi_desktop.models import Project
from rfi_desktop.storage import load_project
from rfi_desktop.ui import MainWindow


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--project")
    parser.add_argument("--output", default="output/qa/ui_workspace.png")
    parser.add_argument("--tab", type=int, default=0)
    args = parser.parse_args()
    app = QApplication([])
    app.setStyle("Fusion")
    project = load_project(args.project) if args.project else Project()
    window = MainWindow(project)
    window.resize(1600, 1000)
    window.show()

    def capture():
        target = Path(args.output)
        target.parent.mkdir(parents=True, exist_ok=True)
        # Dynamic lookup keeps the visual QA independent of widget attribute names.
        from PySide6.QtWidgets import QTabWidget
        tabs = window.findChildren(QTabWidget)
        if tabs:
            tabs[0].setCurrentIndex(min(args.tab, tabs[0].count() - 1))
        if project.rows and args.tab == 1:
            window.rows_table.selectRow(0)
            window._row_selected()
        elif project.documents:
            window._show_document(project.documents[0].id, 1)
        QApplication.processEvents()
        if not window.grab().save(str(target)):
            raise RuntimeError("Could not save UI screenshot")
        window._dirty = False
        window.close()
        app.quit()
        print(str(target.resolve()))

    QTimer.singleShot(600, capture)
    raise SystemExit(app.exec())


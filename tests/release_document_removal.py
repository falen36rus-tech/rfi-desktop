"""Exercise deletion against the actual release modules, not the old src tree."""
import os
import sys
import importlib.abc
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import traceback

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
os.environ['LOCALAPPDATA'] = str(Path('output/qa/isolated_remove_01509').resolve())
from PyInstaller.archive.readers import CArchiveReader
version = os.environ.get('RFI_TEST_VERSION', '01508')
archive = CArchiveReader(f'release_{version}/RFI_Desktop/RFI_Desktop.exe').open_embedded_archive('PYZ.pyz')

class Loader(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def find_spec(self, name, path=None, target=None):
        if name.startswith('rfi_desktop') and name in archive.toc:
            return importlib.util.spec_from_loader(name, self, is_package=archive.toc[name][0] == 1)
    def create_module(self, spec):
        return None
    def exec_module(self, module):
        module.__file__ = str(Path('src', *module.__name__.split('.')).resolve()) + '.py'
        exec(archive.extract(module.__name__), module.__dict__)

sys.meta_path.insert(0, Loader())
from rfi_desktop import ui, workspace
from rfi_desktop.models import Project, DocumentRecord, DocumentState, Candidate, Evidence
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
import fitz

if '--patch' in sys.argv:
    exec(Path('patches/ocr_01509/ui.py').read_text(encoding='utf-8'), ui.__dict__)
app = ui.QApplication([])
errors = []
def collect(kind, error, tb):
    errors.append(str(error))
    traceback.print_exception(kind, error, tb)
sys.excepthook = collect

with TemporaryDirectory(dir='output/qa') as folder:
    docs = []
    states = {}
    for index in range(5):
        path = (Path(folder) / f'{index}.pdf').resolve()
        with fitz.open() as pdf:
            for page in range(2):
                pdf.new_page().insert_text((50, 50), f'Document {index} page {page+1}')
            pdf.save(path)
        doc = DocumentRecord(id=str(index), name=path.name, path=str(path), page_count=2,
                             status='ready', discipline_profile='civil' if index == 4 else 'networks')
        docs.append(doc)
        states[doc.id] = DocumentState(header={'inspector': f'Inspector {index}'},
            candidates=[Candidate('inspector', f'Inspector {index}', [Evidence(doc.id, 1)])],
            supplied_fields_initialized=True, material_fields_version=ui.MATERIAL_FIELDS_VERSION)
    w = ui.MainWindow(Project(documents=docs.copy(), document_states=states))
    w.resize(1200, 850)
    w.show()
    app.processEvents()
    def select(*ids):
        tree = w.documents_tree
        tree.clearSelection()
        for index in range(tree.topLevelItemCount()):
            item = tree.topLevelItem(index)
            if item.data(0, Qt.ItemDataRole.UserRole)[0] in ids:
                item.setSelected(True)
    def remove(*ids, yes=True, keyboard=False):
        select(*ids)
        with patch.object(ui.QMessageBox, 'question', return_value=(
                ui.QMessageBox.StandardButton.Yes if yes else ui.QMessageBox.StandardButton.No)) as question:
            if keyboard:
                w.documents_tree.setFocus()
                QTest.keyClick(w.documents_tree, Qt.Key.Key_Delete)
            else:
                w.remove_document_button.click()
            app.processEvents()
            assert question.call_count == 1, question.call_count
        assert not errors, errors
        live = {doc.id for doc in w.project.documents}
        assert live == set(w.project.document_states)
        tree_ids = {w.documents_tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole)[0]
                    for i in range(w.documents_tree.topLevelItemCount())}
        assert tree_ids == live
    try:
        w._show_document('1', 2)
        app.processEvents()
        remove('1', yes=False)
        assert len(w.project.documents) == 5
        # Reproduce the video: remove the current PDF after opening its pages.
        remove('1')
        assert {d.id for d in w.project.documents} == {'0','2','3','4'}
        assert w.viewer.page_count == 2
        # Delete another PDF without discarding active accepted values.
        active = w.project.active_document_id
        w.project.header['inspector'] = 'Preserved inspector'
        target = next(x for x in ('0','2','3') if x != active)
        remove(target)
        assert w.project.active_document_id == active
        assert w.project.header['inspector'] == 'Preserved inspector'
        w.viewer.set_page(2)
        assert w.viewer.page_number == 2
        # Bulk Delete leaves documents of the other discipline untouched.
        remaining = [d.id for d in w.project.documents if d.discipline_profile == 'networks']
        remove(*remaining, keyboard=True)
        assert [d.id for d in w.project.documents] == ['4']
        assert not w.project.active_document_id
        assert w.viewer.page_count == 0
        assert not w._copy_ready_button.isEnabled()
        w.discipline_profile.setCurrentIndex(w.discipline_profile.findData('civil'))
        app.processEvents()
        assert w.project.active_document_id == '4'
        assert w.project.header['inspector'] == 'Inspector 4'
        remove('4')
        assert not w.project.documents and not w.project.header and not w.project.candidates
        assert not w._buffer_seen and not w._ready_lookup_number and not w._row_history
        # Repeated removal on an empty list remains harmless.
        w.remove_document()
        app.processEvents()
        assert not errors
        assert all(Path(d.path).exists() for d in docs)
    finally:
        w._dirty = False
        w.viewer.close_document()
        w.close()
        app.processEvents()
print('PASS: current/other/bulk/last/empty removal, cancellation, discipline isolation, values, navigation and source files')

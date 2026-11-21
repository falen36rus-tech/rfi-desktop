"""Developer smoke check of the *packaged* GUI/OCR/XLSX stack.

Only generated fixture data is used; user documents are never opened here.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import traceback


def require(condition, message='Self-test check failed'):
    # Executable builds use optimization, which removes Python assert statements.
    if not condition:
        raise RuntimeError(str(message))


def run_core_self_test(report_path):
    """Packaged GUI/material/callout checks, without any Excel operations or API calls."""
    from . import __version__
    target=Path(report_path).resolve();target.parent.mkdir(parents=True,exist_ok=True)
    report={'ok':False,'version':__version__,'checks':{},'excel_tested':False,'live_api_tested':False}
    window=None
    try:
        from .models import Project,DocumentRecord,PageRecord,Evidence,Candidate
        from .drawing_specs import russian_name,specification_rows
        from .drawing_callouts import prefer_callout_coordinates
        from .material_fields import layout
        page=PageRecord(number=2,width=1000,height=700,kind='diagram',method='ocr')
        for text,box in [('FABRICATION MATERIAL / СПЕЦИФИКАЦИЯ',(600,10,990,22)),
            ('COMPONENT DESCRIPTION',(610,30,760,42)),('CODE',(780,30,810,42)),('Quantity',(930,30,980,42)),
            ('1. Pipe D110x10',(610,75,760,87)),('2.375 m',(930,75,980,87)),
            ('Труба D110x10 техническая',(620,110,770,122)),
            ('31А+7.125',(40,300,130,312)),('42Б+9.625',(40,316,130,328)),
            ('31А+8.375',(350,270,440,282)),('42Б+10.875',(350,286,440,298))]:
            page.evidence.append(Evidence('diagnostic',2,box,text,'ocr'))
        doc=DocumentRecord(id='diagnostic',page_count=2,pages=[page])
        rows=specification_rows(page,doc.id)
        require(len(rows)==1 and rows[0].material=='Труба D110x10 техническая','Russian specification translation missing')
        cs=prefer_callout_coordinates([doc],[Candidate('material','Труба D110x10',[Evidence(doc.id,1)]),
            Candidate('coordinates_from','31А+7,125 — 42Б+9,625',[Evidence(doc.id,1)])])
        require([c.value for c in cs if c.field=='coordinates_to']==['31А+8,375 — 42Б+10,875'],'Material-owned callout endpoint missing')
        require(not russian_name('Pipe D110 ГОСТ 18599-2001'),'English material was accepted')
        report['checks']['russian_materials']=True;report['checks']['material_callouts_and_fraction']=True
        p=Project(documents=[doc],candidates=cs,header={'inspection_status':'Принято'},material_fields_version=4)
        require(p.header['inspection_status']=='Принять','Legacy status label did not migrate')
        require(Candidate('inspection_status','Принято с комментариями').value=='Принять с комментариями','Commented status label incorrect')
        report['checks']['accept_status_label']=True
        p.candidates.append(Candidate('scheme_point','31А+7,125 — 42Б+9,625',[Evidence(doc.id,2)]))
        require(any(key=='scheme_point' for key,_ in layout(p)),'Single scheme point is hidden')
        report['checks']['single_point_is_separate']=True
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import QSettings
        app=QApplication.instance() or QApplication([])
        from .ui import MainWindow
        window=MainWindow(p)
        window._settings=QSettings(str(target.with_suffix('.ini')),QSettings.Format.IniFormat)
        window.show();app.processEvents()
        require(__version__ in window.build_info.text(),'Build version missing')
        require(window.tabs.count()==1,'Retired tab is visible')
        require(window.grab().save(str(target.with_suffix('.png'))),'GUI screenshot failed')
        report['checks']['packaged_gui']=True
        window._receive_model_status({'state':'loaded','device':'CPU','text':'Qwen загружена · CPU'})
        require('Qwen загружена' in window.state_label.text(),'Model status label missing')
        window._receive_model_status({'state':'offline','text':'Ollama не запущена / недоступна'})
        require('недоступна' in window.state_label.text(),'Offline status missing')
        report['checks']['live_status_indicator']=True
        from .ocr import LocalOCREngine
        engine=LocalOCREngine();require(engine.available,engine.status)
        report['checks']['bundled_ocr_models']=True
        from . import ollama_local
        require(ollama_local.BASE=='http://127.0.0.1:11434' and ollama_local.MODEL=='qwen3-vl:4b-instruct','Local model configuration mismatch')
        import threading
        event=threading.Event();event.set()
        from .ocr import OCRCancelled
        try:ollama_local.request({'model':ollama_local.MODEL},event)
        except OCRCancelled:report['checks']['local_backend_and_cancel']=True
        else:require(False,'Pre-cancelled local request was not cancelled')
        report['ok']=True
    except Exception as error:
        report['error']=f'{type(error).__name__}: {error}';report['traceback']=traceback.format_exc()
    finally:
        if window is not None:window._dirty=False;window.close()
        target.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return 0 if report['ok'] else 1


def run_self_test(report_path: str) -> int:
    target = Path(report_path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    report = {"ok": False, "checks": {}}
    from . import __version__
    report["version"] = __version__
    window = None
    previous_cloud=os.environ.get('RFI_DISABLE_CLOUD')
    os.environ['RFI_DISABLE_CLOUD']='1'
    try:
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        app.setStyle("Fusion")
        from .ui import MainWindow
        from .models import Project
        window = MainWindow(Project())
        window.resize(1400, 900)
        window.show()
        app.processEvents()
        require(__version__ in window.build_info.text() and 'Богдан Петрович' in window.build_info.text(),'Build identity missing')
        require(window.tabs.count()==1 and window.tabs.tabText(0)=='Реквизиты','Retired work tab is visible')
        report['checks']['header_only_form']=True
        screenshot = target.with_suffix(".png")
        require(window.grab().save(str(screenshot)), "Qt GUI screenshot failed")
        report["checks"]["qt_gui"] = True

        from PIL import Image, ImageDraw, ImageFont
        from .ocr import LocalOCREngine
        import io
        image = Image.new("RGB", (1400, 330), "white")
        font = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 48)
        draw = ImageDraw.Draw(image)
        draw.text((30, 25), "Проверка RFI 99079", font=font, fill="black")
        draw.text((30, 125), "Материал: Труба ПЭ 100", font=font, fill="black")
        draw.text((30, 225), "Количество: 13,44 м", font=font, fill="black")
        stream = io.BytesIO()
        image.save(stream, format="PNG")
        engine = LocalOCREngine()
        require(engine.available, engine.status)
        engine.recognize_line(stream.getvalue())
        recognized = engine.recognize(stream.getvalue())
        text = " ".join(word.text for word in recognized.words)
        require("99079" in text, f"OCR marker missing: {text}")
        require(any("А" <= c <= "я" for c in text), f"Cyrillic model not working: {text}")
        report["checks"]["local_ocr"] = {"ok": True, "text": text}
        report['checks']['ocr_detection_after_line'] = True
        from .native_ocr import recognize_images,verified_axis
        native_image=Image.new('RGB',(650,120),'white')
        ImageDraw.Draw(native_image).text((20,20),'37Б+14.753',font=font,fill='black')
        native_lines=recognize_images([native_image])[0]
        verified=any(verified_axis('375+14.753',line['text'])=='37Б+14.753' for line in native_lines)
        require(not native_lines or verified,'Independent axis verification failed')
        report['checks']['independent_russian_axis']={'available':bool(native_lines),'verified':verified}
        from .rfi_rules import clean_comment
        require(clean_comment('Cancel / Отменить\nИсправить замечание')=='Исправить замечание','Cancel leaked into comments')
        report['checks']['cancel_excluded_from_comments']=True

        from .extraction import extract_document
        from .export import export_project
        from .storage import save_project, load_project
        from openpyxl import load_workbook
        import fitz
        with tempfile.TemporaryDirectory(prefix="rfi-self-test-") as temporary:
            folder = Path(temporary)
            pdf_path = folder / "diagnostic.pdf"
            with fitz.open() as pdf:
                page = pdf.new_page()
                page.insert_text((40, 60), "SELF-TEST-RFI-99079", fontsize=18)
                page.insert_text((40, 100), "Reference text for extraction and document provenance.")
                page.insert_text((40, 130), "QC Inspector name: Diagnostic Person")
                excluded = pdf.new_page()
                excluded.insert_text((40,60),'WELDING WORK LOG',fontsize=18)
                excluded.insert_text((40,100),'QC Inspector name: Excluded Person',fontsize=12)
                pdf.save(pdf_path)
            extracted = extract_document(pdf_path)
            require(extracted.document.status == "ready", extracted.warnings)
            require(any(c.value == "SELF-TEST-RFI-99079" for c in extracted.candidates),'RFI field missing')
            require(any(c.field == 'inspector' and c.value == 'Diagnostic Person' for c in extracted.candidates),'QC inspector field missing')
            require(extracted.document.pages[1].method=='skipped','Welding log was not excluded')
            require(not any(c.value=='Excluded Person' for c in extracted.candidates),'Excluded page leaked into candidates')
            report['checks']['page_filtering']=True
            from .page_routing import ROUTING_VERSION
            report['checks']['page_routing_policy']=ROUTING_VERSION
            from .supplied_fields import parse_supplied_fields
            from .models import PageRecord,Evidence
            sample=PageRecord(number=1,width=600,height=800,kind='rfi',method='ocr',evidence=[
                Evidence('fixture',1,(10,40,190,55),'Supplied material, tag No.','ocr'),
                Evidence('fixture',1,(210,40,580,55),'37A+123.456-24B+8.995;37A+121.1-24B+7.2','ocr'),
                Evidence('fixture',1,(210,70,580,85),'37А+123,456-24Б+8,995;37А+121,1-24Б+7,2','ocr'),
                Evidence('fixture',1,(210,100,580,115),'Труба ПЭ100 SDR11 160х14,6','ocr')])
            proposed={c.field:c.value for c in parse_supplied_fields([sample])}
            require(proposed.get('coordinates_from')=='37А+123,456 — 24Б+8,995','Coordinate start extraction failed')
            require(proposed.get('coordinates_to')=='37А+121,10 — 24Б+7,20','Coordinate end extraction failed')
            require(proposed.get('material')=='Труба ПЭ100 SDR11 160х14,6','Russian supplied material missing')
            report['checks']['dynamic_coordinates_material']=True
            project = Project(documents=[extracted.document], candidates=extracted.candidates)
            from .models import MaterialRow
            project.rows.append(MaterialRow(document_id=extracted.document.id, source_page=1,
                material='Diagnostic pipe', quantity_detected='13.44', unit='м', section='T8 — T9'))
            save_project(project, folder / "project.rfi.json")
            restored = load_project(folder / "project.rfi.json")
            require(restored.documents[0].sha256 == extracted.document.sha256,'Source hash changed')
            xlsx = export_project(restored, folder / "diagnostic.xlsx", draft=True)
            book = load_workbook(xlsx, read_only=True)
            require(book.sheetnames == ["RFI", "Состав работ"],'Unexpected Excel sheets')
            require(dict(book['RFI'].values)['Участок / система'] == 'T8 — T9','RFI section missing')
            book.close()
            from .learning import CorrectionMemory
            memory=CorrectionMemory(folder/"memory.sqlite3")
            require(not memory.error,memory.error)
            memory.learn("inspector","QC-PERS0N","QC-PERSON",extracted.document.sha256)
            require(memory.lookup("inspector","QC-PERS0N",extracted.document.sha256)[0]["replacement"]=="QC-PERSON",'Correction memory lookup failed')
            memory.learn("quantity_detected","13.44","13.45",extracted.document.sha256)
            require(not memory.lookup("quantity_detected","13.44","0"*64),'Quantity correction crossed PDF boundary')
            report["checks"]["local_correction_memory"]=True
            from .material_groups import parse_grouped_material_fields
            from .models import DocumentRecord
            material_page=PageRecord(number=1,width=700,height=800,kind='rfi',method='ocr')
            texts=['31А+1,257/42Б+2,509-31А+3,751/42Б+4,001','Труба стальная D110x10',
                   'Объем по РД: 12,50 м; Объем по RFI: 10,25 м',
                   '51А+5,10/62Б+6,20-51А+7,30/62Б+8,40','Труба ПЭ100 D225x20',
                   'Объем по РД: 20 м; Объем по RFI: 18 м']
            fixture_id=restored.documents[0].id
            material_page.evidence=[Evidence(fixture_id,1,(10,20,180,30),'Supplied material, tag No.','ocr')]
            material_page.evidence.extend(Evidence(fixture_id,1,(210,20+i*23,680,30+i*23),text,'ocr') for i,text in enumerate(texts))
            grouped=parse_grouped_material_fields(DocumentRecord(id=fixture_id,pages=[material_page]))
            from .material_fields import VERSION
            material_project=Project(header={'rfi_number':'SELF-TEST-RFI-99079'},documents=restored.documents,
                                     candidates=grouped,material_fields_version=VERSION)
            window.project=material_project;window.refresh_all()
            for index in range(len(grouped)):
                window.candidates_table.selectRow(index);window.accept_candidate()
            require(material_project.header.get('material')=='Труба стальная D110x10','First material was overwritten')
            require(material_project.header.get('material__2')=='Труба ПЭ100 D225x20','Second material missing')
            require(material_project.header.get('quantity_design__2')=='20' and material_project.header.get('quantity_rfi__2')=='18',
                    'Independent RD/RFI volumes missing')
            require(material_project.header.get('coordinates_from__2')=='51А+5,10 — 62Б+6,20','Material coordinate ownership failed')
            group_book=load_workbook(export_project(material_project,folder/'materials.xlsx'))
            require(dict(group_book['RFI'].values).get('Материал 2')=='Труба ПЭ100 D225x20','Repeated requisites missing from Excel')
            require(dict(group_book['RFI'].values).get('Координата от 1')=='31А+1,257 — 42Б+2,509','Fractional coordinate digits were rounded')
            group_book.close()
            report['checks']['per_material_requisites_and_volumes']=True
            report['checks']['coordinate_fraction_preserved']=True
            require(window.page_spin.buttonSymbols()==window.page_spin.ButtonSymbols.NoButtons
                    and window.page_spin.prefix()=='' and window.page_label.text()=='Стр.',
                    'Page input still has step buttons or an embedded caption')
            report['checks']['editable_page_number_without_buttons']=True
            from .scheme_coordinates import prefer_scheme_coordinates
            scheme_page=PageRecord(number=2,width=800,height=600,kind='diagram',method='ocr')
            scheme_page.evidence=[
                Evidence(fixture_id,2,(10,60,240,72),'Труба D110x10','ocr'),
                Evidence(fixture_id,2,(10,200,240,212),'Проектные координаты оси трубопровода','ocr'),
                Evidence(fixture_id,2,(300,200,440,226),'31А+1,25/42Б+2,50','ocr'),
                Evidence(fixture_id,2,(500,200,640,226),'31А+8,50/42Б+9,25','ocr')]
            scheme_doc=DocumentRecord(id=fixture_id,pages=[scheme_page])
            preferred=prefer_scheme_coordinates([scheme_doc],grouped)
            endpoint=next(c for c in preferred if c.field=='coordinates_to')
            require(endpoint.value=='31А+8,50 — 42Б+9,25' and 'Расходится' in endpoint.reason,
                    'Readable scheme pair did not override the RFI description')
            scheme_page.evidence[-1].text='31А+8,50/425+9,25'
            fallback=prefer_scheme_coordinates([scheme_doc],grouped)
            require(next(c.value for c in fallback if c.field=='coordinates_to')=='31А+3,751 — 42Б+4,001',
                    'An illegible axis replaced the RFI fallback')
            report['checks']['scheme_priority_and_rfi_fallback']=True
            from unittest.mock import patch
            from PySide6.QtWidgets import QMessageBox
            window.project=Project.from_dict(restored.to_dict())
            from . import workspace
            workspace.initialize(window.project)
            previous_id=window.project.documents[0].id
            previous_values=dict(window.project.header)
            previous_candidates=list(window.project.candidates)
            with patch.object(window,'_launch_extraction'):
                window.import_paths([str(pdf_path)])
            require(window.project.header==previous_values and window.project.candidates==previous_candidates,
                    'A duplicate import lost previous decisions')
            require(len(window.project.documents)==1 and window.project.documents[0].id==previous_id,
                    'A duplicate import replaced the existing PDF')
            second_pdf=folder/'second.pdf';second_pdf.write_bytes(pdf_path.read_bytes())
            with patch.object(window,'_launch_extraction'):
                window.import_paths([str(second_pdf)])
            require(len(window.project.documents)==2 and window.project.header==previous_values,
                    'Appending a PDF lost previous values')
            second_id=window.project.documents[1].id
            workspace.activate(window.project,second_id)
            require(not window.project.header and not window.project.candidates,'Values leaked into another PDF')
            workspace.activate(window.project,previous_id)
            require(window.project.header==previous_values,'Switching PDF lost accepted values')
            report['checks']['append_and_independent_pdf_values']=True
            from .cloud_config import _protect
            token=b'diagnostic-not-a-real-key'
            require(_protect(_protect(token),True)==token,'Windows protected key roundtrip failed')
            from .cloud_vision import SCHEMA,normalize
            require(normalize('coordinates_from','37А+123.456 — 24Б+8.995')=='37А+123,456 — 24Б+8,995',
                    'Cloud coordinate validation rounded fractions')
            report['checks']['cloud_client']={'available':bool(SCHEMA),'protected_key_storage':True,'live_api_tested':False}
            window.project=restored
            window._current_document_id=restored.documents[0].id
            window.refresh_all()
            with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes):
                window.remove_document()
            require(not window.project.candidates and not window.project.header and not window.project.rows,
                    'Removing the last document left stale data')
            require(window.candidates_table.rowCount()==0 and not window._source_evidence,
                    'Removing the document left stale candidate UI')
            cleared=load_project(save_project(window.project,folder/'cleared.json'))
            from .supplied_fields import add_missing_supplied_candidates
            require(not add_missing_supplied_candidates(cleared) and not cleared.candidates,
                    'Cleared candidates reappeared after reopening')
            report['checks']['document_removal_resets_candidates']=True
        report["checks"]["pdf_project_excel"] = True
        report["ok"] = True
    except Exception as error:
        report["error"] = f"{type(error).__name__}: {error}"
        report["traceback"] = traceback.format_exc()
    finally:
        if previous_cloud is None:os.environ.pop('RFI_DISABLE_CLOUD',None)
        else:os.environ['RFI_DISABLE_CLOUD']=previous_cloud
        if window is not None:
            window._dirty = False
            window.close()
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if report["ok"] else 1


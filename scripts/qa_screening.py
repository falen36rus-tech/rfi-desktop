"""Compare cold OCR screening against full-page decisions on supplied samples."""
import json
from pathlib import Path
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import fitz
from rfi_desktop.models import Project
from rfi_desktop.page_routing import RoutingContext, Decision, screen_page
from rfi_desktop.ocr import LocalOCREngine

_engine=None

def check(path):
    global _engine
    if _engine is None:
        _engine=LocalOCREngine()
    data=json.loads(path.read_text(encoding='utf-8'))
    document=Project.from_dict(data['project']).documents[0]
    selected={1,2}
    diagrams=[p.number for p in document.pages if p.kind=='diagram']
    excluded=[p.number for p in document.pages if p.method=='skipped']
    if diagrams:selected.add(diagrams[0])
    if excluded:selected.add(excluded[0])
    context=RoutingContext()
    result=[]
    with fitz.open(document.path) as pdf:
        for record in document.pages:
            if record.number in selected:
                preview,decision=screen_page(pdf[record.number-1],_engine,document.id,record.number,context)
                row=dict(file=path.stem,page=record.number,full=record.kind,screen=decision.kind,
                         false_exclusion=decision.excluded and record.method!='skipped')
                result.append(row)
                print(row,flush=True)
            context.remember(Decision(record.kind,record.skip_reason,record.rfi_group))
    return result

if __name__=='__main__':
    results=[]
    with ProcessPoolExecutor(max_workers=3) as pool:
        jobs=[pool.submit(check,p) for p in Path('output/qa/corpus').glob('GCC*.json')]
        for job in as_completed(jobs):results.extend(job.result())
    report=dict(pages=len(results),false_exclusions=sum(r['false_exclusion'] for r in results),results=results)
    Path('output/qa/cold_screening.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    if report['false_exclusions']:raise SystemExit('Required pages excluded')

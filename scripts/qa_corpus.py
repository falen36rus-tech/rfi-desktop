"""Resumeable local corpus audit. Source PDFs are read-only; no approvals learned."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import fitz
from rfi_desktop.extraction import extract_document
from rfi_desktop.ocr import LocalOCREngine
from rfi_desktop.models import HEADER_FIELDS, Project
from rfi_desktop.export import export_project

_engine = None


def audit_one(count, path, output, reparse=False):
    global _engine
    target = output/(path.stem+'.json')
    if target.is_file() and not reparse:
        old = json.loads(target.read_text(encoding='utf-8'))
        if old.get('source_sha') == hashlib.sha256(path.read_bytes()).hexdigest():
            print('RESUME',path.name,flush=True)
            return old['summary']
    if _engine is None:
        _engine = LocalOCREngine()
    if not _engine.available:
        raise RuntimeError(_engine.status)
    started = time.monotonic()
    print('START',path.name,count,'pages',flush=True)
    last = [-1]
    def progress(done,total,message):
        if done != last[0]:
            last[0] = done
            print(path.stem, f'{done}/{total}', message, flush=True)
    result = extract_document(path,ocr=_engine,progress=progress)
    fields = {field:[c.value for c in result.candidates if c.field==field] for field in HEADER_FIELDS}
    summary = dict(file=path.name,pages=count,processed=len(result.document.pages),status=result.document.status,
                   seconds=round(time.monotonic()-started,1),rows=len(result.rows),fields=fields,
                   row_pages=sorted({r.source_page for r in result.rows if r.source_page}),
                   with_quantity=sum(bool(r.quantity_detected) for r in result.rows),
                   with_unit=sum(bool(r.unit) for r in result.rows),
                   with_coordinates=sum(bool(r.coordinates_from and r.coordinates_to) for r in result.rows))
    project = Project(documents=[result.document],candidates=result.candidates,rows=result.rows)
    payload = {'source_sha':result.document.sha256,'summary':summary,'project':project.to_dict()}
    target.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
    export_project(project,output/(path.stem+'.xlsx'))
    print('DONE',path.name,summary['status'],summary['rows'],'rows',summary['seconds'],'seconds',flush=True)
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('folder')
    parser.add_argument('--output', default='output/qa/corpus')
    parser.add_argument('--reparse', action='store_true')
    parser.add_argument('--workers', type=int, default=1)
    args = parser.parse_args()
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    sources = []
    for path in Path(args.folder).glob('*.pdf'):
        with fitz.open(path) as pdf:
            sources.append((len(pdf),path))
    sources.sort(key=lambda p:(p[0],p[1].name))
    summaries = []
    with ProcessPoolExecutor(max_workers=max(1,args.workers)) as pool:
        futures = [pool.submit(audit_one,count,path,output,args.reparse) for count,path in sources]
        for future in as_completed(futures):
            summaries.append(future.result())
            (output/'summary.json').write_text(json.dumps(summaries,ensure_ascii=False,indent=2),encoding='utf-8')
    print('COMPLETE',len(summaries),'documents',sum(s['processed'] for s in summaries),'pages',flush=True)


if __name__ == '__main__':
    main()

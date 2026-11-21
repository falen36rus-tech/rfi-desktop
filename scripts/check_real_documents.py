"""Read-only extraction smoke test, separate from normal user operation.

Pass PDF paths explicitly. Results contain proposals, never human approval.
"""

from dataclasses import asdict
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rfi_desktop.extraction import extract_document
from rfi_desktop.storage import save_project
from rfi_desktop.models import Project


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Pass one or more PDF file paths.")
    started = time.monotonic()
    project = Project()
    for filename in sys.argv[1:]:
        result = extract_document(filename, progress=lambda current, total, message: print(f"{current}/{total}: {message}", flush=True))
        project.documents.append(result.document)
        project.candidates.extend(result.candidates)
        project.rows.extend(result.rows)
        print(json.dumps({"file": Path(filename).name, "status": result.document.status, "pages": result.document.page_count, "candidates": len(result.candidates), "rows": len(result.rows), "warnings": result.warnings[:12]}, ensure_ascii=False), flush=True)
    output = Path(__file__).resolve().parents[1] / "output" / "qa"
    output.mkdir(parents=True, exist_ok=True)
    save_project(project, output / "real_documents.rfi.json")
    (output / "real_documents_summary.json").write_text(json.dumps({"elapsed_seconds": round(time.monotonic() - started, 1), "documents": [asdict(d) for d in project.documents], "rows": [asdict(row) for row in project.rows]}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved review project: {output / 'real_documents.rfi.json'}", flush=True)


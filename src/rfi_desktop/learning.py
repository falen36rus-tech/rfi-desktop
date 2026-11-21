"""Auditable local correction memory, not retraining or unverifiable auto-approval."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3

from .app_paths import user_data_path
from .models import Candidate, Evidence, HEADER_FIELDS
from .material_fields import known_field,base_field,split_field,field_key,VERSION

ROW_FIELDS = ("material", "work_name", "unit", "diameter", "section", "coordinates_from", "coordinates_to", "quantity_detected")
REUSABLE = {"material", "work_name", "unit", "inspector", "inspector_position", "contractor"}


def normalized(value):
    return re.sub(r"\s+", " ", str(value)).strip().casefold()


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def row_context(row):
    original = row.original_values
    context = {k: normalized(original.get(k, str(getattr(row,k)))) for k in ("material","unit","diameter")}
    return json.dumps(context,ensure_ascii=False,sort_keys=True)


class CorrectionMemory:
    def __init__(self, path=None):
        self.path = Path(path or os.environ.get("RFI_MEMORY_PATH") or user_data_path()/"corrections.sqlite3")
        self.error = ""
        self._source_hashes = {}
        try:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            with self._connection() as db:
                db.executescript("""
                CREATE TABLE IF NOT EXISTS rules (
                    id TEXT PRIMARY KEY, field TEXT NOT NULL, original TEXT NOT NULL,
                    replacement TEXT NOT NULL, context TEXT NOT NULL, scope TEXT NOT NULL, updated TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS observations (
                    rule_id TEXT NOT NULL, document_sha TEXT NOT NULL,
                    PRIMARY KEY(rule_id,document_sha));
                """)
        except (OSError,sqlite3.Error) as exc:
            self.error = str(exc)

    @contextmanager
    def _connection(self):
        db=sqlite3.connect(self.path,timeout=5)
        db.row_factory=sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def _scope(self, field, original, document_sha):
        # Short generic material labels are too ambiguous to reuse across PDFs.
        base=base_field(field)
        reusable=base in REUSABLE and not (base=="material" and len(normalized(original))<12)
        return "text" if reusable else "pdf:"+document_sha

    def learn(self, field, original, replacement, document_sha, context="header"):
        if self.error or (field not in ROW_FIELDS and not known_field(field)) or not re.fullmatch(r"[0-9a-fA-F]{64}",document_sha):
            return False
        original,replacement=str(original).strip(),str(replacement).strip()
        if not original or not replacement or original==replacement:
            return False
        if base_field(field) in {"quantity_detected","quantity_design","quantity_rfi"}:
            from .validation import parse_decimal
            try:
                if parse_decimal(replacement) is None or parse_decimal(replacement)<0:
                    return False
            except ValueError:
                return False
        if field=="inspection_date":
            try:
                datetime.strptime(replacement,"%d.%m.%Y")
            except ValueError:
                return False
        scope=self._scope(field,original,document_sha)
        key=digest(json.dumps([field,normalized(original),replacement,context,scope],ensure_ascii=False))
        with self._connection() as db:
            db.execute("INSERT INTO rules VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET updated=excluded.updated",
                       (key,field,original,replacement,context,scope,datetime.now(timezone.utc).isoformat(timespec="seconds")))
            db.execute("INSERT OR IGNORE INTO observations VALUES (?,?)",(key,document_sha))
        return True

    def lookup(self, field, original, document_sha, context="header"):
        if self.error or not str(original).strip():
            return []
        scope=self._scope(field,original,document_sha)
        with self._connection() as db:
            rows=db.execute("SELECT r.*,COUNT(o.document_sha) AS examples FROM rules r LEFT JOIN observations o ON r.id=o.rule_id WHERE field=? AND context=? AND scope=? GROUP BY r.id ORDER BY r.updated DESC",
                            (field,context,scope)).fetchall()
        return [dict(row) for row in rows if normalized(row["original"])==normalized(original)]

    def entries(self):
        if self.error:
            return []
        with self._connection() as db:
            return [dict(row) for row in db.execute("SELECT r.*,COUNT(o.document_sha) AS examples FROM rules r LEFT JOIN observations o ON r.id=o.rule_id GROUP BY r.id ORDER BY updated DESC")]

    def forget(self, ids):
        with self._connection() as db:
            for key in ids:
                db.execute("DELETE FROM observations WHERE rule_id=?",(key,))
                db.execute("DELETE FROM rules WHERE id=?",(key,))

    def source_sha(self, document):
        from .validation import local_source_path
        try:
            path=local_source_path(document.path)
            stat=path.stat()
            key=(str(path),stat.st_size,stat.st_mtime_ns,document.sha256)
            if key not in self._source_hashes:
                sha=hashlib.sha256()
                with path.open("rb") as stream:
                    for chunk in iter(lambda:stream.read(1024*1024),b""):
                        sha.update(chunk)
                self._source_hashes[key]=sha.hexdigest()==document.sha256
            return document.sha256 if self._source_hashes[key] else ""
        except (OSError,ValueError):
            return ""

    def learn_header(self, project):
        if self.error or not project.header_reviewed:
            return
        primary=next((c for c in project.candidates if c.field=="rfi_number" and c.selected and c.evidence),None)
        primary_doc=next((d for d in project.documents if primary and any(e.document_id==d.id for e in primary.evidence)),None)
        if primary_doc is None and len(project.documents)==1:
            primary_doc=project.documents[0]
        for field,value in project.header.items():
            if not known_field(field) or not str(value).strip():
                continue
            selected=next((c for c in project.candidates if c.field==field and c.selected and c.evidence),None)
            document=next((d for d in project.documents if selected and any(e.document_id==d.id for e in selected.evidence)),primary_doc)
            if document:
                sha=self.source_sha(document)
                if sha:
                    source=next((e for e in (selected.evidence if selected else []) if e.document_id==document.id),None)
                    metadata={"page":source.page if source else min(2 if field=="inspection_date" else 1,document.page_count),"bbox":source.bbox if source else None}
                    if field=='comments':metadata['comment_rules']=3
                    if parts:=split_field(field):
                        metadata['material']=project.header.get(field_key('material',parts[1]),'')
                        if parts[0].startswith('coordinates_'):metadata['coordinate_rules']=VERSION
                    context="confirmed-header:"+json.dumps(metadata,sort_keys=True)
                    key=digest(json.dumps([field,value,sha,context],ensure_ascii=False))
                    with self._connection() as db:
                        db.execute("INSERT OR IGNORE INTO rules VALUES (?,?,?,?,?,?,?)",(key,field,"Ранее подтвержденное поле",value,context,"pdf:"+sha,datetime.now(timezone.utc).isoformat(timespec="seconds")))
                        db.execute("INSERT OR IGNORE INTO observations VALUES (?,?)",(key,sha))
        for field,original in project.header_originals.items():
            if not known_field(field):
                continue
            candidate=next((c for c in project.candidates if c.field==field and (c.value==original or c.original_value==original) and c.evidence),None)
            document=next((d for d in project.documents if candidate and any(e.document_id==d.id for e in candidate.evidence)),None)
            if document:
                context='header'
                if (parts:=split_field(field)) and parts[0] in {'coordinates_from','coordinates_to','quantity_design','quantity_rfi'}:
                    identity=project.header.get(field_key('material',parts[1]),'')
                    if identity:context='material:'+normalized(identity)
                    if parts[0].startswith('coordinates_'):context=f'coordinate-rules-{VERSION}:'+context
                self.learn(field,original,project.header.get(field,""),self.source_sha(document),context)

    def remembered_headers(self, document, candidates=()):
        if self.error:
            return []
        with self._connection() as db:
            entries=db.execute("SELECT * FROM rules WHERE scope=? AND context LIKE 'confirmed-header:%'",("pdf:"+document.sha256,)).fetchall()
        output=[]
        for entry in entries:
            if not known_field(entry["field"]):
                continue
            try:
                data=json.loads(entry["context"].split(":",1)[1])
                target=entry['field']
                if target=='comments' and data.get('comment_rules')!=3:continue
                if base_field(target).startswith('coordinates_') and data.get('coordinate_rules')!=VERSION:
                    continue  # Old rules used the previous material/coordinate order.
                if (parts:=split_field(target)) and candidates:
                    identity=data.get('material','') or (entry['replacement'] if parts[0]=='material' else '')
                    matches={p[1] for c in candidates if (p:=split_field(c.field)) and p[0]=='material' and normalized(c.value)==normalized(identity)}
                    if identity and len(matches)==1:
                        target=field_key(parts[0],next(iter(matches)),parts[2])
                    elif identity or (not data.get('material') and len({p[1] for c in candidates if (p:=split_field(c.field))})>1):
                        continue  # An old unowned value cannot be assigned to the first material.
                if not 1<=data["page"]<=document.page_count:
                    continue
                output.append(Candidate(target,entry["replacement"],[Evidence(document.id,data["page"],tuple(data["bbox"]) if data["bbox"] else None,
                    "Значение подтверждено пользователем при предыдущей обработке этого PDF",
                    'local-memory-comment-v3' if target=='comments' else "local-memory")],True,"Ранее подтверждено для того же PDF; требуется повторная сверка"))
            except (ValueError,KeyError,TypeError):
                continue
        return output

    def learn_row(self, project, row):
        document=next((d for d in project.documents if d.id==row.document_id),None)
        if self.error or not document or not row.reviewed:
            return
        sha=self.source_sha(document)
        for field,original in row.original_values.items():
            if field in ROW_FIELDS:
                context=row_context(row)
                if field not in REUSABLE:
                    context+=f":page:{row.source_page}:"+str(next((e.bbox for e in row.evidence if e.bbox),None))
                self.learn(field,original,getattr(row,field),sha,context)


def apply_memory(document, candidates, rows, group_candidates=None):
    memory=CorrectionMemory()
    if memory.error:
        document.warnings.append("Память исправлений недоступна: "+memory.error)
        return
    additions=[]
    group_candidates=candidates if group_candidates is None else group_candidates
    for candidate in candidates:
        context='header'
        if (parts:=split_field(candidate.field)) and parts[0] in {'coordinates_from','coordinates_to','quantity_design','quantity_rfi'}:
            identities={c.value for c in group_candidates if c.field==field_key('material',parts[1])}
            if len(identities)==1:context='material:'+normalized(next(iter(identities)))
            if parts[0].startswith('coordinates_'):context=f'coordinate-rules-{VERSION}:'+context
        for rule in memory.lookup(candidate.field,candidate.value,document.sha256,context):
            evidence=[*candidate.evidence,Evidence(document.id,candidate.evidence[0].page if candidate.evidence else 1,None,
                f"Память исправлений: {candidate.value} → {rule['replacement']}; подтверждений в документах: {rule['examples']}","local-memory")]
            additions.append(Candidate(candidate.field,rule["replacement"],evidence,True,
                "Предложение из локальной памяти подтвержденных исправлений",False,candidate.value))
    candidates.extend(additions)
    existing={(c.field,c.value) for c in candidates}
    for proposal in memory.remembered_headers(document,group_candidates):
        if (proposal.field,proposal.value) not in existing:
            candidates.append(proposal)
            existing.add((proposal.field,proposal.value))
    for row in rows:
        if row.reviewed:
            continue
        for field in ROW_FIELDS:
            row.original_values.setdefault(field,str(getattr(row,field)))
        for field in ROW_FIELDS:
            context=row_context(row)
            if field not in REUSABLE:
                context+=f":page:{row.source_page}:"+str(next((e.bbox for e in row.evidence if e.bbox),None))
            rules=memory.lookup(field,row.original_values[field],document.sha256,context)
            values={rule["replacement"] for rule in rules}
            if len(values)==1:
                value=next(iter(values))
                old=getattr(row,field)
                setattr(row,field,value)
                row.evidence.append(Evidence(document.id,row.source_page or 1,None,
                    f"Память исправлений ({field}): {old} → {value}. Требуется сверка.","local-memory"))
            elif len(values)>1:
                row.evidence.append(Evidence(document.id,row.source_page or 1,None,
                    f"В памяти несколько исправлений поля {field}; автоматический выбор не выполнен.","local-memory"))
        row.reviewed=False

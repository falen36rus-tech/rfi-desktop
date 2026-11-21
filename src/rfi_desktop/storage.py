"""Versioned, atomic JSON persistence. Source PDFs are never modified."""
from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile

from .models import Project, project_from_dict
from .validation import local_source_path

SCHEMA_VERSION = 1


class ProjectFormatError(ValueError):
    pass


def save_project(project: Project, path: str | Path) -> Path:
    target = Path(path)
    if target.suffix.lower() != ".json":
        raise ValueError("Проект сохраняется в файл .json")
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(
        {"version": SCHEMA_VERSION, "project": project.to_dict()},
        ensure_ascii=False, indent=2, allow_nan=False,
    )
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", suffix=".tmp", prefix=f".{target.name}.", dir=target.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return target


def load_project(path: str | Path) -> Project:
    try:
        def reject_constant(value):
            raise ValueError(f"Недопустимое JSON-число: {value}")
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"), parse_constant=reject_constant)
        if not isinstance(data, dict) or type(data.get("version")) is not int or data.get("version") != SCHEMA_VERSION:
            raise ProjectFormatError("Неподдерживаемая версия файла проекта")
        project = project_from_dict(data["project"])
        if project.document_states:
            from .workspace import initialize
            initialize(project)
        # Cheap path/existence checks happen here. Hash verification is a separate
        # worker operation and is repeated unconditionally before final export.
        unavailable = set()
        for document in project.documents:
            try:
                if not local_source_path(document.path).is_file():
                    unavailable.add(document.id)
            except (OSError, ValueError):
                unavailable.add(document.id)
        if unavailable:
            if project.document_states:
                from .workspace import view,put
                for document in project.documents:
                    scoped=view(project,document.id)
                    if document.id in unavailable or any(e.document_id in unavailable for c in scoped.candidates for e in c.evidence):
                        scoped.header_reviewed=False
                    for row in scoped.rows:
                        if row.document_id in unavailable or any(e.document_id in unavailable for e in row.evidence):row.reviewed=False
                    for c in scoped.candidates:
                        if any(e.document_id in unavailable for e in c.evidence):c.needs_review=True
                    put(project,document.id,scoped)
                return project
            project.header_reviewed = False
            for row in project.rows:
                if row.document_id in unavailable or any(e.document_id in unavailable for e in row.evidence):
                    row.reviewed = False
            for candidate in project.candidates:
                if any(e.document_id in unavailable for e in candidate.evidence):
                    candidate.needs_review = True
        return project
    except (KeyError, TypeError, ValueError) as error:
        if isinstance(error, ProjectFormatError):
            raise
        raise ProjectFormatError(f"Не удалось прочитать структуру проекта: {error}") from error

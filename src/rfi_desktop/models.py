"""Shared, serializable project records.

Evidence pages are one-based. Bounding boxes use PDF points on the displayed,
rotated page; they are never construction coordinates.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field as dataclass_field, fields
from functools import lru_cache
import math
from types import UnionType
from typing import Any, get_args, get_origin, get_type_hints
from uuid import uuid4


HEADER_FIELDS: dict[str, str] = {
    "rfi_number": "Номер RFI",
    "inspection_date": "Дата проверки",
    "inspector": "Инспектор по качеству — ФИО",
    "inspector_position": "Должность инспектора по качеству",
    "contractor": "Подрядчик",
    "section": "Участок / система",
    "coordinates_from": "Координата от",
    "coordinates_to": "Координата до",
    "scheme_point": "Координатная точка схемы",
    "segment_section": "Участок / сегмент",
    "material": "Материал",
    "material_size": "Размер материала (SIZE)",
    "quantity_design": "Объем по РД",
    "quantity_rfi": "Объем по RFI",
    "material_unit": "Единица измерения",
    "work_name": "Наименование работ",
    "quality_plan": "План качества",
    "control_point": "Точка контроля качества",
    "inspection_location": "Место проведения инспекции",
    "inspection_status": "Статус проверки",
    "comments": "Комментарии",
}
OMITTED_HEADER_FIELDS = frozenset({"revision", "subcontractor", "installation", "brigade", "issue_date", "contact_person", "coordinator", "discipline", "work_code"})


def _new_id() -> str:
    return uuid4().hex


def canonical_inspection_status(value):
    return {'Принято':'Принять','Принято с комментариями':'Принять с комментариями'}.get(value,value)


@dataclass
class Evidence:
    document_id: str = ""
    page: int = 1
    bbox: tuple[float, float, float, float] | None = None
    text: str = ""
    method: str = ""


@dataclass
class PageRecord:
    number: int = 1
    width: float = 0
    height: float = 0
    text: str = ""
    method: str = ""
    warnings: list[str] = dataclass_field(default_factory=list)
    rotation: int = 0
    ocr_rotation: int = 0
    evidence: list[Evidence] = dataclass_field(default_factory=list)
    kind: str = "unknown"
    skip_reason: str = ""
    rfi_group: str = ""


@dataclass
class DocumentRecord:
    id: str = dataclass_field(default_factory=_new_id)
    path: str = ""
    sha256: str = ""
    name: str = ""
    page_count: int = 0
    pages: list[PageRecord] = dataclass_field(default_factory=list)
    status: str = "new"
    warnings: list[str] = dataclass_field(default_factory=list)
    cancelled: bool = False
    view_rotations: dict[str, int] = dataclass_field(default_factory=dict)
    analysis_note: str = ''


@dataclass
class Candidate:
    field: str = ""
    value: str = ""
    evidence: list[Evidence] = dataclass_field(default_factory=list)
    needs_review: bool = True
    reason: str = ""
    selected: bool = False
    original_value: str = ""

    def __post_init__(self):
        if self.field=='inspection_status':self.value=canonical_inspection_status(self.value)


@dataclass
class MaterialRow:
    id: str = dataclass_field(default_factory=_new_id)
    document_id: str = ""
    section: str = ""
    work_code: str = ""
    work_name: str = ""
    material: str = ""
    diameter: str = ""
    coordinates_from: str = ""
    coordinates_to: str = ""
    quantity_detected: str = ""
    quantity_design: str = ""
    quantity_rfi: str = ""
    unit: str = ""
    source_page: int | None = None
    evidence: list[Evidence] = dataclass_field(default_factory=list)
    reviewed: bool = False
    original_values: dict[str, str] = dataclass_field(default_factory=dict)
    work_name_origin: str = ""

    def __post_init__(self):
        if not self.quantity_detected:
            self.quantity_detected = self.quantity_rfi or self.quantity_design
        self.quantity_rfi = self.quantity_design = ""
        self.work_code = ""


@dataclass
class DocumentState:
    header: dict[str,str] = dataclass_field(default_factory=dict)
    candidates: list[Candidate] = dataclass_field(default_factory=list)
    rows: list[MaterialRow] = dataclass_field(default_factory=list)
    header_reviewed: bool = False
    header_originals: dict[str,str] = dataclass_field(default_factory=dict)
    supplied_fields_initialized: bool = False
    material_fields_version: int = 0
    current_page: int = 1


@dataclass
class Project:
    header: dict[str, str] = dataclass_field(default_factory=dict)
    candidates: list[Candidate] = dataclass_field(default_factory=list)
    documents: list[DocumentRecord] = dataclass_field(default_factory=list)
    rows: list[MaterialRow] = dataclass_field(default_factory=list)
    header_reviewed: bool = False
    header_originals: dict[str, str] = dataclass_field(default_factory=dict)
    supplied_fields_initialized: bool = False
    material_fields_version: int = 0
    document_states: dict[str,DocumentState] = dataclass_field(default_factory=dict)
    active_document_id: str = ''

    def __post_init__(self):
        self.header = {key: value for key, value in self.header.items() if key not in OMITTED_HEADER_FIELDS}
        if 'inspection_status' in self.header:self.header['inspection_status']=canonical_inspection_status(self.header['inspection_status'])
        self.candidates = [c for c in self.candidates if c.field not in OMITTED_HEADER_FIELDS]
        self.header_originals = {k:v for k,v in self.header_originals.items() if k not in OMITTED_HEADER_FIELDS}

    def to_dict(self) -> dict[str, Any]:
        from .workspace import store_active
        store_active(self)
        return asdict(self)

    def export_section(self) -> str:
        """Use the explicit header or all distinct, populated work-row sections."""
        return self.header.get("section", "").strip() or "; ".join(dict.fromkeys(
            row.section.strip() for row in self.rows if row.section.strip()))

    def sync_work_names(self) -> bool:
        """Inherit the accepted RFI name, preserving independent row edits."""
        value = self.header.get("work_name", "").strip()
        changed = False
        for row in self.rows:
            if row.work_name_origin == "manual":
                continue
            if row.work_name_origin == "page" and not value:
                continue
            if row.work_name and row.work_name_origin not in {"header", "page"}:
                continue
            if row.work_name == value:
                continue
            row.work_name = value
            row.work_name_origin = "header"
            # Inheritance is a default, not a correction to teach the OCR memory.
            row.original_values["work_name"] = value
            row.reviewed = False
            changed = True
        return changed

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Project":
        return project_from_dict(data)


@lru_cache(maxsize=None)
def _field_types(cls: type) -> dict[str, Any]:
    return get_type_hints(cls)


def _matches_type(value: Any, annotation: Any) -> bool:
    if annotation is Any:
        return True
    if annotation is type(None):
        return value is None
    if annotation is bool:
        return type(value) is bool
    if annotation is int:
        return type(value) is int
    if annotation is float:
        if type(value) not in (int, float):
            return False
        try:
            return math.isfinite(value)
        except OverflowError:
            return False
    if annotation is str:
        return isinstance(value, str)
    origin, args = get_origin(annotation), get_args(annotation)
    if origin is UnionType:
        return any(_matches_type(value, option) for option in args)
    if origin is list:
        return isinstance(value, list) and all(_matches_type(item, args[0]) for item in value)
    if origin is dict:
        return isinstance(value, dict) and all(_matches_type(k, args[0]) and _matches_type(v, args[1]) for k, v in value.items())
    if origin is tuple:
        return isinstance(value, tuple) and len(value) == len(args) and all(_matches_type(v, t) for v, t in zip(value, args))
    return isinstance(value, annotation)


def _record(cls: type, data: dict[str, Any], **nested: Any) -> Any:
    if not isinstance(data, dict):
        raise ValueError(f"Ожидалась запись {cls.__name__}")
    allowed = {item.name for item in fields(cls)}
    unknown = set(data) - allowed
    if unknown:
        raise ValueError(f"Неизвестные поля {cls.__name__}: {', '.join(sorted(unknown))}")
    values = {**data, **nested}
    for name, value in values.items():
        if not _matches_type(value, _field_types(cls)[name]):
            raise ValueError(f"Некорректный тип поля {cls.__name__}.{name}")
    return cls(**values)


def _records(data: dict[str, Any], key: str) -> list[dict[str, Any]]:
    value = data.get(key, [])
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise ValueError(f"Поле {key} должно содержать список записей")
    return value


def _evidence(data: dict[str, Any]) -> Evidence:
    bbox = data.get("bbox")
    if bbox is not None:
        if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
            raise ValueError("Область источника должна содержать четыре координаты")
        bbox = tuple(bbox)
    return _record(Evidence, data, bbox=bbox)


def _evidence_list(data: dict[str, Any]) -> list[Evidence]:
    return [_evidence(item) for item in _records(data, "evidence")]


def project_from_dict(data: dict[str, Any]) -> Project:
    """Rebuild nested records without opening or changing original documents."""
    if not isinstance(data, dict):
        raise ValueError("Некорректная структура проекта")
    header = data.get("header", {})
    if not isinstance(header, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in header.items()):
        raise ValueError("Реквизиты проекта должны быть текстовыми полями")
    documents = []
    for document in _records(data, "documents"):
        pages = [_record(PageRecord, p, evidence=_evidence_list(p)) for p in _records(document, "pages")]
        documents.append(_record(DocumentRecord, document, pages=pages))
    states=data.get('document_states',{})
    if not isinstance(states,dict):raise ValueError('Некорректные данные документов')
    states={key:_record(DocumentState,value,
             candidates=[_record(Candidate,c,evidence=_evidence_list(c)) for c in _records(value,'candidates')],
             rows=[_record(MaterialRow,r,evidence=_evidence_list(r)) for r in _records(value,'rows')])
            for key,value in states.items()}
    return _record(
        Project, data, header=dict(header), documents=documents,document_states=states,
        candidates=[_record(Candidate, c, evidence=_evidence_list(c)) for c in _records(data, "candidates")],
        rows=[_record(MaterialRow, r, evidence=_evidence_list(r)) for r in _records(data, "rows")],
    )

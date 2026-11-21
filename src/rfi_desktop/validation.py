"""Explicit checks; a successful extraction never implies human verification."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
import hashlib
from pathlib import Path
import re

from .models import HEADER_FIELDS, Evidence, Project
from .material_fields import base_field,field_label,known_field,split_field,field_key


@dataclass(frozen=True)
class ValidationIssue:
    severity: str
    code: str
    message: str
    row_id: str | None = None
    field: str | None = None

    @property
    def blocking(self) -> bool:
        return self.severity == "error"


def parse_decimal(value: str | Decimal | int | None) -> Decimal | None:
    """Parse an exact decimal; never infer ranges, units, thousands, or OCR fixes."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool) or isinstance(value, float):
        raise ValueError("Количество должно быть десятичным числом без округления")
    text = str(value).strip()
    if not re.fullmatch(r"[+-]?\d+(?:[.,]\d+)?", text):
        raise ValueError("Ожидалось одно число, например 12,50")
    try:
        result = Decimal(text.replace(",", "."))
    except InvalidOperation as error:
        raise ValueError("Некорректное количество") from error
    if not result.is_finite():
        raise ValueError("Количество должно быть конечным числом")
    return result


def local_source_path(value: str) -> Path:
    """Accept explicit local filesystem paths, never URI or network targets."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Не указан путь к исходному PDF")
    if value.startswith(("\\\\", "//")):
        raise ValueError("Сетевые пути источников не поддерживаются; выберите локальную копию PDF")
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", value) and not re.match(r"^[A-Za-z]:[\\/]", value):
        raise ValueError("В источнике указан URI вместо локального пути PDF")
    path = Path(value)
    if not path.is_absolute():
        raise ValueError("Путь к исходному PDF должен быть абсолютным")
    if path.suffix.lower() != ".pdf":
        raise ValueError("Источником должен быть локальный PDF")
    return path


def validate_sources(project: Project, reset_reviews: bool = True) -> list[ValidationIssue]:
    """Verify original bytes. Run in a GUI worker; final export always reruns it.

    JSON loading itself does not hash large PDFs. A failed verification removes
    the affected approvals so reopening an old project cannot approve new bytes.
    """
    if project.document_states:
        from .workspace import view,put
        issues=[]
        for doc in project.documents:
            scoped=view(project,doc.id)
            issues.extend(validate_sources(scoped,reset_reviews))
            put(project,doc.id,scoped)
        return issues
    issues: list[ValidationIssue] = []
    changed_ids: set[str] = set()
    for document in project.documents:
        code = ""
        message = ""
        try:
            path = local_source_path(document.path)
            resolved = path.resolve(strict=True)
            local_source_path(str(resolved))
            if not resolved.is_file():
                raise FileNotFoundError("Исходный PDF не является файлом")
            if not re.fullmatch(r"[0-9a-fA-F]{64}", document.sha256):
                code, message = "source_hash_missing", "Нет достоверного SHA-256 исходного PDF; импортируйте документ заново"
            else:
                digest = hashlib.sha256()
                with resolved.open("rb") as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                        digest.update(chunk)
                if digest.hexdigest().lower() != document.sha256.lower():
                    code, message = "source_changed", "Исходный PDF изменился после импорта; требуется повторный импорт и сверка"
        except FileNotFoundError:
            code, message = "source_missing", "Исходный PDF отсутствует; выберите оригинал или импортируйте документ заново"
        except (OSError, ValueError) as error:
            code, message = "source_unavailable", str(error)
        if code:
            changed_ids.add(document.id)
            issues.append(ValidationIssue("error", code, f"{document.name or document.id}: {message}", field="source"))
    if changed_ids and reset_reviews:
        project.header_reviewed = False
        for row in project.rows:
            if row.document_id in changed_ids or any(e.document_id in changed_ids for e in row.evidence):
                row.reviewed = False
        for candidate in project.candidates:
            if any(e.document_id in changed_ids for e in candidate.evidence):
                candidate.needs_review = True
    return issues


def validate_project(project: Project, final: bool = False) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []

    def add(code: str, message: str, *, row_id: str | None = None, field: str | None = None, severity: str = "error") -> None:
        issues.append(ValidationIssue(severity, code, message, row_id, field))

    if not project.header.get("rfi_number", "").strip():
        add("missing_rfi", "Не указан номер RFI", field="rfi_number")
    from .supplied_fields import valid_point
    for key,value in project.header.items():
        if base_field(key) in {'coordinates_from','coordinates_to','scheme_point'} and value.strip() and not valid_point(value.strip()):
            add('invalid_grid_coordinate',f'{field_label(key)}: нужны две оси, каждая в формате две цифры, русская буква, + и число',field=key)
        if base_field(key) in {'quantity_design','quantity_rfi'} and value.strip():
            try:
                if parse_decimal(value)<0:raise ValueError('Объем не может быть отрицательным')
            except ValueError as error:
                add('invalid_header_quantity',f'{field_label(key)}: {error}',field=key)
    for date_field in ("inspection_date",):
        date = project.header.get(date_field, "").strip()
        if date:
            try:
                if not re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", date):
                    raise ValueError
                datetime.strptime(date, "%d.%m.%Y")
            except ValueError:
                add("invalid_date", f"{HEADER_FIELDS[date_field]} должна быть действительной датой в формате дд.мм.гггг", field=date_field)
    if final and not project.header_reviewed:
        add("header_unreviewed", "Реквизиты не подтверждены после ручной сверки")
    if project.header.get("inspection_status") in {"Принять с комментариями","Принято с комментариями"} and not project.header.get("comments", "").strip():
        add("inspection_comment_missing", "При принятии с комментариями необходимо заполнить текст комментария", field="comments")

    groups = defaultdict(list)
    for candidate in project.candidates:
        if known_field(candidate.field):
            groups[candidate.field].append(candidate)
            if final and candidate.needs_review:
                add("candidate_unreviewed", f"Не рассмотрен кандидат реквизита: {field_label(candidate.field)}", field=candidate.field)
    for key, candidates in groups.items():
        distinct = {str(c.value).strip() for c in candidates if str(c.value).strip()}
        selected = [c for c in candidates if c.selected]
        if len(selected) > 1:
            add("multiple_selected_candidates", f"Выбрано несколько значений: {field_label(key)}", field=key)
        if len(distinct) > 1 and len(selected) != 1:
            add("candidate_conflict", f"Не разрешены разные значения: {field_label(key)}", field=key)
        if selected and str(selected[0].value).strip() != project.header.get(key, "").strip():
            add("candidate_header_mismatch", f"Реквизит не совпадает с выбранным кандидатом: {field_label(key)}", field=key)
    slots={p[1] for key in project.header if (p:=split_field(key))}
    for slot in slots:
        if slot>1 and not project.header.get(field_key('material',slot),'').strip() and any(
            value.strip() for key,value in project.header.items() if (p:=split_field(key)) and p[1]==slot and p[0]!='material'):
            add('missing_material_name',f'Материал {slot}: укажите название для принятых координат и объемов',field=field_key('material',slot))
        rd=project.header.get(field_key('quantity_design',slot),'')
        rfi=project.header.get(field_key('quantity_rfi',slot),'')
        try:
            if rd and rfi and parse_decimal(rd)!=parse_decimal(rfi):
                add('quantity_difference',f'Материал {slot}: объемы по РД и RFI отличаются; значения сохранены раздельно',severity='warning')
        except ValueError:pass

    doc_ids = Counter(d.id for d in project.documents)
    for doc_id, count in doc_ids.items():
        if not doc_id or count > 1:
            add("duplicate_document_id", "Идентификатор документа пустой или повторяется")
    documents = {d.id: d for d in project.documents}
    for document in project.documents:
        if final and (document.cancelled or document.status not in {"ready", "reviewed", "partial"}):
            add("document_incomplete", f"Не завершена обработка или сверка документа: {document.name or document.id}")
        if document.status == "partial":
            add("document_partial", f"Документ распознан не полностью; реквизиты и строки необходимо сверить: {document.name or document.id}", severity="warning")
        if document.warnings:
            for warning in document.warnings:
                add("document_warning", f"{document.name or document.id}: {warning}", severity="warning")

    def check_evidence(evidence: Evidence, row_id: str | None = None) -> None:
        document = documents.get(evidence.document_id)
        if document is None:
            add("evidence_document_missing", "Источник ссылается на отсутствующий документ", row_id=row_id)
        elif not isinstance(evidence.page, int) or isinstance(evidence.page, bool) or not 1 <= evidence.page <= document.page_count:
            add("evidence_page_invalid", "Страница источника выходит за пределы документа", row_id=row_id)

    for candidate in project.candidates:
        for evidence in candidate.evidence:
            check_evidence(evidence)
    seen = set()
    for row in project.rows:
        if not row.id or row.id in seen:
            add("duplicate_row_id", "Идентификатор строки пустой или повторяется", row_id=row.id)
        seen.add(row.id)
        for key in ("material", "unit"):
            if not str(getattr(row, key)).strip():
                add(f"missing_{key}", "Не указан материал" if key == "material" else "Не указана единица измерения", row_id=row.id, field=key, severity="warning")
        for key in ("quantity_detected",):
            try:
                amount = parse_decimal(getattr(row, key))
                if amount is None:
                    add("missing_quantity_detected", "Не указано количество из документа", row_id=row.id, field=key, severity="warning")
                elif amount is not None and amount < 0:
                    add("negative_quantity", "Количество не может быть отрицательным", row_id=row.id, field=key)
                elif amount is not None and len(amount.as_tuple().digits) > 15:
                    add("excel_precision", "Количество содержит более 15 значащих цифр; точный перенос в числовую ячейку Excel невозможен", row_id=row.id, field=key)
            except ValueError as error:
                add("invalid_quantity", str(error), row_id=row.id, field=key)
        document = documents.get(row.document_id)
        if document is None:
            add("row_document_missing", "Не выбран документ-источник строки", row_id=row.id, field="document_id")
        elif not isinstance(row.source_page, int) or isinstance(row.source_page, bool) or not 1 <= row.source_page <= document.page_count:
            add("row_page_invalid", "Укажите существующую страницу документа-источника", row_id=row.id, field="source_page")
        for evidence in row.evidence:
            check_evidence(evidence, row.id)
            if evidence.method == "section-proposal":
                add("section_proposal", evidence.text, row_id=row.id, severity="warning")
    return issues

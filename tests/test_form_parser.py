from copy import deepcopy

from rfi_desktop.form_parser import parse_coordinate_points, parse_form_candidates, russian_work_name
from rfi_desktop.models import Evidence, PageRecord


def item(text, x, y, width=90, height=10):
    return Evidence("doc", 1, (x, y, x + width, y + height), text, "ocr")


def test_bilingual_labels_use_their_own_right_cell_and_keep_pair_sources():
    page = PageRecord(number=1, width=600, height=800, evidence=[
        item("Contractor", 20, 100, 60), item("Подрядчик", 20, 112, 70), item("COMPANY-A", 150, 108),
        item("Subcontractor", 310, 100, 90), item("Субподрядчик", 310, 112, 100), item("COMPANY-B", 465, 108),
        item("Date of inspection", 20, 140, 100), item("Дата инспекции", 20, 152, 100), item("24.09.2025", 170, 147),
        item("Time of inspection", 310, 140, 100), item("10:00", 480, 147, 50),
        item("Inspection and Test Plan No.", 20, 180, 160), item("GCC-AB-QC-PLN-12345-02", 240, 185, 170),
        item("RFI No.", 310, 60, 45), item("ABC-DEF-RFI-00123", 410, 66, 160),
    ])
    candidates = parse_form_candidates([page])
    values = {candidate.field: candidate.value for candidate in candidates}
    assert values == {"rfi_number": "ABC-DEF-RFI-00123", "contractor": "COMPANY-A", "quality_plan": "GCC-AB-QC-PLN-12345-02"}
    assert all(candidate.needs_review and not candidate.selected for candidate in candidates)
    assert all(len(candidate.evidence) >= 2 for candidate in candidates)
    assert page.evidence[0].bbox == (20, 100, 80, 110)


def test_distant_dates_checkbox_options_and_person_roles_are_not_inferred():
    page = PageRecord(width=600, height=800, evidence=[
        item("Date of inspection", 20, 100, 110), item("31.02.2025", 180, 105),
        item("01.03.2025", 180, 300),
        item("Contractor's quality control point", 20, 150, 180), item("□ W □ S □ R", 250, 150, 120),
        item("Inspector", 20, 200), item("PERSON NAME", 200, 200),
        item("Inspection location", 20, 250, 120), item("Shop Site Laboratory", 220, 250, 200),
    ])
    assert parse_form_candidates([page]) == []


def test_overlay_crop_duplicate_does_not_create_truncated_rfi_alternative():
    page = PageRecord(width=600, evidence=[item("RFI №", 20, 100, 50),
        item("ABC-DEF-RFI-12345", 150, 105, 150), item("2345", 270, 105, 30)])
    values = [c.value for c in parse_form_candidates([page])]
    assert values == ["ABC-DEF-RFI-12345"]


def test_complete_nodes_are_returned_without_guessing_direction_or_fixing_ocr():
    page = PageRecord(width=600, height=800, evidence=[
        item("Т4", 100, 100, 20), item("13А+92,30", 75, 114, 75), item("11Б+03,20", 75, 126, 75),
        item("T5", 400, 300, 20), item("13A+92,30", 375, 314, 75), item("10Б+89,76", 375, 326, 75),
    ])
    points = parse_coordinate_points(page)
    assert {point.label: point.value for point in points} == {"Т4": "13А+92,30; 11Б+03,20", "T5": "13A+92,30; 10Б+89,76"}
    assert all(len(point.evidence) == 3 for point in points)
    ambiguous = deepcopy(page)
    ambiguous.evidence[2].text = "115+03,20"
    assert [point.label for point in parse_coordinate_points(ambiguous)] == ["T5"]


def test_coordinates_from_separate_or_ambiguous_nodes_are_not_joined():
    page = PageRecord(width=600, height=800, evidence=[
        item("T1", 100, 100, 20), item("13A+92,30", 75, 114, 75),
        item("T2", 100, 125, 20), item("11Б+03,20", 75, 140, 75),
    ])
    assert parse_coordinate_points(page) == []


def test_semantic_rotation_changes_reading_geometry_but_not_source_evidence():
    # Rotate the intended reading boxes clockwise in a displayed 800x600 page;
    # semantic OCR correction is counterclockwise 90 degrees.
    original = [item("Contractor", 20, 100, 110), item("COMPANY", 170, 105, 90)]
    displayed = []
    for evidence in original:
        x0, y0, x1, y1 = evidence.bbox
        displayed.append(Evidence("doc", 1, (800 - y1, x0, 800 - y0, x1), evidence.text, "ocr"))
    page = PageRecord(width=800, height=600, rotation=0, ocr_rotation=90, evidence=displayed)
    candidates = parse_form_candidates([page])
    assert [(c.field, c.value) for c in candidates] == [("contractor", "COMPANY")]
    assert candidates[0].evidence == displayed


def test_work_name_requires_russian_source_not_translation_or_english_fallback():
    assert russian_work_name("3.2 Welding and assembly works") is None
    assert russian_work_name("3.2 Сварочно-монтажные работы; Укладка трубопровода в траншею") == "Сварочно-монтажные работы; Укладка трубопровода в траншею"
    assert russian_work_name("Welding and assembly works / Сварочно-монтажные работы") == "Сварочно-монтажные работы"
    page=PageRecord(width=600,height=800,evidence=[
        item("ITP activity No.",20,100,100),
        item("№ пункта ПИИ",20,112,100),
        item("3.2 Welding works",180,100,140),
        item("3.2 Сварочно-монтажные работы",180,113,220)])
    names=[c.value for c in parse_form_candidates([page]) if c.field=="work_name"]
    assert names == ["Сварочно-монтажные работы"]

CHECKBOX_REQUISITES = {
    'control_point': (
        ('control_h', 'H', 'H'), ('control_w', 'W', 'W'),
        ('control_s', 'S', 'S'), ('control_r', 'R', 'R'),
    ),
    'inspection_location': (
        ('location_shop', 'Shop/Склад', 'Склад'), ('location_site', 'Site/Площадка', 'Площадка'),
        ('location_laboratory', 'Laboratory/Лаборатория', 'Лаборатория'), ('location_other', 'Other/Другое', 'Другое'),
    ),
}


def checkbox_requisite_flags(candidates):
    output = [candidate for candidate in candidates if candidate.field not in CHECKBOX_REQUISITES]
    for legacy, options in CHECKBOX_REQUISITES.items():
        allowed = {value for _, _, value in options}
        marked = [candidate for candidate in candidates if candidate.field == legacy and candidate.value in allowed
                  and any(item.method == 'checkbox-image' for item in candidate.evidence)]
        if not marked:
            continue
        active = {candidate.value for candidate in marked}
        marked_evidence = [item for candidate in marked for item in candidate.evidence]
        for field, _, value in options:
            evidence = [item for candidate in marked if candidate.value == value for item in candidate.evidence]
            if not evidence:
                evidence = marked_evidence.copy()
            flag = str(int(value in active))
            output.append(Candidate(field, flag, evidence, needs_review=True,
                                    reason='Отмечено на форме PDF' if flag == '1' else 'Поле не отмечено в распознанной строке PDF'))
    return output

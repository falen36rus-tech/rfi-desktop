"""Do not inherit exclusions across an unread as-built profile drawing."""

_classify_before_profile_sheets = classify_page
_screen_before_profile_sheets = screen_page


def _profile_sheet(record):
    text = _cyr(record.text or '\n'.join(e.text for e in record.evidence))
    text = re.sub(r'\s+', ' ', text)
    profile = bool(re.search(r'продольн\w*\s+профил', text))
    nodes = bool(re.search(r'номер\w*\s+колод\w*|номер\w*.{0,35}угл\w*.{0,15}поворот', text))
    captions = sum(bool(re.search(pattern, text)) for pattern in (
        r'фактическ\w*\s+длин', r'проектн\w*\s+длин',
        r'обозначени\w*\s+труб', r'отклонени\w*\s+в\s+плане',
        r'координат\w*.{0,30}трубопровод', r'условн\w*\s+обознач',
        r'фактическ\w*\s+уклон',
    ))
    return (profile and captions >= 1) or (nodes and captions >= 1) or captions >= 3


def classify_page(record, previous_kind='unknown', previous_group='', incoming_groups=(), required_groups=()):
    decision = _classify_before_profile_sheets(record, previous_kind, previous_group, incoming_groups, required_groups)
    if decision.kind != 'rfi' and _profile_sheet(record):
        return Decision('diagram', 'Продольный профиль исполнительной схемы: полное распознавание', decision.group)
    # An image-only next page has not been read yet. Inheriting ACT VK or
    # certificate exclusion here used to bypass screen_page altogether.
    if decision.excluded and not (record.text or '').strip() and not record.evidence:
        return Decision('unknown', 'Сначала проверить изображение следующего листа', decision.group)
    return decision


def screen_page(pdf_page, engine, document_id, number, context=None, cancel_event=None):
    record, decision = _screen_before_profile_sheets(pdf_page, engine, document_id, number, context, cancel_event)
    rect = pdf_page.rect
    if decision.excluded and rect.height > rect.width * 1.1:
        original_rotation = pdf_page.rotation
        try:
            pdf_page.set_rotation((original_rotation + 90) % 360)
            _, rotated = screen_page(pdf_page, engine, document_id, number, context, cancel_event)
            if rotated.kind == 'diagram':
                return record, Decision('diagram', 'Схема распознана после проверки поворота листа', rotated.group)
        finally:
            pdf_page.set_rotation(original_rotation)
    if decision.excluded and rect.width > rect.height * 1.1:
        # Read row captions, not the whole body of a possible excluded table.
        import fitz
        scale = min(2.5, 2000 / max(rect.width, 1))
        clip = fitz.Rect(0, rect.height * .26, rect.width * .46, rect.height * .86)
        pix = pdf_page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=clip, alpha=False, colorspace=fitz.csRGB)
        result = engine.recognize(pix.tobytes('png'), cancel_event=cancel_event)
        for word in result.words:
            box = tuple((value + (pix.x if i % 2 == 0 else pix.y)) / scale for i, value in enumerate(word.bbox))
            record.evidence.append(Evidence(document_id, number, box, word.text, 'page-screen-profile'))
        record.text = '\n'.join(e.text for e in record.evidence)
        decision = classify_page(record, getattr(context, 'previous_kind', 'unknown'),
                                 getattr(context, 'previous_group', ''),
                                 getattr(context, 'incoming_groups', ()),
                                 getattr(context, 'required_groups', ()))
        if decision.excluded:
            # Montage sheets keep their specification and drawing name in
            # small type on the right; the low-resolution header can miss it.
            for clip in (fitz.Rect(rect.width * .60, 0, rect.width, rect.height * .30),
                         fitz.Rect(rect.width * .54, rect.height * .72, rect.width, rect.height)):
                pix = pdf_page.get_pixmap(matrix=fitz.Matrix(3, 3), clip=clip, alpha=False, colorspace=fitz.csRGB)
                result = engine.recognize(pix.tobytes('png'), cancel_event=cancel_event)
                for word in result.words:
                    box = tuple((value + (pix.x if i % 2 == 0 else pix.y)) / 3 for i, value in enumerate(word.bbox))
                    record.evidence.append(Evidence(document_id, number, box, word.text, 'page-screen-title-block'))
                record.text = '\n'.join(e.text for e in record.evidence)
                decision = classify_page(record, getattr(context, 'previous_kind', 'unknown'),
                                         getattr(context, 'previous_group', ''),
                                         getattr(context, 'incoming_groups', ()),
                                         getattr(context, 'required_groups', ()))
                if not decision.excluded:
                    break
    return record, decision


ROUTING_VERSION += '-profile-sheets-v3'

"""Read the civil contractor's signature column and its blue stamp."""

from datetime import date
from io import BytesIO
from difflib import SequenceMatcher
import re

import fitz
import numpy as np
from PIL import Image, ImageOps

from .models import Candidate, Evidence
from .rfi_rules import display_box, signature_column

_TITLE = re.compile(r'^(?:contractor(?:[’\x27]s)?\b.*\b(?:qc|inspector)|подрядчика\W*$|качества\s+подрядчика\W*$)', re.I)
_POSITION = re.compile(r'(?:(?:вед\w*\.?|главн\w*\.?|старш\w*\.?)\s*)?ин[жш]енер(?:\s+(?:QC|ТК|СК|[ТT][КK]|[СC][КK]))?', re.I)
_STAMP_NAME = re.compile(r'(?<![А-ЯЁа-яё])([А-ЯЁ][А-ЯЁа-яё-]{2,})\s+([А-ЯЁ])\s*\.?\s*([А-ЯЁ])(?:\.|\b)', re.I)
_BLUE_FIELDS = frozenset({'inspector', 'inspector_position', 'inspection_date'})


def _line_label(text, *variants):
    return re.sub(r'[\W_]+', '', text.casefold()) in variants


def _cover_column(items):
    names = [item for item in items if _line_label(item.text, 'name', 'фио', 'nameфио')]
    dates = [item for item in items if _line_label(item.text, 'date', 'дата', 'dateдата')]
    for name in names:
        titles = [item for item in items if 0 < name.box[1] - item.box[1] < 70
                  and item.box[0] > name.box[2] and _TITLE.search(item.text)]
        if not titles:
            continue
        header = min(titles, key=lambda item: item.box[1])
        date_labels = [item for item in dates if 25 < item.box[1] - name.box[1] < 155
                       and abs(item.box[0] - name.box[0]) < 30]
        if date_labels:
            return header, name, date_labels
    return None


def _ink(image):
    channels = np.asarray(image.convert('RGB'), dtype=np.int16)
    r, g, b = channels.transpose(2, 0, 1)
    mask = (b - r >= 7) & (b - g >= 4)
    return Image.fromarray(np.where(mask, np.clip(255 - 3 * (b-r), 0, 255), 255).astype('uint8'))


def _ocr_line(image, engine, cancel_event):
    ink = ImageOps.invert(image.convert('L')).point(lambda level: 255 if level > 45 else 0)
    bbox = ink.getbbox()
    if bbox is None:
        return ''
    data = BytesIO()
    ImageOps.expand(image.crop(bbox).convert('RGB'), border=14, fill='white').save(data, format='PNG')
    return ' '.join(word.text for word in engine.recognize_line(data.getvalue(), cancel_event=cancel_event).words)


def _stamp_lines(image, engine, cancel_event):
    blue = _ink(image)
    # Stamps can span the Name and Position grid rows at an angle.
    # Isolate coloured ink, then rotate to align the stamped lines.
    def pose(angle):
        rotated = blue.rotate(angle, expand=True, fillcolor=255)
        right = int(rotated.width * .84) if abs(angle) >= 12 else rotated.width
        cropped = rotated.crop((0, 0, right, rotated.height))
        counts = np.count_nonzero(np.asarray(cropped) < 200, axis=1)
        return cropped, counts

    angles = range(-32, 33, 4)
    best = max(angles, key=lambda angle: np.sum(pose(angle)[1] ** 2))
    lines = []
    for angle in dict.fromkeys((best, 0, -20, -16, 20)):
        rotated, counts = pose(angle)
        rows = np.flatnonzero(counts >= max(8, rotated.width * .03))
        for group in np.split(rows, np.flatnonzero(np.diff(rows) > 5) + 1):
            if group.size < 12:
                continue
            top, bottom = max(0, int(group[0])-3), min(rotated.height, int(group[-1])+4)
            if text := _ocr_line(rotated.crop((0, top, rotated.width, bottom)), engine, cancel_event):
                lines.append(text)
        if any(_STAMP_NAME.search(text.upper()) for text in lines) and any(_stamp_position(text) for text in lines):
            break
    return lines


def _stamp_position(text):
    if match := _POSITION.search(text):
        value = match[0].strip().lower().capitalize()
        return value.replace('.инж', '. инж').replace(' qc', ' QC').replace(' тк', ' ТК').replace(' ск', ' СК')
    words = [re.sub(r'[^а-яё]', '', word) for word in text.casefold().split()]
    words = [word for word in words if len(word) >= 4]
    if (len(words) == 2
            and SequenceMatcher(None, words[0], 'ведущий').ratio() >= .68
            and SequenceMatcher(None, words[1], 'инженер').ratio() >= .56):
        return 'Ведущий инженер'
    return ''


def _date_value(text):
    text = text.strip().replace(' ', '')
    if match := re.fullmatch(r'(\d{1,2})[./-](\d{1,2})[./-](\d{2}|\d{4})[.]?', text):
        day, month, year = map(int, match.groups())
    elif re.fullmatch(r'\d{6}|\d{8}', text):
        day, month, year = int(text[:2]), int(text[2:4]), int(text[4:])
    else:
        return ''
    try:
        return date(year + 2000 if year < 100 else year, month, day).strftime('%d.%m.%Y')
    except ValueError:
        return ''


def _within(item, box):
    x, y, right, bottom = item.box
    # Require most of the word to be inside the column. Stamps may touch a border.
    overlap = min(right, box[2]) - max(x, box[0])
    return overlap > (right - x) * .75 and box[1] <= (y + bottom) / 2 <= box[3]


def contractor_candidates(document, pages, engine, cancel_event, page_items, printed_date):
    if not document.path:
        return []
    found = []
    with fitz.open(document.path) as pdf:
        for page in pages:
            if cancel_event is not None and cancel_event.is_set():
                break
            items = page_items(page)
            anchors = _cover_column(items)
            if not anchors:
                continue
            header, name_row, date_rows = anchors
            source = pdf[page.number - 1]
            angle = (page.rotation + page.ocr_rotation) % 360
            scale = min(3, 3500 / max(source.rect.width, source.rect.height))
            pixels = source.get_pixmap(matrix=fitz.Matrix(scale, scale).prerotate(angle), alpha=False)
            full = Image.frombytes('RGB', (pixels.width, pixels.height), pixels.samples)
            date_top = min(item.box[1] for item in date_rows) - 2
            date_end = max(item.box[3] for item in date_rows) + 3
            left, right = signature_column(full, scale, header, date_end, full.width / scale)
            stamp_box = (left, name_row.box[1] - 4, right, min(date_top, name_row.box[1] + 49))
            date_box = (left, date_top, right, date_end)

            def add(field, value, box, text):
                source_box = display_box(page, box)
                evidence = Evidence(document.id, page.number, tuple(source_box), text, 'civil-contractor')
                found.append(Candidate(field, value, [evidence], True, 'Из колонки «Инспектор контроля качества Подрядчика»'))

            def crop(box, dpi_scale=8):
                rect = fitz.Rect(display_box(page, box)) & source.rect
                pix = source.get_pixmap(matrix=fitz.Matrix(dpi_scale, dpi_scale).prerotate(angle), clip=rect, alpha=False)
                return Image.frombytes('RGB', (pix.width, pix.height), pix.samples)

            printed = [item.text for item in items if _within(item, stamp_box)]
            stamp = _stamp_lines(crop(stamp_box, 7), engine, cancel_event) if engine and engine.available else []
            positions = [(value, text) for text in stamp + printed if (value := _stamp_position(text))]
            if positions:
                position, raw = max(positions, key=lambda option: option[0].startswith(('Вед', 'Глав', 'Стар')))
                add('inspector_position', position, stamp_box, raw)
            for line in stamp + printed:
                if match := _STAMP_NAME.search(line.upper()):
                    surname, first, second = match.groups()
                    if surname not in {'ИНЖЕНЕР', 'ВЕДУЩИЙ', 'КОНТРОЛЯ'}:
                        add('inspector', f'{surname.capitalize()} {first}.{second}.', stamp_box, line)
                        break
            else:
                name_box = (left, name_row.box[1]-3, right, name_row.box[3]+5)
                for item in items:
                    value = item.text.strip()
                    if (_within(item, name_box) and not _POSITION.search(value)
                            and re.fullmatch(r'[А-ЯЁ][а-яё-]{2,}(?: [А-ЯЁ][а-яё-]{2,}){1,2}', value)):
                        add('inspector', value, item.box, value)
                        break

            dates = [item.text for item in items if _within(item, date_box)]
            if engine and engine.available:
                date_image = crop(date_box)
                blue = _ink(date_image)
                dates.extend(_ocr_line(blue.rotate(angle, expand=True, fillcolor=255), engine, cancel_event)
                             for angle in (0, 5, -5))
                dates.append(_ocr_line(date_image, engine, cancel_event))
            reference, _ = printed_date(items)
            for reading in dates:
                value = _date_value(reading)
                if not value and reference and re.fullmatch(r'\s*\d{1,2}[. ]+1[eе]\s+\d{2}\s*', reading, re.I):
                    # A closed handwritten zero sometimes reads as e. Accept
                    # that correction only when it confirms the same PDF's
                    # independently printed inspection date.
                    option = re.sub(r'(?i)1[eе]\s+', '10.', reading).strip()
                    if _date_value(option) == reference:
                        value = reference
                if value:
                    add('inspection_date', value, date_box, reading)
                    break
    return list({(candidate.field, candidate.value): candidate for candidate in found}.values())

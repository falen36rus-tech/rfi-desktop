"""Read short selections and preserve manually selected RD codes."""

from functools import lru_cache
from io import BytesIO
from PIL import Image, ImageOps


@lru_cache(maxsize=1)
def _requisite_ocr_engine():
    return LocalOCREngine()


def _read_requisite_region(path, number, bbox, angle):
    with fitz.open(path) as pdf:
        page = pdf[number - 1]
        rect = fitz.Rect(bbox) & page.rect
        if rect.is_empty:
            return ''
        native = page.get_text('text', clip=rect * page.derotation_matrix, sort=True).strip()
        if native and '\ufffd' not in native:
            return native
        scale = min(6, 3500 / max(rect.width, rect.height))
        pixels = page.get_pixmap(matrix=fitz.Matrix(scale, scale).prerotate(angle),
                                 clip=rect, colorspace=fitz.csRGB, alpha=False)

    image = Image.frombytes('RGB', (pixels.width, pixels.height), pixels.samples)
    if image.width >= 2 * image.height:
        # Exclude table rules along the upper and lower edges of a short crop.
        gray = image.convert('L')
        edge = image.height // 5
        top = 0
        bottom = image.height
        for y in range(edge):
            if sum(gray.crop((0, y, image.width, y + 1)).histogram()[:225]) > image.width * .75:
                top = y + 1
        for y in range(image.height - 1, image.height - edge - 1, -1):
            if sum(gray.crop((0, y, image.width, y + 1)).histogram()[:225]) > image.width * .75:
                bottom = y
        ink_rows = [
            y for y in range(top, bottom)
            if sum(gray.crop((0, y, image.width, y + 1)).histogram()[:125]) > image.width * .015
        ]
        if ink_rows:
            margin = max(2, image.height // 18)
            top = max(top, ink_rows[0] - margin)
            bottom = min(bottom, ink_rows[-1] + margin + 1)
        image = image.crop((0, top, image.width, bottom))
    image = ImageOps.expand(image, border=12, fill='white')
    stream = BytesIO()
    image.save(stream, format='PNG')
    data = stream.getvalue()
    engine = _requisite_ocr_engine()
    result = engine.recognize(data)
    if not result.words and pixels.width >= 2 * pixels.height:
        result = engine.recognize_line(data)
    return ' '.join(word.text for word in result.words)


_region_value_before_manual_rd = _requisite_region_value


def _requisite_region_value(field, text):
    value = _region_value_before_manual_rd(field, text)
    if not value and re.fullmatch(r'rd_code(?:__\d+)?', field):
        # The operator chose the exact fragment. Legacy forms may use other
        # identifiers, so the automatic NVK rule must not discard this text.
        return ' '.join(text.split()) if any(char.isalnum() for char in text) else ''
    return value


_region_result_before_format_notice = _RequisiteRegionResult.apply


def _apply_region_with_format_notice(self, result):
    document, _, _, field, previous, raw, error = result
    window = self.window
    if (not error and raw.strip() and not _requisite_region_value(field, raw)
            and window._doc() is document and window.project.header.get(field, '') == previous):
        window._requisite_region_busy = False
        window.statusBar().showMessage('Текст прочитан, но не подходит для реквизита: ' + ' '.join(raw.split())[:100], 9000)
        return
    return _region_result_before_format_notice(self, result)


_RequisiteRegionResult.apply = _apply_region_with_format_notice



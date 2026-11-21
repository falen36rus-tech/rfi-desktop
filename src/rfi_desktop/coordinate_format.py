"""Display/export alphabet and separators; never change measured numbers."""
import re

# The agreed grid alphabet is Latin A and Cyrillic Б. OCR B/В are axis Б.
_AXES = str.maketrans({'А': 'A', 'B': 'Б', 'Б': 'Б', 'В': 'Б', 'С': 'C', 'Е': 'E',
                     'Н': 'H', 'К': 'K', 'М': 'M', 'О': 'O', 'Р': 'P',
                     'Т': 'T', 'Х': 'X', 'У': 'Y'})


def coordinate_field(key):
    return key.startswith(('section_coordinate_', 'work_coordinates_', 'coordinates_')) or bool(
        re.fullmatch(r'scheme_point(?:__\d+){0,2}', key))


def format_coordinate(value):
    text = re.sub(r'\s+', '', str(value or ''))
    text = re.sub('[‐‑‒–—−]', '-', text)
    return re.sub(r'(?<=\d)[A-Za-zА-Яа-яЁё](?=\+)',
                  lambda match: match[0].upper().translate(_AXES), text)


def format_header(header):
    return {key: format_coordinate(value) if coordinate_field(key) else value
            for key, value in header.items()}

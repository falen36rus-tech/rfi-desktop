"""The normal page OCR supplies section labels without a coordinate-only pass."""

from .coordinate_format import coordinate_field


def is_retired_coordinate(field):
    base = field.split('__', 1)[0]
    return coordinate_field(field) or base == 'coordinate_range'


def probe_scheme_coordinates(document, engine, cancel_event=None):
    return None


def prefer_scheme_coordinates(documents, candidates):
    return [candidate for candidate in candidates if not is_retired_coordinate(candidate.field)]


def scheme_only_candidates(document, candidates):
    return [candidate for candidate in candidates if not is_retired_coordinate(candidate.field)]

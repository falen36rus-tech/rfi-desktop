from .coordinate_format import format_header as _format_transfer_header
_coordinate_previous_build_package = build_package
def build_package(header, state, catalog, document_id=''):
    return _coordinate_previous_build_package(_format_transfer_header(header), state, catalog, document_id)

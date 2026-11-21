"""Use the PDF-backed work basis during common-file lookup."""

_common_values_before_pdf_work = _common_values


def _common_values(row, project):
    values = _common_values_before_pdf_work(row, project)
    values.pop('work_name', None)
    return values

from .civil import REMOVED_CIVIL_FIELDS, civil_reference_directory

_civil_reference_directory = civil_reference_directory
_populate_candidates_before_civil_catalog = MainWindow._populate_candidates


def _populate_candidates_with_civil_catalog(self):
    if _civil_project(self.project):
        self.project.candidates[:] = [
            candidate for candidate in self.project.candidates if candidate.field not in REMOVED_CIVIL_FIELDS
        ]
    return _populate_candidates_before_civil_catalog(self)


MainWindow._populate_candidates = _populate_candidates_with_civil_catalog

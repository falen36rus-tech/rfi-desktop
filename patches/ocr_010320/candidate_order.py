_populate_candidates_before_sort = MainWindow._populate_candidates


def _populate_candidates_in_header_order(self):
    ranks = {key: number for number, (key, _) in enumerate(header_layout(self.project))}
    self.project.candidates.sort(key=lambda candidate: ranks.get(candidate.field, len(ranks)))
    _populate_candidates_before_sort(self)


MainWindow._populate_candidates = _populate_candidates_in_header_order

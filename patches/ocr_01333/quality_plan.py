"""Retire the old register provenance when an operator accepts a PDF plan."""

_accept_before_quality_plan_provenance = MainWindow.accept_candidate


def _accept_quality_plan(self):
    index = self.candidates_table.currentRow()
    candidate = self.project.candidates[index] if 0 <= index < len(self.project.candidates) else None
    result = _accept_before_quality_plan_provenance(self)
    if candidate and candidate.field == 'quality_plan' and candidate.selected:
        if self.project.header.get('quality_plan') == candidate.value:
            state = _common_state(self.project)
            if 'quality_plan' in state.get('values', {}):
                del state['values']['quality_plan']
                self.project.header[_COMMON_STATE] = json.dumps(state, ensure_ascii=False)
    return result


MainWindow.accept_candidate = _accept_quality_plan

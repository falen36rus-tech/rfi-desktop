"""Use PDF candidates as the source of the RFI quality plan."""

_quality_plan_previous_common_values = _common_values


def _common_values(row, project):
    values = _quality_plan_previous_common_values(row, project)
    values.pop('quality_plan', None)
    return values


_quality_plan_previous_lookup = MainWindow._nv_lookup


def _quality_plan_lookup(self, document_id, number, attempt=0):
    if attempt == 0 and number and document_id in self.project.document_states:
        scoped = workspace.view(self.project, document_id)
        if scoped.header.get('rfi_number') == number:
            state = _common_state(scoped)
            imported = state.get('values', {})
            changed = 'quality_plan' in imported
            if changed:
                old_plan = imported.pop('quality_plan')
                if scoped.header.get('quality_plan') == old_plan:
                    scoped.header.pop('quality_plan', None)
                    scoped.header_originals.pop('quality_plan', None)
                    for candidate in scoped.candidates:
                        if candidate.field == 'quality_plan':
                            candidate.selected = False
                scoped.header[_COMMON_STATE] = json.dumps(state, ensure_ascii=False)

            hidden = _requisite_settings(scoped).get('hidden', [])
            if not scoped.header.get('quality_plan') and 'quality_plan' not in hidden:
                plans = {candidate.value.strip() for candidate in scoped.candidates
                         if candidate.field == 'quality_plan' and candidate.value.strip()}
                if len(plans) == 1:
                    scoped.header['quality_plan'] = plans.pop()
                    changed = True
            if changed:
                workspace.put(self.project, document_id, scoped)
                self._mark_dirty()
    return _quality_plan_previous_lookup(self, document_id, number, attempt)


MainWindow._nv_lookup = _quality_plan_lookup

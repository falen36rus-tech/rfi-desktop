"""Common Excel is a lookup source, not a list of fields to display wholesale."""
_FORM_COMMON_FIELDS = frozenset({
    'rfi_number', 'inspection_date', 'inspector', 'inspector_position',
    'contractor', 'brigade', 'work_name', 'quality_plan', 'control_point',
    'inspection_location', 'inspection_status', 'comments',
})


def _form_common_field(key):
    if key in _FORM_COMMON_FIELDS:
        return True
    return bool(re.fullmatch(
        r'(?:section_from|section_to|section_coordinate_from|section_coordinate_to|'
        r'material|material_size|material_unit|quantity_design|quantity_rfi|'
        r'coordinates_from|coordinates_to)(?:__\d+)?', key))


_form_previous_common_values = _common_values
def _common_values(row, project):
    # Preserve established parsing, normalization and material matching, then
    # explicitly whitelist destination fields rather than importing every column.
    return {key: value for key, value in _form_previous_common_values(row, project).items()
            if _form_common_field(key)}


# These used to be offered in the add-requisite list as well as auto-imported.
for _form_key in list(HEADER_FIELDS):
    if _form_key.startswith('common_') or _form_key == 'inspection_time':
        HEADER_FIELDS.pop(_form_key, None)


def _form_prune_common_fields(project):
    removed = {key for key in project.header
               if key.startswith('common_') or key == 'inspection_time'}
    for key in removed:
        project.header.pop(key, None)
        project.header_originals.pop(key, None)
    if removed:
        state = _common_state(project)
        if state:
            state['values'] = {key: value for key, value in state.get('values', {}).items()
                               if _form_common_field(key)}
            project.header[_COMMON_STATE] = json.dumps(state, ensure_ascii=False)
    return bool(removed)


_form_previous_lookup = MainWindow._nv_lookup
def _form_lookup(self, document_id, number, attempt=0):
    if document_id in self.project.document_states:
        scoped = workspace.view(self.project, document_id)
        if _form_prune_common_fields(scoped):
            workspace.put(self.project, document_id, scoped)
            if self.project.active_document_id == document_id:
                self._refresh_document_fields()
    return _form_previous_lookup(self, document_id, number, attempt)
MainWindow._nv_lookup = _form_lookup


_form_previous_init = MainWindow.__init__
def _form_init(self, *args, **kwargs):
    _form_previous_init(self, *args, **kwargs)
    changed = False
    for document_id in list(self.project.document_states):
        scoped = workspace.view(self.project, document_id)
        if _form_prune_common_fields(scoped):
            workspace.put(self.project, document_id, scoped)
            changed = True
    if changed:
        self._refresh_document_fields()
MainWindow.__init__ = _form_init

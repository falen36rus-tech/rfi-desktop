_previous_section_format_layout = header_layout


def header_layout(project):
    for key, value in project.header.items():
        if value and _SECTION_REQUISITE_PATTERN.fullmatch(key):
            project.header[key] = _section_node(value)
    for candidate in project.candidates:
        if candidate.value and _SECTION_REQUISITE_PATTERN.fullmatch(candidate.field):
            candidate.value = _section_node(candidate.value)
    return _previous_section_format_layout(project)

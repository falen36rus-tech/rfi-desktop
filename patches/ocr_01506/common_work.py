"""Shared work titles selected by the plan and its ITP activity code."""

import json
import re
import sys
from pathlib import Path
from functools import lru_cache


def catalogue_path():
    app = Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path.cwd()
    shared = app.parent.parent / 'reference' if app.parent.name.startswith('release_') else app / 'reference'
    path = shared / 'Виды работ общие.xls'
    return path if path.is_file() else app / 'reference' / 'Виды работ общие.xls'


@lru_cache(maxsize=4)
def _load(path, size, modified):
    import xlrd
    book = xlrd.open_workbook(path, on_demand=True)
    try:
        records = []
        for sheet in book.sheets():
            for number in range(1, sheet.nrows):
                if sheet.ncols >= 4:
                    code, plan, title, english = (str(sheet.cell_value(number, column)).strip() for column in range(4))
                    if code and plan and title:
                        records.append(dict(code=code, plan=plan, title=title, english=english))
        return records
    finally:
        book.release_resources()


def _plan(value):
    return re.sub(r'\s+', '', str(value)).upper().replace('_', '-')


def titles_for(document):
    from .civil import _page_items, _printed_plan

    path = catalogue_path()
    try:
        stat = path.stat()
        records = _load(str(path), stat.st_size, stat.st_mtime_ns)
    except (OSError, ValueError, KeyError) as error:
        document.warnings.append('Общий справочник оснований работ: ' + str(error))
        return {}
    plans = {_plan(value) for page in document.pages if page.method != 'skipped'
             if (value := _printed_plan(_page_items(page))[0])}
    exact = [row for row in records if _plan(row['plan']) in plans]
    if not exact and plans:
        bases = {re.sub(r'-\d{2}$', '', plan) for plan in plans}
        exact = [row for row in records if re.sub(r'-\d{2}$', '', _plan(row['plan'])) in bases]
    choices = {}
    for row in exact if plans else records:
        code = row['code'].strip().replace(',', '.')
        if not re.fullmatch(r'\d+(?:\.\d+)+', code):
            continue
        choices.setdefault(code, set()).add(code + ' ' + ' '.join(row['title'].split()))
    return {code: next(iter(values)) for code, values in choices.items() if len(values) == 1}


def resolve(result, engine=None, cancel_event=None):
    from .civil import _civil_activity_sources, _page_items
    from .models import Candidate

    titles = titles_for(result.document)
    matches = {}
    for page in result.document.pages:
        if page.method in {'skipped', 'error'} or page.kind == 'diagram':
            continue
        for code, evidence in _civil_activity_sources(result.document, page, _page_items(page), titles, engine, cancel_event):
            matches.setdefault(titles[code], evidence)
    if matches:
        result.candidates = [c for c in result.candidates if c.field != 'work_name'] + [
            Candidate('work_name', title, [evidence], True, 'Наименование из справочника по номеру пункта ПИИ')
            for title, evidence in matches.items()
        ]

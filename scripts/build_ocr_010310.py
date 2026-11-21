from pathlib import Path
import re

root = Path.cwd()
patches = root / 'patches/ocr_010310'
shared = (patches / 'sections.py').read_text(encoding='utf-8')
ui = (root / 'patches/ocr_01039/ui.py').read_text(encoding='utf-8')
start = ui.index('def _nv_prepare_sections')
end = ui.index('_nv_init_previous', start)
ui = ui[:start] + shared + '\n' + (patches / 'section_ui.py').read_text(encoding='utf-8') + '\n\n' + ui[end:]
ui = ui.replace("Path.cwd()/'release_01039/RFI_Desktop'", "Path.cwd()/'release_010310/RFI_Desktop'")

builder = (root / 'scripts/build_ocr_01039.py').read_text(encoding='utf-8')
builder = builder.replace('rollback_01039', 'rollback_010310')
builder = builder.replace("dst=root/'release_01039/RFI_Desktop'", "dst=root/'release_010310/RFI_Desktop'")
builder = builder.replace('0.10.3.9', '0.10.3.10')
builder = builder.replace("Path('release_01038/RFI_Desktop/reference/", "Path('release_01039/RFI_Desktop/reference/")
line = next(line for line in builder.splitlines() if line.startswith("startup_patch+='\\n'+Path('patches/ocr_01039"))
extraction = shared + '\n' + (patches / 'extraction.py').read_text(encoding='utf-8')
builder = builder.replace(line, 'startup_patch+=' + repr('\n' + ui) +
                          '\nextraction_patch+=' + repr('\n' + extraction))
builder += "\ninfo['changes'].append('Участок от и участок до; русская строка при совпадении, короткий дефис в обозначениях')\n"
builder += "(dst/'BUILD_INFO.json').write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf-8')\n"
exec(compile(builder, __file__, 'exec'))

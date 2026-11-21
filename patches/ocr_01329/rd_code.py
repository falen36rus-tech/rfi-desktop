"""Keep the NVK discipline segment in the RD code from the common register."""

_RD_CODE_WITH_DISCIPLINE = re.compile(
    r'(?P<base>\bGCC(?:\s*-\s*[A-Z0-9]+){5})(?P<discipline>\s*-\s*NVK\b)?'
)


def _card_rd_codes(text):
    text = re.sub('[‐‑‒–—−]', '-', str(text or '')).upper()
    codes = {}
    for match in _RD_CODE_WITH_DISCIPLINE.finditer(text):
        base = re.sub(r'\s+', '', match['base'])
        if match['discipline']:
            codes[base] = base + '-NVK'
        else:
            codes.setdefault(base, base)
    return list(codes.values())

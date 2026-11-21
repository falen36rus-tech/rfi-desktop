"""Use the same network mapping for the RFI form and drawings."""

NETWORK_NAMES.update(PW='Хозяйственно-питьевой водопровод', SD='Бытовая канализация')
_NETWORK_PATTERNS['PW'] = re.compile(r'\b(?:(?:хозяйственно\s*[-‐‑‒–—−]\s*)?питьевой\s+водопровод|питьевая\s+вода)\b', re.I)
_NETWORK_PATTERNS['SD'] = re.compile(r'\bбытовая\s+канализация\b', re.I)
_network_codes = '|'.join(NETWORK_NAMES)
_NETWORK_CODE_IN_CELL = re.compile(
    rf'\b(?:{_NETWORK_MARKER}\s*[:№]?\s*({_network_codes})\b|'
    rf'({_network_codes})\s+network\b|'
    rf'NVK\s*[-–—]\s*({_network_codes})\s*[-–—]\s*\d+\b)', re.I)
_NETWORK_CODE_ON_DRAWING = re.compile(rf'\b{_NETWORK_MARKER}\s*[:№]?\s*({_network_codes})\b', re.I)


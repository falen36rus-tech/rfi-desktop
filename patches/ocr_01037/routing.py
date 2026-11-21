import threading as _manual_threads
_manual_page_scope=_manual_threads.local()
_cert_previous_classifier=classify_page
EXCLUDED.add('certificate')
LABELS['certificate']='Паспорт / свидетельство / сертификат'
def classify_page(record,previous_kind='unknown',previous_group='',incoming_groups=(),required_groups=()):
    original=_cert_previous_classifier(record,previous_kind,previous_group,incoming_groups,required_groups)
    if getattr(_manual_page_scope,'enabled',False):
        return Decision('unknown' if original.excluded else original.kind,'Принудительное сканирование выбранного листа',original.group)
    text=record.text or '\n'.join(e.text for e in record.evidence)
    ru=_cyr(text);en=_latin(text)
    request=bool(re.search(r'запрос\s+на\s+(?:проведение|проведения)\s+контрол|request\s*for\s*inspection',ru+' '+en,re.I))
    request=request or bool(original.kind=='rfi' and re.search(r'ct[- ]pr[o0][- ]00703',en,re.I))
    if not request:
        title_ru=any(re.match(r'^\s*(?:технический\s+)?(?:паспорт|свидетельство|сертификат)\b',line,re.I) for line in ru.splitlines() if len(line)<160)
        title_en=any(re.match(r'^\s*(?:(?:quality|material\s+test|inspection|test)\s+)?(?:certificate|passport)\b',line,re.I) for line in en.splitlines() if len(line)<160)
        if title_ru or title_en:return Decision('certificate','Заголовок паспорта, свидетельства или сертификата: исключено из извлечения',original.group)
        if previous_kind=='certificate' and original.kind=='unknown':return Decision('certificate','Продолжение паспорта/сертификата: пропуск до следующего RFI/схемы',previous_group)
    return original
ROUTING_VERSION=ROUTING_VERSION+'-certificates-v1'

"""Conservative content routing: keep RFI/schemes, omit weld logs/incoming acts."""
from dataclasses import dataclass
import re
from difflib import SequenceMatcher

from .models import Evidence, PageRecord
from .form_parser import _items

ROUTING_VERSION = 'rfi-schemes-no-weld-no-incoming-v3'
EXCLUDED = {'welding_log','incoming_control'}
LABELS = {'rfi':'Запрос на контроль / согласование', 'diagram':'Схема',
          'supporting_report':'Заключение / протокол контроля',
          'welding_log':'Журнал сварочных работ', 'incoming_control':'Входной контроль',
          'unknown':'Тип не определён — полная обработка'}


@dataclass
class Decision:
    kind: str = 'unknown'
    reason: str = 'Нет однозначных признаков исключаемого документа'
    group: str = ''

    @property
    def excluded(self):
        return self.kind in EXCLUDED


def _cyr(text):
    return text.translate(str.maketrans('ABCEHKMOPTXYabcehkmoptxy','АВСЕНКМОРТХУавсенкмортху')).casefold()


def _latin(text):
    return text.translate(str.maketrans('АВСЕНКМОРТХУавсенкмортху','ABCEHKMOPTXYabcehkmoptxy')).casefold()


def classify_page(record, previous_kind='unknown', previous_group='', incoming_groups=(), required_groups=()):
    items = _items(record)
    height = record.width if (record.rotation+record.ocr_rotation)%180 else record.height
    top = '\n'.join(i.text for i in sorted(items,key=lambda i:(i.box[1],i.box[0])) if i.box[1] < height*.4)
    whole = '\n'.join(i.text for i in sorted(items,key=lambda i:(i.box[1],i.box[0]))) or record.text
    if not top and not items:
        top = '\n'.join(record.text.splitlines()[:10])
    ru, en = _cyr(top), _latin(top)
    all_ru, all_en = _cyr(whole), _latin(whole)
    identifiers = re.findall(r'rf[i1l]\s*(?:no\.?|number|№)?\s*[-_:#=]*\s*(\d{3,})',all_en)
    structured = r'\b[a-z0-9]{2,}(?:-[a-z0-9]+)+-rf[i1l]-(\d{3,})'
    header_ids = re.findall(structured,en)
    footer_ids = re.findall(structured,all_en)
    group = header_ids[0] if header_ids else (footer_ids[-1] if footer_ids else (identifiers[-1] if identifiers else ''))
    def result(kind,reason):
        return Decision(kind,reason,group or (previous_group if kind=='incoming_control' else ''))
    # Incoming inspection can use the same RFI cover sheet as installation work.
    # Use the stated activity, not the request title or its filename.
    incoming_activity = False
    for line in whole.splitlines():
        numbered = bool(re.match(r'^\s*\[?\d+[. ]\d+',line))
        r = re.sub(r'^\s*\d+(?:\.\d+)*[.)]?\s*','',_cyr(line)).strip()
        e = re.sub(r'^\s*\d+(?:\.\d+)*[.)]?\s*','',_latin(line)).strip()
        if (re.match(r'входн\w*\s+контрол',r) or re.match(r'(?:supplied\s+materials?\s+incoming\s+contro[li]|incoming\s+(?:inspection|control)\s+of)',e)):
            incoming_activity = True
        words = re.findall(r'[а-яa-z]+',r)
        eng = re.findall(r'[a-z]+',e)
        if numbered and len(words)>=2:
            if SequenceMatcher(None,words[0],'входной').ratio()>.65 and SequenceMatcher(None,words[1],'контроль').ratio()>.65:
                incoming_activity=True
        if numbered and eng and SequenceMatcher(None,eng[0],'supplied').ratio()>.7 and 'incoming' in e and re.search(r'contr',e):
            incoming_activity=True
    if not incoming_activity and (re.search(r'(?m)^\s*(?:запрос\s+на\s+(?:проведение|проведения)\s+контроля)',all_ru)
            or re.search(r'(?m)^\s*request\s*for\s*inspection',all_en)):
        return result('rfi','Обнаружен заголовок запроса на проведение контроля')
    # A reference to an as-built drawing inside a weld-test report is not the
    # drawing itself. Keep the report for ordinary OCR, never send it to vision.
    report_results=bool(re.search(r'результат\w*\s+контрол|control\s+results',all_ru+' '+all_en))
    report_lab=bool(re.search(r'лаборатор|laborator|testing\s+done',all_ru+' '+all_en))
    report_joints=bool(re.search(r'способ\s+сварки|welding\s+method|welded\s+joint',all_ru+' '+all_en))
    if report_results and report_lab and report_joints:
        return result('supporting_report','Таблица результатов лабораторного контроля со ссылкой на схему; не сама схема')
    if re.search(r'fabrication\s+material',all_en) and (re.search(r'component\s+description',all_en) or re.search(r'описание\s+компонента',all_ru)):
        return result('diagram','Спецификация компонентов исполнительной схемы FABRICATION MATERIAL')
    # A possible scheme takes precedence over a log/act. Unknown pages are kept.
    for line in whole.splitlines():
        r,e = _cyr(line), _latin(line)
        if (re.search(r'схем[аы]\b',r) or re.search(r'\b(?:scheme|diagram)\b|as[- ]built\s+drawing',e)):
            if not re.search(r'^(?:\s*\d+[.)]?\s*)?(?:см\.?|по|согласно|смотри)\s+схем',r):
                return result('diagram','Есть признаки схемы; страница сохраняется для полной обработки')
    if re.search(r'услов\w*.{0,20}обозн[ао]ч',all_ru,re.S) and re.search(r'коо?рдинат|строительн\w*\s+сетк',all_ru):
        return result('diagram','Условные обозначения и координатная сетка схемы')
    if incoming_activity:
        return result('incoming_control','Вид контроля указан как входной контроль материалов')
    qc_role = bool(re.search(r'qc\s*inspector',all_en) or re.search(r'инспектор.{0,45}качества.{0,25}субподрядчика',all_ru,re.S))
    inspection_result = bool(re.search(r'result\s+of\s+inspection',all_en) or 'результат инспекции' in all_ru)
    request_form = bool(re.search(r'ct[- ]pr[o0][- ]00703',all_en))
    if group in required_groups and request_form and qc_role:
        return result('rfi','Подписи и результаты основного запроса на контроль')
    if group in incoming_groups and (request_form or qc_role or re.search(r'паспорт|сопроводительн',all_ru)):
        return result('incoming_control','Продолжение ранее определённого входного контроля')
    if (re.search(r'журнал.{0,45}свароч|свароч.{0,30}журнал',all_ru,re.S)
            or re.search(r'welding.{0,30}(?:log|journal)|(?:log|journal).{0,30}welding',en,re.S)):
        return result('welding_log','Заголовок журнала сварочных работ')
    if re.search(r'список.{0,80}персонал',all_ru,re.S) and re.search(r'сварочн\w*\s+работ',all_ru):
        return result('welding_log','Список персонала в составе журнала сварочных работ')
    if re.search(r'список\s+сварщик',all_ru):
        return result('welding_log','Список сварщиков в составе журнала сварочных работ')
    weld_columns = [r'клеймо',r'атмосферн',r'марк[аи].{0,18}примен',
                    r'подпи[сш].{0,25}свар',r'соединяем',r'сдаче.{0,15}приемке']
    if sum(bool(re.search(pattern,all_ru,re.S)) for pattern in weld_columns)>=3:
        return result('welding_log','Характерные графы журнала сварочных работ')
    if (re.search(r'акт[ауе]?\s*а?вк\b',all_ru) or re.search(r'входн\w*.{0,35}контрол',ru,re.S)
            or re.search(r'incoming.{0,30}(?:inspection|control)',en,re.S)):
        return result('incoming_control','Заголовок акта/формы входного контроля')
    if 'сопроводительн' in ru and 'документац' in ru and 'материал' in ru:
        return result('incoming_control','Таблица материалов и сопроводительной документации входного контроля')
    if re.search(r'товар\s+(?:принят|получен)\s+на\s+склад',all_ru):
        return result('incoming_control','Табличное продолжение приёмки материалов с отметкой склада')
    if previous_kind == 'incoming_control':
        qty_count = len(re.findall(r'\d+\s*(?:pcs|шт|рсs)',all_en+' '+all_ru))
        same_group = bool(group and previous_group and group==previous_group)
        if request_form and (same_group or not group) and (qc_role or inspection_result or qty_count>=3):
            return result('incoming_control','Продолжение формы входного контроля материалов')
        if inspection_result and not qc_role:
            return result('incoming_control','Продолжение перечня материалов с блоком результата входного контроля')
        if re.search(r'составил',all_ru) and re.search(r'менеджер\s+по\s+(?:материал|качеств)',all_ru):
            return result('incoming_control','Подписанное продолжение перечня материалов входного контроля')
        if len(re.findall(r'паспорт\s*(?:издел|[- ]сертификат)|сертификат\s+(?:качеств|соответств)',all_ru)) >= 3:
            return result('incoming_control','Продолжение перечня паспортов и сертификатов входного контроля')
    if group in required_groups and request_form:
        return result('rfi','Продолжение ранее найденного запроса на контроль')
    if qc_role and (inspection_result or previous_kind == 'rfi'):
        return result('rfi','Продолжение запроса: результаты и подписи инспекторов QC')
    incoming_columns = [r'документ.{0,12}качеств',r'завод.{0,12}изготов|производител',
                        r'дат[аы].{0,12}изготов',r'номер.{0,12}партии|номер.{0,12}паспорт',
                        r'результат.{0,20}входн',r'предъявлен.{0,30}контрол']
    score = sum(bool(re.search(pattern,ru,re.S)) for pattern in incoming_columns)
    if score >= 4 or (previous_kind == 'incoming_control' and score >= 2):
        return result('incoming_control','Табличное продолжение сведений входного контроля')
    if previous_kind == 'welding_log':
        if re.search(r'список|допускной\s+лист',all_ru) and re.search(r'аттестац|к\s+сварке',all_ru):
            return result('welding_log','Продолжение сведений о персонале журнала сварочных работ')
        weld_columns = [r'дат[аы]|выполнен\w*\s+работ',r'клеймо',r'сварщик',r'присадоч|электрод',r'атмосферн|режим']
        if sum(bool(re.search(p,all_ru,re.S)) for p in weld_columns) >= 3:
            return result('welding_log','Продолжение таблицы журнала сварочных работ')
    if ('qc inspector' in all_en or 'инспектор' in all_ru) and ('representative' in all_en or 'представитель' in all_ru):
        return result('rfi','Страница согласования и подписей инспекции')
    return result('unknown','Нет однозначных признаков исключаемого документа')


class RoutingContext:
    def __init__(self):
        self.previous_kind='unknown'
        self.previous_group=''
        self.incoming_groups=set()
        self.required_groups=set()

    def classify(self,record):
        return classify_page(record,self.previous_kind,self.previous_group,self.incoming_groups,self.required_groups)

    def remember(self,decision):
        self.previous_kind=decision.kind
        self.previous_group=decision.group
        if decision.group and decision.kind=='incoming_control':
            self.incoming_groups.add(decision.group)
        if decision.group and decision.kind=='rfi':
            self.required_groups.add(decision.group)


def screen_page(pdf_page, engine, document_id, number, context=None, cancel_event=None):
    """Read short header/footer clips, never the dense body of an excluded table."""
    import fitz
    rect = pdf_page.rect
    context = context or RoutingContext()
    scale = min(2.0,1200/max(1,rect.width))
    record = PageRecord(number=number,width=rect.width,height=rect.height,
                        rotation=pdf_page.rotation,ocr_rotation=(-pdf_page.rotation)%360,method='screen')
    def read(clip):
        pix = pdf_page.get_pixmap(matrix=fitz.Matrix(scale,scale),clip=clip,alpha=False,colorspace=fitz.csRGB)
        result = engine.recognize(pix.tobytes('png'),cancel_event=cancel_event)
        for word in result.words:
            box = tuple((v+(pix.x if i%2==0 else pix.y))/scale for i,v in enumerate(word.bbox))
            record.evidence.append(Evidence(document_id,number,box,word.text,'page-screen'))
        record.text = '\n'.join(e.text for e in record.evidence)
    read(fitz.Rect(0,0,rect.width,rect.height*.32))
    decision = context.classify(record)
    if decision.kind == 'rfi' or (decision.kind == 'unknown' and context.previous_kind == 'incoming_control'):
        read(fitz.Rect(0,rect.height*.32,rect.width,rect.height*.58))
        decision = context.classify(record)
    if decision.excluded:
        # A scheme title block can be at the bottom, outside the log/act header.
        read(fitz.Rect(0,rect.height*.76,rect.width,rect.height))
        decision = context.classify(record)
    return record,decision

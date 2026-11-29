"""Bounded local extraction and conservative mapping; no database or model execution here."""
import json
import re
from datetime import date

HEADER = {'contract_no':'合同编号', 'merchant_name':'乙方签约主体全称', 'brand_name':'品牌',
          'signed_on':'签约日期', 'lease_start':'租期开始日', 'lease_end':'租期结束日',
          'handover_date':'实际交付日（有明确变更按变更，否则按约定交付日）',
          'opening_date':'实际开业日（有明确变更按变更，否则按约定开业日）', 'deposit_amount':'押金金额'}
TABLES = {
    'units': {'unit':'铺位编号', 'leased_area':'合同计租面积'},
    'charge_rules': {'charge_label':'费用名称', 'charge_type':['租金','物业费','推广费','其他固定费用'],
        'effective_from':'收费开始日期', 'effective_to':'收费结束日期',
        'pricing_basis':['固定月额','元/平方米/月','元/平方米/日'], 'rate':'月额或单位价格',
        'charge_area':'该费用计费面积', 'period_mode':['自然月','合同锚定月'], 'period_day':'计费月开始日',
        'proration':['当月实际天数','固定30天','完整计费周期实际天数','实际天数乘日单价','按条款人工确认'],
        'tax_basis':['含税','未税','待确认']},
    'concessions': {'charge_label':'费用名称', 'reduction_type':['全免','按比例减免','定额减免'],
        'reduction_percent':'减掉的百分比', 'reduction_amount':'减免金额',
        'amount_basis':['每收费期','整个减免区间合计'], 'start_basis':['固定日期','实际交付日','实际开业日','租期开始日'],
        'start_date':'固定开始日期', 'end_date':'固定结束日期', 'duration':'时长', 'duration_unit':['天','日历月'],
        'include_event_day':'是否明确包含起算当天，未明确必须null'},
    'payment_rules': {'charge_label':'费用名称', 'payment_cycle':['月付','双月付','季付','半年付','年付'],
        'cycle_anchor':'明确的首期开始日期', 'due_basis':['期初前N天','期末后N天','指定月份固定日'],
        'due_days':'提前或延后天数', 'due_month_offset':'相对期初月份偏移', 'due_day':'固定交租日',
        'short_month_policy':['取当月最后一天','报错等待确认'], 'first_due_override':'首期特殊付款日期'}
}
NUMBERS = {'deposit_amount','leased_area','rate','charge_area','reduction_percent','reduction_amount'}
INTS = {'period_day','duration','due_days','due_month_offset','due_day'}
DATES = {'signed_on','lease_start','lease_end','handover_date','opening_date','effective_from','effective_to','start_date','end_date','cycle_anchor','first_due_override'}
DETAILS = {
    'reduction_type':'免租N天或免租期内不收租金=全免；减半或折扣=按比例减免；仅明确减掉某金额才是定额减免。天数不是金额。',
    'amount_basis':'仅定额减免且原文明确每期或整个区间金额时填写；全免或比例减免必须null',
    'effective_from':'本费用明确约定的收费开始日期；不能替换为实际交付日或免租结束日；未明确则null',
    'effective_to':'本费用明确约定的收费结束日期；未明确则null',
    'period_day':'仅合同锚定月的每期开始日；自然月或未约定必须null',
    'cycle_anchor':'首个付款周期开始的具体年月日，不能填“期初”；原文没有具体日期则null',
    'due_days':'仅期初前N天或期末后N天的N；固定日算法为null',
    'due_day':'仅指定月份固定日算法的每月几号；提前N天不能填成固定日，其他情况null',
    'due_month_offset':'仅指定月份固定日算法，明确当月为0、前月-1、后月1；其他算法或未明确为null',
    'short_month_policy':'仅原文明确约定月份没有该固定日时的处理方式才填写，否则null',
    'include_event_day':'是否明确计入事件当天；未约定或明确说未写明的必须null',
    'period_mode':'只有原文明确写出自然月或合同锚定月才填写，否则null',
    'tax_basis':'只有明确含税或未税才填写，否则null',
}

def field_schema(key, description):
    kind = 'number' if key in NUMBERS else 'integer' if key in INTS else 'boolean' if key == 'include_event_day' else 'string'
    result = {'type':[kind,'null']}
    if isinstance(description, list):
        result['enum'] = description + [None]
        result['description'] = '仅依据原文选择，未明确为null'
    else:
        result['description'] = description
    if key in DATES:
        result['pattern'] = r'^\d{4}-\d{2}-\d{2}$'
        result['description'] = str(description)+'，仅YYYY-MM-DD或null'
    if key in DETAILS:
        result['description'] = DETAILS[key]+('，日期格式YYYY-MM-DD' if key in DATES else '')
    return result

def object_schema(fields):
    props = {k:field_schema(k,v) for k,v in fields.items()}
    return {'type':'object','properties':props,'required':list(props),'additionalProperties':False}

SCHEMA = {'type':'object', 'properties':{
    'header':object_schema(HEADER),
    **{k:{'type':'array','items':object_schema(v)} for k,v in TABLES.items()},
    'warnings':{'type':'array','items':{'type':'string'}}
}, 'required':['header',*TABLES,'warnings'], 'additionalProperties':False}

def chunks(text, limit=1800, overlap=180):
    for start in range(0, len(text), limit-overlap):
        yield text[start:start+limit]

def validate_object(obj, fields, text):
    if not isinstance(obj, dict) or set(obj) != set(fields) | {'_quote'}:
        raise ValueError('模型字段结构不符合要求')
    quote = obj.get('_quote')
    compact = lambda s: re.sub(r'\s+', '', s)
    if not isinstance(quote, str) or (any(obj[k] is not None for k in fields) and
            (not quote.strip() or compact(quote) not in compact(text))):
        raise ValueError('模型条款依据无法在本段原文中找到，请重试或手工录入')
    for key, desc in fields.items():
        value = obj[key]
        if value is None:
            continue
        if key in NUMBERS | INTS:
            if isinstance(value, bool) or not isinstance(value, (int,float)) or not -1e12 < value < 1e12:
                raise ValueError('无效数字：'+key)
            if key in INTS and not isinstance(value,int):
                raise ValueError('需要整数：'+key)
        elif key == 'include_event_day':
            if not isinstance(value,bool): raise ValueError('无效布尔值')
        elif not isinstance(value,str) or len(value)>1000:
            raise ValueError('无效文字字段：'+key)
        if isinstance(desc,list) and value not in desc: raise ValueError('不支持的规则值：'+key)
        if key in DATES:
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value): raise ValueError('日期格式无效：'+key)
            date.fromisoformat(value)

def validate_result(result, text):
    if not isinstance(result,dict) or set(result) != set(SCHEMA['required']):
        raise ValueError('模型返回结构不完整')
    validate_object(result['header'],HEADER,text)
    for table, fields in TABLES.items():
        if not isinstance(result[table],list) or len(result[table])>80: raise ValueError('明细结构错误')
        for row in result[table]: validate_object(row,fields,text)
    if not isinstance(result['warnings'],list) or any(not isinstance(w,str) for w in result['warnings']):
        raise ValueError('核对提示结构错误')
    return result

def merge_results(results):
    merged = {'header':{}, **{k:[] for k in TABLES}, 'warnings':[], 'evidence':[]}
    conflicts=set()
    seen={k:set() for k in TABLES}
    for page, result in results:
        merged['evidence'].append({'page':page, **result})
        for key in HEADER:
            value=result['header'].get(key)
            if value is None or key in conflicts: continue
            if key in merged['header'] and merged['header'][key]!=value:
                merged['header'].pop(key); conflicts.add(key)
                merged['warnings'].append(f'{HEADER[key]}存在不同提取值，已留空，请查原件。')
            else: merged['header'][key]=value
        for table in TABLES:
            for row in result[table]:
                clean={k:v for k,v in row.items() if k!='_quote' and v is not None}
                if not clean: continue
                fingerprint=tuple(sorted(clean.items()))
                if fingerprint in seen[table]: continue
                seen[table].add(fingerprint)
                clean['clause_ref']=f'PDF第{page}页'
                clean['notes']=row['_quote']
                merged[table].append(clean)
        merged['warnings'].extend(result['warnings'])
    merged['warnings']=list(dict.fromkeys(merged['warnings']))
    return merged

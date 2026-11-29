"""Pure Word-template filling. No model, macro, network or money recalculation."""
from copy import deepcopy
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from io import BytesIO
import json
import re
from zipfile import ZipFile, ZIP_DEFLATED
from lxml import etree

FORMAT_VERSION='review-v1'
W='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
NS={'w':W}
TOKEN=re.compile(r'\{\{([a-z_][a-z_0-9.]*)\}\}')
from mall_ops.standard_template import template_bytes

def amount(value):
    try: value=Decimal(str(value))
    except (InvalidOperation,ValueError): raise ValueError('计划金额无效')
    if not value.is_finite() or value<0 or value!=value.quantize(Decimal('.01')):
        raise ValueError('计划金额必须是非负的两位小数，不在通知书中再次取整')
    return value

def fmt(value): return f'{amount(value):,.2f}'
def date_text(value): return str(value)[:10].replace('-','.')

def chinese_money(value):
    value=amount(value)
    if value>=Decimal('1000000000000'): raise ValueError('人民币大写暂支持万亿元以下金额')
    digits='零壹贰叁肆伍陆柒捌玖'
    def four(n):
        result='';zero=False
        for base,unit in [(1000,'仟'),(100,'佰'),(10,'拾'),(1,'')]:
            digit,n=divmod(n,base)
            if digit:
                if zero and result:result+='零'
                result+=digits[digit]+unit;zero=False
            elif result and n:zero=True
        return result
    integer=int(value);groups=[]
    while integer:groups.append(integer%10000);integer//=10000
    text='';gap=False
    for i in range(len(groups)-1,-1,-1):
        group=groups[i]
        if not group:
            if text:gap=True
            continue
        if text and (gap or group<1000):text+='零'
        text+=four(group)+['','万','亿'][i];gap=False
    text=(text or '零')+'元'
    cents=int(value*100)%100;jiao,fen=divmod(cents,10)
    if not cents:return text+'整'
    if jiao:text+=digits[jiao]+'角'
    elif fen:text+='零'
    if fen:text+=digits[fen]+'分'
    return text

def groups(rows):
    result={}
    for row in rows:
        key='|'.join(str(row.get(k) or '') for k in ('due_date','notice_date','delivery_time'))
        key=sha256(key.encode()).hexdigest()[:24]
        entry=result.setdefault(key,{'key':key,'due_date':str(row['due_date']),
            'notice_date':str(row['notice_date']),'delivery_time':str(row.get('delivery_time') or ''),'rows':[]})
        for field in ('base_amount','discount_amount','added_tax','payable_amount'):amount(row[field])
        if amount(row['base_amount'])-amount(row['discount_amount'])+amount(row['added_tax'])!=amount(row['payable_amount']):
            raise ValueError('计划行金额不平，请重新核对计划')
        entry['rows'].append(dict(row))
    for group in result.values():
        group['total']=str(sum((amount(r['payable_amount']) for r in group['rows']),Decimal(0)))
    return sorted(result.values(),key=lambda r:(r['due_date'],r['notice_date'],r['delivery_time']))

def build_payload(plan,lease,profile,group,notice_no,issue_date):
    total=amount(group['total'])
    if total==0: raise ValueError('本组全为零元，无需付款，不生成付款通知书')
    currency=plan['currency'];money_name='人民币' if currency=='CNY' else currency
    result={'notice_no':notice_no,'issue_date':date_text(issue_date),'due_date':date_text(group['due_date']),
        'merchant_name':plan.get('merchant_name') or '待核对商户名称',
        'contract_no':plan['contract_no'],'unit_names':'、'.join(str(r['unit']) for r in lease.get('units',[])),
        'issuer_name':profile.get('issuer_name') or lease.get('company') or '待填写出具单位',
        'payee_name':profile.get('payee_name') or '待填写',
        'bank_name':profile.get('bank_name') or '待填写',
        'bank_account':profile.get('bank_account') or '待填写',
        'contact_name':profile.get('contact_name') or '待填写',
        'contact_phone':profile.get('contact_phone') or '待填写',
        'currency':currency,'total':fmt(total),'money_name':money_name,
        'amount_words':chinese_money(total) if currency=='CNY' else money_name+' '+fmt(total),
        'review_banner':'格式核对样例  请勿据此付款',
        'source_reference':str(plan['name'])+' / '+FORMAT_VERSION,
        'rows':[]}
    for row in sorted(group['rows'],key=lambda r:(r['charge_label'],r['period_no'])):
        tax_note='含税' if row['tax_basis']=='含税' else f"未税，另计税率{Decimal(str(row.get('tax_rate') or 0)):g}%"
        result['rows'].append({'charge_label':f"{row['charge_label']}\n第{row['period_no']}期 · {tax_note}",
            'period':date_text(row['period_start'])+'\n至 '+date_text(row['period_end']),
            **{k:fmt(row[k]) for k in ('base_amount','discount_amount','added_tax','payable_amount')}})
    result['total_base']=fmt(sum((amount(r['base_amount']) for r in group['rows']),Decimal(0)))
    result['total_discount']=fmt(sum((amount(r['discount_amount']) for r in group['rows']),Decimal(0)))
    result['total_tax']=fmt(sum((amount(r['added_tax']) for r in group['rows']),Decimal(0)))
    notes=[]
    for row in group['rows']:
        if not amount(row['discount_amount']):continue
        segments=sorted((r for r in plan.get('calculation_details',[]) if r['charge_label']==row['charge_label']
            and int(r['period_no'])==int(row['period_no']) and Decimal(str(r.get('discount_unrounded') or 0))>0),key=lambda r:str(r['from_date']))
        # The plan is authoritative; details only locate the applicable dates.
        windows=[]
        from datetime import date,timedelta
        for s in segments:
            a,b=str(s['from_date'])[:10],str(s['to_date'])[:10]
            if windows and date.fromisoformat(a)==date.fromisoformat(windows[-1][1])+timedelta(days=1):windows[-1][1]=b
            else:windows.append([a,b])
        dates='、'.join(date_text(a)+'至'+date_text(b) for a,b in windows)
        notes.append(f"{row['charge_label']}第{row['period_no']}期减免{fmt(row['discount_amount'])}元"+('，适用日期'+dates if dates else '')+'。')
    result['reduction_note']=''.join(notes) or '本次费用无减免。'
    result['payment_note']=profile.get('payment_note') or '汇款时请注明合同编号及商户名称。付款后请将凭证提供给经办人员核对；如已支付，请联系核实。'
    return result



def merge_repeated_notes(cells):
    """Mirror the original vertically merged note only when adjacent rows share it."""
    start = 0
    while start < len(cells):
        end = start + 1
        note = cells[start][0]
        while note and end < len(cells) and cells[end][0] == note:
            end += 1
        if end - start > 1:
            for offset, (_, cell) in enumerate(cells[start:end]):
                props = cell.find('w:tcPr', NS)
                if props is None:
                    props = etree.Element('{'+W+'}tcPr')
                    cell.insert(0, props)
                tag = etree.SubElement(props, '{'+W+'}vMerge')
                tag.set('{'+W+'}val', 'continue' if offset else 'restart')
                if offset:
                    for text in cell.findall('.//w:t', NS):
                        text.text = ''
        start = end


def render_docx(payload, template=None):
    template=template or template_bytes()
    if len(template)>5*1024*1024:raise ValueError('模板过大')
    source=ZipFile(BytesIO(template))
    if sum(i.file_size for i in source.infolist())>20*1024*1024:raise ValueError('模板展开后过大')
    if any('vbaProject' in n or n.endswith('.bin') for n in source.namelist()):raise ValueError('不支持宏或嵌入对象模板')
    parser=etree.XMLParser(resolve_entities=False,no_network=True)
    for name in source.namelist():
        if name.endswith('.rels'):
            rel=etree.fromstring(source.read(name),parser)
            if any(r.get('TargetMode')=='External' for r in rel):raise ValueError('模板不能包含外部链接或外部图片')
    root=etree.fromstring(source.read('word/document.xml'),parser)
    if payload.get('event_deadline'):
        deadline_labels = {
            '根据合同及已核对应付计划，请于 {{due_date}} 前支付以下费用。': '{{due_date}}',
            '本期款项最后到账期限为：{{due_date}}': '付款约定：{{due_date}}',
        }
        for node in root.findall('.//w:t', NS):
            if node.text in deadline_labels:
                node.text = deadline_labels[node.text]
    prototype=[tr for tr in root.findall('.//w:tr',NS) if '{{row.charge_label}}' in ''.join(tr.itertext())]
    if len(prototype)!=1:raise ValueError('模板必须且只能包含一个费用明细样板行')
    tr=prototype[0];parent=tr.getparent();index=parent.index(tr)
    unified = parent.find('w:tblPr/w:tblCaption[@w:val="MallUnifiedChargeTable"]', NS) is not None
    all_text=''.join(root.itertext())
    for required in ('merchant_name', *(('contract_no',) if not unified else ()), 'due_date','total','review_banner','payee_name','bank_name','bank_account',
                     'row.charge_label','row.period','row.payable_amount',
                     *(('row.base_amount','row.discount_amount','row.added_tax') if '{{row.amount_note}}' not in all_text else ())):
        if '{{'+required+'}}' not in all_text:raise ValueError('模板缺少必需字段：'+required)
    def fill(element,values):
        for paragraph in element.findall('.//w:p',NS):
            nodes=paragraph.findall('.//w:t',NS)
            text=''.join(n.text or '' for n in nodes)
            if not TOKEN.search(text):continue
            positions=[];offset=0
            for n in nodes:
                positions.append((offset,offset+len(n.text or ''),n));offset+=len(n.text or '')
            # Replace backwards across text runs. Keep fields, trailing text and formatting in place.
            for match in reversed(list(TOKEN.finditer(text))):
                key=match.group(1)
                if key not in values:raise ValueError('模板包含未知字段：'+key)
                touched=[(a,b,n) for a,b,n in positions if a<match.end() and b>match.start()]
                for index,(a,b,n) in enumerate(touched):
                    old=n.text or '';left=max(0,match.start()-a);right=min(b-a,match.end()-a)
                    n.text=old[:left]+(str(values[key]) if index==0 else '')+old[right:]
            for _,_,n in positions:
                n.set('{http://www.w3.org/XML/1998/namespace}space','preserve')
                if '\n' not in (n.text or ''):continue
                lines=n.text.split('\n');n.text=lines[0];parent=n.getparent();index=parent.index(n)+1
                for line in lines[1:]:
                    br=etree.Element('{'+W+'}br');t=etree.Element('{'+W+'}t');t.text=line
                    t.set('{http://www.w3.org/XML/1998/namespace}space','preserve')
                    parent.insert(index,br);parent.insert(index+1,t);index+=2
    if unified:
        payload = dict(payload, issue_date=re.sub(r'^(\d{4})\.(\d{2})\.(\d{2})$',r'\1年\2月\3日',payload['issue_date']))
        if payload['currency'] != 'CNY':
            for node in root.findall('.//w:t', NS):
                if node.text:
                    node.text = (node.text.replace('金额（元）', '金额（'+payload['currency']+'）')
                                 .replace('{{total}} 元', '{{total}}').replace('人民币账号', '收款账号'))
    rows = payload['rows']
    note_cells = []
    if unified:
        rows = sorted(rows, key=lambda r: '租金' not in r['charge_label'].split('\n', 1)[0])
    for row in rows:
        values={'row.'+k:v for k,v in row.items()}
        if '{{row.amount_note}}' in all_text:
            detail=[]
            for key,label in [('discount_amount','减免'),('added_tax','另计税')]:
                if Decimal(str(row[key]).replace(',','')):detail.append(label+row[key])
            label,_,period_tax=row['charge_label'].partition('\n')
            values['row.charge_label']=label
            note=['原额'+row['base_amount'],*detail] if detail else []
            values['row.amount_note']='，'.join(x for x in [period_tax,*note] if x)
            if unified:
                values['row.period'] = row['period'].replace('\n至 ', '–')
                cycle = {'双月付':'两月为一期','季付':'三月为一期','半年付':'半年为一期','年付':'一年为一期'}.get(row.get('payment_cycle'))
                values['row.amount_note'] = '，'.join(x for x in [cycle, *note] if x)
        item=deepcopy(tr);fill(item,values);parent.insert(index,item);index+=1
        if unified:
            note_cells.append((values['row.amount_note'],item.findall('w:tc',NS)[-1]))
    if unified:
        merge_repeated_notes(note_cells)
    parent.remove(tr)
    fill(root,{k:v for k,v in payload.items() if k!='rows'})
    result=BytesIO()
    with ZipFile(result,'w',ZIP_DEFLATED) as output:
        for info in source.infolist():
            data=source.read(info.filename)
            if info.filename=='word/document.xml':data=etree.tostring(root,xml_declaration=True,encoding='UTF-8',standalone=True)
            elif re.match(r'word/(header|footer)\d+\.xml$',info.filename):
                part=etree.fromstring(data,parser)
                fill(part,{k:v for k,v in payload.items() if k!='rows'})
                data=etree.tostring(part,xml_declaration=True,encoding='UTF-8',standalone=True)
            output.writestr(info,data)
    source.close()
    return result.getvalue()

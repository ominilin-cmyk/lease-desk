"""Deterministic full-term rent planning. No AI, ledger posting or delivery side effects."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP, localcontext
from fractions import Fraction
from calendar import monthrange
import hashlib
import json

from mall_ops.rules import RuleError, as_date, number, shift_months, reduction_window, validate_lease

from mall_ops.supplement_terms import confirmed_documents, effective_terms

ENGINE_VERSION = '1.0.0'
DAY = timedelta(days=1)
CYCLES = {'月付':1, '双月付':2, '季付':3, '半年付':6, '年付':12}
POLICY = ('日期含首尾；付款周期始终从原始锚点加月；每费用每付款期原额与比例减免分别四舍五入到分；'
          '定额减免按覆盖原额占比分摊，分币余数优先分配给小数余数较大、日期较早的期次；'
          '应付=原额-减免+另计税额。含税价不另加税；未税价在减免后按税率计算并按期到分。'
          '押金不纳入周期计划；计划不登记应收、不生成通知书、不发送。')

def fraction(value):
    return Fraction(number(value))

def money(value, places=2):
    value = Fraction(value)
    with localcontext() as ctx:
        ctx.prec = 50
        dec = Decimal(value.numerator) / Decimal(value.denominator)
        return dec.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)

def text_money(value, places=2):
    return format(money(value, places), f'.{places}f')

RATE_DOCUMENT_TYPES = ('开业率达标确认', '开业率数值确认')
RATE_DOCUMENT_FIELDS = ('attachment_title','attachment_type','file','first_period','last_period',
                        'confirmed_rate','effective_date','notes')


def rate_documents(lease):
    return [row for row in lease.get('attachments') or [] if row.get('attachment_type') in RATE_DOCUMENT_TYPES]


def documented_rates(lease):
    """Index a written confirmation by the affected fee and payment-window start."""
    documents = rate_documents(lease)
    if not documents:
        return {}
    conditions = {row['charge_label']:row for row in lease.get('concessions') or []
                  if row.get('start_basis') == '当期项目开业率'}
    end = as_date(lease.get('lease_end'))
    if not conditions or not end:
        raise RuleError('请先录入合同的开业率减免条款和租期，再登记开业率确认文件')
    windows = {}
    for row in lease.get('payment_rules') or []:
        label = row.get('charge_label')
        if label not in conditions:
            continue
        anchor = as_date(row.get('cycle_anchor'))
        months = CYCLES.get(row.get('payment_cycle'))
        if not anchor or not months or (end-anchor).days > 18300:
            raise RuleError('请先核对开业率条款对应的交租周期和起始日')
        starts = set()
        offset = 0
        while shift_months(anchor,offset) <= end:
            starts.add(shift_months(anchor,offset))
            offset += months
        windows[label] = starts
    if conditions.keys() != windows.keys():
        raise RuleError('请为开业率涉及的费用填写交租周期及起始日')
    indexed = {}
    for doc in documents:
        title = doc.get('attachment_title')
        if not title or not doc.get('file'):
            raise RuleError('开业率确认文件须填写名称并上传原件')
        first = as_date(doc.get('first_period'))
        last = as_date(doc.get('last_period')) or first
        if not first or last < first:
            raise RuleError(f'{title}：请填写有效的适用付款期开始日')
        if doc['attachment_type'] == '开业率数值确认':
            value = doc.get('confirmed_rate')
            if value is None or not str(value).strip() or not 0 <= number(value) <= 100:
                raise RuleError(f'{title}：请按文件填写0至100之间的开业率')
            rate = number(value)
        else:
            thresholds = {number(c.get('condition_threshold')) for c in conditions.values()}
            if len(thresholds)!=1 or any(c.get('condition_operator')!='<' for c in conditions.values()):
                raise RuleError(f'{title}：合同门槛不同或包含等号，请选择数值确认并填写原文数值')
            rate = thresholds.pop()
        for label,starts in windows.items():
            if first not in starts or last not in starts:
                raise RuleError(f'{title}：适用期间须填写{label}实际付款期的开始日')
            for day in starts:
                if first <= day <= last:
                    if (label,day) in indexed:
                        raise RuleError(f'{label} {day} 有多份开业率确认文件，请核对重叠期间')
                    indexed[label,day] = (rate, title, doc['attachment_type'])
    return indexed


def snapshot(lease):
    """Only source fields, excluding volatile metadata and derived previews."""
    from mall_ops.extraction import TABLES
    tables = {**TABLES, 'charge_rules':{**TABLES['charge_rules'],'tax_rate':''}}
    result = {k:lease.get(k) for k in ('name','contract_no','merchant','merchant_name','company','currency',
        'signed_on','lease_start','lease_end','handover_date','opening_date','deposit_amount','contract_file',
        'terms_confirmed','docstatus','recipient_user','recipient_email','delivery_channel','word_template','revision_note')}
    for key, fields in tables.items():
        extras = ['clause_ref','notes','tax_note','notice_days','delivery_time','holiday_note']
        result[key] = [{k:r.get(k) for k in [*fields,*extras] if k in r} for r in lease.get(key,[])]
        for out,row in zip(result[key],lease.get(key,[])):
            for field in ('explicit_zero','partial_daily_rate','first_due_terms','condition_operator','condition_threshold'):
                if row.get(field): out[field]=row[field]
    if any(c.get('start_basis')=='当期项目开业率' for c in lease.get('concessions') or []):
        result['opening_rate_policy'] = '以书面确认调整合同'
    if lease.get('revision_basis_file'):
        result['revision_basis_file'] = lease['revision_basis_file']
    documents = rate_documents(lease)
    if documents:
        result['attachments'] = [{k:row.get(k) for k in RATE_DOCUMENT_FIELDS} for row in documents]
    approved=confirmed_documents(lease)
    if approved:
        result['confirmed_changes']=[{k:r.get(k) for k in ('attachment_title','file','file_digest','change_json','reviewed_at','reviewer')} for r in approved]
    # Frappe date/Decimal/time values are represented canonically for audit hashing.
    return json.loads(json.dumps(result, ensure_ascii=False, default=str))

def source_hash(lease):
    return hashlib.sha256(json.dumps(snapshot(lease), sort_keys=True, ensure_ascii=False,
                                    separators=(',',':')).encode()).hexdigest()

def month_start(year, month, day):
    return date(year, month, min(day, monthrange(year, month)[1]))

def billing_windows(start, end, rule):
    day = 1 if rule['period_mode']=='自然月' else int(rule['period_day'])
    current = month_start(start.year,start.month,day)
    if current > start:
        prior = shift_months(current.replace(day=1),-1)
        current = month_start(prior.year,prior.month,day)
    while current <= end:
        next_month = shift_months(current.replace(day=1),1)
        following = month_start(next_month.year,next_month.month,day)
        yield current, following-DAY
        current = following

def payment_windows(rule, end):
    anchor = as_date(rule['cycle_anchor'])
    months = CYCLES[rule['payment_cycle']]
    i = 0
    while True:
        start = shift_months(anchor,i*months)
        if start > end: break
        stop = min(end,shift_months(anchor,(i+1)*months)-DAY)
        basis = rule['due_basis']
        if basis == '期初前N天': due = start - timedelta(days=int(rule.get('due_days') or 0))
        elif basis == '期末后N天': due = stop + timedelta(days=int(rule.get('due_days') or 0))
        else:
            target = shift_months(start.replace(day=1),int(rule.get('due_month_offset') or 0))
            day = int(rule['due_day']); last = monthrange(target.year,target.month)[1]
            if day > last and rule.get('short_month_policy') != '取当月最后一天':
                raise RuleError(f"{rule['charge_label']}第{i+1}期：当月不存在交租日{day}日，请核对短月规则")
            due = target.replace(day=min(day,last))
        if i==0 and rule.get('first_due_override'): due=as_date(rule['first_due_override'])
        notice = due - timedelta(days=int(rule.get('notice_days') or 0))
        yield i+1,start,stop,due,notice
        i+=1

def apportion(amount, weights):
    """Allocate an exact cent budget to positive weights, stable largest-remainder method."""
    total=sum(weights.values(),Fraction(0))
    cents=int(money(amount)*100)
    if total<=0: raise RuleError('定额减免没有可分配的收费金额')
    exact={key:Fraction(cents)*weight/total for key,weight in weights.items()}
    allocated={key:int(value) for key,value in exact.items()}
    remainder=cents-sum(allocated.values())
    priority=sorted(exact,key=lambda key:(-(exact[key]-allocated[key]),key))
    for key in priority[:remainder]: allocated[key]+=1
    return {key:Fraction(value,100) for key,value in allocated.items()}

def generate(lease, options=None, *, preview=False):
    data=effective_terms(lease); options=options or {}
    if not preview and int(data.get('docstatus') or 0)!=1: raise RuleError('只有已确认合同可以生成应付计划')
    if options.get('opening_rates'):
        raise RuleError('开业率须有合同附件确认')
    validate_lease(data,submitting=not preview)
    if preview:
        fees={r['charge_label'] for r in data['charge_rules']}
        if fees!={r['charge_label'] for r in data.get('payment_rules',[])}:
            raise RuleError('费用的交租规则尚未配齐，暂不能计算变更前后金额')
    rates = documented_rates(data)
    start,end=as_date(data['lease_start']),as_date(data['lease_end'])
    if (end-start).days>18300: raise RuleError('租期超过50年，请拆分合同范围')
    if not data.get('currency'): raise RuleError('合同币种未明确')
    if data['currency'] not in ('CNY','HKD','USD','EUR','GBP','AUD','SGD'):
        raise RuleError('当前计划按两位小数计价；此币种尚未验证，请先明确金额精度')
    charges=data['charge_rules']; concessions=data.get('concessions',[])
    payments={r['charge_label']:r for r in data['payment_rules']}
    warnings=[]; rows=[]; details=[]; count_days=0
    fixed_scope=options.get('fixed_discount_scope')
    if any(r['reduction_type']=='定额减免' and r['amount_basis']=='每收费期' for r in concessions):
        if fixed_scope not in ('费用计费月','付款周期'):
            raise RuleError('存在“每收费期”定额减免，请明确按费用计费月还是付款周期执行')
    for label in sorted(payments):
        payment=payments[label]
        if payment.get('holiday_note') and not options.get('holiday_unadjusted'):
            raise RuleError(f'{label}有节假日说明；本版不自动顺延，请明确接受按原日期生成后人工核对')
        rules=[(i+1,r) for i,r in enumerate(charges) if r['charge_label']==label]
        tax_modes={(r.get('tax_basis'),number(r.get('tax_rate'))) for _,r in rules}
        if len(tax_modes)>1: raise RuleError(f'{label}各阶段税费口径／税率不一致，请拆分费用名称')
        tax_basis,tax_rate=next(iter(tax_modes)); tax_rate=number(tax_rate)
        if tax_basis not in ('含税','未税'): raise RuleError(f'{label}价格税费口径待确认')
        if tax_basis=='未税' and not 0<tax_rate<=100:
            raise RuleError(f'{label}未税价格需要明确大于0且不超过100的税率；特殊免税条款须另行明确')
        windows=list(payment_windows(payment,end))
        period_days={day:n for n,a,b,_,_ in windows for day in (a+timedelta(days=j) for j in range((b-a).days+1))}
        daily={}
        for rule_index,rule in rules:
            a,b=as_date(rule['effective_from']),as_date(rule['effective_to'])
            if rule.get('period_mode') not in ('自然月','合同锚定月'): raise RuleError(f'{label}计费期间未明确')
            mode=rule['proration']; pricing=rule['pricing_basis']
            manual_partial = pricing=='固定月额' and mode=='足月按月额，不足月待核对'
            dual_rate = pricing=='固定月额' and mode=='实际天数乘日单价' and (
                number(rule.get('partial_daily_rate'))>0 and number(rule.get('charge_area'))>0 or rule.get('explicit_zero') and not number(rule['rate']))
            if mode=='按条款人工确认' and not manual_partial: raise RuleError(f'{label}不足期折算仍为人工确认，不能自动计算')
            if pricing=='元/平方米/日' and mode!='实际天数乘日单价': raise RuleError(f'{label}日单价须选择实际天数乘日单价')
            if pricing!='元/平方米/日' and not (manual_partial or dual_rate) and mode not in ('当月实际天数','完整计费周期实际天数','固定30天'):
                raise RuleError(f'{label}月额与折算口径不匹配')
            if mode=='当月实际天数' and rule['period_mode']!='自然月':
                raise RuleError(f'{label}合同锚定月请选择完整计费周期实际天数或明确的固定30天口径')
            unit=fraction(rule['rate'])*(fraction(rule['charge_area']) if pricing!='固定月额' else 1)
            for bill_start,bill_end in billing_windows(a,b,rule):
                left,right=max(a,bill_start),min(b,bill_end)
                days=(right-left).days+1; total_days=(bill_end-bill_start).days+1
                if pricing=='元/平方米/日': block=unit*days; formula=f"{rule['rate']}×{rule['charge_area']}×{days}天"
                elif (left!=bill_start or right!=bill_end) and dual_rate:
                    block=fraction(rule.get('partial_daily_rate'))*fraction(rule.get('charge_area'))*days
                    formula=f"不足月按日单价{rule.get('partial_daily_rate')}×{rule.get('charge_area')}×{days}天"
                else:
                    if manual_partial and (left!=bill_start or right!=bill_end):
                        raise RuleError(f'{label}存在不足月计费段，请核对折算口径')
                    if left==bill_start and right==bill_end: ratio=Fraction(1)
                    elif mode=='固定30天': ratio=Fraction(min(days,30),30)
                    else: ratio=Fraction(days,total_days)
                    block=unit*ratio
                    formula=f"月额{text_money(unit,6)}×{ratio.numerator}/{ratio.denominator}"
                for j in range(days):
                    day=left+timedelta(days=j)
                    daily[day]={'gross':block/days,'variable':Fraction(0),'fixed':Fraction(0),
                        'period':period_days[day],'rule_index':rule_index,'bill_start':bill_start,'bill_end':bill_end,
                        'block_start':left,'block_end':right,'block_days':days,'formula':formula,
                        'proration':mode,'concession':0,'reduction_note':''}
                count_days+=days
                if count_days>200000: raise RuleError('计划规模过大，请按合同拆分费用配置')
        gaps=[]; missing_start=None
        for j in range((end-start).days+1):
            day=start+timedelta(days=j)
            if day not in daily and missing_start is None: missing_start=day
            if day in daily and missing_start is not None:
                gaps.append((missing_start,day-DAY));missing_start=None
        if missing_start: gaps.append((missing_start,end))
        if gaps:
            msg=label+'未配置收费的区间：'+'；'.join(f'{a}至{b}' for a,b in gaps)
            if not options.get('allow_gaps'): raise RuleError(msg+'。请补齐规则或明确这些区间不计费。')
            warnings.append(msg+'（已选择不计费，核对时须检查）')
        fixed_by_period=defaultdict(Fraction)
        for ci,c in enumerate(concessions,1):
            if c['charge_label']!=label: continue
            if c.get('start_basis')=='当期项目开业率': continue
            ca,cb=reduction_window(c,data)
            eligible={day:info for day,info in daily.items() if ca<=day<=cb}
            if not eligible:
                if c['reduction_type']=='全免' and cb < min(daily): continue
                raise RuleError(f'{label}减免第{ci}行没有对应收费日')
            kind=c['reduction_type']
            if kind!='定额减免':
                ratio=Fraction(1) if kind=='全免' else fraction(c['reduction_percent'])/100
                for day,info in eligible.items():
                    if info['proration']=='固定30天' and not (ca<=info['block_start'] and cb>=info['block_end']):
                        raise RuleError(f'{label}固定30天与部分计费段减免的折算口径尚不明确；请拆分收费阶段或改为已明确的实际天数口径')
                    info['variable']=info['gross']*ratio;info['concession']=ci
                    info['reduction_note']=kind+(f" {c['reduction_percent']}%" if kind!='全免' else '')
            else:
                amount=fraction(c['reduction_amount'])
                if money(amount)!=Decimal(str(c['reduction_amount'])): raise RuleError('定额减免金额最多填写两位小数')
                groups=defaultdict(dict)
                for day,info in eligible.items():
                    key='total' if c['amount_basis']=='整个减免区间合计' else (
                        info['period'] if fixed_scope=='付款周期' else info['bill_start'])
                    groups[key][day]=info
                for group in groups.values():
                    gross=sum((i['gross'] for i in group.values()),Fraction(0))
                    if amount>gross: raise RuleError(f'{label}定额减免{str(c["reduction_amount"])}超过适用区间原额，须调整约定，系统不静默截断')
                    weights=defaultdict(Fraction)
                    for info in group.values(): weights[info['period']]+=info['gross']
                    allocated=apportion(amount,weights)
                    for period,value in allocated.items(): fixed_by_period[period]+=value
                    for info in group.values():
                        info['fixed']+=allocated[info['period']]*info['gross']/weights[info['period']]
                        info['concession']=ci;info['reduction_note']=f"定额减免{c['reduction_amount']}（{c['amount_basis']}，{fixed_scope or '全区间'}）"
        for n,a,b,due,notice in windows:
            selected=[(day,info) for day,info in daily.items() if info['period']==n]
            special_due=data.get('supplement_due',{}).get((label,a))
            if special_due:
                due=special_due
                notice=due-timedelta(days=int(payment.get('notice_days') or 0))
            elif preview and n==1 and payment.get('first_due_terms') and not payment.get('first_due_override'):
                due=notice=None
            for fee,first,last,title in data.get('supplement_waivers',[]):
                if fee!=label: continue
                for day,info in selected:
                    if first<=day<=last:
                        if info['proration']=='固定30天' and not(first<=info['block_start'] and last>=info['block_end']):
                            raise RuleError('该免租条款涉及固定30天折算的不足月，请核定折算口径')
                        fixed_by_period[n]-=info['fixed']
                        info.update(variable=info['gross'],fixed=0,reduction_note='依据'+title+'全免')
            condition_note=''
            for ci,c in enumerate(concessions,1):
                if c['charge_label']!=label or c.get('start_basis')!='当期项目开业率': continue
                evidence = rates.get((label,a))
                if evidence is None:
                    condition_note='；本期按已确认合同执行'
                    continue
                rate,title,kind = evidence
                threshold=number(c['condition_threshold'])
                waive=rate<threshold if c['condition_operator']=='<' else rate<=threshold
                observed = f'达到合同门槛{threshold}%' if kind=='开业率达标确认' else f'开业率{rate}%'
                condition_note=f'；依据《{title}》{observed}，'+('当期全免' if waive else '按原收费及其他减免规则计费')
                if waive:
                    fixed_by_period[n]=0
                    for _,info in selected:
                        info.update(variable=info['gross'],fixed=0,concession=ci,reduction_note=condition_note)
            raw=sum((i['gross'] for _,i in selected),Fraction(0))
            variable=sum((i['variable'] for _,i in selected),Fraction(0))
            gross=money(raw); discount=money(variable)+money(fixed_by_period[n])
            if discount>gross: raise RuleError(f'{label}第{n}期减免超过原额（含分币分配），请调整减免区间')
            net=gross-discount
            tax=money(Fraction(net)*Fraction(tax_rate)/100) if tax_basis=='未税' else Decimal('0.00')
            payable=net+tax
            rows.append({'charge_label':label,'period_no':n,'period_start':a.isoformat(),'period_end':b.isoformat(),
                'due_date':due.isoformat() if due else '', 'notice_date':notice.isoformat() if notice else '','delivery_time':str(payment.get('delivery_time') or ''),
                'base_amount':str(gross),'discount_amount':str(discount),'added_tax':str(tax),'payable_amount':str(payable),
                'tax_basis':tax_basis,'tax_rate':str(tax_rate),'line_status':'零元' if payable==0 else '应付',
                'calculation_note':f'原额{gross} - 减免{discount} + 另计税{tax} = {payable}；收费{len(selected)}天；付款规则第{list(payments).index(label)+1}行'+condition_note})
            segment=None
            for day,info in sorted(selected):
                key=(info['rule_index'],info['bill_start'],info['concession'],info['reduction_note'])
                if segment is None or segment['_key']!=key or day!=segment['_last']+DAY:
                    if segment: details.append(finish_detail(segment))
                    segment={'charge_label':label,'period_no':n,'from_date':day.isoformat(),'to_date':day.isoformat(),
                        'days':0,'rule_index':info['rule_index'],'concession_index':info['concession'],
                        'billing_start':info['bill_start'].isoformat(),'billing_end':info['bill_end'].isoformat(),
                        'calculation_note':info['formula']+f"；本段按计费块{info['block_days']}天分配；"+info['reduction_note'],
                        '_gross':Fraction(0),'_discount':Fraction(0),'_key':key,'_last':day}
                segment['days']+=1;segment['to_date']=day.isoformat();segment['_last']=day
                segment['_gross']+=info['gross'];segment['_discount']+=info['variable']+info['fixed']
            if segment: details.append(finish_detail(segment))
        if payment.get('holiday_note'): warnings.append(f'{label}节假日未自动调整：'+payment['holiday_note'])
    totals={key:str(sum((Decimal(r[key]) for r in rows),Decimal(0))) for key in ('base_amount','discount_amount','added_tax','payable_amount')}
    return {'rows':sorted(rows,key=lambda r:(r['due_date'],r['charge_label'],r['period_no'])),
            'details':details,'totals':totals,'warnings':warnings,'policy':POLICY,'engine_version':ENGINE_VERSION}

def finish_detail(segment):
    segment['base_unrounded']=text_money(segment.pop('_gross'),8)
    segment['discount_unrounded']=text_money(segment.pop('_discount'),8)
    segment.pop('_key');segment.pop('_last')
    return segment

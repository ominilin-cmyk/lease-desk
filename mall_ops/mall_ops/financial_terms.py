"""Reconcile page extractions with explicit price schedules and payment clauses."""
import re
from .lease_sources import compact, dates


def ref(n):
    return f'PDF第{n}页'


def resolve_financials(result, pages):
    if result.get('financial_sources_version') == 1:
        return result
    texts = [(p['page'], compact(p['text']).replace('_','')) for p in pages]
    full = '\n'.join(t for _,t in texts)
    rent, service, waivers, conditions = [], [], [], []
    conditional_review=[]
    decor = decor_rule = rent_due = rent_cycle = deposit_due = first_rent = linked_fee = None
    fixed_only = bool(re.search(r'按第\(1\)种方式计算租金.{0,10}\(1\)固定租金',full))
    tax = '含税' if re.search(r'附表一、?附表二.{0,16}金额均为含税价',full) else None
    area = sum(u.get('leased_area') or 0 for u in result.get('units',[]))
    for p in pages:
        n = p['page']
        lines = [compact(x).replace('_','') for x in p['text'].splitlines() if x.strip()]
        for i,line in enumerate(lines):
            period = dates(line)
            if len(period)==2 and period[0]<=period[1]:
                if line.startswith('装修期'):
                    decor=(period,n,line)
                price_line=line
                if i+1<len(lines) and '月租金' not in line and '日租金' in lines[i+1]:
                    price_line+=lines[i+1]
                monthly=re.search(r'月租金(?:为|标准为)?(?:人民币|￥)?([\d,]+(?:\.\d+)?)元',price_line)
                daily=re.search(r'日租金(?:为)?(?:人民币)?([\d.]+)元(?:每天每平方米|[/／](?:平方米|㎡)[/／](?:天|日))',price_line)
                if monthly and not re.search(r'按第\(?[23]\)?种方式计算租金',full):
                    amount=float(monthly[1].replace(',',''))
                    row=dict(charge_label='固定租金',charge_type='租金',effective_from=period[0],effective_to=period[1],
                             pricing_basis='固定月额',rate=amount,period_mode='自然月' if '日历月' in full else None,
                             proration='实际天数乘日单价' if daily else '足月按月额，不足月待核对',tax_basis=tax,
                             charge_area=area or None, partial_daily_rate=float(daily[1]) if daily else None,
                             explicit_zero=int(amount==0),clause_ref=ref(n),notes=price_line)
                    rent.append(row)
                    if amount==0:
                        waivers.append(dict(charge_label='固定租金',reduction_type='全免',start_basis='固定日期',
                                            start_date=period[0],end_date=period[1],clause_ref=ref(n),notes='合同列明月租金为零。'+price_line))
                fee=re.search(r'(物业(?:服务|管理)?费).*?每月(?:为|计|合计)?(?:人民币)?([\d,]+(?:\.\d+)?)元',line)
                if fee:
                    service.append(dict(charge_label=fee[1],charge_type='物业费',pricing_basis='固定月额',
                                        rate=float(fee[2].replace(',','')),effective_from=period[0],effective_to=period[1],
                                        period_mode='自然月' if '日历月' in full else None,proration='足月按月额，不足月待核对',
                                        tax_basis=tax,clause_ref=ref(n),notes=line))
        text=''.join(lines)
        match=re.search(r'装修期内[^。;]{0,30}(?:不收取|免收|免除)[^。;]{0,10}租金',text)
        if match:
            clause = text[match.start():text.find('。',match.end())+1] or match[0]
            recapture = re.search(r'(?:如|若)乙方实际租赁不满[^。]{0,130}装修期内未收取的所有租金',text)
            decor_rule=(n,clause+(' '+recapture[0] if recapture else ''))
        match=re.search(r'每(\d+)个日历月为一个交租期支付固定租金',text)
        if match: rent_cycle=({'1':'月付','2':'双月付','3':'季付','6':'半年付','12':'年付'}.get(match[1]),n)
        match=re.search(r'其后每期的固定租金[^。;]{0,65}?(?:前一|上)个月的?(\d{1,2})日前',text)
        if match: rent_due=(int(match[1]),n,match[0])
        match=re.search(r'支付履约保证金的同时[^。;]{0,12}第一期固定租金',text)
        if match: first_rent=(n,match[0])
        match=re.search(r'本合同签订后[^。;]{1,90}?先到者为准[^。;]{0,90}?支付履约保证金',text)
        if match: deposit_due=(n,match[0])
        match=re.search(r'第一期物业(?:服务|管理)?费[^。;]{0,100}?与租金同时支付',text)
        if match: linked_fee=(n,match[0])
        for m in re.finditer(r'(?:当|若|如)?(?:项目|商场)开业率(低于|不足|未达到|不高于|小于等于)(\d+(?:\.\d+)?)%([^。；;]{0,180})',text):
            body=m[3]
            clause=text[max(0,text.rfind('。',0,m.start())+1):m.end()]
            if '租金' not in body:
                continue
            full_waiver=re.search(r'租金(?:予以)?(?:免除|全免)|(?:免收|免除|全免)(?:当期)?(?:固定)?租金|免(?:当期)?租金',body)
            limited=re.search(r'部分|减半|[0-9]+%|(?:不|不得|不能|不予)(?:予以)?免|且|同时满足|连续|经.{0,12}(?:审批|同意)|租金及物业费.{0,8}免|免.{0,8}租金及物业费|仅限|仅适用|前[一二三四五六七八九十0-9]+个?月',body)
            if not full_waiver or limited or not 0<float(m[2])<=100:
                conditional_review.append(ref(n)+'：'+clause)
                continue
            conditions.append(dict(charge_label='固定租金' if rent or fixed_only else '租金',reduction_type='全免',
                                   start_basis='当期项目开业率',condition_operator='≤' if m[1] in ('不高于','小于等于') else '<',
                                   condition_threshold=float(m[2]),clause_ref=ref(n),notes=clause))
    if decor and decor_rule:
        (a,b),n,quote=decor
        waivers.append(dict(charge_label='固定租金' if rent or fixed_only else '租金',reduction_type='全免',start_basis='固定日期',
                            start_date=a,end_date=b,clause_ref=ref(decor_rule[0])+'、'+ref(n),notes=quote+'；'+decor_rule[1]))
    # Replace only the fee families for which a dated schedule was found.
    def is_rent(row): return row.get('charge_label') in ('租金','固定租金','基本租金')
    def is_fee(row): return row.get('charge_label') in ('物业费','物业服务费','物业管理费')
    def unused_turnover(row): return fixed_only and '营业租金' in (row.get('charge_label') or '')
    charges=result.get('charge_rules',[])
    def covered(row,schedule):
        if not schedule: return False
        a,b=row.get('effective_from'),row.get('effective_to')
        return (not a and not b) or any(a==x['effective_from'] and b==x['effective_to'] for x in schedule)
    result['charge_rules']=[row for row in charges if not (is_rent(row) and covered(row,rent)
                            or is_fee(row) and covered(row,service) or unused_turnover(row))]+rent+service
    names={x['charge_label'] for x in result['charge_rules'] if x.get('charge_type')=='租金'}
    if len(names)==1:
        for row in conditions+waivers:
            row['charge_label']=next(iter(names))
    existing=result.get('concessions',[])
    ranges={(w['start_date'],w['end_date']) for w in waivers}
    model_conditional=[w for w in existing if '开业率' in (w.get('notes') or '') and
                       not w.get('start_date') and not w.get('duration')]
    for w in model_conditional:
        if not any(c['clause_ref']==w.get('clause_ref') for c in conditions):
            conditional_review.append(w.get('clause_ref','')+'：'+w.get('notes',''))
    result['concessions']=[w for w in existing if w not in model_conditional and not (is_rent(w) and (
        (w.get('start_date'),w.get('end_date')) in ranges or
        any(c['clause_ref']==w.get('clause_ref') for c in conditions) and '开业率' in w.get('notes','')))
        and not unused_turnover(w)]+waivers+conditions
    payments=[x for x in result.get('payment_rules',[]) if not unused_turnover(x)]
    if rent and rent_cycle and rent_cycle[0] and rent_due:
        for rows,match,link in ((rent,is_rent,True),(service,is_fee,linked_fee)):
            if not rows or not link: continue
            # An opening partway through the month may result in a longer first period.
            if min(x['effective_from'] for x in rows)[-2:]!='01' and '合并作为首个交租期' in full:
                result.setdefault('draft_sources',[]).append('请按首期合并交租的条款核对首个付款周期。')
                continue
            label=rows[0]['charge_label']
            refs=[rent_cycle[1],rent_due[1]]
            note=rent_due[2]+'。'
            if rows is service: refs.append(linked_fee[0]);note+=linked_fee[1]+'。'
            first=''
            if first_rent:
                first='首期随履约保证金预付。'
                if deposit_due: first+=deposit_due[1]+'。';refs.append(deposit_due[0])
            row=dict(charge_label=label,payment_cycle=rent_cycle[0],cycle_anchor=min(x['effective_from'] for x in rows),
                     due_basis='指定月份固定日',due_month_offset=-1,due_day=rent_due[0],
                     first_due_terms=first,clause_ref='PDF第'+'、'.join(str(x) for x in sorted(set(refs)))+'页',notes=note+first)
            payments=[x for x in payments if not match(x)]+[row]
    result['payment_rules']=payments
    # An extracted fee with no schedule may be a one-off cost or an unselected blank template.
    # Preserve it for review outside the recurring schedule when a schedule is explicit.
    if rent and service and fixed_only:
        other=[x for x in result['charge_rules'] if x not in rent+service and not x.get('effective_from') and not x.get('effective_to')]
        result['other_fee_notes']='\n'.join(dict.fromkeys(
            f"{x['charge_label']}（{x.get('clause_ref','')}）：{x.get('notes','')}" for x in other))
        result['charge_rules']=[x for x in result['charge_rules'] if x not in other]
        labels={x.get('charge_label') for x in result['charge_rules']}
        result['payment_rules']=[x for x in payments if x.get('charge_label') in labels]
    result['financial_sources_version']=1
    if conditional_review:
        review='\n'.join(dict.fromkeys(conditional_review))
        result['other_fee_notes']=(result.get('other_fee_notes','')+'\n条件条款待人工核对：\n'+review).strip()
        result.setdefault('draft_sources',[]).append('请在“收费标准”核对尚未结构化的条件条款。')
    return result

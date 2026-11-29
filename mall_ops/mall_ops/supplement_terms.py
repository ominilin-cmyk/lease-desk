"""Apply supported written changes to a copy of the contract, keeping the signed terms intact."""
from copy import deepcopy
from datetime import timedelta
import json
from mall_ops.rules import RuleError, as_date, number

DATE_FIELDS = {'实际交付日':'handover_date','实际开业日':'opening_date','租期开始日':'lease_start','租期结束日':'lease_end'}
KINDS = ('开业率','开业率达标','固定月额','全免','指定付款日','押金',*DATE_FIELDS,'其他待核对','仅记录说明')
DAY = timedelta(days=1)


def confirmed_documents(lease):
    return sorted((r for r in lease.get('attachments') or [] if r.get('review_status')=='已确认'),
                  key=lambda r: (str(r.get('reviewed_at')),r.get('name') or ''))


def amounts(value):
    if value is None or not str(value).strip() or number(value)<0:
        raise RuleError('请核对原文中的数值')
    return number(value)


def split_price(data, item, start, end, title):
    updated = []
    covered = 0
    price = amounts(item['value'])
    for row in data['charge_rules']:
        a,b = as_date(row['effective_from']),as_date(row['effective_to'])
        left,right=max(start,a),min(end,b)
        if row['charge_label']!=item['fee'] or left>right:
            updated.append(row)
            continue
        if row['pricing_basis']!='固定月额':
            raise RuleError('原收费按面积计价，请在修订版核对新单价、面积及折算方式')
        covered += (right-left).days+1
        if a<left: updated.append(dict(row,effective_to=left-DAY))
        updated.append(dict(row,effective_from=left,effective_to=right,rate=float(price),explicit_zero=int(not price),
                            clause_ref=title,notes=item['quote']))
        if right<b: updated.append(dict(row,effective_from=right+DAY))
    if covered!=(end-start).days+1:
        raise RuleError('调整期间未被原收费阶段完整覆盖，请核对费用和日期')
    data['charge_rules']=updated


def apply_document(data, changes, title, file):
    from mall_ops.billing import payment_windows
    if not changes: raise RuleError('请至少核对一条变更')
    labels={r.get('charge_label') for r in data.get('charge_rules',[])}
    seen=[]
    for item in changes:
        kind=item['kind']
        if kind not in ('仅记录说明','其他待核对'):
            for previous in seen:
                group=lambda c: '开业率' if c['kind']=='开业率达标' else c['kind']
                if group(previous)!=group(item) or previous.get('fee')!=item.get('fee'): continue
                if kind in DATE_FIELDS or kind=='押金' or (previous.get('start','')<=item.get('end','') and item.get('start','')<=previous.get('end','')):
                    raise RuleError('同一文件对相同事项有重复或重叠约定，请在草稿中核对后合并')
            seen.append(item)
        if kind not in KINDS or kind=='其他待核对':
            raise RuleError('有待核对条款，请补全变更，或明确选择“仅记录说明”')
        if not str(item.get('quote') or '').strip(): raise RuleError('请保留修改条款的原文依据')
        if kind=='仅记录说明': continue
        if not as_date(item.get('effective')): raise RuleError('请核对条款生效日期')
        if kind in DATE_FIELDS:
            new=as_date(item.get('value'))
            if not new: raise RuleError('请填写变更后的合同日期')
            data[DATE_FIELDS[kind]]=new
            continue
        if kind=='押金':
            data['deposit_amount']=float(amounts(item.get('value')))
            continue
        start,end=as_date(item.get('start')),as_date(item.get('end'))
        if not start or not end or end<start or start<as_date(data.get('lease_start')) or end>as_date(data.get('lease_end')):
            raise RuleError('请填写租期内完整的适用起止日期')
        if kind in ('开业率','开业率达标'):
            rate=amounts(item.get('value')) if kind=='开业率' else None
            if rate is not None and rate>100: raise RuleError('开业率应在0至100之间')
            condition_labels={c['charge_label'] for c in data.get('concessions',[]) if c['start_basis']=='当期项目开业率'}
            if not condition_labels: raise RuleError('原合同缺少适用的开业率条款')
            if kind=='开业率达标' and item.get('value'):
                if any(number(c.get('condition_threshold'))!=amounts(item['value']) for c in data['concessions'] if c.get('start_basis')=='当期项目开业率'):
                    raise RuleError('文件中的开业率门槛与原合同不一致，请核对')
            matches=set()
            for pay in data['payment_rules']:
                if pay['charge_label'] not in condition_labels: continue
                periods=[(a,b) for _,a,b,*_ in payment_windows(pay,as_date(data['lease_end'])) if start<=a<=end]
                if not periods or periods[0][0]!=start or periods[-1][1]!=end:
                    raise RuleError('开业率文件的适用日期须覆盖完整付款期')
                matches.add(periods[-1][0])
            if len(matches)!=1: raise RuleError('开业率对应付款周期不一致，需要核对')
            data['attachments'].append(dict(attachment_type='开业率数值确认' if rate is not None else '开业率达标确认',attachment_title=title,file=file,
                                      first_period=start,last_period=matches.pop(),confirmed_rate=str(rate)))
            continue
        if item.get('fee') not in labels: raise RuleError('请选择原合同中对应的费用名称')
        if kind=='固定月额': split_price(data,item,start,end,title)
        elif kind=='全免':
            data.setdefault('supplement_waivers',[]).append((item['fee'],start,end,title))
        elif kind=='指定付款日':
            due=as_date(item.get('value'))
            rule=next((r for r in data['payment_rules'] if r['charge_label']==item['fee']),None)
            if not due or not rule: raise RuleError('请核对费用及变更后的付款日')
            periods=[(a,b) for _,a,b,*_ in payment_windows(rule,as_date(data['lease_end'])) if start==a and end==b]
            if not periods: raise RuleError('指定付款日须对应单个完整付款期')
            data.setdefault('supplement_due',{})[(item['fee'],start)]=due
            if start==as_date(rule['cycle_anchor']): rule['first_due_override']=due


def effective_terms(lease):
    data=deepcopy(lease)
    for row in confirmed_documents(lease):
        apply_document(data,json.loads(row['change_json']),row['attachment_title'],row['file'])
    return data


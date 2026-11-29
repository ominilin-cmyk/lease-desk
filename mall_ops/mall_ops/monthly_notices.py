"""Find complete collection batches by fee-period start month and issue immutable PDF notices."""
from hashlib import sha256
import frappe
from frappe.utils import getdate, nowdate, now_datetime
from mall_ops.monthly_assessment import month_bounds, get_batch
from mall_ops.payment_notice import locked_plan, encode
from mall_ops.notice_document import amount, build_payload
from mall_ops.notice_templates import current_notice_template
from mall_ops.notice_output import add_layout_context, save_notice_pdf


def authorized_issue():
    frappe.only_for(['System Manager', '商场合同管理员'])


@frappe.whitelist()
def list_batches(month, merchant):
    first, last = month_bounds(month)
    frappe.get_doc('Mall Merchant', merchant).check_permission('read')
    results = []
    for lease_name in frappe.get_list('Mall Lease',filters={'merchant':merchant,'docstatus':['<',2]},
                                      pluck='name',limit_page_length=0):
        assessments = frappe.get_list('Mall Monthly Assessment',filters={
            'lease':lease_name,'billing_month':month,'docstatus':1},pluck='name',limit_page_length=0)
        for name in assessments:
            doc = frappe.get_doc('Mall Monthly Assessment', name)
            total = sum(amount(r.payable_amount) for r in doc.rows)
            results.append(dict(source=name, kind='assessment', batch=name, lease=lease_name,
                                due_date=doc.due_date or doc.due_terms, total=str(total), items=[r.charge_label for r in doc.rows]))
        if assessments:
            continue
        for name in frappe.get_list('Mall Payment Plan',filters={
                'active_lease':lease_name,'docstatus':1},pluck='name',limit_page_length=0):
            _, _, batches = locked_plan(name)
            for batch in batches:
                if any(first <= getdate(r['period_start']) <= last for r in batch['rows']):
                    results.append(dict(source=name,kind='plan',batch=batch['key'],lease=lease_name,
                                        due_date=batch['due_date'],total=batch['total'],
                                        items=[r['charge_label'] for r in batch['rows']]))
    return results


def collection_profile(lease):
    fields = dict(issuer_name='notice_issuer',payee_name='notice_payee',bank_name='notice_bank',bank_account='notice_account')
    name = frappe.db.get_value('Mall Notice Profile',{'company':lease.company,'commercial_project':lease.commercial_project},'name')
    profile = frappe.get_doc('Mall Notice Profile',name).as_dict() if name else {}
    if any(lease.get(k) for k in fields.values()):
        if not lease.collection_source or any(not (lease.get(k) or '').strip() for k in fields.values()):
            frappe.throw('请在合同上补齐出具单位、收款户名、银行、账号和原件出处')
        # A company-wide contact can refer to a different collection entity.
        if profile.get('payee_name') != lease.notice_payee:
            profile = {}
        profile.update({k:lease.get(v) for k,v in fields.items()})
    if any(not str(profile.get(k) or '').strip() for k in fields):
        frappe.throw('请先核对该合同的出具单位和完整收款资料')
    return profile


@frappe.whitelist(methods=['POST'])
def issue(month, merchant, kind, source, batch, issue_date=None):
    authorized_issue()
    first,last = month_bounds(month)
    if kind == 'assessment':
        doc, lease, plan, chosen = get_batch(source)
        if batch != source or doc.billing_month != month:
            frappe.throw('该单期核定不属于所选月份')
        key = 'monthly:' + source
    elif kind == 'plan':
        doc, lease, batches = locked_plan(source)
        chosen = next((g for g in batches if g['key'] == batch), None)
        if not chosen or not any(first <= getdate(r['period_start']) <= last for r in chosen['rows']):
            frappe.throw('付款批次不属于所选月份')
        if frappe.db.exists('Mall Monthly Assessment',{'lease':lease.name,'billing_month':month,'docstatus':1}):
            frappe.throw('本月已有生效的单期核定，请从对应核定记录出单')
        plan = frappe._dict(doc.as_dict())
        key = source + ':' + batch
    else:
        frappe.throw('收费依据类型无效')
    if lease.merchant != merchant or amount(chosen['total']) <= 0:
        frappe.throw('商户不匹配或整期应付为零')
    # Keep the review sample and issued originals independently addressable.
    db_key = key if kind == 'assessment' else 'issued:' + key
    existing = frappe.db.get_value('Mall Payment Notice',{'active_key':db_key},'name')
    if existing:
        previous = frappe.get_doc('Mall Payment Notice', existing)
        previous.check_permission('read')
        return previous.name
    profile = collection_profile(lease)
    record, template = current_notice_template()
    date = str(getdate(issue_date or nowdate()))
    if chosen.get('eligible_from'):
        date = max(date, str(getdate(chosen['eligible_from'])))
    payload = build_payload(plan, lease.as_dict(), profile, chosen, '待生成编号', date)
    if chosen.get('due_terms'):
        payload['due_date'] = chosen['due_terms']
        payload['event_deadline'] = True
    payload.update(review_banner='', unit_area=str(lease.total_area or ''),source_reference=source,
                   contact_name=profile.get('contact_name') or '—',contact_phone=profile.get('contact_phone') or '—')
    units = [frappe.db.get_value('Mall Unit', row.unit, 'unit_code') or row.unit for row in lease.units]
    payload['unit_names'] = '、'.join(units)
    if kind == 'assessment':
        for rendered, row in zip(payload['rows'], sorted(chosen['rows'], key=lambda r:r['charge_label'])):
            rendered['charge_label'] = row['charge_label']
        payload['reduction_note'] = '；'.join(
            r['charge_label']+'减免 '+format(amount(r['discount_amount']),',.2f')+' 元'
            for r in chosen['rows'] if amount(r['discount_amount'])) or '本次费用无减免。'
    add_layout_context(payload, lease)
    digest = sha256(template).hexdigest()
    notice = frappe.get_doc(dict(doctype='Mall Payment Notice', lease=lease.name, merchant_name=lease.merchant_name,
                        plan=source if kind=='plan' else None, assessment=source if kind=='assessment' else None,
                        contract_no=plan.contract_no, notice_status='已出具', issue_date=date, due_date=chosen['due_date'],
                        due_terms=chosen.get('due_terms'),
                        eligible_from=chosen.get('eligible_from'),
                        notice_date=chosen['notice_date'], delivery_time=chosen['delivery_time'], currency=plan.currency,
                        total_payable=chosen['total'], used_template=record.name, template_label=record.display_name, template_digest=digest,
                        format_version='issued-pdf-v1', generated_by=frappe.session.user, generated_at=now_datetime(),
                        request_hash=sha256((encode(payload)+digest).encode()).hexdigest(),
                        group_key=batch if kind=='plan' else None, active_key=db_key))
    notice.flags.generated_notice=True
    notice.insert(ignore_permissions=True)
    payload['notice_no']=notice.name
    save_notice_pdf(notice, payload, template)
    return notice.name

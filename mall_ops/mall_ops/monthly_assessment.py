"""Per-period review for contracts whose historical schedules cannot be reconstructed."""
import calendar
import hashlib
import json
import re
from datetime import date
from decimal import Decimal
import frappe
from frappe.utils import getdate, now_datetime
from mall_ops.billing import source_hash
from mall_ops.notice_document import amount
from mall_ops.payment_plan import locked_lease


def month_bounds(month):
    if not isinstance(month, str) or not re.fullmatch(r'20\d{2}-(?:0[1-9]|1[0-2])', month):
        frappe.throw('请选择费用期开始的年月（YYYY-MM）')
    first = date.fromisoformat(month + '-01')
    return first, first.replace(day=calendar.monthrange(first.year, first.month)[1])


def lease_hash(lease):
    fields = ('signed_evidence', 'notice_issuer', 'notice_payee', 'notice_bank', 'notice_account',
              'collection_source', 'other_fee_notes', 'import_review', 'merchant_name', 'brand_name')
    data = [source_hash(lease.as_dict()), [lease.get(k) for k in fields],
            [(r.get('file'), r.get('file_digest'), r.get('attachment_title')) for r in lease.attachments]]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, default=str).encode()).hexdigest()


def validate_assessment(doc):
    first, last = month_bounds(doc.billing_month)
    if bool(doc.due_date) == bool((doc.due_terms or '').strip()):
        frappe.throw('请填写一个到账截止日，或填写合同规定的事件期限')
    lease = locked_lease(doc.lease)
    if lease.docstatus == 2 or not lease.contract_file or not lease.lease_start or not lease.lease_end:
        frappe.throw('请先登记有效合同原件及租期')
    if not lease.merchant or not lease.merchant_name or not lease.units:
        frappe.throw('请核定合同签约商户及铺位')
    if not doc.rows:
        frappe.throw('请逐项填写该付款批次的费用')
    seen = {}
    for row in doc.rows:
        start, end = getdate(row.period_start), getdate(row.period_end)
        if not first <= start <= last or end < start or start < getdate(lease.lease_start) or end > getdate(lease.lease_end):
            frappe.throw('费用起止日期须位于合同租期内，且开始日须位于所选月')
        label = (row.charge_label or '').strip()
        if not label or any(a <= end and b >= start for a,b in seen.setdefault(label, [])):
            frappe.throw('费用项目缺失或同一费用期间重叠')
        seen[label].append((start,end))
        row.charge_label = label
        base, discount, tax = [amount(row.get(k) or 0) for k in ('base_amount','discount_amount','added_tax')]
        if discount > base or (tax and (row.tax_basis != '未税' or not row.tax_rate)):
            frappe.throw('请核对减免、另计税额及税率')
        row.payable_amount = base - discount + tax
    if doc.docstatus != 1:
        return
    if not doc.terms_reviewed or not (doc.evidence or '').strip():
        frappe.throw('请对照条款核对完整批次并填写定位依据')
    if not (lease.signed_evidence or (lease.docstatus == 1 and lease.signed_on)):
        frappe.throw('请先在合同记录中核对签章页')
    if not frappe.db.exists('File', {'file_url': lease.contract_file, 'is_private': 1}):
        frappe.throw('签署合同私有原件不存在')
    # Serialize submissions with the lease lock. A full plan already covers these fees.
    if frappe.db.exists('Mall Payment Plan', {'active_lease': lease.name, 'docstatus': 1}):
        frappe.throw('本合同已有已核对的全租期计划，请按其付款批次出单')
    for other in frappe.get_all('Mall Monthly Assessment', filters={'lease': lease.name, 'docstatus': 1}, pluck='name'):
        for row in frappe.get_doc('Mall Monthly Assessment', other).rows:
            if any(a <= getdate(row.period_end) and b >= getdate(row.period_start)
                   for a,b in seen.get(row.charge_label, [])):
                frappe.throw('该费用期间已有生效的单期核定 ' + other)
    doc.lease_hash = lease_hash(lease)
    doc.reviewed_by = frappe.session.user
    doc.reviewed_at = now_datetime()


def cancel_assessment(doc):
    locked_lease(doc.lease)
    for row in frappe.get_all('Mall Payment Notice', filters={'assessment':doc.name,'notice_status':'已出具'}, pluck='name'):
        frappe.get_doc('Mall Payment Notice', row).db_set(
            {'notice_status':'已失效','active_key':None,'invalidated_reason':'单期核定已取消'})


def get_batch(name):
    assessment = frappe.get_doc('Mall Monthly Assessment', name)
    assessment.check_permission('read')
    lease = locked_lease(assessment.lease)
    assessment = frappe.get_doc('Mall Monthly Assessment', name, for_update=True)
    if assessment.docstatus != 1 or lease.docstatus == 2 or assessment.lease_hash != lease_hash(lease):
        frappe.throw('单期核定已变化或失效，请重新核对')
    rows = []
    total = Decimal(0)
    for row in assessment.rows:
        item = row.as_dict()
        item.update(period_no=1, due_date=assessment.due_date, notice_date=None, delivery_time=None)
        rows.append(item)
        total += amount(item['payable_amount'])
    plan = frappe._dict(name=assessment.name, merchant_name=lease.merchant_name, currency=lease.currency or 'CNY',
                        company=lease.company, contract_no=lease.contract_no or '系统归档号 ' + lease.name,
                        calculation_details=[])
    batch = dict(key=assessment.name, rows=rows, total=str(total), due_date=assessment.due_date,
                 due_terms=assessment.due_terms,
                 eligible_from=assessment.eligible_from,
                 notice_date=None, delivery_time=None)
    return assessment, lease, plan, batch

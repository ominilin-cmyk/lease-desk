"""Manual PDF samples from locked, reviewed payment plans."""
import json
from hashlib import sha256
import frappe
from frappe.utils import getdate,nowdate,now_datetime
from mall_ops.billing import source_hash
from mall_ops.payment_plan import locked_lease
from mall_ops.notice_document import groups,amount,build_payload
from mall_ops.notice_output import add_layout_context, save_notice_pdf
from mall_ops.notice_templates import current_notice_template

def encode(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,default=str)

def locked_plan(name):
    lease_name=frappe.db.get_value('Mall Payment Plan',name,'lease')
    if not lease_name:frappe.throw('应付计划不存在')
    lease=locked_lease(lease_name)
    plan=frappe.get_doc('Mall Payment Plan',name,for_update=True);plan.check_permission('read')
    if plan.docstatus!=1 or plan.plan_status!='已核对' or not plan.calculation_reviewed or plan.active_lease!=lease.name:
        frappe.throw('只有已核对且有效的应付计划可以生成通知书')
    if lease.docstatus!=1 or source_hash(lease.as_dict())!=plan.source_hash:
        frappe.throw('合同状态或规则与计划不一致，请重新核对')
    rows=[r.as_dict() for r in plan.schedule]
    batches=groups(rows)
    for column,total in [('base_amount','total_base'),('discount_amount','total_discount'),('added_tax','total_tax'),('payable_amount','total_payable')]:
        if sum(amount(r[column]) for r in rows)!=amount(plan.get(total)):
            frappe.throw('计划汇总金额不一致，请重新核对')
    return plan,lease,batches

@frappe.whitelist(methods=['POST'])
def available_groups(plan):
    doc,lease,batches=locked_plan(plan)
    return [{k:v for k,v in g.items() if k!='rows'}|{'row_count':len(g['rows'])} for g in batches if amount(g['total'])>0]

@frappe.whitelist(methods=['POST'])
def template_default(plan):
    locked_plan(plan)
    record,_ = current_notice_template()
    return {'template_id':record.name,'require_choice':False,'description':record.display_name}

@frappe.whitelist(methods=['POST'])
def generate_notice(plan,group_key,issue_date=None,template_id=None):
    # Generation follows the plan's read permission; immutable records cannot be manually inserted.
    doc,lease,batches=locked_plan(plan)
    chosen=next((g for g in batches if g['key']==group_key),None)
    if not chosen:frappe.throw('付款分组不存在，请刷新计划')
    if amount(chosen['total'])<=0:frappe.throw('零元分组无需付款，不生成付款通知书')
    date=str(getdate(issue_date or nowdate()))
    profile_name=frappe.db.get_value('Mall Notice Profile',{'company':doc.company,'commercial_project':lease.commercial_project},'name')
    profile=frappe.get_doc('Mall Notice Profile',profile_name).as_dict() if profile_name else {}
    record,template=current_notice_template()
    if template_id and template_id != record.name:
        frappe.throw('当前统一使用本站标准收费单模板，请刷新页面后重试')
    if lease.get('collection_source'):
        for key,field in [('issuer_name','notice_issuer'),('payee_name','notice_payee'),
                          ('bank_name','notice_bank'),('bank_account','notice_account')]:
            profile[key] = lease.get(field)
    digest=sha256(template).hexdigest()
    payload=build_payload(doc.as_dict(),lease.as_dict(),profile,chosen,'待生成编号',date)
    add_layout_context(payload,lease)
    fingerprint=sha256((encode(payload)+digest+record.name).encode()).hexdigest()
    active_key='review-pdf-v1:'+plan+':'+group_key
    old=frappe.db.get_value('Mall Payment Notice',{'active_key':active_key},['name','request_hash'],as_dict=True)
    if old:
        existing=frappe.get_doc('Mall Payment Notice',old.name);existing.check_permission('read')
        if old.request_hash!=fingerprint:frappe.throw('该批次已有样例且出具日期、收款信息或模板已变化。请先作废旧样例，再生成新版本。')
        return old.name
    notice=frappe.get_doc({'doctype':'Mall Payment Notice','plan':plan,'lease':lease.name,
        'contract_no':doc.contract_no,'merchant_name':doc.merchant_name,'notice_status':'待格式确认',
        'issue_date':date,'due_date':chosen['due_date'],'notice_date':chosen['notice_date'],
        'delivery_time':chosen['delivery_time'],'currency':doc.currency,'total_payable':chosen['total'],
        'used_template':record.name,'template_label':record.display_name,'template_digest':digest,
        'format_version':'review-pdf-v1','generated_by':frappe.session.user,'generated_at':now_datetime(),
        'request_hash':fingerprint,'group_key':group_key,'active_key':active_key})
    notice.flags.generated_notice=True;notice.insert(ignore_permissions=True)
    payload['notice_no']=notice.name
    save_notice_pdf(notice, payload, template)
    return notice.name

@frappe.whitelist(methods=['POST'])
def void_notice(name):
    lease=frappe.db.get_value('Mall Payment Notice',name,'lease');locked_lease(lease)
    notice=frappe.get_doc('Mall Payment Notice',name,for_update=True);notice.check_permission('read')
    if notice.get('assessment'):
        frappe.get_doc('Mall Monthly Assessment',notice.assessment).check_permission('cancel')
    else:
        frappe.get_doc('Mall Payment Plan',notice.plan).check_permission('cancel')
    if notice.notice_status not in ('待格式确认','已出具'):return name
    notice.db_set({'notice_status':'已作废','active_key':None,'invalidated_reason':'人工作废通知书'})
    notice.add_comment('Info','通知书已作废。原Word文件保留供追溯。')
    return name

def invalidate_for_plan(plan):
    for name in frappe.get_all('Mall Payment Notice',filters={'plan':plan.name,'notice_status':['in',['待格式确认','已出具']]},pluck='name'):
        notice=frappe.get_doc('Mall Payment Notice',name)
        notice.db_set({'notice_status':'已失效','active_key':None,'invalidated_reason':'来源应付计划已取消'})
        notice.add_comment('Info','来源应付计划已取消，通知书同步失效；原文件保留供追溯。')

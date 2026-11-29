"""Frappe orchestration. Calculation uses only confirmed structured contract rules."""
import json
import frappe
from frappe.utils import cint
from mall_ops.billing import generate, snapshot, source_hash, ENGINE_VERSION
from mall_ops.rules import RuleError
from mall_ops.supplement_terms import effective_terms

def locked_lease(name):
    frappe.db.sql('select name from `tabMall Lease` where name=%s for update',name)
    doc=frappe.get_doc('Mall Lease',name,for_update=True)
    doc.check_permission('read')
    return doc

def normalize_options(options):
    if isinstance(options,str): options=json.loads(options)
    options=options or {}
    scope=options.get('fixed_discount_scope') or ''
    if scope not in ('','费用计费月','付款周期'): frappe.throw('定额减免口径不支持')
    normalized={'fixed_discount_scope':scope,'allow_gaps':bool(cint(options.get('allow_gaps'))),
                'holiday_unadjusted':bool(cint(options.get('holiday_unadjusted')))}
    if options.get('opening_rates'):
        frappe.throw('请在合同附件登记开业率告知书或确认函，再生成计划。')
    return normalized

@frappe.whitelist()
def generate_plan(lease,options=None):
    frappe.has_permission('Mall Payment Plan','create',throw=True)
    contract=locked_lease(lease)
    if contract.docstatus!=1: frappe.throw('只有已确认合同可以生成应付计划')
    options=normalize_options(options)
    matches=frappe.db.sql('select name from `tabMall Payment Plan` where active_lease=%s for update',lease)
    current=matches[0][0] if matches else None
    if current:
        plan=frappe.get_doc('Mall Payment Plan',current,for_update=True);plan.check_permission('read')
        if plan.source_hash!=source_hash(contract.as_dict()): frappe.throw('原有计划与合同规则不一致，请先作废或取消旧计划')
        if plan.engine_version!=ENGINE_VERSION: frappe.throw('已有旧引擎版本计划，请核对后作废或取消，再生成新版本')
        if normalize_options(plan.options_json)!=options: frappe.throw('已有不同计算选项的有效计划，请先打开旧计划并作废或取消')
        return current
    plan=frappe.get_doc({'doctype':'Mall Payment Plan','lease':lease,
        'options_json':json.dumps(options,ensure_ascii=False),'calculation_reviewed':0})
    plan.flags.generated_from_contract=True
    plan.insert()
    return plan.name

@frappe.whitelist()
def discard_plan(name):
    lease=frappe.db.get_value('Mall Payment Plan',name,'lease')
    locked_lease(lease)
    plan=frappe.get_doc('Mall Payment Plan',name);plan.check_permission('write')
    if plan.docstatus!=0: frappe.throw('已核对计划请使用取消功能')
    if plan.plan_status=='已失效': return name
    plan.db_set({'plan_status':'已失效','active_lease':None,'calculation_reviewed':0})
    plan.add_comment('Info','未确认计划已作废，保留原计算记录。')
    return name

def invalidate_for_cancel(contract):
    """Called within lease cancellation transaction; submitted plans are cancelled first."""
    for row in frappe.get_all('Mall Payment Plan',filters={'active_lease':contract.name},fields=['name','docstatus']):
        plan=frappe.get_doc('Mall Payment Plan',row.name)
        if row.docstatus==1:
            plan.check_permission('cancel');plan.cancel()
        else:
            plan.db_set({'plan_status':'已失效','active_lease':None,'calculation_reviewed':0})
            plan.add_comment('Info','来源合同取消，本计划同步失效；未产生任何付款通知书。')

def calculate_document(plan):
    contract=locked_lease(plan.lease)
    if contract.docstatus!=1: frappe.throw('来源合同已取消或未确认，不能保存或确认计划')
    data=contract.as_dict()
    digest=source_hash(data)
    old=plan.get_doc_before_save()
    if old:
        if plan.lease!=old.lease or old.plan_status!='待核对': frappe.throw('计划来源或状态不能修改；需要重新计算时请作废后重新生成')
        if old.source_hash!=digest or old.engine_version!=ENGINE_VERSION: frappe.throw('合同规则或计算版本已变化，请作废后重新生成')
        plan.options_json=old.options_json
    elif not plan.flags.generated_from_contract:
        frappe.throw('请从已确认合同的“生成全租期应付计划”按钮生成计划')
    options=normalize_options(plan.options_json)
    try: result=generate(data,options)
    except (RuleError,ValueError) as exc: frappe.throw(str(exc),title='暂不能生成应付计划')
    effective=effective_terms(data)
    for key in ('contract_no','merchant','merchant_name','company','currency','lease_start','lease_end'):
        plan.set(key,effective.get(key))
    if not plan.contract_no:
        plan.contract_no = '系统归档号 ' + contract.name
    plan.source_snapshot=json.dumps(snapshot(data),ensure_ascii=False,indent=2)
    plan.source_hash=digest;plan.engine_version=ENGINE_VERSION
    plan.options_json=json.dumps(options,ensure_ascii=False,sort_keys=True)
    plan.active_lease=contract.name
    plan.plan_status='待核对'
    plan.set('schedule',result['rows']);plan.set('calculation_details',result['details'])
    plan.total_base=result['totals']['base_amount'];plan.total_discount=result['totals']['discount_amount']
    plan.total_tax=result['totals']['added_tax'];plan.total_payable=result['totals']['payable_amount']
    plan.row_count=len(result['rows']);plan.policy=result['policy']
    plan.warnings='\n'.join(result['warnings']) or '结构化规则计算通过；请对照合同原文核对后确认计划。'
    plan.reviewed_by=None;plan.reviewed_at=None
    # Caller-supplied amounts, fingerprints, status and snapshot are always overwritten by server calculation.


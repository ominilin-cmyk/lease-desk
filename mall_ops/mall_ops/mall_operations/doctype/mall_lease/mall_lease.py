import frappe
from frappe.model.document import Document
from frappe.utils import flt, now_datetime, validate_email_address
from mall_ops.rules import RuleError, validate_lease
from mall_ops.billing import documented_rates, rate_documents, snapshot
from mall_ops.supplement_terms import effective_terms


class MallLease(Document):
    def on_update(self):
        from mall_ops.supplement_review import start_new
        start_new(self)

    def on_update_after_submit(self):
        self.on_update()


    def before_validate(self):
        # Paper archives can be saved before every business field has been transcribed.
        self.flags.ignore_mandatory = bool(self.docstatus == 0 and self.contract_file)
        # Imported drafts retain missing values. Full required-field and rule checks run on submit.
        if self.import_source:
            source = frappe.get_doc('Mall Contract Import', self.import_source)
            source.check_permission('read')
            if not self.is_new() and self.has_value_changed('import_source'):
                frappe.throw('不能更换合同识别来源')
            if source.lease and source.lease != self.name and not self.amended_from:
                frappe.throw('此识别记录已有合同草稿')
            self.flags.ignore_mandatory = self.docstatus == 0

    def validate_rate_documents(self):
        try:
            documented_rates(self.as_dict())
        except (RuleError, ValueError) as exc:
            frappe.throw(str(exc))
        for row in rate_documents(self.as_dict()):
            files = frappe.get_all("File", filters={"file_url":row.file}, pluck="name")
            if not any(frappe.has_permission("File","read",doc=frappe.get_doc("File",name)) for name in files):
                frappe.throw("请上传可访问的开业率确认文件原件")

    def before_update_after_submit(self):
        from mall_ops.supplement_review import guard
        guard(self)
        old = self.get_doc_before_save()
        if {r.name for r in old.attachments} - {r.name for r in self.attachments}:
            frappe.throw("已确认的合同附件须保留，请通过合同修订更正")
        self.validate_rate_documents()
        if snapshot(old.as_dict()).get("attachments") != snapshot(self.as_dict()).get("attachments"):
            self.check_permission("submit")
            if frappe.db.exists("Mall Payment Plan", {"active_lease":self.name}):
                frappe.throw("本合同已有有效应付计划。请先核对并作废或取消该计划，再保存确认文件并重新生成计划。")

    def validate(self):
        from mall_ops.supplement_review import guard
        guard(self)
        self.validate_rate_documents()
        self.contract_no = (self.contract_no or "").strip()
        self.active_contract_no = (self.contract_no or None) if self.docstatus != 2 else None
        if self.active_contract_no and frappe.db.exists("Mall Lease", {
                "commercial_project": self.commercial_project, "active_contract_no": self.active_contract_no,
                "name": ["!=", self.name or ""]}):
            frappe.throw("本项目内该合同原编号已有草稿或已确认记录，请打开原记录；合同修订请先取消原记录再修订。")
        data = self.as_dict()
        try:
            data=effective_terms(data)
            validate_lease(data, submitting=self.docstatus == 1)
        except (RuleError, ValueError) as exc:
            if (self.import_source or self.contract_file) and self.docstatus == 0:
                # Clear stale calculated values when an incomplete draft cannot be validated.
                areas = [flt(row.leased_area) for row in self.units]
                self.total_area = sum(areas) if all(area > 0 for area in areas) else 0
                self.rule_check = '识别草稿待补齐：' + str(exc)
                self.confirmation_status = '草稿'
                for row in self.concessions:
                    row.resolved_from = row.resolved_to = None
                    row.resolution_status = '待核对'
                for row in self.payment_rules:
                    row.first_period_end = row.first_due_date = row.first_notice_date = None
                return
            frappe.throw(str(exc), title="合同规则需要调整")
        self.total_area = data["total_area"]
        self.rule_check = data["rule_check"]
        for original, checked in zip(self.concessions, data.get("concessions", [])):
            for field in ("resolved_from", "resolved_to", "resolution_status"):
                original.set(field, checked.get(field))
        for original, checked in zip(self.payment_rules, data.get("payment_rules", [])):
            for field in ("first_period_end", "first_due_date", "first_notice_date"):
                original.set(field, checked.get(field))
        self.confirmation_status = {0: "草稿", 1: "已确认", 2: "已取消"}[self.docstatus]
        if self.delivery_channel == "邮件附件" and not self.recipient_email:
            frappe.throw("选择邮件交付时请填写接收邮箱")
        if self.recipient_email:
            validate_email_address(self.recipient_email, throw=True)
        if self.word_template and not self.word_template.lower().split("?")[0].endswith(".docx"):
            frappe.throw("付款通知书模板请使用 .docx 格式")

    def before_submit(self):
        if (not self.signed_on or not self.contract_no) and not (self.signed_evidence or '').strip():
            frappe.throw('原件编号或签署日留白时，请记录签章所在页和核对结果')
        if self.amended_from:
            original = frappe.get_doc("Mall Lease", self.amended_from)
            before, after = snapshot(original.as_dict()), snapshot(self.as_dict())
            business_fields = ("lease_start","lease_end","signed_on","handover_date","opening_date","deposit_amount",
                               "currency","units","charge_rules","concessions","payment_rules")
            if any(before.get(k) != after.get(k) for k in business_fields):
                basis = self.revision_basis_file
                files = frappe.get_all("File",filters={"file_url":basis},pluck="name") if basis else []
                if basis == original.contract_file or not any(
                        frappe.has_permission("File","read",doc=frappe.get_doc("File",name)) for name in files):
                    frappe.throw("本次修订改变已确认条款，请在“本次修订依据文件”上传或选择相应协议、告知书或确认函")
        if not frappe.db.exists("File", {"file_url": self.contract_file}):
            frappe.throw("合同原件文件不存在，请重新上传后提交")
        self.confirmed_by = frappe.session.user
        self.confirmed_at = now_datetime()

    def before_cancel(self):
        for name in frappe.get_all('Mall Monthly Assessment', filters={'lease':self.name,'docstatus':1}, pluck='name'):
            frappe.get_doc('Mall Monthly Assessment',name).cancel()
        from mall_ops.payment_plan import invalidate_for_cancel
        invalidate_for_cancel(self)
        self.confirmation_status = "已取消"
        self.active_contract_no = None

    @frappe.whitelist()
    def check_rules(self):
        self.check_permission("read")
        data = self.as_dict()
        try:
            validate_lease(data)
        except (RuleError, ValueError) as exc:
            frappe.throw(str(exc), title="合同规则需要调整")
        return {"message": data["rule_check"], "total_area": data["total_area"],
                "concessions": len(data.get("concessions", [])),
                "payment_rules": len(data.get("payment_rules", []))}

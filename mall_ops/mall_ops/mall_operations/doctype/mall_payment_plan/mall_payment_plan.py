import frappe
from frappe.model.document import Document
from frappe.utils import now_datetime
from mall_ops.payment_plan import calculate_document, locked_lease

class MallPaymentPlan(Document):
    def validate(self):
        calculate_document(self)

    def before_submit(self):
        if not self.calculation_reviewed:
            frappe.throw('请逐期核对金额、减免、税费、日期和计算口径后勾选核对确认')
        self.plan_status='已核对'
        self.reviewed_by=frappe.session.user
        self.reviewed_at=now_datetime()

    def before_cancel(self):
        locked_lease(self.lease)
        from mall_ops.payment_notice import invalidate_for_plan
        invalidate_for_plan(self)
        self.plan_status='已取消';self.active_lease=None


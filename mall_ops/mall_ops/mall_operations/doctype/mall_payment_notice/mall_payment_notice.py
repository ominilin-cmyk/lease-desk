import frappe
from frappe.model.document import Document

class MallPaymentNotice(Document):
    def validate(self):
        if not self.is_new() or not self.flags.generated_notice:
            frappe.throw('通知书为不可改写的生成记录，请从已核对计划生成；修改格式时请作废后重建')

    def on_trash(self):
        frappe.throw('通知书须保留追溯记录，请使用作废功能')

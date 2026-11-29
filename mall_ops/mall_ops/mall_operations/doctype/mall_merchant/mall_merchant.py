import frappe
from frappe.model.document import Document
from frappe.utils import validate_email_address
from mall_ops.project_keys import validate_project_key


class MallMerchant(Document):
    def validate(self):
        self.merchant_name = (self.merchant_name or "").strip()
        if not self.merchant_name:
            frappe.throw("请填写商户签约全称")
        validate_project_key(self, "merchant_name")
        if self.email:
            validate_email_address(self.email, throw=True)

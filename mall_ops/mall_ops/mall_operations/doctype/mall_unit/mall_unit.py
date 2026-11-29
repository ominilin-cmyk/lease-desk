import frappe
from frappe.model.document import Document
from mall_ops.rules import number
from mall_ops.project_keys import validate_project_key


class MallUnit(Document):
    def validate(self):
        self.unit_code = (self.unit_code or "").strip()
        validate_project_key(self, "unit_code")
        if number(self.default_area) <= 0:
            frappe.throw("铺位参考面积必须大于零")

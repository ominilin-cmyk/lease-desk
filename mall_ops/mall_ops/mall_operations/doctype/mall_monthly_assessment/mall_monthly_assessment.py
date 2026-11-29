from frappe.model.document import Document
from mall_ops.monthly_assessment import validate_assessment, cancel_assessment


class MallMonthlyAssessment(Document):
    def validate(self):
        validate_assessment(self)

    def before_cancel(self):
        cancel_assessment(self)

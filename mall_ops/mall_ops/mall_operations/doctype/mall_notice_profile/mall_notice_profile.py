from frappe.model.document import Document
from mall_ops.project_keys import validate_project_key


class MallNoticeProfile(Document):
    def validate(self):
        validate_project_key(self, "company")

import re

import frappe
from frappe.model.document import Document

from mall_ops.ai_models import ENDPOINTS


class MallOnlineModel(Document):
    def validate(self):
        if self.provider not in ENDPOINTS:
            frappe.throw('请选择已支持的服务商')
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.:_-]{0,99}', self.model_id or ''):
            frappe.throw('请填写有效的模型 ID，可包含字母、数字、点、冒号、短横线及下划线')

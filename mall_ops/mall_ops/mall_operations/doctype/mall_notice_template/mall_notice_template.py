from hashlib import sha256
import frappe
from frappe.model.document import Document
from mall_ops.notice_templates import read_template, validate_layout


class MallNoticeTemplate(Document):
    def validate(self):
        self.template_name=(self.template_name or '').strip()
        self.version_label=(self.version_label or '').strip()
        if not self.template_name or not self.version_label:frappe.throw('请填写模板名称和版本')
        self.display_name=self.template_name+' · '+self.version_label
        old=self.get_doc_before_save()
        self.published_hash=old.published_hash if old else None
        if self.published_hash and (self.template_status=='草稿' or any(self.has_value_changed(k)
                for k in ('template_name','version_label','template_file'))):
            frappe.throw('此版本已启用过。请点击“新建版本”上传修改后的文件。')
        if self.template_status=='启用':
            content=read_template(self.template_file)
            digest=sha256(content).hexdigest()
            if self.published_hash and self.published_hash!=digest: frappe.throw('文件内容已变化，请另建新版')
            validate_layout(content)
            self.published_hash=digest


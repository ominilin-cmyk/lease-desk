import frappe
from frappe.model.document import Document

from mall_ops.project_migration import PROJECT_DOCTYPE, SCOPED_DOCTYPES, FILE_PROJECT_FIELD


class MallCommercialProject(Document):
    def has_permission(self, permtype="read", *, debug=False, user=None):
        if permtype == "create" and self.is_new() and not self.flags.ignore_permissions:
            # A manager limited to existing project names cannot already hold a grant
            # for an as-yet nonexistent project. Check the role's native create right;
            # after_insert grants access only to the record they just created.
            return frappe.has_permission(PROJECT_DOCTYPE, "create", user=user)
        return super().has_permission(permtype, debug=debug, user=user)

    def before_validate(self):
        self.project_name = (self.project_name or "").strip()
        if not self.project_name or self.project_name != self.name:
            frappe.throw("项目名称应与记录名称一致；更名请使用重命名功能。")

    def after_insert(self):
        user = frappe.session.user
        if not user or user in ("Administrator", "Guest"):
            return
        if frappe.has_permission(PROJECT_DOCTYPE, "create") and frappe.db.exists(
                "User Permission", {"user": user, "allow": PROJECT_DOCTYPE}):
            frappe.get_doc({
                "doctype": "User Permission", "user": user, "allow": PROJECT_DOCTYPE,
                "for_value": self.name, "apply_to_all_doctypes": 1,
            }).insert(ignore_permissions=True)

    def check_usage(self):
        frappe.db.get_value(PROJECT_DOCTYPE, self.name, "name", for_update=True)
        for doctype in SCOPED_DOCTYPES:
            if frappe.db.exists(doctype, {"commercial_project": self.name}):
                frappe.throw("项目已有关联业务记录，不能删除或更名。")
        if frappe.db.has_column("File", FILE_PROJECT_FIELD) and frappe.db.exists(
                "File", {FILE_PROJECT_FIELD: self.name}):
            frappe.throw("项目已有关联文件，不能删除或更名。")

    def before_rename(self, old, new, merge=False):
        self.check_usage()
        if merge and old != new:
            target = frappe.get_doc(PROJECT_DOCTYPE, new)
            target.check_permission("write")
            target.check_usage()

    def on_trash(self):
        self.check_usage()

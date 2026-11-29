import frappe


def validate_project_key(doc, fieldname):
    """Report a project-local duplicate before the database's race-safe unique constraint."""
    value = doc.get(fieldname)
    if value and doc.commercial_project and frappe.db.exists(doc.doctype, {
            "commercial_project": doc.commercial_project, fieldname: value, "name": ["!=", doc.name or ""]}):
        frappe.throw(f"本项目已有相同的{doc.meta.get_label(fieldname)}，请使用原记录。")

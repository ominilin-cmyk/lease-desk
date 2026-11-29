"""Read-only access to issued notices for explicitly configured service accounts."""
import base64
import calendar
import hashlib
import re
from datetime import date
from pathlib import Path
from urllib.parse import unquote

import frappe
from frappe.utils import getdate, nowdate

from mall_ops.billing import source_hash

ROLE = "商场收费单取件"
PROJECT_DOCTYPE = "Mall Commercial Project"
MAX_BYTES = 20 * 1024 * 1024


def service_project():
    """Bind the existing allowlists to their actual service user and one explicit User Permission."""
    user = frappe.session.user
    frappe.only_for(ROLE)
    allowed = frappe.conf.get("mall_notice_service_users") or []
    if not isinstance(allowed, list) or user not in allowed or not frappe.db.get_value("User", user, "enabled"):
        raise frappe.PermissionError
    grants = frappe.get_all("User Permission", filters={"user": user, "allow": PROJECT_DOCTYPE},
                            fields=["for_value", "apply_to_all_doctypes", "applicable_for"], limit_page_length=2)
    if len(grants) != 1 or not grants[0].apply_to_all_doctypes or grants[0].applicable_for:
        raise frappe.PermissionError
    project = grants[0].for_value
    if not project or not frappe.db.exists(PROJECT_DOCTYPE, project):
        raise frappe.PermissionError
    if getattr(frappe.local, "request", None):
        requested = unquote(frappe.get_request_header("X-Mall-Project") or "")
        if requested and requested != project:
            raise frappe.PermissionError
    return project


@frappe.whitelist(methods=["POST"])
def project_scope():
    return {"commercial_project": service_project()}


def scoped_doc(doctype, name, project):
    if not name or not frappe.db.exists(doctype, {"name": name, "commercial_project": project}):
        raise frappe.PermissionError
    doc = frappe.get_doc(doctype, name)
    if doc.get("commercial_project") != project:
        raise frappe.PermissionError
    return doc


def notice_file_name(notice, project, url):
    return frappe.db.get_value("File", {"attached_to_doctype": "Mall Payment Notice", "attached_to_name": notice,
                                        "mall_commercial_project": project, "file_url": url,
                                        "is_private": 1, "is_folder": 0}, "name")


def delivery_file(doc):
    """Return an issued PDF only when its private path and digest are present."""
    if doc.get("format_version") != "issued-pdf-v1":
        return None
    url, digest = doc.get("pdf_file"), doc.get("pdf_hash")
    if (not isinstance(url, str) or not url.startswith("/private/files/")
            or Path(url).suffix.lower() != ".pdf" or not isinstance(digest, str)
            or not re.fullmatch("[0-9a-f]{64}", digest)):
        return None
    return "pdf", url, digest


@frappe.whitelist(methods=["POST"])
def search(month, merchant=""):
    project = service_project()
    if not isinstance(month, str) or not re.fullmatch(r"20[0-9]{2}-(?:0[1-9]|1[0-2])", month):
        frappe.throw("请填写 YYYY-MM 格式的收费年月")
    if not isinstance(merchant, str) or len(merchant) > 100:
        frappe.throw("商户关键字过长")
    first = date.fromisoformat(month + "-01")
    last = first.replace(day=calendar.monthrange(first.year, first.month)[1])
    meta = frappe.get_meta("Mall Payment Notice")
    due_terms = "n.due_terms" if meta.has_field("due_terms") else "NULL"
    release_gate = "AND (n.eligible_from IS NULL OR n.eligible_from <= %s)" if meta.has_field("eligible_from") else ""
    pdf_fields = ", ".join("n." + field if meta.has_field(field) else "NULL AS " + field
                           for field in ("pdf_file", "pdf_hash"))
    file_fields = f"n.format_version, n.word_file, n.file_hash, {pdf_fields}"
    # Match a fee period's starting month, using all rows in the existing payment batch.
    query = f"""
        SELECT DISTINCT n.name, n.merchant_name, n.contract_no, n.due_date, {due_terms} AS due_terms,
            {file_fields}, NULL AS assessment
        FROM `tabMall Payment Notice` n
        JOIN `tabMall Lease` l ON l.name = n.lease AND l.docstatus = 1
        JOIN `tabMall Payment Plan` p ON p.name = n.plan AND p.active_lease = l.name
        JOIN `tabMall Payable Row` r ON r.parent = p.name AND r.parentfield = 'schedule'
            AND r.parenttype = 'Mall Payment Plan' AND r.due_date = n.due_date
            AND r.notice_date <=> n.notice_date AND r.delivery_time <=> n.delivery_time
        WHERE n.commercial_project = %s AND l.commercial_project = n.commercial_project
            AND p.commercial_project = n.commercial_project
            AND n.notice_status = '已出具' AND n.docstatus < 2 AND n.active_key = CONCAT('issued:', p.name, ':', n.group_key)
            {release_gate}
            AND p.docstatus = 1 AND p.calculation_reviewed = 1 AND p.plan_status = '已核对'
            AND r.period_start BETWEEN %s AND %s
            AND LOCATE(%s, CONCAT_WS(' ', n.name,l.name,n.contract_no,n.merchant_name,l.brand_name)) > 0
    """
    today = nowdate()
    values = [project] + ([today] if release_gate else []) + [first, last, merchant.strip()]
    if meta.has_field("assessment"):
        query += f"""
            UNION ALL
            SELECT n.name, n.merchant_name, n.contract_no, n.due_date, {due_terms} AS due_terms,
                {file_fields}, a.name AS assessment
            FROM `tabMall Payment Notice` n
            JOIN `tabMall Monthly Assessment` a ON a.name = n.assessment AND a.docstatus = 1
            JOIN `tabMall Lease` l ON l.name = a.lease AND n.lease = l.name AND l.docstatus < 2
            WHERE n.commercial_project = %s AND l.commercial_project = n.commercial_project
                AND a.commercial_project = n.commercial_project AND n.notice_status = '已出具' AND n.docstatus < 2
                {release_gate}
                AND n.active_key = CONCAT('monthly:', a.name) AND a.billing_month = %s
                AND LOCATE(%s, CONCAT_WS(' ', n.name,l.name,n.contract_no,n.merchant_name,l.brand_name)) > 0
        """
        values.extend([project] + ([today] if release_gate else []) + [month, merchant.strip()])
    rows = []
    for row in frappe.db.sql(query + " ORDER BY due_date, name", values, as_dict=True):
        asset = delivery_file(row)
        if not asset:
            continue
        if not notice_file_name(row.name, project, asset[1]):
            continue
        assessment = row.pop("assessment")
        if assessment and not current_assessment(scoped_doc("Mall Monthly Assessment", assessment, project), project):
            continue
        rows.append({field: row[field] for field in ("name", "merchant_name", "contract_no", "due_date", "due_terms")}
                    | {"format": asset[0]})
        if len(rows) == 21:
            break
    return {"commercial_project": project, "items": rows[:20], "more": len(rows) > 20}


def current_assessment(assessment, project):
    from mall_ops.monthly_assessment import lease_hash

    lease = scoped_doc("Mall Lease", assessment.lease, project)
    return (assessment.docstatus == 1 and lease.docstatus != 2
            and assessment.lease_hash == lease_hash(lease))


@frappe.whitelist(methods=["POST"])
def attachment(notice, expected_sha256=None):
    project = service_project()
    if not isinstance(notice, str) or not re.fullmatch(r"MPN-[0-9]{4}-[0-9]{5,}", notice):
        frappe.throw("通知单编号无效")
    doc = scoped_doc("Mall Payment Notice", notice, project)
    if doc.get("eligible_from") and getdate(doc.eligible_from) > getdate(nowdate()):
        frappe.throw("尚未到本通知单的交付日期")
    if doc.notice_status != "已出具" or doc.docstatus == 2:
        frappe.throw("此单据尚未出具或已经失效")
    if doc.get("assessment"):
        assessment = scoped_doc("Mall Monthly Assessment", doc.assessment, project)
        valid = (assessment.lease == doc.lease and doc.active_key == "monthly:" + assessment.name
                 and current_assessment(assessment, project))
    else:
        plan = scoped_doc("Mall Payment Plan", doc.plan, project)
        lease = scoped_doc("Mall Lease", doc.lease, project)
        valid = (doc.group_key and doc.active_key == f"issued:{doc.plan}:{doc.group_key}" and lease.docstatus == 1
                 and plan.docstatus == 1 and plan.active_lease == lease.name and plan.lease == lease.name
                 and plan.plan_status == "已核对" and plan.calculation_reviewed
                 and plan.source_hash == source_hash(lease.as_dict()))
    if not valid:
        frappe.throw("收费单来源已发生变化，请先复核")
    selected = delivery_file(doc)
    if not selected:
        frappe.throw("此通知单的正式 PDF 尚未就绪")
    kind, url, expected_digest = selected
    suffix = ".pdf"
    file_name = notice_file_name(doc.name, project, url)
    if not file_name:
        raise frappe.PermissionError
    file = frappe.get_doc("File", file_name)
    root = Path(frappe.get_site_path("private", "files")).resolve()
    path = Path(file.get_full_path()).resolve()
    if not path.is_relative_to(root) or path.suffix.lower() != suffix or not 0 < path.stat().st_size <= MAX_BYTES:
        frappe.throw("收费单文件无效")
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    digest = hashlib.sha256(data).hexdigest()
    if kind == "pdf" and not (data.startswith(b"%PDF-") and data.rstrip().endswith(b"%%EOF")):
        frappe.throw("附件不是有效的收费单 PDF")
    if len(data) > MAX_BYTES or digest != expected_digest or (expected_sha256 is not None and expected_sha256 != digest):
        frappe.throw("收费单附件摘要已变化")
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(doc.merchant_name or "")).strip()[:48]
    result = {"commercial_project": project, "notice": notice, "filename": f"{notice}-{name}-收费通知单{suffix}",
              "sha256": digest, "format": kind}
    if expected_sha256 is None:
        result["data"] = base64.b64encode(data).decode("ascii")
    return result

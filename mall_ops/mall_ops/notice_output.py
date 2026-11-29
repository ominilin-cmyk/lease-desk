"""Render the site's unified notice layout for both issuance and non-posting previews."""
import json
from hashlib import sha256

import frappe
from frappe.utils.file_manager import save_file

from mall_ops.notice_document import render_docx
from mall_ops.notice_pdf import convert_docx
from mall_ops.notice_templates import current_notice_template


def add_layout_context(payload, lease):
    payload["project_name"] = lease.get("commercial_project") or ""
    payload.setdefault('unit_area', str(lease.total_area or ''))
    cycles = {r.charge_label: r.payment_cycle for r in lease.payment_rules}
    for row in payload['rows']:
        label = row['charge_label'].split('\n', 1)[0]
        row.setdefault('payment_cycle', cycles.get(label) or '')
    return payload


def save_notice_pdf(notice, payload, template):
    content = convert_docx(render_docx(payload, template))
    suffix = '-试验样张.pdf' if notice.notice_status == '待格式确认' else '-收费通知单.pdf'
    file = save_file(notice.name + suffix, content, notice.doctype, notice.name, is_private=1)
    archived = file.get_content(encodings=[])
    if (not file.is_private or file.attached_to_name != notice.name or file.attached_to_doctype != notice.doctype
            or archived != content):
        frappe.throw('PDF 归档校验失败，请重新生成')
    notice.db_set({'pdf_file': file.file_url, 'pdf_hash': sha256(archived).hexdigest(),
                   'source_payload': json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)})


@frappe.whitelist(methods=['GET'])
def download_preview(name):
    """Preview a saved issue using its original monetary snapshot; create no new receivable or notice."""
    notice = frappe.get_doc('Mall Payment Notice', name)
    notice.check_permission('read')
    if notice.notice_status != '已出具' or not notice.source_payload:
        frappe.throw('请从已出具的收费单打开模板试样')
    lease = frappe.get_doc('Mall Lease', notice.lease)
    lease.check_permission('read')
    payload = json.loads(notice.source_payload)
    if 'project_name' not in payload:
        add_layout_context(payload, lease)
    payload['review_banner'] = '试验样张　请勿据此付款'
    _, template = current_notice_template()
    content = convert_docx(render_docx(payload, template))
    frappe.local.response.update({'filename': notice.name + '-模板试样.pdf',
                                  'filecontent': content, 'type': 'download',
                                  'content_type': 'application/pdf',
                                  'display_content_as': 'attachment'})

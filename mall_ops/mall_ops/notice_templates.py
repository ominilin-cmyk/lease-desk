"""Reusable, versioned Word layouts for payment notices."""
from hashlib import sha256
from pathlib import Path
from zipfile import BadZipFile
from lxml.etree import XMLSyntaxError
import frappe
from mall_ops.notice_document import render_docx
from mall_ops.standard_template import template_bytes

UNIFIED_NAME = '通用收费通知书'
UNIFIED_VERSION = 'V1'


def read_template(url):
    if not url or not url.startswith(('/files/','/private/files/')) or not url.lower().endswith('.docx'):
        frappe.throw('请上传本站的 .docx 模板文件')
    for name in frappe.get_all('File',filters={'file_url':url},pluck='name'):
        file=frappe.get_doc('File',name)
        if frappe.has_permission('File','read',doc=file):
            if file.file_size and file.file_size>5*1024*1024: frappe.throw('模板不能超过5 MB')
            content=file.get_content()
            if not content:frappe.throw('模板文件为空')
            return content
    frappe.throw('请上传有权读取的模板文件')


def validate_layout(content):
    # Validate merge fields in memory without storing sample business records.
    fields = (
        "notice_no issue_date due_date merchant_name contract_no unit_names issuer_name "
        "payee_name bank_name bank_account contact_name contact_phone currency total "
        "money_name amount_words review_banner source_reference total_base total_discount "
        "total_tax reduction_note payment_note project_name unit_area"
    )
    payload = dict.fromkeys(fields.split(), "")
    payload["currency"] = "CNY"
    row = dict.fromkeys(("charge_label", "period", "payment_cycle"), "")
    row.update(dict.fromkeys(("base_amount", "discount_amount", "added_tax", "payable_amount"), "0"))
    payload["rows"] = [row]
    try:
        render_docx(payload,content)
    except (ValueError,KeyError,BadZipFile,XMLSyntaxError) as exc:
        frappe.throw('模板校验失败：'+frappe.utils.escape_html(str(exc)))


def published_template(name):
    doc=frappe.get_doc('Mall Notice Template',name,for_update=True)
    doc.check_permission('read')
    if doc.template_status!='启用':frappe.throw('该模板已停用或尚未启用，请选择其他版本')
    content=read_template(doc.template_file)
    if sha256(content).hexdigest()!=doc.published_hash:frappe.throw('模板文件与已启用版本不一致，请重新上传为新版')
    return doc,content


def current_notice_template():
    name = frappe.db.get_value('Mall Notice Template', {
        'template_name': UNIFIED_NAME, 'version_label': UNIFIED_VERSION,
    }, 'name')
    if not name:
        frappe.throw('统一收费单模板尚未发布，请检查站点迁移结果')
    return published_template(name)


def seed_library():
    from frappe.utils.file_manager import save_file
    if frappe.db.exists('Mall Notice Template', {'template_name': UNIFIED_NAME, 'version_label': UNIFIED_VERSION}):
        return
    doc = frappe.get_doc({
        'doctype': 'Mall Notice Template', 'template_name': UNIFIED_NAME,
        'version_label': UNIFIED_VERSION, 'template_status': '草稿',
    }).insert(ignore_permissions=True)
    file = save_file('standard-payment-notice-v1.docx', template_bytes(), doc.doctype, doc.name, is_private=1)
    doc.template_file = file.file_url
    doc.template_status = '启用'
    doc.save(ignore_permissions=True)

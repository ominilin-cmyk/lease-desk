"""Commercial project context for Desk sessions and explicitly scoped background jobs."""
from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
from urllib.parse import unquote

import frappe
from frappe.core.doctype.user_permission.user_permission import get_user_permissions
from frappe.sessions import get_expiry_in_seconds


PROJECT = 'Mall Commercial Project'
BUSINESS = ('Mall Merchant', 'Mall Unit', 'Mall Lease', 'Mall Contract Import', 'Mall Payment Plan',
            'Mall Monthly Assessment', 'Mall Payment Notice', 'Mall Notice Profile')
CHILD_PARENTS = {'Mall Lease Unit':'Mall Lease', 'Mall Charge Rule':'Mall Lease',
                 'Mall Concession Rule':'Mall Lease', 'Mall Payment Rule':'Mall Lease',
                 'Mall Lease Attachment':'Mall Lease', 'Mall Payable Row':'Mall Payment Plan',
                 'Mall Calculation Detail':'Mall Payment Plan', 'Mall Monthly Charge Row':'Mall Monthly Assessment'}
_job_project = ContextVar('mall_job_project', default=None)


def _denied(message='请先选择有权使用的商业项目'):
    frappe.throw(message, frappe.PermissionError)


def _session_key():
    sid = frappe.session.get('sid')
    if not sid or sid == 'Guest' or frappe.session.user == 'Guest':
        return None
    return 'mall-project-session:' + sha256((frappe.session.user+'\0'+sid).encode()).hexdigest()


def _permitted(project):
    if not project or not frappe.has_permission(PROJECT, 'read'):
        return False
    permissions = get_user_permissions().get(PROJECT, [])
    if permissions and project not in {item.doc for item in permissions}:
        return False
    return bool(frappe.db.exists(PROJECT, project))


def active_project():
    if _job_project.get():
        return _job_project.get()
    if not getattr(frappe.local,'request',None) or frappe.session.user == 'Guest':
        return None
    if hasattr(frappe.local,'mall_selected_project'):
        return frappe.local.mall_selected_project
    key = _session_key()
    if key:
        project = frappe.cache.get_value(key)
    else:
        # Stateless API clients explicitly identify the scope of each request.
        project = unquote(frappe.get_request_header('X-Mall-Project') or '')
    frappe.local.mall_selected_project = project if _permitted(project) else None
    return frappe.local.mall_selected_project


def require_project():
    project = active_project()
    if not project:
        _denied()
    return project


@frappe.whitelist()
def get_context():
    frappe.has_permission(PROJECT,'read',throw=True)
    permissions = get_user_permissions().get(PROJECT, [])
    filters = {'name':['in',[r.doc for r in permissions]]} if permissions else {}
    projects = frappe.get_list(PROJECT, filters=filters, fields=['name','project_name'],
                               order_by='project_name', limit_page_length=0)
    selected = active_project()
    return {'projects':projects, 'active_project':next((p for p in projects if p.name==selected),None),
            'can_create':bool(frappe.has_permission(PROJECT,'create'))}


@frappe.whitelist(methods=['POST'])
def select_project(project):
    if not isinstance(project,str) or not _permitted(project):
        _denied('没有该商业项目的访问权限')
    key = _session_key()
    if not key:
        _denied('请选择已登录的工作台会话')
    frappe.cache.set_value(key, project, expires_in_sec=get_expiry_in_seconds())
    frappe.local.mall_selected_project = project
    return get_context()


@contextmanager
def job_context(project):
    if not _permitted(project):
        _denied()
    token = _job_project.set(project)
    try:
        yield
    finally:
        _job_project.reset(token)


def document_project(doc):
    if doc.doctype in BUSINESS:
        return doc.get('commercial_project')
    if doc.doctype == 'File':
        return doc.get('mall_commercial_project')
    parent = CHILD_PARENTS.get(doc.doctype)
    if parent and doc.get('parenttype') == parent and doc.get('parent'):
        return frappe.db.get_value(parent,doc.parent,'commercial_project')


def in_scope(doc):
    project = document_project(doc)
    if doc.doctype == 'File' and not project:
        return True
    selected = active_project()
    if not selected:
        return False
    return project == selected or (not project and doc.is_new() and doc.doctype in BUSINESS)


def project_permission(doc, **kwargs):
    return in_scope(doc)


def permission_condition(user=None,doctype=None):
    project = active_project()
    if doctype == 'File':
        if (frappe.flags.in_install or frappe.flags.in_migrate) and not frappe.get_meta('File').has_field('mall_commercial_project'):
            return ''
        column = '`tabFile`.`mall_commercial_project`'
        empty = f"COALESCE({column}, '') = ''"
        return f'({empty} OR {column} = {frappe.db.escape(project)})' if project else empty
    if doctype in BUSINESS:
        return f'`tab{doctype}`.`commercial_project` = {frappe.db.escape(project)}' if project else '1=0'
    if doctype in CHILD_PARENTS:
        if not project:
            return '1=0'
        parent = CHILD_PARENTS[doctype]
        return (f"`tab{doctype}`.parenttype = {frappe.db.escape(parent)} AND `tab{doctype}`.parent IN "
                f"(SELECT name FROM `tab{parent}` WHERE commercial_project={frappe.db.escape(project)})")


class ProjectDocumentMixin:
    def has_permission(self, permtype='read', *, debug=False, user=None):
        if self.is_new() and not self.get('commercial_project'):
            self.commercial_project = active_project()
        return in_scope(self) and super().has_permission(permtype,debug=debug,user=user)

    def _validate_links(self):
        validate_business_document(self)
        return super()._validate_links()


class ProjectChildMixin:
    def has_permission(self, permtype='read', *, debug=False, user=None):
        return in_scope(self) and super().has_permission(permtype,debug=debug,user=user)

    def _validate_links(self):
        if not in_scope(self):
            _denied()
        if self.name:
            old = frappe.db.get_value(self.doctype,self.name,['parent','parenttype'],as_dict=True)
            if old and (old.parent!=self.parent or old.parenttype!=self.parenttype):
                _denied('不能将其他单据的明细行移入当前记录')
        for field in self.meta.get_link_fields():
            name = self.get(field.fieldname)
            if name and field.options in BUSINESS and frappe.db.get_value(field.options,name,'commercial_project') != require_project():
                _denied()
        return super()._validate_links()


def check_existing_scope(doc, method=None):
    if frappe.db.get_value(doc.doctype,doc.name,'commercial_project') != require_project():
        _denied()


def validate_business_document(doc, method=None):
    project = require_project()
    if not frappe.db.sql("SELECT name FROM `tabMall Commercial Project` WHERE name=%s LOCK IN SHARE MODE",project):
        _denied()
    supplied = doc.get('commercial_project')
    if supplied and supplied != project:
        _denied('单据所属项目与当前项目不一致')
    if not doc.is_new() and frappe.db.get_value(doc.doctype,doc.name,'commercial_project') != project:
        _denied('不能跨商业项目更改单据')
    doc.commercial_project = project
    # Check linked masters, source records and attachments, including every child table.
    from mall_ops.project_files import check_attachment_link
    targets = {}
    children = doc.get_all_children()
    by_type = {}
    for row in children:
        if row.name:
            by_type.setdefault(row.doctype,[]).append(row.name)
    for dt,ids in by_type.items():
        parents=frappe.get_all(dt,filters={'name':['in',ids]},fields=['parent','parenttype'])
        if any(r.parent!=doc.name or r.parenttype!=doc.doctype for r in parents):
            _denied('不能跨单据引用原有明细行')
    for row in [doc, *children]:
        for field in row.meta.get_link_fields():
            name = row.get(field.fieldname)
            if name and field.options in BUSINESS:
                targets.setdefault(field.options,set()).add(name)
        for field in row.meta.get('fields', {'fieldtype':['in',['Attach','Attach Image']]}):
            url = row.get(field.fieldname)
            if url:
                check_attachment_link(url,project,template=field.fieldname=='word_template')
    for dt,names in targets.items():
        found = frappe.get_all(dt,filters={'name':['in',list(names)],'commercial_project':project},pluck='name')
        if set(found) != names:
            _denied('关联的商户、铺位或来源单据必须属于当前商业项目')


def check_request_scope():
    header = frappe.get_request_header('X-Mall-Project') or ''
    path = frappe.request.path
    if header and _session_key() and not path.endswith(('.get_context','.select_project')):
        if unquote(header) != active_project():
            _denied('此会话已切换商业项目，请刷新后继续')


def no_project_cache(response, request=None):
    if request and (request.path.startswith('/private/files/') or request.headers.get('X-Mall-Project')
                    or getattr(frappe.local,'mall_project_request',False)):
        response.headers['Cache-Control'] = 'private, no-store'
        response.vary.add('Cookie')
        response.vary.add('X-Mall-Project')

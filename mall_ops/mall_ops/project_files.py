"""Project ownership of private originals, temporary uploads and issued attachments."""
from urllib.parse import unquote

import frappe
from mall_ops.project_scope import BUSINESS, _denied, active_project, require_project


def check_attachment_link(url, project, *, template=False):
    if not isinstance(url,str) or not url.startswith('/private/files/'):
        _denied('商业项目附件须使用本站的私有文件')
    rows = frappe.get_all('File', filters={'file_url':unquote(url),'is_private':1},
                          fields=['name','mall_commercial_project','attached_to_doctype','owner'])
    for row in rows:
        if row.mall_commercial_project == project or (template and row.attached_to_doctype=='Mall Notice Template'):
            file = frappe.get_doc('File',row.name)
            if file.has_permission('read'):
                return file
    _denied('文件尚未归入当前商业项目，或当前账号没有读取权限')


def _prepare(file):
    if (frappe.flags.in_install or frappe.flags.in_migrate) and not file.meta.has_field('mall_commercial_project'):
        return
    owner_project = file.get('mall_commercial_project')
    if not file.is_new():
        stored = frappe.db.get_value('File',file.name,'mall_commercial_project')
        if stored and (owner_project != stored or active_project() != stored):
            _denied('不能移动其他项目的附件')
    if file.attached_to_doctype in BUSINESS:
        project = require_project()
        if file.attached_to_name:
            actual = frappe.db.get_value(file.attached_to_doctype,file.attached_to_name,'commercial_project')
            temporary = not actual and str(file.attached_to_name).startswith('new-')
            if temporary:
                frappe.has_permission(file.attached_to_doctype,'create',throw=True)
            elif actual != project:
                _denied('文件和关联单据必须属于同一项目')
    elif not file.attached_to_doctype and not file.is_folder:
        request = getattr(frappe.local,'request',None)
        scoped_upload = not request or request.headers.get('X-Mall-Project')
        project = owner_project or (active_project() if scoped_upload else None)
    else:
        project = None
    if owner_project and (active_project()!=owner_project or (file.attached_to_doctype and project!=owner_project)):
        _denied('不能将项目附件转到其他项目或公共档案')
    if not project:
        if file.is_new() and file.file_url and not file.get('content') and not file.is_folder:
            refs = frappe.get_all('File', filters={'file_url':unquote(file.file_url)}, fields=['mall_commercial_project'])
            if refs and all(r.mall_commercial_project for r in refs):
                _denied('项目文件只能关联到同一项目')
        return
    if file.file_url:
        url = unquote(file.file_url)
        if not url.startswith('/private/files/'):
            _denied('项目文件必须存放在本站私有附件目录')
        if not file.get('content') and file.is_new():
            others = frappe.get_all('File',filters={'file_url':url},fields=['mall_commercial_project'])
            if others and not any(r.mall_commercial_project==project for r in others):
                _denied('请在本项目上传原件，或选择本项目已有附件')
    file.mall_commercial_project = project
    file.is_private = 1


class ProjectFileMixin:
    def has_permission(self, permtype='read', *, debug=False, user=None):
        project = self.get('mall_commercial_project')
        if project and active_project()!=project:
            return False
        return super().has_permission(permtype,debug=debug,user=user)

    def is_downloadable(self):
        project = self.get('mall_commercial_project')
        return (not project or project == active_project()) and super().is_downloadable()

    def before_insert(self):
        _prepare(self)
        return super().before_insert()

    def validate(self):
        _prepare(self)
        return super().validate()

"""Keep the standard Desk, REST and link-search surfaces in the selected project."""
from urllib.parse import unquote
import json

import frappe
from mall_ops.project_scope import BUSINESS, CHILD_PARENTS, active_project, in_scope, _denied


LIST_METHODS = {
    'frappe.client.get_list', 'frappe.client.get_value', 'frappe.client.get_count',
    'frappe.desk.reportview.get', 'frappe.desk.reportview.get_list',
    'frappe.desk.reportview.get_count', 'frappe.desk.reportview.export_query',
    'frappe.desk.search.search_link', 'frappe.desk.search.search_widget',
    'frappe.client.validate_link_and_fetch',
}


def _add_filter(args, doctype, field, operator, value):
    filters = args.get('filters') or {}
    if isinstance(filters,str):
        try:
            filters = json.loads(filters)
        except ValueError:
            filters = {'name':filters}
    if isinstance(filters, str):
        filters = {'name':filters}
    if isinstance(filters,dict):
        filters = [[doctype,k,*(v if isinstance(v,list) and len(v)==2 else ['=',v])] for k,v in filters.items()]
    if not isinstance(filters,list):
        frappe.throw('筛选条件无效')
    args.filters = [*filters,[doctype,field,operator,value]]


def guard_request():
    from mall_ops.project_scope import check_request_scope
    check_request_scope()
    args = frappe.form_dict
    parts = frappe.request.path.strip('/').split('/')
    cmd = args.get('cmd') or (parts[-1] if 'method' in parts else None)
    doctype = args.get('doctype')
    name = args.get('docname') or args.get('name')
    rest = parts[:2] == ['api','resource'] or parts[:3] in (['api','v1','resource'],['api','v2','document'])
    if rest:
        route = parts[2:] if parts[1]=='resource' else parts[3:]
        doctype = unquote(route[0]) if route else ''
        name = unquote(route[1]) if len(route)>1 else None
    if not isinstance(doctype,str) or doctype not in (*BUSINESS,*CHILD_PARENTS,'File'):
        return
    frappe.local.mall_project_request = True
    list_request = cmd in LIST_METHODS or (rest and not name and frappe.request.method=='GET')
    if list_request:
        if doctype in BUSINESS:
            project = active_project()
            _add_filter(args,doctype,'commercial_project' if project else 'name','=',project or '')
        elif doctype=='File':
            # Frappe appends shared documents with OR after normal permission hooks.
            # Exclude any foreign shares using an outer request filter as well.
            shares = frappe.get_all('DocShare',filters={'share_doctype':'File'},pluck='share_name')
            if shares:
                rows = frappe.get_all('File',filters={'name':['in',shares]},fields=['name','mall_commercial_project'])
                other = [r.name for r in rows if r.mall_commercial_project and r.mall_commercial_project!=active_project()]
                if other:
                    _add_filter(args,doctype,'name','not in',other)
    if name and isinstance(name,str):
        if doctype in BUSINESS:
            actual = frappe.db.get_value(doctype,name,'commercial_project')
            if actual and actual != active_project():
                _denied()
        elif doctype == 'File':
            actual = frappe.db.get_value('File',name,'mall_commercial_project')
            if actual and actual != active_project():
                _denied()


@frappe.whitelist()
def global_search(text, start=0, limit=20, doctype=''):
    from frappe.utils.global_search import search
    results = search(text,start,limit,doctype)
    return [r for r in results if r.doctype not in (*BUSINESS, 'File')
            or in_scope(frappe.get_lazy_doc(r.doctype,r.name))]

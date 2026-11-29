app_name = "mall_ops"
app_title = "商场合同"
app_publisher = "商场运营"
app_description = "商户、铺位、租赁合同及免租交租规则"
app_email = ""
app_license = "MIT"
required_apps = ["erpnext"]
before_install = "mall_ops.install.ensure_roles"
after_install = ["mall_ops.project_migration.migrate", "mall_ops.install.setup"]
after_migrate = ["mall_ops.project_migration.migrate", "mall_ops.install.setup"]
app_include_js = ["/assets/mall_ops/js/project_desk.js"]
add_to_apps_screen = [{
    "name": "mall_ops", "logo": "/assets/mall_ops/logo.svg",
    "title": "商业项目", "route": "/desk/mall-operations/mall-project-select",
}]

from mall_ops.project_scope import BUSINESS as _business, CHILD_PARENTS as _children

permission_query_conditions = dict.fromkeys((*_business,*_children,'File'), 'mall_ops.project_scope.permission_condition')
has_permission = dict.fromkeys((*_business,*_children,'File'), 'mall_ops.project_scope.project_permission')
extend_doctype_class = {
    **dict.fromkeys(_business, ['mall_ops.project_scope.ProjectDocumentMixin']),
    **dict.fromkeys(_children, ['mall_ops.project_scope.ProjectChildMixin']),
    'File':['mall_ops.project_files.ProjectFileMixin'],
}
doc_events = {dt: {'on_trash':'mall_ops.project_scope.check_existing_scope'} for dt in _business}
auth_hooks = ["mall_ops.project_requests.guard_request"]
after_request = ["mall_ops.project_scope.no_project_cache"]
override_whitelisted_methods = {'frappe.utils.global_search.search':'mall_ops.project_requests.global_search'}

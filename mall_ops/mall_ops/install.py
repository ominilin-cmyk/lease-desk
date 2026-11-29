import json
from pathlib import Path
import frappe


def ensure_roles():
    for name in ("商场合同管理员", "商场合同录入", "商场收费单取件"):
        if not frappe.db.exists("Role", name):
            frappe.get_doc({"doctype": "Role", "role_name": name, "desk_access": int(name != "商场收费单取件")}).insert(ignore_permissions=True)


def ensure_project_navigation(sidebar, workspace):
    """The Dock opens the first navigable sidebar item, including on upgraded sites."""
    entries = [('mall-project-select', '选择商业项目'), ('mall-project-home', '项目首页')]
    ordered = []
    for route, label in entries:
        item = next((r for r in sidebar.items if r.link_type == 'Page' and r.link_to == route), None)
        if not item:
            item = sidebar.append('items', {'type': 'Link', 'label': label, 'link_type': 'Page', 'link_to': route})
        ordered.append(item)
    merged = ordered + [item for item in sidebar.items if item not in ordered]
    if any(item.idx != i for i, item in enumerate(merged, 1)) or any(item.is_new() for item in ordered):
        sidebar.items[:] = merged
        for i, item in enumerate(sidebar.items, 1):
            item.idx = i
        sidebar.save(ignore_permissions=True)
    content = json.loads(workspace.content or '[]')
    added = []
    for route, label in entries:
        if not any(r.type == 'Page' and r.link_to == route for r in workspace.shortcuts):
            workspace.append('shortcuts', {'label': label, 'type': 'Page', 'link_to': route})
            added.append({'id': route, 'type': 'shortcut', 'data': {'shortcut_name': label, 'col': 3}})
    if added:
        position = next((i for i, block in enumerate(content) if block.get('type') == 'shortcut'), len(content))
        content[position:position] = added
        workspace.content = json.dumps(content, ensure_ascii=False)
        workspace.save(ignore_permissions=True)


def setup():
    ensure_roles()
    # Docker images include this link for every service; support non-Docker benches too.
    link = Path(frappe.get_site_path("..", "assets")) / "mall_ops"
    if not link.exists() and not link.is_symlink():
        link.symlink_to(frappe.get_app_path("mall_ops", "public"))
    if not frappe.db.exists("Workspace", "Mall Contracts"):
        shortcuts = [("新建租赁合同", "Mall Lease", "New"), ("租赁合同台账", "Mall Lease", "List"),
                     ("商户档案", "Mall Merchant", "List"), ("铺位档案", "Mall Unit", "List")]
        content = [{"id": "mall-title", "type": "header", "data": {"text": "<b>商场合同录入</b>", "col": 12}},
                   {"id": "mall-guide", "type": "paragraph", "data": {"text": "录入顺序：商户档案 → 铺位档案 → 租赁合同。合同内按页签填写收费标准、免租减免与交租规则；保存后核对自动计算的日期。", "col": 12}}]
        content += [{"id": f"mall-shortcut-{i}", "type": "shortcut", "data": {"shortcut_name": title, "col": 3}}
                    for i, (title, _, _) in enumerate(shortcuts)]
        frappe.get_doc({"doctype": "Workspace", "label": "Mall Contracts", "title": "商场合同工作台",
                        "module": "Mall Operations", "type": "Workspace", "public": 1,
                        "icon": "file", "sequence_id": 1, "content": json.dumps(content, ensure_ascii=False),
                        "shortcuts": [{"label": title, "type": "DocType", "link_to": doctype, "doc_view": view}
                                      for title, doctype, view in shortcuts]}).insert(ignore_permissions=True)
    if not frappe.db.exists("Sidebar", "Mall Operations"):
        frappe.get_doc({"doctype": "Sidebar", "title": "Mall Operations", "module": "Mall Operations",
                        "header_icon": "🏬", "standard": 0,
                        "items": [
                            {"type": "Link", "label": "合同工作台", "link_type": "Workspace", "link_to": "Mall Contracts", "icon": "🏬"},
                            {"type": "Link", "label": "租赁合同", "link_type": "DocType", "link_to": "Mall Lease", "icon": "📄"},
                            {"type": "Link", "label": "商户档案", "link_type": "DocType", "link_to": "Mall Merchant", "icon": "🏪"},
                            {"type": "Link", "label": "铺位档案", "link_type": "DocType", "link_to": "Mall Unit", "icon": "📍"},
                        ]}).insert(ignore_permissions=True)
    dock_name = frappe.db.get_value("Dock", {"app": "erpnext", "user": "", "standard": 0}, "name")
    dock = frappe.get_doc("Dock", dock_name) if dock_name else frappe.get_doc({"doctype": "Dock", "app": "erpnext", "user": "", "standard": 0})
    if not any(r.link_type == "Sidebar" and r.link_to == "Mall Operations" for r in dock.items):
        dock.append("items", {"link_type": "Sidebar", "link_to": "Mall Operations", "title": "商场合同", "icon": "🏬", "added": 1})
        dock.save(ignore_permissions=True)
    # Append the new entry without replacing the user's existing workspace layout.
    sidebar = frappe.get_doc('Sidebar', 'Mall Operations')
    if not any(r.link_to == 'Mall Contract Import' for r in sidebar.items):
        sidebar.append('items', {'type':'Link','label':'合同PDF识别','link_type':'DocType','link_to':'Mall Contract Import','icon':'📥'})
        sidebar.save(ignore_permissions=True)
    workspace = frappe.get_doc('Workspace', 'Mall Contracts')
    if not any(r.link_to == 'Mall Contract Import' for r in workspace.shortcuts):
        workspace.append('shortcuts', {'label':'合同PDF识别','type':'DocType','link_to':'Mall Contract Import','doc_view':'List'})
        content = json.loads(workspace.content)
        content.append({'id':'mall-import','type':'shortcut','data':{'shortcut_name':'合同PDF识别','col':3}})
        workspace.content = json.dumps(content, ensure_ascii=False)
        workspace.save(ignore_permissions=True)
    if not any(r.link_to == 'Mall Payment Plan' for r in sidebar.items):
        sidebar.append('items', {'type':'Link','label':'全租期应付计划','link_type':'DocType','link_to':'Mall Payment Plan','icon':'📅'})
        sidebar.save(ignore_permissions=True)
    if not any(r.link_to == 'Mall Payment Plan' for r in workspace.shortcuts):
        workspace.append('shortcuts', {'label':'全租期应付计划','type':'DocType','link_to':'Mall Payment Plan','doc_view':'List'})
        content=json.loads(workspace.content)
        content.append({'id':'mall-payment-plan','type':'shortcut','data':{'shortcut_name':'全租期应付计划','col':3}})
        workspace.content=json.dumps(content,ensure_ascii=False)
        workspace.save(ignore_permissions=True)
    for item in sidebar.items:
        if item.link_to == 'Mall Payment Notice' and item.label == 'Word付款通知书':
            item.label = '收费通知单'
            sidebar.save(ignore_permissions=True)
    for item in workspace.shortcuts:
        if item.link_to == 'Mall Payment Notice' and item.label == 'Word付款通知书':
            item.label = '收费通知单'
            content = json.loads(workspace.content)
            for block in content:
                if block.get('data', {}).get('shortcut_name') == 'Word付款通知书':
                    block['data']['shortcut_name'] = item.label
            workspace.content=json.dumps(content,ensure_ascii=False)
            workspace.save(ignore_permissions=True)
    for doctype,label,icon in [('Mall Payment Notice','收费通知单','📄'),('Mall Notice Profile','付款通知书设置','⚙️'),('Mall Notice Template','收费单模板','📄')]:
        if not any(r.link_to==doctype for r in sidebar.items):
            sidebar.append('items',{'type':'Link','label':label,'link_type':'DocType','link_to':doctype,'icon':icon})
            sidebar.save(ignore_permissions=True)
        if not any(r.link_to==doctype for r in workspace.shortcuts):
            workspace.append('shortcuts',{'label':label,'type':'DocType','link_to':doctype,'doc_view':'List'})
            content=json.loads(workspace.content)
            content.append({'id':doctype.lower().replace(' ','-'),'type':'shortcut','data':{'shortcut_name':label,'col':3}})
            workspace.content=json.dumps(content,ensure_ascii=False);workspace.save(ignore_permissions=True)
    if not any(r.link_to == 'mall-ai-settings' for r in sidebar.items):
        sidebar.append('items', {'type': 'Link', 'label': 'AI 模型设置', 'link_type': 'Page',
                                 'link_to': 'mall-ai-settings', 'icon': '⚙️'})
        sidebar.save(ignore_permissions=True)
    if not any(r.link_to == 'mall-ai-settings' for r in workspace.shortcuts):
        workspace.append('shortcuts', {'label': 'AI 模型设置', 'type': 'Page', 'link_to': 'mall-ai-settings'})
        content = json.loads(workspace.content)
        content.append({'id': 'mall-ai-settings', 'type': 'shortcut',
                        'data': {'shortcut_name': 'AI 模型设置', 'col': 3}})
        workspace.content = json.dumps(content, ensure_ascii=False)
        workspace.save(ignore_permissions=True)
    from mall_ops.notice_templates import seed_library
    for target, label, kind in [('mall-monthly-notices','按月生成收费通知单','Page'),
                                ('Mall Monthly Assessment','单期收费核定','DocType')]:
        if not any(r.link_to == target for r in sidebar.items):
            sidebar.append('items', {'type':'Link','label':label,'link_type':kind,'link_to':target})
            sidebar.save(ignore_permissions=True)
        if not any(r.link_to == target for r in workspace.shortcuts):
            workspace.append('shortcuts', {'label':label,'type':kind,'link_to':target})
            content = json.loads(workspace.content)
            content.append({'id':target.lower().replace(' ','-'),'type':'shortcut',
                            'data':{'shortcut_name':label,'col':3}})
            workspace.content=json.dumps(content,ensure_ascii=False)
            workspace.save(ignore_permissions=True)
    ensure_project_navigation(sidebar, workspace)
    seed_library()
    frappe.clear_cache()

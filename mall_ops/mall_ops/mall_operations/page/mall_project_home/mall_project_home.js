frappe.pages['mall-project-home'].on_page_load = function (wrapper) {
    const page = frappe.ui.make_app_page({parent: wrapper, title: '项目首页', single_column: true});
    const panel = $('<section class="mall-project-home">').appendTo(page.main);
    const title = $('<h1>').appendTo(panel);
    const groups = $('<div class="mall-project-sections">').appendTo(panel);
    const work = [
        ['合同与档案', [
            ['租赁合同台账', 'Mall Lease'], ['合同 PDF 识别', 'Mall Contract Import'],
            ['商户档案', 'Mall Merchant'], ['铺位档案', 'Mall Unit']
        ]],
        ['收费管理', [
            ['按月生成收费通知单', 'mall-monthly-notices'], ['收费通知单', 'Mall Payment Notice'],
            ['全租期应付计划', 'Mall Payment Plan'], ['单期收费核定', 'Mall Monthly Assessment'],
            ['项目收款设置', 'Mall Notice Profile']
        ]],
        ['设置', [
            ['统一收费单模板', 'Mall Notice Template'], ['个人 AI 模型设置', 'mall-ai-settings']
        ]]
    ];
    wrapper.showHome = async () => {
        const state = await mall_ops.projects.readContext();
        if (!state.active_project) return mall_ops.projects.go(mall_ops.projects.chooser, true);
        const name = state.active_project.project_name;
        title.text(name);
        page.set_breadcrumbs([{label: '商业项目', href: '/desk/mall-operations/mall-project-select'}, {label: name}]);
        groups.empty();
        for (const [heading, entries] of work) {
            const group = $('<section class="mall-project-section">');
            $('<h2>').text(heading).appendTo(group);
            const links = $('<div class="mall-project-links">').appendTo(group);
            for (const [label, target] of entries) {
                const isPage = target.startsWith('mall-');
                if (isPage ? !frappe.boot.page_info?.[target] : !frappe.model.can_read(target)) continue;
                const slug = isPage ? target : frappe.router.slug(target);
                $('<a>').attr('href', '/desk/mall-operations/' + slug).text(label).appendTo(links);
            }
            if (links.children().length) groups.append(group);
        }
        if (frappe.model.can_create('Mall Lease')) page.set_primary_action('新建租赁合同', () => frappe.new_doc('Mall Lease'));
        page.set_secondary_action('合同工作台', () => mall_ops.projects.go('mall-contracts'));
    };
};
frappe.pages['mall-project-home'].on_page_show = wrapper => wrapper.showHome();

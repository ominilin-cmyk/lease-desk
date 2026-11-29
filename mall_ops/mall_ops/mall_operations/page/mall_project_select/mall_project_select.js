frappe.pages['mall-project-select'].on_page_load = function (wrapper) {
    const page = frappe.ui.make_app_page({
        parent: wrapper, title: '选择商业项目', single_column: true, hide_sidebar: true
    });
    const panel = $('<section class="mall-project-selector">').appendTo(page.main);
    $('<h1>').text('选择商业项目').appendTo(panel);
    const tools = $('<div class="mall-project-tools">').appendTo(panel);
    const search = $('<input class="form-control" type="search" placeholder="搜索项目" aria-label="搜索项目">')
        .appendTo(tools).hide();
    const status = $('<p class="text-muted" role="status">').appendTo(panel);
    const list = $('<div class="mall-project-grid" aria-label="商业项目">').appendTo(panel);
    let state, submitting = false;

    function render() {
        const query = search.val().trim().toLocaleLowerCase();
        list.empty();
        const projects = state.projects.filter(item => item.project_name.toLocaleLowerCase().includes(query));
        status.text(projects.length ? '' : (state.projects.length ? '没有匹配的项目。' : '当前账号尚无可进入的商业项目。'));
        status.toggle(!projects.length);
        for (const item of projects) {
            const button = $('<button type="button" class="mall-project-option">')
                .attr('data-project', item.name).appendTo(list);
            $('<strong>').text(item.project_name).appendTo(button);
            $('<span class="mall-project-enter">').text(item.name === state.active_project?.name ? '进入当前项目 →' : '进入项目 →').appendTo(button);
            button.on('click', async () => {
                if (submitting) return;
                submitting = true;
                list.find('button').prop('disabled', true);
                try {
                    await mall_ops.projects.enter(item.name);
                } catch (error) {
                    submitting = false;
                    list.find('button').prop('disabled', false);
                    status.text('进入项目失败，请重新选择。').show();
                }
            });
        }
    }
    search.on('input', render);
    wrapper.showProjects = async () => {
        list.empty();
        search.val('').hide();
        page.clear_primary_action();
        page.clear_secondary_action();
        status.text('正在读取可进入的项目…').show();
        try {
            state = await mall_ops.projects.readContext();
            if (state.can_create) page.set_primary_action('新建商业项目', () => frappe.new_doc(mall_ops.projects.projectDoc));
            if (frappe.model.can_read(mall_ops.projects.projectDoc)) {
                page.set_secondary_action('管理项目', () => frappe.set_route('List', mall_ops.projects.projectDoc));
            }
            search.toggle(state.projects.length > 6);
            render();
        } catch (error) {
            status.empty().append(document.createTextNode('未能读取项目。 '));
            $('<button type="button" class="btn btn-default btn-sm">重试</button>').appendTo(status).on('click', wrapper.showProjects);
        }
    };
};
frappe.pages['mall-project-select'].on_page_show = wrapper => wrapper.showProjects();

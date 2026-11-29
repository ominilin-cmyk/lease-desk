frappe.pages['mall-ai-settings'].on_page_load = function (wrapper) {
    const page = frappe.ui.make_app_page({parent: wrapper, title: 'AI 模型设置', single_column: true});
    const form = $('<div class="p-4">').css('max-width', '44rem').appendTo(page.main);
    $('<p class="text-muted">').text('设置仅对当前账号新发起的合同和补充文件识别任务生效。').appendTo(form);

    function select(label, id) {
        const group = $('<div class="form-group">').appendTo(form);
        $('<label class="control-label">').attr('for', id).text(label).appendTo(group);
        const input = $('<select class="form-control">').attr('id', id).appendTo(group);
        return {group, input};
    }
    const mode = select('条款分析模式', 'mall-ai-mode').input;
    const model = select('在线模型', 'mall-ai-model');
    const hint = $('<p class="text-muted">').attr('aria-live', 'polite').appendTo(form);
    for (const [value, label] of [
        ['subscription', 'GPT 订阅 · GPT-6.2-Sol · medium'],
        ['local', '仅本地 · Qwen3.5-9B'],
        ['online', '仅在线'],
        ['prefer_online', '在线优先，连接失败时使用本地 Qwen']
    ]) mode.append(new Option(label, value));

    let models = [];
    let ready = false;
    function refresh() {
        const online = ['online', 'prefer_online'].includes(mode.val());
        model.group.toggle(online);
        const valid = !online || models.includes(model.input.val());
        page.btn_primary.prop('disabled', !ready || !valid);
        if (mode.val() === 'subscription') {
            hint.text('通过本机已登录的 Codex 订阅分析合同文字。扫描页由本地模型转录。');
        } else if (!online) {
            hint.text('扫描页转录和条款分析均在本机完成。');
        } else {
            const selectHint = !models.length ? '管理员接入并启用模型后，即可选择具体型号。' : '';
            hint.text(selectHint + '合同原文片段将发送给所选服务商。扫描件先由本地 Qwen 转成文字，原始页面图片保留在本机。');
        }
    }
    mode.add(model.input).on('change', refresh);
    page.set_primary_action('保存设置', async () => {
        await frappe.call({method: 'mall_ops.ai_models.save_settings', freeze: true,
            args: {mode: mode.val(), model: model.group.is(':visible') ? model.input.val() : ''}});
        frappe.show_alert({message: '个人模型设置已保存', indicator: 'green'});
    });
    if (frappe.user.has_role('System Manager')) {
        page.set_secondary_action('管理在线模型', () => frappe.set_route('List', 'Mall Online Model'));
    }
    wrapper.loadModelSettings = async () => {
        ready = false;
        refresh();
        const {message} = await frappe.call({method: 'mall_ops.ai_models.get_settings'});
        const saved = message.preference;
        models = message.models;
        model.input.empty().append(new Option('请选择已接入的型号', ''));
        for (const name of models) model.input.append(new Option(name, name));
        if (['online', 'prefer_online'].includes(saved.mode) && saved.model && !models.includes(saved.model)) {
            model.input.append(new Option(saved.model + '（已停用或删除）', saved.model));
        }
        mode.val(saved.mode);
        model.input.val(saved.model || '');
        ready = true;
        refresh();
    };
};

frappe.pages['mall-ai-settings'].on_page_show = wrapper => wrapper.loadModelSettings();

frappe.pages['mall-monthly-notices'].on_page_load = function (wrapper) {
    const page = frappe.ui.make_app_page({parent: wrapper, title: '按月生成收费通知单', single_column: true});
    const form = $('<div class="p-4">').appendTo(page.main);
    const monthGroup = $('<div class="form-group">').appendTo(form);
    $('<label for="collection-month">费用期起始月</label>').appendTo(monthGroup);
    const month = $('<input id="collection-month" type="month" class="form-control">').css('max-width','20rem')
        .val(frappe.datetime.get_today().slice(0,7)).appendTo(monthGroup);
    let version = 0;
    const merchant = frappe.ui.form.make_control({parent:form[0], render_input:true,
        df:{fieldtype:'Link', options:'Mall Merchant', label:'签约商户', fieldname:'merchant', onchange:refresh}});
    const status = $('<p class="text-muted" role="status">').appendTo(form);
    const list = $('<div>').appendTo(form);
    const canIssue = ['System Manager','商场合同管理员'].some(role => frappe.user.has_role(role));

    async function refresh() {
        const ticket = ++version;
        list.empty();
        const m = month.val(), id = merchant.get_value();
        if (!id || !m) {status.text('选择月份和商户后可查看该月开始的付款批次。'); return;}
        status.text('正在查询收费批次…');
        const {message: rows} = await frappe.call({method:'mall_ops.monthly_notices.list_batches', args:{month:m,merchant:id}});
        if (ticket !== version) return;
        status.text(rows.length ? '新出具的收费单按统一模板生成 PDF。' : '该商户在所选月没有已核定的付款批次。');
        for (const row of rows) {
            const box = $('<div class="mb-3 p-3 border rounded">').appendTo(list);
            $('<strong>').text(row.items.join('、') + '　' + row.total + ' 元').appendTo(box);
            $('<p>').text('到账截止日 ' + row.due_date + '　合同 ' + row.lease + '　依据 ' + row.source).appendTo(box);
            if (Number(row.total) <= 0) {$('<span>').text('本期全免，无须付款。').appendTo(box); continue;}
            if (canIssue) {
                $('<button class="btn btn-primary">生成收费通知单 PDF</button>').appendTo(box).on('click',async function () {
                    const button = $(this).prop('disabled',true);
                    try {
                        const response = await frappe.call({method:'mall_ops.monthly_notices.issue',freeze:true,
                            args:{month:m,merchant:id,kind:row.kind,source:row.source,batch:row.batch}});
                        frappe.set_route('Form','Mall Payment Notice',response.message);
                    } finally {button.prop('disabled',false);}
                });
            }
        }
    }
    month.on('change',refresh);
    page.set_secondary_action('单期收费核定',()=>frappe.set_route('List','Mall Monthly Assessment'));
    refresh();
};

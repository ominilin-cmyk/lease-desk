frappe.listview_settings['Mall Payment Plan'] = {
    add_fields: ['plan_status','total_payable','currency'],
    get_indicator(doc) {
        const colors={'待核对':'orange','已核对':'green','已取消':'gray','已失效':'red'};
        return [doc.plan_status,colors[doc.plan_status]||'gray','plan_status,=,'+doc.plan_status];
    },
    onload(listview) {
        listview.page.add_inner_button('从已确认合同生成',()=>frappe.set_route('List','Mall Lease',{docstatus:1}));
    }
};

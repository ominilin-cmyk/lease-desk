frappe.ui.form.on('Mall Notice Template',{
    refresh(frm){
        if(frm.doc.published_hash){
            ['template_name','version_label','template_file'].forEach(k=>frm.set_df_property(k,'read_only',1));
        }
        if (!frm.is_new() && frappe.model.can_create('Mall Notice Template')) {
            frm.add_custom_button('新建版本',()=>frappe.new_doc('Mall Notice Template',{
                template_name:frm.doc.template_name,template_status:'草稿'
            }));
        }
    }
});


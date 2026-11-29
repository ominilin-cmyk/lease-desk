frappe.ui.form.on('Mall Payment Notice',{
    refresh(frm){
        frm.disable_save();
        const issued = frm.doc.notice_status==='已出具';
        const sample = frm.doc.notice_status==='待格式确认';
        frm.set_intro(issued?'已出具收费通知单。':sample?'当前为格式核对样例，请勿据此付款。':'此通知书已作废或失效，原文件仅供历史追溯。',issued?'green':'orange');
        if(frm.doc.pdf_file)frm.add_custom_button('下载 PDF',()=>window.open(frm.doc.pdf_file,'_blank','noopener')).addClass('btn-primary');
        if(frm.doc.word_file)frm.add_custom_button('下载原版 Word',()=>window.open(frm.doc.word_file,'_blank','noopener'));
        if(issued && !frm.doc.pdf_file)frm.add_custom_button('试排现行模板 PDF',()=>{
            window.open('/api/method/mall_ops.notice_output.download_preview?name='+encodeURIComponent(frm.doc.name),'_blank','noopener');
        });
        if(frm.doc.assessment)frm.add_custom_button('查看单期核定',()=>frappe.set_route('Form','Mall Monthly Assessment',frm.doc.assessment));
        if(frm.doc.plan)frm.add_custom_button('查看来源计划',()=>frappe.set_route('Form','Mall Payment Plan',frm.doc.plan));
        if((issued || sample) && (frappe.user_roles.includes('商场合同管理员')||frappe.user_roles.includes('System Manager'))){
            frm.add_custom_button('作废此通知',()=>frappe.confirm('作废后保留历史文件，可重新生成。继续吗？',async()=>{
                await frappe.call({method:'mall_ops.payment_notice.void_notice',args:{name:frm.doc.name},freeze:true});frm.reload_doc();
            }));
        }
    }
});

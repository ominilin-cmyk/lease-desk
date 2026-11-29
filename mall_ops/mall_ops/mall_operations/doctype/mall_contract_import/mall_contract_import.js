frappe.ui.form.on('Mall Contract Import', {
    async after_save(frm) {
        if (frm.doc.pdf_file && frm.doc.status==='待识别') {
            await frappe.call({method:'mall_ops.contract_import.start',args:{name:frm.doc.name,auto_draft:1},freeze:true});
            await frm.reload_doc();
        }
    },
    refresh(frm) {
        frm.set_intro('每份 PDF 最多 200 页、100 MB。上传私有 PDF 并保存后会自动识别、生成合同草稿。可离开页面后回来核对。', 'blue');
        frm.toggle_display('result_json', ['待核对', '已生成草稿'].includes(frm.doc.status));
        if (frm.is_new()) return;
        if (frm.doc.lease) {
            frm.add_custom_button('打开合同草稿', () => frappe.set_route('Form', 'Mall Lease', frm.doc.lease));
            if (frm.perm[0]?.delete && frappe.model.can_delete('Mall Lease')) {
                frm.add_custom_button('删除合同及识别记录', () => {
                    const {name, lease, modified} = frm.doc;
                    const escape = frappe.utils.escape_html;
                    frappe.confirm(
                        `确认删除租赁合同 <b>${escape(lease)}</b> 和识别记录 <b>${escape(name)}</b>？两条记录上的 PDF、其他附件及识别结果也会一起删除。`,
                        async () => {
                            await frappe.call({
                                method:'mall_ops.contract_import.delete_with_lease',
                                args:{name, lease_name:lease, modified}, freeze:true
                            });
                            frappe.show_alert({message:'已删除合同及识别记录', indicator:'green'});
                            frappe.set_route('List', 'Mall Contract Import');
                        }
                    );
                });
            }
        } else if (['待识别', '失败'].includes(frm.doc.status)) {
            frm.add_custom_button('开始识别', async () => {
                if (frm.is_dirty()) {
                    await frm.save();
                    if (!['待识别','失败'].includes(frm.doc.status)) return;
                }
                await frappe.call({method:'mall_ops.contract_import.start', args:{name:frm.doc.name,auto_draft:1}, freeze:true});
                await frm.reload_doc();
            }).addClass('btn-primary');
        } else if (frm.doc.status === '待核对') {
            frm.add_custom_button('生成合同草稿', async () => {
                const r = await frappe.call({method:'mall_ops.contract_import.create_draft', args:{name:frm.doc.name}, freeze:true});
                frappe.set_route('Form', 'Mall Lease', r.message);
            }).addClass('btn-primary');
        }
        if (['排队中','识别中'].includes(frm.doc.status)) {
            frm.add_custom_button('刷新进度', () => frm.reload_doc());
            frm.add_custom_button('恢复超时任务', async () => {
                await frappe.call({method:'mall_ops.contract_import.recover',args:{name:frm.doc.name}});
                frm.reload_doc();
            });
            clearTimeout(frm._import_poll);
            const name = frm.doc.name;
            const poll = async () => {
                if (cur_frm !== frm || frm.doc.name !== name) return;
                try {
                    const {message} = await frappe.call({
                        method:'mall_ops.contract_import.get_progress', args:{name}
                    });
                    if (cur_frm !== frm || frm.doc.name !== name) return;
                    if (!['排队中','识别中'].includes(message.status)) {
                        await frm.reload_doc();
                        return;
                    }
                    Object.assign(frm.doc, message);
                    frm.refresh_field('progress');
                    frm.refresh_field('status');
                } catch {
                    // A transient connection failure does not stop the background job.
                }
                clearTimeout(frm._import_poll);
                frm._import_poll = setTimeout(poll, 5000);
            };
            frm._import_poll = setTimeout(poll, 5000);
        }
    }
});

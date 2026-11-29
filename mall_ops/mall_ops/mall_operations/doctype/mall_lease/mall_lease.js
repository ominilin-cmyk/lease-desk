frappe.ui.form.on("Mall Lease", {
    setup(frm) {
        frm.set_query('preferred_notice_template',()=>({filters:{template_status:'启用'}}));
        frm.set_query("merchant", () => ({filters: {merchant_status: "正常"}}));
        frm.set_query("recipient_user", () => ({filters: {enabled: 1, user_type: "System User"}}));
    },
    async onload(frm) {
        if (frm.is_new() && !frm.doc.company) {
            const companies = await frappe.db.get_list("Company", {fields: ["name", "default_currency"], limit: 2});
            if (companies.length === 1) {
                frm.set_value("company", companies[0].name);
                frm.set_value("currency", companies[0].default_currency);
            }
        }
    },
    refresh(frm) {
        // Permit incomplete imported drafts in the browser too. Submit is still validated on the server.
        const partial = Boolean(frm.doc.import_source && frm.doc.docstatus === 0);
        frm.meta.fields.forEach(df => {
            if (df._mall_reqd === undefined) df._mall_reqd = df.reqd || 0;
            if (df._mall_reqd) frm.set_df_property(df.fieldname, 'reqd', partial ? 0 : df._mall_reqd);
            const grid = frm.fields_dict[df.fieldname]?.grid;
            if (grid) grid.docfields.forEach(child => {
                if (child._mall_reqd === undefined) child._mall_reqd = child.reqd || 0;
                if (child._mall_mandatory === undefined) child._mall_mandatory = child.mandatory_depends_on || '';
                if (child._mall_reqd) grid.update_docfield_property(child.fieldname, 'reqd', partial ? 0 : child._mall_reqd);
                if (child._mall_mandatory) grid.update_docfield_property(child.fieldname, 'mandatory_depends_on', partial ? '' : child._mall_mandatory);
            });
        });
        frm.set_intro("先录入商户与铺位，再填写收费标准、免租及交租规则。提交确认后锁定条款，并可生成全租期应付计划。核对应付计划后可按统一模板出具 PDF 收费通知单。", "blue");
        if (partial) frm.set_intro('合同已存为草稿。请在“原件与核对”核对签章和计费条款后提交；已核定的单期费用可从按月出单页查看。', 'orange');
        if (!frm.is_new()) {
            frm.add_custom_button('收费单模板库',()=>frappe.set_route('List','Mall Notice Template'));
            frm.add_custom_button('查看应付计划',()=>frappe.set_route('List','Mall Payment Plan',{lease:frm.doc.name}));
        }
        if (!frm.is_new() && frm.doc.docstatus!==2) {
            if (!frm.doc.notice_sample && frm.fields_dict.notice_sample.get_status() === 'Write') {
                frm.add_custom_button('上传收费单样品', () => frm.fields_dict.notice_sample.on_attach_click());
            }
            frm.add_custom_button('上传补充文件',()=>uploadLeaseSupplement(frm));
            frm.add_custom_button('核对文件变更',()=>showLeaseSupplements(frm));
        }
        if (frm.doc.docstatus===1) {
            frm.add_custom_button('生成全租期应付计划',()=>{
                const fields=[{fieldname:'intro',fieldtype:'HTML',options:'<p>从已确认规则计算全部租期，先生成待核对计划。原额、减免和税额按每费用每付款期四舍五入到分；押金不计入。相同合同和选项重复操作会打开已有计划。</p>'}];
                if ((frm.doc.concessions||[]).some(r=>r.reduction_type==='定额减免'&&r.amount_basis==='每收费期')) {
                    fields.push({fieldname:'fixed_discount_scope',fieldtype:'Select',label:'“每收费期”定额减免按哪种周期执行',options:'\n费用计费月\n付款周期',reqd:1});
                }
                fields.push({fieldname:'allow_gaps',fieldtype:'Check',label:'已核实未配置收费的租期区间确实不计费',default:0});
                if ((frm.doc.payment_rules||[]).some(r=>r.holiday_note)) {
                    fields.push({fieldname:'holiday_unadjusted',fieldtype:'Check',label:'接受本版不自动顺延节假日，按原日期生成后人工核对',default:0});
                }
                const dialog=new frappe.ui.Dialog({title:'生成待核对应付计划',fields,primary_action_label:'生成计划',
                    async primary_action(values) {
                        const r=await frappe.call({method:'mall_ops.payment_plan.generate_plan',args:{lease:frm.doc.name,options:values},freeze:true,freeze_message:'正在展开全租期并计算费用…'});
                        dialog.hide();frappe.set_route('Form','Mall Payment Plan',r.message);
                    }});
                dialog.show();
            }).addClass('btn-primary');
        }
        if (!frm.is_new()) {
            frm.add_custom_button("检查合同规则", () => {
                if (frm.is_dirty()) {
                    frappe.msgprint("请先保存，再检查已保存的合同规则。"); return;
                }
                frm.call("check_rules").then(r => {
                    frappe.msgprint({title: "规则检查", message: frappe.utils.escape_html(r.message.message).replace(/\n/g, "<br>"), indicator: "blue"});
                });
            });
        }
        if (frm.doc.docstatus === 0) {
            frm.add_custom_button("为费用补全交租行", () => {
                const labels = [...new Set((frm.doc.charge_rules || []).map(r => r.charge_label).filter(Boolean))];
                if (!labels.length) { frappe.msgprint("请先在收费标准中填写费用名称。"); return; }
                const existing = new Set((frm.doc.payment_rules || []).map(r => r.charge_label));
                let count = 0;
                labels.forEach(label => {
                    if (existing.has(label)) return;
                    const dates = frm.doc.charge_rules.filter(r => r.charge_label === label).map(r => r.effective_from).filter(Boolean).sort();
                    frm.add_child("payment_rules", {charge_label: label, cycle_anchor: dates[0] || frm.doc.lease_start,
                        payment_cycle: "月付", notice_days: 7, delivery_time: "09:00:00", short_month_policy: "取当月最后一天"});
                    count++;
                });
                frm.refresh_field("payment_rules");
                if (count) frm.dirty();
                frappe.show_alert({message: `已补充 ${count} 行，请在“交租与交付”中按合同选择付款周期及截止日算法。`, indicator: "blue"});
            });
        }
    },
    async merchant(frm) {
        if (!frm.doc.merchant) return;
        const r = await frappe.db.get_value("Mall Merchant", frm.doc.merchant, ["merchant_name", "brand_name", "email"]);
        if (r.message) {
            frm.set_value("merchant_name", r.message.merchant_name);
            frm.set_value("brand_name", r.message.brand_name);
            if (!frm.doc.recipient_email) frm.set_value("recipient_email", r.message.email);
        }
    }
});
frappe.ui.form.on("Mall Lease Unit", {
    async unit(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        if (row.unit && !row.leased_area) {
            const r = await frappe.db.get_value("Mall Unit", row.unit, "default_area");
            frappe.model.set_value(cdt, cdn, "leased_area", r.message.default_area);
        }
    }
});
frappe.ui.form.on("Mall Charge Rule", {
    charge_rules_add(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        row.effective_from = frm.doc.lease_start;
        row.effective_to = frm.doc.lease_end;
        row.charge_area = frm.doc.total_area;
        frm.refresh_field("charge_rules");
    },
    charge_type(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        if (!row.charge_label && row.charge_type !== "其他固定费用") {
            frappe.model.set_value(cdt, cdn, "charge_label", row.charge_type);
        }
    }
});
function uploadLeaseSupplement(frm) {
    if (frm.is_dirty()) return frappe.msgprint('请先保存合同，再上传补充文件。');
    new frappe.ui.FileUploader({
        doctype:frm.doctype, docname:frm.doc.name, is_private:1, allow_multiple:false,
        restrictions:{allowed_file_types:['.pdf']},
        async on_success(file) {
            await frappe.call({method:'mall_ops.supplement_review.upload',
                args:{lease:frm.doc.name,file_url:file.file_url},freeze:true});
            await frm.reload_doc();
            showLeaseSupplements(frm);
        }
    });
}

function showLeaseSupplements(frm) {
    const dialog=new frappe.ui.Dialog({title:'合同文件变更', size:'large',
        fields:[{fieldname:'list',fieldtype:'HTML'}]});
    const render=()=>{
        const list=dialog.fields_dict.list.$wrapper.empty();
        const rows=(frm.doc.attachments||[]).filter(r=>r.review_status || (['补充协议','告知书','确认函'].includes(r.attachment_type) && r.file?.toLowerCase().endsWith('.pdf')));
        if (!rows.length) list.text('本合同还没有补充文件。');
        for (const row of rows) {
            const box=$('<div class="mb-3"></div>').appendTo(list);
            $('<strong>').text(row.attachment_title+' · '+(row.review_status||'待识别')).appendTo(box);
            if(row.file) $('<a class="ml-2" target="_blank" rel="noopener">查看原件</a>').attr('href',frappe.utils.get_file_link(row.file)).appendTo(box);
            $('<div style="white-space:pre-wrap;max-height:18rem;overflow:auto">').text(row.review_text||'').appendTo(box);
            if(row.review_status==='待核对') $('<button class="btn btn-primary btn-xs mt-2">核对变更草稿</button>').appendTo(box).on('click',async()=>{
                const res=await frappe.call({method:'mall_ops.supplement_review.review',args:{lease:frm.doc.name,row_name:row.name}});
                dialog.hide();openLeaseChangeDraft(frm,row,res.message);
            });
            if(!row.review_status || row.review_status==='失败' || (row.review_status==='识别中' && Date.now()-new Date(row.modified).getTime()>2700000))
                $('<button class="btn btn-default btn-xs mt-2">重新识别</button>').appendTo(box).on('click',async()=>{
                    await frappe.call({method:'mall_ops.supplement_review.retry',args:{lease:frm.doc.name,row_name:row.name}});
                    await frm.reload_doc();render();
                });
        }
    };
    dialog.show();render();
    let busy=false;
    const timer=setInterval(async()=>{
        if(!dialog.$wrapper.is(':visible')) { clearInterval(timer);return; }
        if(busy || !(frm.doc.attachments||[]).some(r=>r.review_status==='识别中')) return;
        busy=true;
        try {await frm.reload_doc();render();} finally {busy=false;}
    },5000);
}

function openLeaseChangeDraft(frm,row,initial) {
    const esc=v=>frappe.utils.escape_html(String(v??''));
    const kinds=['开业率','开业率达标','固定月额','全免','指定付款日','押金','实际交付日','实际开业日','租期开始日','租期结束日','其他待核对','仅记录说明'];
    const fields=[
        {fieldname:'kind',label:'变更类型',fieldtype:'Select',options:kinds.join('\n'),in_list_view:1,columns:2},
        {fieldname:'clause',label:'条款／事项',fieldtype:'Data',in_list_view:1,columns:3},
        {fieldname:'fee',label:'原合同费用名称',fieldtype:'Select',options:['',...new Set((frm.doc.charge_rules||[]).map(r=>r.charge_label))].join('\n')},
        {fieldname:'effective',label:'生效日',fieldtype:'Date',in_list_view:1,columns:2},
        {fieldname:'start',label:'影响开始日（含）',fieldtype:'Date'},
        {fieldname:'end',label:'影响结束日（含）',fieldtype:'Date'},
        {fieldname:'value',label:'新金额、比例或日期',fieldtype:'Data',in_list_view:1,columns:2},
        {fieldname:'page',label:'PDF页',fieldtype:'Int',in_list_view:1,columns:1},
        {fieldname:'quote',label:'文件原文',fieldtype:'Small Text'}
    ];
    let checked=initial;
    const changes=()=>dialog.fields_dict.changes.grid.get_data().map(r=>Object.fromEntries(fields.map(f=>[f.fieldname,r[f.fieldname]??''])));
    const render=()=>{
        const list=checked.changes.map((c,i)=>'<li><b>'+esc(c.clause||c.kind)+'</b> · PDF 第'+esc(c.page)+'页 · 原合同 '+esc(checked.original[i]||'待核对')+'<br>'+esc(c.quote)+'<br>生效 '+esc(c.effective||'待核对')+'，适用 '+esc(c.start||'—')+' 至 '+esc(c.end||'—')+'</li>').join('');
        const rows=checked.impact.map(r=>'<tr>'+[r.start+' 至 '+r.end,r.fee,r.before??'—',r.after??'—',r.due_before||'待定',r.due_after||'待定'].map(x=>'<td>'+esc(x)+'</td>').join('')+'</tr>').join('');
        const issues=checked.warnings.map(w=>'<div class="text-danger">'+esc(w)+'</div>').join('');
        dialog.fields_dict.result.$wrapper.html('<ol>'+list+'</ol>'+issues+(rows?'<div style="max-height:22rem;overflow:auto"><table class="table table-sm"><thead><tr><th>付款期</th><th>费用</th><th>原应付</th><th>变更后</th><th>原付款日</th><th>新付款日</th></tr></thead><tbody>'+rows+'</tbody></table></div>':(!issues?'未产生周期应付金额或付款日差异。':'')));
    };
    async function recalc() {
        const res=await frappe.call({method:'mall_ops.supplement_review.review',args:{lease:frm.doc.name,row_name:row.name,changes:changes()},freeze:true});
        checked=res.message;render();return checked;
    }
    const dialog=new frappe.ui.Dialog({title:'核对文件变更 · '+row.attachment_title,size:'extra-large',
        fields:[{fieldname:'changes',label:'识别到的条款（展开行可修正）',fieldtype:'Table',fields,data:initial.changes,in_place_edit:true},
                {fieldname:'result',label:'条款依据与金额影响',fieldtype:'HTML'}],
        secondary_action_label:'重新预览',secondary_action:recalc,
        primary_action_label:'确认应用变更',async primary_action(){
            const oldToken=checked.token;
            const current=await recalc();
            if(current.warnings.length) return;
            if(oldToken!==current.token) return frappe.msgprint('已按修改后的条款重算，请核对后再点确认。');
            await frappe.call({method:'mall_ops.supplement_review.confirm',args:{lease:frm.doc.name,row_name:row.name,changes:current.changes,token:current.token},freeze:true});
            dialog.hide();await frm.reload_doc();frappe.show_alert('已确认本次文件变更');
        }});
    dialog.show();render();
}

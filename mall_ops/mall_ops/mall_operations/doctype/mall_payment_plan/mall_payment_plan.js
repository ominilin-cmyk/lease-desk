frappe.ui.form.on('Mall Payment Plan', {
    refresh(frm) {
        const esc=frappe.utils.escape_html;
        const amount=value=>Number(value||0).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
        const rows=(frm.doc.schedule||[]).map(r=>`<tr>
            <td>${esc(r.charge_label)}<br><small>第${r.period_no}期${r.line_status==='零元'?' · 零元':''}</small></td>
            <td style="white-space:nowrap">${esc(r.period_start)}<br>至 ${esc(r.period_end)}</td>
            <td>${esc(r.due_date)}</td><td>${esc(r.notice_date)}<br><small>${esc(r.delivery_time||'')}</small></td>
            <td class="text-right">${amount(r.base_amount)}</td><td class="text-right">${amount(r.discount_amount)}</td>
            <td class="text-right">${amount(r.added_tax)}</td><td class="text-right"><strong>${amount(r.payable_amount)}</strong></td></tr>`).join('');
        frm.fields_dict.schedule_preview.$wrapper.html(`<p>币种：${esc(frm.doc.currency||'')} · 共${frm.doc.row_count||0}期 · 通知日期仅为计划，本阶段不发送</p>
            <div style="overflow-x:auto"><table class="table table-bordered table-sm" style="font-variant-numeric:tabular-nums;min-width:760px;width:100%;font-size:12px">
            <thead><tr><th>费用／期次</th><th>费用期间（含首尾）</th><th>付款截止日</th><th>计划通知日／时刻</th><th>约定价格原额</th><th>减免</th><th>另计税</th><th>应付</th></tr></thead>
            <tbody>${rows}</tbody><tfoot><tr><th colspan="4">全租期合计</th><th class="text-right">${amount(frm.doc.total_base)}</th>
            <th class="text-right">${amount(frm.doc.total_discount)}</th><th class="text-right">${amount(frm.doc.total_tax)}</th><th class="text-right">${amount(frm.doc.total_payable)}</th></tr></tfoot></table></div>`);
        frm.set_intro('先查看全租期应付明细及分段计算依据，再到“核对与版本”勾选并提交。确认计划后，可从按月出单页生成正式 PDF。', 'blue');
        if (frm.doc.lease) frm.add_custom_button('查看来源合同',()=>frappe.set_route('Form','Mall Lease',frm.doc.lease));
        if (frm.doc.docstatus===1 && frm.doc.plan_status==='已核对') {
            frm.set_intro('计划已核对。试样使用统一收费单模板，带有“请勿据此付款”标记。正式 PDF 请从按月出单页生成。','blue');
            frm.add_custom_button('生成 PDF 试样',async()=>{
                const response=await frappe.call({method:'mall_ops.payment_notice.available_groups',args:{plan:frm.doc.name},freeze:true});
                const groups=response.message||[];
                if (!groups.length) return frappe.msgprint('本计划没有应付金额大于零的通知批次。');
                const options=groups.map(g=>({value:g.key,label:`截止 ${g.due_date} · 通知 ${g.notice_date} ${g.delivery_time} · ${g.row_count}项 · ${frm.doc.currency} ${amount(g.total)}`}));
                const dialog=new frappe.ui.Dialog({title:'生成 PDF 试样',fields:[
                    {fieldname:'group_key',label:'付款通知批次',fieldtype:'Select',options,default:options[0].value,reqd:1},
                    {fieldname:'issue_date',label:'样例出具日期',fieldtype:'Date',default:frappe.datetime.get_today(),reqd:1},
                    {fieldtype:'HTML',options:'<p>同一付款截止日、计划通知日和时刻的费用合并。全免费用保留展示；整批零元不出具通知。重复生成会打开原样例。</p>'}
                ],primary_action_label:'生成并查看',primary_action:async values=>{
                    const result=await frappe.call({method:'mall_ops.payment_notice.generate_notice',args:{plan:frm.doc.name,...values},freeze:true,freeze_message:'正在生成 PDF 试样…'});
                    dialog.hide();frappe.set_route('Form','Mall Payment Notice',result.message);
                }});dialog.show();
            });
            frm.add_custom_button('查看收费通知单',()=>frappe.set_route('List','Mall Payment Notice',{plan:frm.doc.name}));
        }
        if (!frm.is_new() && frm.doc.docstatus===0 && frm.doc.plan_status==='待核对') {
            frm.add_custom_button('作废此计划',()=>{
                frappe.confirm('作废后保留本次结果，可从合同重新生成。继续吗？',async()=>{
                    await frappe.call({method:'mall_ops.payment_plan.discard_plan',args:{name:frm.doc.name},freeze:true});
                    frm.reload_doc();
                });
            });
        }
        if (frm.doc.plan_status==='已失效') {
            frm.disable_save();
            frm.set_intro('此计划已失效，保留供历史核对。请到有效的已确认合同重新生成。','orange');
        }
    }
});

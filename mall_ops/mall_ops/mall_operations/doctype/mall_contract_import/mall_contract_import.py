import frappe
from frappe.model.document import Document

class MallContractImport(Document):
    def validate(self):
        if self.is_new():
            self.status='待识别'
            for key in ('lease','run_id','requested_by','result_json','extracted_text','review_notes','file_hash','progress'):
                self.set(key,None)
        else:
            old=self.get_doc_before_save()
            if old:
                for key in ('status','lease','run_id','requested_by','result_json','extracted_text','review_notes','file_hash','progress'):
                    self.set(key,old.get(key))
                if (self.pdf_file!=old.pdf_file or self.force_ocr!=old.force_ocr) and old.status!='待识别':
                    frappe.throw('开始识别后原件与识别方式已锁定；更换文件请新建识别记录。')

    def on_trash(self):
        if self.status in ('排队中','识别中'):
            frappe.throw('任务进行中，不能删除。')

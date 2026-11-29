"""Build a generic, metadata-free Word notice from field placeholders only."""
from io import BytesIO
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
CONTENT_TYPES = """<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>"""
RELS = """<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="document" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""


def paragraph(text, size=20, bold=False, after=65):
    return (
        f'<w:p><w:pPr><w:spacing w:after="{after}"/></w:pPr><w:r><w:rPr>'
        '<w:rFonts w:ascii="Liberation Sans" w:hAnsi="Liberation Sans" w:eastAsia="Noto Sans CJK SC"/>'
        + ('<w:b/>' if bold else '')
        + f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/></w:rPr>'
        + f'<w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'
    )


def charge_table():
    columns = [
        ("费用项目", "charge_label", 1450), ("费用期间", "period", 1770),
        ("原金额", "base_amount", 1330), ("减免", "discount_amount", 1150),
        ("另计税款", "added_tax", 1150), ("应付金额", "payable_amount", 1450),
    ]
    borders = ''.join(
        f'<w:{edge} w:val="single" w:sz="4" w:color="BCC4CB"/>'
        for edge in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV')
    )
    parts = [
        '<w:tbl><w:tblPr><w:tblW w:w="8300" w:type="dxa"/>',
        f'<w:tblBorders>{borders}</w:tblBorders><w:tblLayout w:type="fixed"/></w:tblPr>',
        '<w:tblGrid>' + ''.join(f'<w:gridCol w:w="{w}"/>' for _, _, w in columns) + '</w:tblGrid>',
    ]
    for header in (True, False):
        parts.append('<w:tr><w:trPr><w:tblHeader/></w:trPr>' if header else '<w:tr>')
        for title, field, width in columns:
            fill = '<w:shd w:val="clear" w:fill="E6EDF2"/>' if header else ''
            text = title if header else '{{row.' + field + '}}'
            parts.append(
                f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/>{fill}</w:tcPr>'
                + paragraph(text, size=17, bold=header, after=50) + '</w:tc>'
            )
        parts.append('</w:tr>')
    return ''.join(parts) + '</w:tbl>'


def template_bytes():
    """Pack only the document body and the two required package manifests."""
    body = ''.join([
        paragraph('{{project_name}}', size=22),
        paragraph('收费通知单', size=36, bold=True),
        paragraph('{{review_banner}}', bold=True),
        paragraph('通知编号  {{notice_no}}     出具日期  {{issue_date}}'),
        paragraph('商户名称  {{merchant_name}}'),
        paragraph('合同编号  {{contract_no}}     铺位  {{unit_names}}'),
        paragraph('付款期限  {{due_date}}', after=140),
        charge_table(),
        paragraph('应付合计  {{currency}} {{total}}', size=26, bold=True),
        paragraph('大写金额  {{amount_words}}'),
        paragraph('{{reduction_note}}'),
        paragraph('收款信息', size=24, bold=True),
        paragraph('收款户名  {{payee_name}}'),
        paragraph('开户银行  {{bank_name}}'),
        paragraph('收款账号  {{bank_account}}'),
        paragraph('{{payment_note}}'),
        paragraph('出具单位  {{issuer_name}}'),
        paragraph('经办人  {{contact_name}}     联系电话  {{contact_phone}}'),
    ])
    document = (
        f'<w:document xmlns:w="{WORD}"><w:body>{body}<w:sectPr>'
        '<w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1250" w:right="1450" '
        'w:bottom="1250" w:left="1450" w:header="600" w:footer="600" w:gutter="0"/>'
        '</w:sectPr></w:body></w:document>'
    )
    buffer = BytesIO()
    with ZipFile(buffer, 'w') as archive:
        for name, content in (('[Content_Types].xml', CONTENT_TYPES), ('_rels/.rels', RELS),
                              ('word/document.xml', document)):
            archive.writestr(ZipInfo(name), content.encode('utf-8'), compress_type=ZIP_DEFLATED)
    return buffer.getvalue()

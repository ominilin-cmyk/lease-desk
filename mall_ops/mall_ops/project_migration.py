"""Maintain project-scoped schema and attachment ownership."""
import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


PROJECT_DOCTYPE = "Mall Commercial Project"
FILE_PROJECT_FIELD = "mall_commercial_project"
SCOPED_DOCTYPES = (
    "Mall Merchant", "Mall Unit", "Mall Lease", "Mall Contract Import",
    "Mall Payment Plan", "Mall Monthly Assessment", "Mall Payment Notice", "Mall Notice Profile",
)
PROJECT_KEYS = {
    "Mall Merchant": "merchant_name", "Mall Unit": "unit_code",
    "Mall Lease": "active_contract_no", "Mall Notice Profile": "company",
}


def _backfill_files():
    create_custom_fields({"File": [{
        "fieldname": FILE_PROJECT_FIELD, "label": "商业项目", "fieldtype": "Link",
        "options": PROJECT_DOCTYPE, "insert_after": "attached_to_name",
        "hidden": 1, "read_only": 1, "no_copy": 1, "search_index": 1,
    }]})
    for doctype in SCOPED_DOCTYPES:
        if frappe.db.sql(f"""SELECT 1 FROM `tabFile` f
                JOIN `tab{doctype}` d ON d.name=f.attached_to_name
                WHERE f.attached_to_doctype=%s AND COALESCE(f.mall_commercial_project, '') != ''
                  AND f.mall_commercial_project != d.commercial_project LIMIT 1""", doctype):
            frappe.throw("文件所登记的商业项目与其业务文档不符，请先核对文件归属。")
        frappe.db.sql(f"""UPDATE `tabFile` f
            JOIN `tab{doctype}` d ON d.name = f.attached_to_name
            SET f.mall_commercial_project = d.commercial_project
            WHERE f.attached_to_doctype = %s AND f.is_folder = 0
              AND COALESCE(f.mall_commercial_project, '') = ''""", doctype)

    # A file URL may have multiple File records (including unbound upload copies).
    # Reuse only an unambiguous business attachment, never a shared template or URL.
    candidates = frappe.db.sql("""SELECT f.name, f.file_url, f.attached_to_doctype,
            f.attached_to_name, owner.project FROM `tabFile` f JOIN (
            SELECT file_url, MIN(NULLIF(mall_commercial_project, '')) AS project
            FROM `tabFile` WHERE is_folder=0 AND COALESCE(file_url, '') != ''
            GROUP BY file_url
            HAVING COUNT(DISTINCT NULLIF(mall_commercial_project, '')) = 1
              AND SUM(CASE WHEN attached_to_doctype IN %(scoped)s
                            AND COALESCE(attached_to_name, '') != ''
                            AND COALESCE(mall_commercial_project, '') != '' THEN 1 ELSE 0 END) > 0
        ) AS owner ON owner.file_url=f.file_url
        WHERE COALESCE(f.mall_commercial_project, '')='' AND f.is_folder=0""",
        {"scoped": SCOPED_DOCTYPES}, as_dict=True)
    by_url = {}
    for row in candidates:
        by_url.setdefault(row.file_url, []).append(row)
    for rows in by_url.values():
        # Some old uploads retain the name of a Data Import that no longer exists.
        # A surviving non-business parent, however, makes the URL shared.
        if any(row.attached_to_doctype and row.attached_to_name and
               frappe.db.exists("DocType", row.attached_to_doctype) and
               frappe.db.exists(row.attached_to_doctype, row.attached_to_name) for row in rows):
            continue
        frappe.db.sql("""UPDATE `tabFile` SET mall_commercial_project=%(project)s
             WHERE name IN %(names)s AND COALESCE(mall_commercial_project, '')=''""",
             {"project": rows[0].project, "names": tuple(row.name for row in rows)})


def _indexes(table):
    grouped = {}
    for item in frappe.db.sql(f"SHOW INDEX FROM {table}", as_dict=True):
        if not item.Non_unique and item.Key_name != "PRIMARY":
            grouped.setdefault(item.Key_name, {})[item.Seq_in_index] = item.Column_name
    return {name: [cols[n] for n in sorted(cols)] for name, cols in grouped.items()}


def _create_scoped_keys():
    # Use NULL to exempt cancelled and unnumbered contracts from active-number uniqueness.
    frappe.db.sql("""UPDATE `tabMall Lease`
       SET active_contract_no=IF(docstatus=2, NULL, NULLIF(TRIM(contract_no), ''))
       WHERE NOT (active_contract_no <=> IF(docstatus=2, NULL, NULLIF(TRIM(contract_no), '')))""")
    for doctype, key in PROJECT_KEYS.items():
        table = f"`tab{doctype}`"
        indexes = _indexes(table)
        if ["commercial_project", key] not in indexes.values():
            if frappe.db.sql(f"""SELECT 1 FROM {table} WHERE {key} IS NOT NULL
                GROUP BY commercial_project, {key} HAVING COUNT(*) > 1 LIMIT 1"""):
                frappe.throw(f"{doctype} 存在项目内重复的 {key}，请核实原记录后再升级。")
            # MariaDB scopes this inspection and DDL to the active site's database.
            # Frappe's add_unique on the deployed version looks up names across all schemas.
            frappe.db.sql_ddl(f"ALTER TABLE {table} ADD UNIQUE INDEX `mall_project_{key}` (commercial_project, `{key}`)")
        for name, cols in indexes.items():
            if cols == [key]:
                quoted = name.replace("`", "``")
                frappe.db.sql_ddl(f"ALTER TABLE {table} DROP INDEX `{quoted}`")


def _reserve_existing_names():
    # Older records used an operator-entered unit code or company name as their
    # primary key. Leave them in place even when one resembles a new series ID.
    for doctype, field, prefix in (("Mall Unit", "unit_code", "MUN-"), ("Mall Notice Profile", "company", "MNP-")):
        largest = frappe.db.sql(f"""SELECT MAX(CAST(SUBSTRING(name, 5) AS UNSIGNED))
            FROM `tab{doctype}` WHERE name={field} AND name REGEXP %s""",
            "^" + prefix + "[0-9]{5,9}$")[0][0]
        if largest:
            frappe.db.sql("""INSERT INTO `tabSeries` (name, current) VALUES (%s, %s)
                ON DUPLICATE KEY UPDATE current=GREATEST(current, VALUES(current))""", (prefix, largest))


def migrate():
    """Run after native DocTypes are synced, on a new installation and subsequent upgrades."""
    _backfill_files()
    _create_scoped_keys()
    _reserve_existing_names()

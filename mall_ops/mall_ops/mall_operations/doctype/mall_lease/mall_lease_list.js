frappe.listview_settings["Mall Lease"] = {
    add_fields: ["confirmation_status", "lease_end"],
    get_indicator(doc) {
        const state = doc.confirmation_status || "草稿";
        return [state, {"草稿": "orange", "已确认": "green", "已取消": "gray"}[state], `confirmation_status,=,${state}`];
    }
};

(() => {
    const chooser = 'mall-project-select';
    const home = 'mall-project-home';
    const shell = '/desk/mall-operations/';
    const method = 'mall_ops.project_scope.';
    const projectDoc = 'Mall Commercial Project';
    const changeKey = 'mall_ops.project_changed';
    const broadcast = window.BroadcastChannel ? new BroadcastChannel(changeKey) : null;
    let context, pending, invalidated = false, leaving = false;

    function go(page, replace = false) {
        frappe.route_options = null;
        if (replace) frappe.route_flags.replace_route = true;
        return frappe.set_route(shell + page);
    }

    function restart(page) {
        if (leaving) return;
        leaving = true;
        // A new Desk boot clears cached documents, searches, form controls and request callbacks.
        localStorage.removeItem('route_options');
        if ((localStorage.getItem('session_last_route') || '').includes('mall-')) {
            localStorage.removeItem('session_last_route');
        }
        window.location.replace(shell + page);
    }

    async function readContext() {
        if (!pending) {
            pending = Promise.resolve(frappe.call({method: method + 'get_context', type: 'GET', cache: false}))
                .then(({message}) => {
                    const previous = context?.active_project?.name;
                    if (previous && previous !== message.active_project?.name) {
                        // Keep the original request header until this document has actually unloaded.
                        invalidated = true;
                        restart(message.active_project ? home : chooser);
                        return message;
                    }
                    context = message;
                    return message;
                }).finally(() => { pending = null; });
        }
        return pending;
    }

    async function enter(project) {
        await frappe.call({method: method + 'select_project', args: {project}, type: 'POST', freeze: true});
        const signal = {user: frappe.session.user, time: Date.now()};
        if (broadcast) broadcast.postMessage(signal);
        else localStorage.setItem(changeKey, JSON.stringify(signal));
        restart(home);
    }

    function isProjectMaster(route) {
        return route[1] === projectDoc || route[0] === 'mall-commercial-project';
    }

    function isBusiness(route) {
        if (isProjectMaster(route)) return false;
        return /^mall-/.test(route[0] || '') || /^Mall /.test(route[1] || '') ||
            (route[0] === 'Workspaces' && route[route.length - 1] === 'Mall Contracts');
    }

    function projectChanged(signal) {
        if (!signal || signal.user !== frappe.session?.user || leaving) return;
        invalidated = true;
        // Leave other ERP modules and their in-progress edits alone. Discard their cached
        // commercial pages before the next commercial view is opened.
        if (isBusiness(frappe.get_route()) || isProjectMaster(frappe.get_route())) restart(home);
    }

    if (broadcast) broadcast.onmessage = event => projectChanged(event.data);
    else window.addEventListener('storage', event => {
        if (event.key === changeKey && event.newValue) projectChanged(JSON.parse(event.newValue));
    });
    window.addEventListener('pageshow', event => {
        if (event.persisted && isBusiness(frappe.get_route())) restart(home);
    });

    const render = frappe.router.render;
    frappe.router.render = function (...args) {
        const route = this.current_route || [];
        const startWorkspace = frappe.boot.user.default_workspace;
        const defaultDesk = Boolean(frappe.boot.page_info?.[chooser]) && (
            !route[0] || route[0] === 'desktop' ||
            (!context && startWorkspace && route[0] === 'Workspaces' && route[1] === startWorkspace)
        );
        if (route[0] === chooser || (!defaultDesk && !isBusiness(route))) {
            return render.apply(this, args);
        }
        if (invalidated) return restart(home);
        // Frappe 16 fires router "change" after rendering. Check here, before the form or
        // list factory can load records or display a previously cached page.
        readContext().then(state => {
            if (leaving || route !== this.current_route) return;
            if (!state.active_project) return go(chooser, true);
            if (!route[0] || route[0] === 'mall-operations') return go(home, true);
            render.apply(this, args);
        }).catch(() => {
            if (!leaving && route === this.current_route) go(chooser, true);
        });
    };

    const newDoc = frappe.model.get_new_doc;
    frappe.model.get_new_doc = function (doctype, ...args) {
        const doc = newDoc.call(this, doctype, ...args);
        if (!args[0] && doctype.startsWith('Mall ') && context?.active_project) {
            const field = frappe.get_meta(doctype).fields.find(df => df.fieldtype === 'Link' && df.options === projectDoc);
            if (field) doc[field.fieldname] = context.active_project.name;
        }
        return doc;
    };
    // A Link field or the Desk search can open Quick Entry without navigating to a form.
    const openNew = frappe.new_doc;
    frappe.new_doc = function (doctype, ...args) {
        if (!doctype.startsWith('Mall ') || doctype === projectDoc) return openNew.call(this, doctype, ...args);
        if (invalidated) return restart(home);
        return readContext().then(state => {
            if (leaving) return;
            return state.active_project ? openNew.call(this, doctype, ...args) : go(chooser, true);
        });
    };

    function scopeHeader(url, data = '') {
        const active = context?.active_project?.name;
        if (!active || !url) return null;
        const target = new URL(url, window.location.href);
        if (target.origin !== window.location.origin || !target.pathname.startsWith('/api/')) return null;
        if (target.pathname.endsWith('/' + method + 'get_context') ||
            target.pathname.endsWith('/' + method + 'select_project')) return null;
        if (invalidated && !isBusiness(frappe.get_route()) && !target.pathname.includes('mall_ops.') &&
            !/Mall(?:%20|\+|\s)|mall_ops\./i.test(target.pathname + target.search + String(data))) return null;
        return encodeURIComponent(active);
    }
    const upload = '/api/method/upload_file';
    $(document).on('ajaxSend.mallProject', (_event, xhr, options) => {
        const value = scopeHeader(options.url, options.data);
        if (value && new URL(options.url, window.location.href).pathname !== upload) {
            xhr.setRequestHeader('X-Mall-Project', value);
        }
    });
    // Frappe FileUploader does not use frappe.call or jQuery.
    const open = XMLHttpRequest.prototype.open;
    XMLHttpRequest.prototype.open = function (verb, url, ...args) {
        const result = open.call(this, verb, url, ...args);
        const value = scopeHeader(url);
        if (value && new URL(url, window.location.href).pathname === upload) {
            this.setRequestHeader('X-Mall-Project', value);
        }
        return result;
    };

    $(document).on('page-change.mallProject', (_event, page) => {
        const route = frappe.get_route();
        const host = $(page).find('.standard-items-section').first();
        host.children('.mall-project-switch').remove();
        if (route[0] === chooser || (!isBusiness(route) && !isProjectMaster(route))) return;
        const name = context?.active_project?.project_name;
        const button = $('<button type="button" class="btn btn-default btn-sm mall-project-switch">')
            .attr('title', name ? '当前项目：' + name + '，点击切换' : '返回项目选择')
            .attr('aria-label', name ? '当前项目：' + name + '，切换项目' : '选择商业项目')
            .css({marginRight: '8px', maxWidth: 'min(34vw, 18rem)'})
            .on('click', () => go(chooser));
        $('<span class="ellipsis">').text(name ? name + ' · 切换项目' : '选择商业项目').appendTo(button);
        host.prepend(button);
    });

    frappe.provide('mall_ops');
    mall_ops.projects = {readContext, enter, go, chooser, home, projectDoc};
})();

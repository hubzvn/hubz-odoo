/** @odoo-module **/
// Copyright (c) 2026 BMS Technology
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
import { Component, onMounted, onWillStart, onWillUnmount, useRef, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

/**
 * Menu Hubz: the whole Hubz web app (inbox, AI reminders, customers, reports, settings…) inside Odoo, for the current
 * user's Hubz staff account and with that account's permissions. Same app as app.hubz.vn, so every Hubz feature is here
 * on every Odoo version without being rewritten in Odoo.
 */
export class HubzApp extends Component {
    static template = "hubz_connector.HubzApp";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.frame = useRef("frame");
        this.state = useState({ loading: true, data: null });
        onWillStart(() => this.load());
        // The embedded app asks for a new token when its token expires: hand one over, no reload.
        const onMessage = async (ev) => {
            if (ev.data?.type !== "hubz:embed-expired" || ev.source !== this.frame.el?.contentWindow) {
                return;
            }
            const data = await this.orm.call("res.users", "hubz_app", []);
            if (data.token && data.origin === this.state.data?.origin) {
                this.frame.el.contentWindow.postMessage({ type: "hubz:embed-token", token: data.token }, data.origin);
            } else {
                this.state.data = data;
            }
        };
        onMounted(() => window.addEventListener("message", onMessage));
        onWillUnmount(() => window.removeEventListener("message", onMessage));
    }

    async load() {
        this.state.loading = true;
        try {
            this.state.data = await this.orm.call("res.users", "hubz_app", []);
        } finally {
            this.state.loading = false;
        }
    }

    openSettings() {
        this.action.doAction("base_setup.action_general_configuration");
    }
}

registry.category("actions").add("hubz_connector.app", HubzApp);

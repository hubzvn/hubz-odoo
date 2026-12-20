/** @odoo-module **/
// Copyright (c) 2026 BMS Technology
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
import { Component, onMounted, onWillStart, onWillUnmount, proxy, t, useOnChange, useProps } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";

/**
 * Zalo panel shown inside the chatter: Hubz's own chat page (real time, same as the Hubz inbox) embedded for the
 * customer of this record. The embed address is short-lived, bound to one conversation and to the current user's
 * Hubz staff account. Any model can show it by implementing `hubz_panel(conversation_id=None)` and the link actions.
 * Odoo 20 / Owl 3: props through useProps, reactive state through proxy, templates read everything from `this`.
 */
export class HubzPanel extends Component {
    static template = "hubz_connector.HubzPanel";
    props = useProps({ resModel: t.string(), resId: t.number() });

    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.state = proxy({ loading: true, data: null, error: null });
        onWillStart(() => this.load());
        useOnChange(
            () => [this.props.resModel, this.props.resId],
            () => this.load(),
            { initialRun: false }
        );
        // The embedded page asks for a fresh address when its token expires.
        const onMessage = (ev) => {
            if (ev.data?.type === "hubz:embed-expired") {
                this.load(this.state.data?.conversationId);
            }
        };
        onMounted(() => window.addEventListener("message", onMessage));
        onWillUnmount(() => window.removeEventListener("message", onMessage));
    }

    async load(conversationId = null) {
        this.state.loading = true;
        this.state.error = null;
        try {
            this.state.data = await this.orm.call(this.props.resModel, "hubz_panel", [[this.props.resId]], {
                conversation_id: conversationId,
            });
        } catch (e) {
            this.state.error = e.data?.message || e.message;
        } finally {
            this.state.loading = false;
        }
    }

    /** "08:23" today, "18/11 08:23" before. */
    formatTime(iso) {
        const d = new Date(iso);
        const time = d.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" });
        return d.toDateString() === new Date().toDateString()
            ? time
            : `${d.toLocaleDateString("vi-VN", { day: "2-digit", month: "2-digit" })} ${time}`;
    }

    async call(method) {
        try {
            await this.orm.call(this.props.resModel, method, [[this.props.resId]]);
            await this.load();
        } catch (e) {
            this.notification.add(e.data?.message || e.message, { type: "warning" });
        }
    }
}

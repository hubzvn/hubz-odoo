/** @odoo-module **/
// Copyright (c) 2026 BMS Technology
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
import { Component, onMounted, onPatched, onWillStart, proxy, signal, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";
/** Hubz sends ISO times ("2026-11-20T03:24:00.000Z"): shown in the user's time zone. */
function hubzIsoTime(value) {
    if (!value) {
        return "";
    }
    const dt = luxon.DateTime.fromISO(value).toLocal();
    return dt.hasSame(luxon.DateTime.local(), "day") ? dt.toFormat("HH:mm") : dt.toFormat("HH:mm dd/MM/yyyy");
}

/**
 * "Zalo message" of an Odoo contact (quick messaging): pick one of the customer's Zalo channels the user may send from,
 * see the last messages, type, send. The full conversation of a channel is on its Hubz Contact.
 */
export class HubzQuickMessage extends Component {
    static template = "hubz_connector.HubzQuickMessage";
    props = useProps({ ...standardActionServiceProps });

    setup() {
        this.hubzIsoTime = hubzIsoTime;
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.partnerId = this.props.action.params?.partner_id || this.props.action.context?.active_id;
        this.state = proxy({ data: null, loading: true, sending: false, text: "", error: null });
        this.list = signal.ref();
        this.input = signal.ref();
        onWillStart(() => this.load());
        const scroll = () => {
            if (this.list()) {
                this.list().scrollTop = this.list().scrollHeight;
            }
        };
        onMounted(() => {
            scroll();
            this.input()?.focus();
        });
        onPatched(scroll);
    }

    async load(conversationId = null) {
        this.state.loading = true;
        this.state.error = null;
        try {
            this.state.data = await this.orm.call("res.partner", "hubz_quick_data", [[this.partnerId]], { conversation_id: conversationId });
        } catch (e) {
            this.state.error = e.data?.message || e.message;
        } finally {
            this.state.loading = false;
        }
    }

    get placeholder() {
        return this.current?.usable ? _t("Type a message… (Ctrl+Enter to send)") : _t("You may only read this channel.");
    }

    chipTitle(c) {
        if (c.usable) {
            return "";
        }
        return c.accountStatus !== "connected" ? _t("Disconnected") : _t("View only");
    }

    get current() {
        return this.state.data?.current;
    }

    async choose(channel) {
        await this.load(channel.id);
        this.input()?.focus();
    }

    async send() {
        const text = this.state.text.trim();
        if (!text || !this.current?.usable || this.state.sending) {
            return;
        }
        this.state.sending = true;
        try {
            this.state.data = await this.orm.call("res.partner", "hubz_quick_send", [[this.partnerId], this.current.id, text]);
            this.state.text = "";
            this.notification.add(_t("Sent through %s.", this.current.accountName), { type: "success" });
        } catch (e) {
            this.notification.add(e.data?.message || e.message, { type: "danger" });
        } finally {
            this.state.sending = false;
            this.input()?.focus();
        }
    }

    onKeydown(ev) {
        if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey)) {
            ev.preventDefault();
            this.send();
        }
    }

    /** Detail of a channel: its Hubz Contact (whole conversation, files, sync history). */
    openFull() {
        const id = this.current?.hubzContactId;
        if (id) {
            this.action.doAction({ type: "ir.actions.act_window", res_model: "hubz.contact", res_id: id, views: [[false, "form"]] });
        }
    }

    openLinks() {
        this.action.doAction({ type: "ir.actions.act_window", res_model: "res.partner", res_id: this.partnerId, views: [[false, "form"]] });
    }
}

registry.category("actions").add("hubz_connector.quick_message", HubzQuickMessage);

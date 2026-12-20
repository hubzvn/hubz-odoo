/** @odoo-module **/
// Copyright (c) 2026 BMS Technology
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
import { Component, onWillStart, onWillUpdateProps, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { usePopover } from "@web/core/popover/popover_hook";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import {
    HubzAddLinkDialog, HubzRowMenu, hubzDateTime, hubzImage, hubzInitials, runHubzAction,
} from "./hubz_link_dialogs";

/**
 * "Hubz links" tab of an Odoo contact: the Hubz Contacts linked to it (one per company Zalo number the customer talks to),
 * the main one, possible duplicates to check (above the list), and the actions: add, make main, unlink, change contact,
 * sync history. Placed on the contact's hubz_contact_count field.
 */
export class HubzLinksField extends Component {
    static template = "hubz_connector.HubzLinksField";
    static props = { ...standardFieldProps };

    setup() {
        Object.assign(this, { hubzDateTime, hubzImage, hubzInitials });
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.action = useService("action");
        this.notification = useService("notification");
        this.menu = usePopover(HubzRowMenu, { position: "bottom-end" });
        this.state = useState({ data: null, loading: true, busy: false, manage: false, filter: "all" });
        onWillStart(() => this.load());
        onWillUpdateProps((next) => {
            if (next.record.resId !== this.props.record.resId) {
                return this.load(next);
            }
        });
    }

    async load(props = this.props) {
        const id = props.record.resId;
        if (!id) {
            this.state.data = null;
            this.state.loading = false;
            return;
        }
        this.state.loading = true;
        this.state.data = await this.orm.call("res.partner", "hubz_links_data", [[id]]);
        if (!this.state.data.count) {
            this.state.manage = true; // nothing linked yet: show "Add a link" right away
        }
        this.state.loading = false;
    }

    /** After a change: this tab and the rest of the form (Zalo name, channels…) show the new links. */
    async refresh() {
        await this.load();
        await this.props.record.load();
    }

    async ensureSaved() {
        if (this.props.record.isDirty) {
            await this.props.record.save();
        }
        return !!this.props.record.resId;
    }

    async addLink() {
        if (!(await this.ensureSaved())) {
            this.notification.add(_t("Save the contact first."), { type: "warning" });
            return;
        }
        this.dialog.add(HubzAddLinkDialog, {
            partner: this.state.data.partner, hasMain: this.state.data.hasMain, onDone: () => this.refresh(),
        });
    }

    pad(n) {
        return String(n).padStart(2, "0");
    }

    get visibleLinks() {
        const links = this.state.data?.links || [];
        if (this.state.filter === "main") {
            return links.filter((l) => l.isMain);
        }
        if (this.state.filter === "other") {
            return links.filter((l) => !l.isMain);
        }
        return links;
    }

    toggleManage() {
        this.state.manage = !this.state.manage;
    }

    /** "Main Hubz Contact" select: the previous main one is no longer main (a contact has at most one). */
    async onMainChange(ev) {
        const id = parseInt(ev.target.value) || false;
        try {
            await this.ensureSaved();
            await this.orm.call("res.partner", "hubz_set_main_contact", [[this.props.record.resId], id]);
            this.notification.add(id ? _t("Main Hubz Contact changed.") : _t("No main Hubz Contact for now."), { type: "success" });
        } catch (e) {
            this.notification.add(e.data?.message || e.message, { type: "danger" });
        }
        await this.refresh();
    }

    /** Quick messaging window of this customer. */
    async quickMessage() {
        await this.ensureSaved();
        const action = await this.orm.call("res.partner", "action_hubz_quick_message", [[this.props.record.resId]]);
        return this.action.doAction(action);
    }

    async run(name, card) {
        await this.ensureSaved();
        return runHubzAction(this, name, card, () => this.refresh());
    }

    openMenu(ev, card) {
        this.menu.open(ev.currentTarget, { card, onAction: (name, c) => this.run(name, c) });
    }

    async decide(check, same) {
        this.state.busy = true;
        try {
            await this.orm.call("hubz.contact", same ? "hubz_confirm_same" : "hubz_mark_different", [[check.other.id], check.linked.id]);
            this.notification.add(same ? _t("%s is linked to this customer.", check.other.code)
                                       : _t("Marked as two different records."), { type: "success" });
            await this.refresh();
        } catch (e) {
            this.notification.add(e.data?.message || e.message, { type: "danger" });
        } finally {
            this.state.busy = false;
        }
    }
}

registry.category("fields").add("hubz_links", {
    component: HubzLinksField,
    displayName: "Hubz links",
    supportedTypes: ["integer"],
});

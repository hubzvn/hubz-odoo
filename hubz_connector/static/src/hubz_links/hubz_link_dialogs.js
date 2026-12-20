/** @odoo-module **/
// Copyright (c) 2026 BMS Technology
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
import { Component, onMounted, onWillStart, proxy, signal, t, useProps } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { _t } from "@web/core/l10n/translation";
import { deserializeDateTime, formatDateTime } from "@web/core/l10n/dates";
import { useService } from "@web/core/utils/hooks";

export function hubzDateTime(value) {
    return value ? formatDateTime(deserializeDateTime(value), { format: "HH:mm dd/MM/yyyy" }) : "";
}

export function hubzImage(card) {
    return card.image ? `/web/image/hubz.contact/${card.id}/image_128` : null;
}

export function hubzInitials(name) {
    const words = (name || "?").trim().split(/\s+/);
    return ((words[0] || "?")[0] + (words.length > 1 ? words[words.length - 1][0] : "")).toUpperCase();
}

const helpers = { hubzDateTime, hubzImage, hubzInitials };

/** ⋮ menu at the end of a Hubz Contact (card in the "Hubz links" tab, row of the Hubz Contacts list). */
export class HubzRowMenu extends Component {
    static template = "hubz_connector.HubzRowMenu";
    props = useProps({ card: t.object(), onAction: t.function(), close: t.function() });

    run(name) {
        this.props.close();
        this.props.onAction(name, this.props.card);
    }
}

/** "Add a Hubz Contact to the customer": search the synced Hubz Contacts (no UID typed by hand) and link one. */
export class HubzAddLinkDialog extends Component {
    get title() {
        return _t("Add a Hubz Contact to the customer");
    }

    static template = "hubz_connector.HubzAddLinkDialog";
    static components = { Dialog };
    props = useProps({ partner: t.object(), hasMain: t.boolean(), onDone: t.function(), close: t.function() });

    setup() {
        Object.assign(this, helpers);
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.state = proxy({ term: "", results: [], loading: true, busy: false, makeMain: !this.props.hasMain });
        this.timer = null;
        this.searchRef = signal.ref();
        onWillStart(() => this.search());
        onMounted(() => this.searchRef()?.focus());
    }

    onInput(ev) {
        this.state.term = ev.target.value;
        clearTimeout(this.timer);
        this.timer = setTimeout(() => this.search(), 250);
    }

    async search() {
        this.state.loading = true;
        const res = await this.orm.call("hubz.contact", "hubz_search_for_link", [this.props.partner.id, this.state.term]);
        this.state.results = res.results;
        this.state.loading = false;
    }

    async link(card) {
        this.state.busy = true;
        try {
            await this.orm.call("hubz.contact", "hubz_link", [[card.id], this.props.partner.id], { make_main: this.state.makeMain });
            this.notification.add(_t("%(code)s is linked to %(name)s.", { code: card.code, name: this.props.partner.name }), { type: "success" });
            this.state.makeMain = false;
            await this.props.onDone();
            await this.search();
        } catch (e) {
            this.notification.add(e.data?.message || e.message, { type: "danger" });
        } finally {
            this.state.busy = false;
        }
    }
}

/** "Unlink Hubz Contact?": says what is kept so nobody thinks they delete a customer. */
export class HubzUnlinkDialog extends Component {
    get title() {
        return _t("Unlink Hubz Contact?");
    }

    static template = "hubz_connector.HubzUnlinkDialog";
    static components = { Dialog };
    props = useProps({ card: t.object(), onDone: t.function(), close: t.function() });

    setup() {
        Object.assign(this, helpers);
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.state = proxy({ others: [], newMain: false, busy: false, partner: null });
        onWillStart(async () => {
            const partnerId = this.props.card.partner?.id;
            if (!partnerId) {
                return;
            }
            const data = await this.orm.call("res.partner", "hubz_links_data", [[partnerId]]);
            this.state.partner = data.partner;
            this.state.others = data.links.filter((l) => l.id !== this.props.card.id);
            this.state.newMain = this.props.card.isMain && this.state.others.length === 1 ? this.state.others[0].id : false;
        });
    }

    async confirm() {
        this.state.busy = true;
        try {
            await this.orm.call("hubz.contact", "hubz_unlink", [[this.props.card.id]], { new_main_id: this.state.newMain || false });
            this.notification.add(_t("%s is unlinked. Nothing was deleted.", this.props.card.code), { type: "success" });
            await this.props.onDone();
            this.props.close();
        } catch (e) {
            this.notification.add(e.data?.message || e.message, { type: "danger" });
            this.state.busy = false;
        }
    }
}

/** "Change Odoo contact": move a Hubz Contact to another Odoo contact (one Odoo contact at a time). */
export class HubzChangePartnerDialog extends Component {
    get title() {
        return _t("Change Odoo contact");
    }

    static template = "hubz_connector.HubzChangePartnerDialog";
    static components = { Dialog };
    props = useProps({ card: t.object(), onDone: t.function(), close: t.function() });

    setup() {
        Object.assign(this, helpers);
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.state = proxy({ term: this.props.card.name || "", results: [], chosen: null, makeMain: false, busy: false });
        this.timer = null;
        onWillStart(() => this.search());
    }

    onInput(ev) {
        this.state.term = ev.target.value;
        clearTimeout(this.timer);
        this.timer = setTimeout(() => this.search(), 250);
    }

    async search() {
        const found = await this.orm.call("res.partner", "name_search", [], {
            name: this.state.term, limit: 8, domain: [["user_ids", "=", false]],
        });
        const current = this.props.card.partner?.id;
        this.state.results = found.filter(([id]) => id !== current).map(([id, name]) => ({ id, name }));
    }

    async confirm() {
        if (!this.state.chosen) {
            return;
        }
        this.state.busy = true;
        try {
            await this.orm.call("hubz.contact", "hubz_link", [[this.props.card.id], this.state.chosen.id], { make_main: this.state.makeMain });
            this.notification.add(_t("%(code)s now belongs to %(name)s.", { code: this.props.card.code, name: this.state.chosen.name }), { type: "success" });
            await this.props.onDone();
            this.props.close();
        } catch (e) {
            this.notification.add(e.data?.message || e.message, { type: "danger" });
            this.state.busy = false;
        }
    }
}

/** "Sync history" of a Hubz Contact: from Hubz, to Hubz, links, main, duplicate checks. */
export class HubzHistoryDialog extends Component {
    get title() {
        return _t("Sync history");
    }

    static template = "hubz_connector.HubzHistoryDialog";
    static components = { Dialog };
    props = useProps({ card: t.object(), close: t.function() });

    setup() {
        Object.assign(this, helpers);
        this.orm = useService("orm");
        this.state = proxy({ events: [], loading: true });
        this.icons = { sync: "cloud_download", push: "cloud_upload", link: "link", unlink: "link_off",
                       main: "star", check: "check_box" };
        onWillStart(async () => {
            const data = await this.orm.call("hubz.contact", "hubz_history", [[this.props.card.id]]);
            this.state.events = data.events;
            this.state.loading = false;
        });
    }
}

/**
 * Runs a row-menu action on a Hubz Contact. `owner` is the component showing it (it has the dialog / action services);
 * `onDone` reloads what it shows.
 */
export async function runHubzAction(owner, name, card, onDone) {
    const { dialog, action, orm, notification } = owner;
    if (name === "open") {
        return action.doAction({ type: "ir.actions.act_window", res_model: "hubz.contact", res_id: card.id, views: [[false, "form"]] });
    }
    if (name === "open_partner" && card.partner) {
        return action.doAction({ type: "ir.actions.act_window", res_model: "res.partner", res_id: card.partner.id, views: [[false, "form"]] });
    }
    if (name === "change") {
        return dialog.add(HubzChangePartnerDialog, { card, onDone });
    }
    if (name === "unlink") {
        return dialog.add(HubzUnlinkDialog, { card, onDone });
    }
    if (name === "history") {
        return dialog.add(HubzHistoryDialog, { card });
    }
    if (name === "main") {
        try {
            await orm.call("hubz.contact", "hubz_set_main", [[card.id]]);
            notification.add(_t("%s is now the main Hubz Contact.", card.code), { type: "success" });
            await onDone();
        } catch (e) {
            notification.add(e.data?.message || e.message, { type: "danger" });
        }
    }
}

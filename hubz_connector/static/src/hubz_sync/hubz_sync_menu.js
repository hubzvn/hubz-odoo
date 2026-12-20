/** @odoo-module **/
// Copyright (c) 2026 BMS Technology
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
import { Component } from "@odoo/owl";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { _t } from "@web/core/l10n/translation";
import { STATIC_ACTIONS_GROUP_NUMBER } from "@web/search/action_menus/action_menus";

/**
 * Contacts › gear menu › "Sync contacts from Hubz" (administrators): runs the contact sync now, also when the 5-minute
 * job is off. "Sync all again" goes through every Hubz customer instead of only the changed ones.
 */
export class HubzSyncContacts extends Component {
    static template = "hubz_connector.HubzSyncContacts";
    static components = { DropdownItem };

    async sync(full) {
        // The gear menu closes (and this component is destroyed) as soon as the item is clicked: use the services from
        // env, not useService, whose calls never resolve once the component is gone.
        const { orm, action, notification } = this.env.services;
        const closing = notification.add(
            full ? _t("Syncing every contact from Hubz…") : _t("Syncing contacts from Hubz…"),
            { type: "info", sticky: true }
        );
        try {
            await action.doAction(await orm.call("hubz.contact.sync", "action_sync_now", [], { full }));
        } catch (e) {
            notification.add(e.data?.message || e.message, { type: "danger" });
        } finally {
            closing();
        }
    }
}

registry.category("cogMenu").add(
    "hubz-sync-contacts",
    {
        Component: HubzSyncContacts,
        groupNumber: STATIC_ACTIONS_GROUP_NUMBER,
        isDisplayed: async (env) =>
            ["res.partner", "hubz.contact"].includes(env.searchModel?.resModel) &&
            env.config.actionType === "ir.actions.act_window" &&
            ["kanban", "list"].includes(env.config.viewType) &&
            (await user.hasGroup("base.group_system")),
    },
    { sequence: 5 }
);

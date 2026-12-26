/** @odoo-module **/
// Copyright (c) 2026 BMS Technology
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
import { registry } from "@web/core/registry";
import { ListController } from "@web/views/list/list_controller";
import { listView } from "@web/views/list/list_view";

/**
 * Hubz Contacts list: a click on a row opens the Hubz Contact itself (Zalo identity per company number: UID, global id,
 * channel, conversation, sync history, possible duplicates). The customer's Odoo contact opens from the name in the
 * "Odoo contact" column, so the two menus (Contacts / Hubz Contacts) no longer lead to the same form.
 */
export class HubzContactListController extends ListController {}

registry.category("views").add("hubz_contact_list", { ...listView, Controller: HubzContactListController });

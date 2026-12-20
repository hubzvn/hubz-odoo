/** @odoo-module **/
// Copyright (c) 2026 BMS Technology
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
import { registry } from "@web/core/registry";
import { ListController } from "@web/views/list/list_controller";
import { listView } from "@web/views/list/list_view";
import { m2o } from "./hubz_list_cells";

/**
 * Hubz Contacts list: a click anywhere on a linked row opens the customer's Odoo contact (personal details, sales,
 * invoices, "Hubz links" tab). A row not linked yet opens its Hubz Contact; the Zalo details and conversation of a
 * number stay one click away in the row's ⋮ menu (Messages and details).
 */
export class HubzContactListController extends ListController {
    async openRecord(record, ...args) {
        const partner = m2o(record.data.partner_id);
        if (partner) {
            return this.env.services.action.doAction({
                type: "ir.actions.act_window",
                res_model: "res.partner",
                res_id: partner.id,
                views: [[false, "form"]],
            });
        }
        return super.openRecord(record, ...args);
    }
}

registry.category("views").add("hubz_contact_list", { ...listView, Controller: HubzContactListController });

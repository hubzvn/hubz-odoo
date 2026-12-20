/** @odoo-module **/
// Copyright (c) 2026 BMS Technology
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
import { Component, useProps } from "@odoo/owl";
import { usePopover } from "@web/core/popover/popover_hook";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { HubzRowMenu, hubzInitials, runHubzAction } from "./hubz_link_dialogs";

/** Many2one value of a record: [id, name] up to Odoo 18, { id, display_name } since Odoo 19. */
export function m2o(value) {
    if (!value) {
        return null;
    }
    return Array.isArray(value) ? { id: value[0], name: value[1] } : { id: value.id, name: value.display_name };
}

/** Hubz Contacts list: picture, name, code and UID in one cell. */
export class HubzContactCell extends Component {
    static template = "hubz_connector.HubzContactCell";
    props = useProps({ ...standardFieldProps });

    get data() {
        return this.props.record.data;
    }

    get image() {
        return this.data.avatar_key ? `/web/image/hubz.contact/${this.props.record.resId}/image_128` : null;
    }

    get initials() {
        return hubzInitials(this.data.name);
    }
}

/** Hubz Contacts list: Zalo channel with its number and departments. */
export class HubzChannelCell extends Component {
    static template = "hubz_connector.HubzChannelCell";
    props = useProps({ ...standardFieldProps });

    get channel() {
        return m2o(this.props.record.data.connection_id)?.name || "";
    }

    get departments() {
        return (this.props.record.data.departments || "").split(",").map((d) => d.trim()).filter(Boolean);
    }
}

/** Hubz Contacts list: the Odoo contact as a link that opens it (its "Hubz links" tab shows every linked record). */
export class HubzPartnerLink extends Component {
    static template = "hubz_connector.HubzPartnerLink";
    props = useProps({ ...standardFieldProps });

    setup() {
        this.action = useService("action");
    }

    get partner() {
        return m2o(this.props.record.data.partner_id);
    }

    open(ev) {
        ev.stopPropagation();
        ev.preventDefault();
        this.action.doAction({ type: "ir.actions.act_window", res_model: "res.partner", res_id: this.partner.id, views: [[false, "form"]] });
    }
}

/** ⋮ at the end of a row: view, change Odoo contact, unlink, sync history. */
export class HubzRowMenuCell extends Component {
    static template = "hubz_connector.HubzRowMenuCell";
    props = useProps({ ...standardFieldProps });

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.action = useService("action");
        this.notification = useService("notification");
        this.menu = usePopover(HubzRowMenu, { position: "bottom-end" });
    }

    async open(ev) {
        ev.stopPropagation();
        const target = ev.currentTarget;
        const card = await this.orm.call("hubz.contact", "hubz_card", [[this.props.record.resId]]);
        this.menu.open(target, {
            card, onAction: (name, c) => runHubzAction(this, name, c, () => this.props.record.model.load()),
        });
    }
}

const fields = registry.category("fields");
fields.add("hubz_contact_cell", { component: HubzContactCell, supportedTypes: ["char"] });
fields.add("hubz_channel_cell", { component: HubzChannelCell, supportedTypes: ["many2one"] });
fields.add("hubz_partner_link", { component: HubzPartnerLink, supportedTypes: ["many2one", "char"] });
fields.add("hubz_row_menu", { component: HubzRowMenuCell, supportedTypes: ["char"] });

/** @odoo-module **/
// Copyright (c) 2026 BMS Technology
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
import { Component, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { HubzPanel } from "../hubz_chat/hubz_panel";

/**
 * "Zalo conversation" tab of a Hubz Contact: the whole conversation through this company number (Hubz's own chat page,
 * real time: history, files, reply). Detail per number; quick messaging is on the Odoo contact.
 */
export class HubzConversationField extends Component {
    static template = "hubz_connector.HubzConversationField";
    static components = { HubzPanel };
    props = useProps({ ...standardFieldProps });
}

registry.category("fields").add("hubz_conversation", { component: HubzConversationField, supportedTypes: ["char"] });

/** @odoo-module **/
// Copyright (c) 2026 BMS Technology
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
import { onMounted, onPatched, onWillStart, onWillUnmount, useRef, useState } from "@odoo/owl";
import { Chatter } from "@mail/core/web/chatter";
import { patch } from "@web/core/utils/patch";
import { useService } from "@web/core/utils/hooks";
import { HubzPanel } from "./hubz_panel";

/** Models whose chatter gets the Zalo button. Bridge modules (CRM, Sales, Invoicing…) add theirs. */
export const HUBZ_MODELS = new Set(["res.partner", "hubz.contact"]);

Chatter.components = { ...Chatter.components, HubzPanel };

patch(Chatter.prototype, {
    setup() {
        super.setup(...arguments);
        this.hubz = useState({ open: false, allowed: false, compact: false });
        // The button shows only its icon when the chatter top bar would overflow (narrow chatter, e.g. Odoo 17
        // Enterprise or a Full HD screen at 125%), and its label again as soon as there is room. Measured, not guessed.
        this.hubzBtn = useRef("hubzBtn");
        let observed = null;
        const fit = () => {
            const btn = this.hubzBtn.el;
            const bar = btn?.parentElement;
            if (!bar) {
                return;
            }
            // Try the full button: the spacer in the bar absorbs free room, so only a real test tells if it fits.
            btn.classList.remove("o_hubz_compact");
            const overflow = bar.scrollWidth > bar.clientWidth + 1;
            btn.classList.toggle("o_hubz_compact", overflow);
            if (this.hubz.compact !== overflow) {
                this.hubz.compact = overflow;
            }
        };
        const resize = new ResizeObserver(() => fit());
        const watch = () => {
            const bar = this.hubzBtn.el?.parentElement;
            if (bar && bar !== observed) {
                observed?.parentElement && resize.unobserve(observed);
                resize.observe(bar);
                observed = bar;
            }
            fit();
        };
        onMounted(watch);
        onPatched(watch);
        onWillUnmount(() => resize.disconnect());
        const user = useService("user");
        onWillStart(async () => {
            this.hubz.allowed = await user.hasGroup("hubz_connector.group_hubz_user");
        });
    },

    get hubzAvailable() {
        return this.hubz.allowed && HUBZ_MODELS.has(this.props.threadModel) && !!this.props.threadId;
    },

    toggleHubz() {
        this.hubz.open = !this.hubz.open;
        if (this.hubz.open) {
            this.state.composerType = false;
        }
    },

    toggleComposer() {
        // Writing a message or a note closes the Zalo panel: one thing at a time at the top of the chatter.
        this.hubz.open = false;
        return super.toggleComposer(...arguments);
    },
});

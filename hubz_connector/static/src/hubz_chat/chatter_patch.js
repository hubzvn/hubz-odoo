/** @odoo-module **/
// Copyright (c) 2026 BMS Technology
// License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
import { onMounted, onPatched, onWillStart, onWillUnmount, proxy, signal } from "@odoo/owl";
import { Chatter } from "@mail/chatter/web_portal_project/chatter";
import { user } from "@web/core/user";
import { patch } from "@web/core/utils/patch";
import { HubzPanel } from "./hubz_panel";

/** Models whose chatter gets the Hubz button. Bridge modules (CRM, Sales, Invoicing…) add theirs. */
export const HUBZ_MODELS = new Set(["res.partner", "hubz.contact"]);

Object.assign(Chatter.components, { HubzPanel });

// Odoo 20 / Owl 3: the chatter reads its record through the threadModel() / threadId() signals, refs are signals.
patch(Chatter.prototype, {
    setup() {
        super.setup(...arguments);
        this.hubz = proxy({ open: false, allowed: false, compact: false });
        onWillStart(async () => {
            this.hubz.allowed = await user.hasGroup("hubz_connector.group_hubz_user");
        });
        // The button shows only its icon when the chatter top bar would overflow, and its label again as soon as
        // there is room. Measured, not guessed: the spacer in the bar absorbs free room, so only a real try tells.
        this.hubzBtn = signal.ref(HTMLButtonElement);
        let observed = null;
        // Odoo 20 wraps the buttons in an inner flex div that grows with its content: measure the scrolling top bar.
        const topbar = (btn) => btn?.closest(".o-mail-Chatter-topbar") ?? btn?.parentElement;
        const fit = () => {
            const btn = this.hubzBtn();
            const bar = topbar(btn);
            if (!bar) {
                return;
            }
            btn.classList.remove("o_hubz_compact");
            const overflow = bar.scrollWidth > bar.clientWidth + 1;
            btn.classList.toggle("o_hubz_compact", overflow);
            if (this.hubz.compact !== overflow) {
                this.hubz.compact = overflow;
            }
        };
        const resize = new ResizeObserver(() => fit());
        const watch = () => {
            const bar = topbar(this.hubzBtn());
            if (bar && bar !== observed) {
                if (observed) {
                    resize.unobserve(observed);
                }
                resize.observe(bar);
                observed = bar;
            }
            fit();
        };
        onMounted(watch);
        onPatched(watch);
        onWillUnmount(() => resize.disconnect());
    },

    get hubzAvailable() {
        return this.hubz.allowed && HUBZ_MODELS.has(this.threadModel()) && !!this.threadId();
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

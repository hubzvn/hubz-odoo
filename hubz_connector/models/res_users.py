# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
from odoo import _, api, fields, models

from .common import error_text, hubz_client, is_configured, origin
from .hubz_client import HubzError


class ResUsers(models.Model):
    _inherit = "res.users"

    hubz_email = fields.Char(
        "Hubz email",
        help="Email of this person's staff account on Hubz. Zalo messages sent from Odoo go out under that name and follow "
             "that account's permissions. Empty: the user's email, then the login.",
    )

    # Company Zalo numbers this person may see on Hubz (rights per number: department / team). Kept from Hubz, asked as
    # the person, so the Zalo lines of a contact in Odoo follow the same rule: sales staff do not see that the customer
    # also writes to the accounting number. Refreshed by every contact sync and whenever the person opens a Zalo panel.
    hubz_account_ids = fields.Char("Zalo numbers on Hubz", readonly=True, copy=False,
                                   help="Ids of the company Zalo numbers this user may see on Hubz, comma separated.")
    # Customer pool (Hubz): staff see on a number only the customers nobody looks after, theirs, and the ones they talked
    # to; team leads see all of their team's numbers. Hubz Contacts in Odoo follow the same list, taken from Hubz as the
    # person (GET /v1/contacts/changes). Owners and supervisors on Hubz see every customer of their numbers.
    hubz_contacts_limited = fields.Boolean("Hubz Contacts limited to their customers", readonly=True, copy=False)
    hubz_visible_contact_ids = fields.Many2many("hubz.contact", "hubz_contact_visible_user_rel", "user_id", "contact_id",
                                                string="Hubz Contacts they may see", readonly=True, copy=False)

    def _hubz_remember_access(self, accounts):
        """accounts: /v1/accounts as this user ({id: account} or list)."""
        self.ensure_one()
        ids = ",".join(sorted(accounts if isinstance(accounts, dict) else [a["id"] for a in accounts]))
        if (self.hubz_account_ids or "") != ids:
            self.sudo().write({"hubz_account_ids": ids})
            # Odoo 20: access domains are cached per user, not per value of the user fields they read.
            self.env.transaction.invalidate_access_cache()

    def _hubz_remember_contacts(self, client, role):
        """Customers this person may see on Hubz, for the Hubz Contacts rule (customer pool)."""
        self.ensure_one()
        if role in ("owner", "supervisor"):
            vals = {"hubz_contacts_limited": False, "hubz_visible_contact_ids": [(5, 0, 0)]}
        else:
            hubz_ids, cursor = [], {}
            while True:
                page = client.contact_changes(after=cursor.get("after"), after_id=cursor.get("afterId"), limit=500)
                hubz_ids += [c["id"] for c in page.get("contacts", [])]
                cursor = page.get("next") or {}
                if not cursor:
                    break
            found = self.env["hubz.contact"].sudo().with_context(active_test=False).search([("hubz_id", "in", hubz_ids)])
            if self.hubz_contacts_limited and set(found.ids) == set(self.sudo().hubz_visible_contact_ids.ids):
                return
            vals = {"hubz_contacts_limited": True, "hubz_visible_contact_ids": [(6, 0, found.ids)]}
        self.sudo().write(vals)
        self.env.transaction.invalidate_access_cache()

    @api.model
    def _hubz_refresh_access(self):
        """Ask Hubz, for each internal user with Hubz, which company numbers they may see."""
        users = self.sudo().search([("share", "=", False), ("all_group_ids", "in", self.env.ref("hubz_connector.group_hubz_user").id)])
        for user in users:
            client = hubz_client(self.env, as_user=user._hubz_email())
            try:
                user._hubz_remember_access(client.accounts())
                user._hubz_remember_contacts(client, ((client.me() or {}).get("user") or {}).get("role"))
            except HubzError as e:
                if e.status in (401, 403):  # not (or no longer) a staff member on Hubz: no Zalo number, no customer
                    user._hubz_remember_access([])
                    if not user.hubz_contacts_limited or user.hubz_visible_contact_ids:
                        user.sudo().write({"hubz_contacts_limited": True, "hubz_visible_contact_ids": [(5, 0, 0)]})
                        self.env.transaction.invalidate_access_cache()

    def _hubz_email(self):
        self.ensure_one()
        return self.hubz_email or self.email or self.login

    @api.model
    def hubz_app(self):
        """The Hubz app (menu Hubz): address of the whole Hubz web app, embedded for the current user's staff account.

        The token is also returned on its own: when it expires the embedded page asks for a new one, and the Odoo page
        hands it over without reloading (the person keeps the conversation and the message they are typing).
        """
        user = self.env.user
        if not user.has_group("hubz_connector.group_hubz_user"):
            return {"configured": False, "error": _("You do not have access to Hubz.")}
        if not is_configured(self.env):
            return {"configured": False, "isAdmin": user.has_group("base.group_system")}
        try:
            res = hubz_client(self.env, as_user=user._hubz_email()).embed_token(app=True)
        except HubzError as e:
            return {"configured": True, "error": error_text(e)}
        return {"configured": True, "url": res["url"], "token": res.get("token"), "origin": origin(res["url"])}

# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
from odoo import _, api, fields, models

from .common import hubz_client, is_configured, origin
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

    def _hubz_remember_access(self, accounts):
        """accounts: /v1/accounts as this user ({id: account} or list)."""
        self.ensure_one()
        ids = ",".join(sorted(accounts if isinstance(accounts, dict) else [a["id"] for a in accounts]))
        if (self.hubz_account_ids or "") != ids:
            self.sudo().write({"hubz_account_ids": ids})

    @api.model
    def _hubz_refresh_access(self):
        """Ask Hubz, for each internal user with Hubz, which company numbers they may see."""
        users = self.sudo().search([("share", "=", False), ("all_group_ids", "in", self.env.ref("hubz_connector.group_hubz_user").id)])
        for user in users:
            try:
                user._hubz_remember_access(hubz_client(self.env, as_user=user._hubz_email()).accounts())
            except HubzError as e:
                if e.status in (401, 403):  # not (or no longer) a staff member on Hubz: no Zalo number
                    user._hubz_remember_access([])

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
            return {"configured": True, "error": str(e)}
        return {"configured": True, "url": res["url"], "token": res.get("token"), "origin": origin(res["url"])}

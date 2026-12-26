# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
from odoo import _, api, fields, models
from odoo.exceptions import UserError

from odoo.addons.hubz_connector.models.common import error_text, hubz_client, is_configured
from odoo.addons.hubz_connector.models.hubz_client import HubzError


class HelpdeskTeam(models.Model):
    _inherit = "helpdesk.team"

    hubz_create_tickets = fields.Boolean(
        "Tickets from Zalo",
        help="When a customer writes to one of the Zalo numbers below and has no open ticket in this conversation, "
             "a ticket is created in this team. Later messages of the conversation go into that ticket until it is closed.",
    )
    hubz_account_ids = fields.Many2many(
        "hubz.zalo.account", string="Zalo numbers",
        help="Zalo numbers whose messages open tickets in this team. Empty: every Zalo number not taken by another team.",
    )

    def action_hubz_load_accounts(self):
        """Fetch the company's Zalo numbers from Hubz to choose from."""
        if not is_configured(self.env):
            raise UserError(_("Hubz is not connected. An administrator connects Odoo to Hubz in Settings › Hubz."))
        try:
            accounts = hubz_client(self.env).accounts()
        except HubzError as e:
            raise UserError(_("Hubz: %s", error_text(e))) from e
        self.env["hubz.zalo.account"].sudo()._hubz_sync(accounts or [])
        return True

    @api.model
    def _hubz_team_for(self, account_id):
        """Team that opens a ticket for a message received on this Hubz Zalo number: a team that lists the number,
        otherwise a team without a list. Lower sequence first."""
        teams = self.sudo().search([("hubz_create_tickets", "=", True)], order="sequence, id")
        listed = teams.filtered(lambda t: account_id in t.hubz_account_ids.mapped("hubz_id"))
        return listed[:1] or teams.filtered(lambda t: not t.hubz_account_ids)[:1]

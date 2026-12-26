# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
from odoo import api, fields, models


class HubzZaloAccount(models.Model):
    """A Zalo number of the company on Hubz, so a helpdesk team can say which numbers open its tickets."""
    _name = "hubz.zalo.account"
    _description = "Zalo number on Hubz"
    _order = "name"

    name = fields.Char(required=True)
    phone = fields.Char()
    hubz_id = fields.Char("Hubz ID", required=True, index=True)
    active = fields.Boolean(default=True)

    _sql_constraints = [("hubz_id_uniq", "unique(hubz_id)", "This Zalo number is already listed.")]

    @api.depends("name", "phone")
    def _compute_display_name(self):
        for acc in self:
            acc.display_name = "%s · %s" % (acc.name, acc.phone) if acc.phone else acc.name

    @api.model
    def _hubz_sync(self, accounts):
        """Create or rename the Zalo numbers returned by GET /v1/accounts. Numbers deleted on Hubz are archived: they
        cannot receive messages any more, and listing them showed the same name twice (old and new Hotline)."""
        existing = {a.hubz_id: a for a in self.with_context(active_test=False).search([("hubz_id", "in", [a["id"] for a in accounts])])}
        for a in accounts:
            vals = {"name": a.get("name") or a.get("phone") or a["id"], "phone": a.get("phone") or False,
                    "active": a.get("status") != "deleted"}
            if a["id"] in existing:
                existing[a["id"]].write(vals)
            else:
                self.create(dict(vals, hubz_id=a["id"]))
        return self.search([])

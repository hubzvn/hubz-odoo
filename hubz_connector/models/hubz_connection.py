# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
from odoo import _, api, fields, models

from .hubz_utils import pretty_phone


class HubzConnection(models.Model):
    """A company Zalo number connected to Hubz (a "channel"), with the departments it is given to on Hubz. Copied from
    Hubz by the contact sync; a Hubz Contact always belongs to one of them."""
    _name = "hubz.connection"
    _description = "Company Zalo number on Hubz"
    _order = "name"

    hubz_id = fields.Char("Hubz id", required=True, index=True, readonly=True)
    name = fields.Char("Zalo channel", required=True, readonly=True)
    phone = fields.Char("Number", readonly=True)
    phone_display = fields.Char("Phone number", compute="_compute_phone_display")
    departments = fields.Char("Department", readonly=True,
                              help="Departments the company Zalo number is given to on Hubz (Hubz › Staff › Departments).")
    status = fields.Selection([("connected", "Connected"), ("disconnected", "Disconnected"), ("pending_qr", "Waiting for QR"),
                               ("banned", "Blocked by Zalo"), ("deleted", "Deleted")], readonly=True)
    hubz_contact_ids = fields.One2many("hubz.contact", "connection_id", "Hubz contacts")
    active = fields.Boolean(default=True)
    # Odoo 20: ir.access domains cannot call Python on `user`; the rights per number go through this searchable field.
    hubz_visible = fields.Boolean("Visible to me on Hubz", compute="_compute_hubz_visible", search="_search_hubz_visible")

    _hubz_id_uniq = models.Constraint("unique(hubz_id)", "This company Zalo number is already in Odoo.")

    def _hubz_my_account_ids(self):
        return [i for i in (self.env.user.hubz_account_ids or "").split(",") if i]

    @api.depends_context("uid")
    def _compute_hubz_visible(self):
        mine = set(self._hubz_my_account_ids())
        for rec in self:
            rec.hubz_visible = rec.hubz_id in mine

    def _search_hubz_visible(self, operator, value):
        if operator not in ("=", "!=") or not isinstance(value, bool):
            return NotImplemented
        positive = (operator == "=") == value
        return [("hubz_id", "in" if positive else "not in", self._hubz_my_account_ids())]

    @api.depends("phone")
    def _compute_phone_display(self):
        for rec in self:
            rec.phone_display = pretty_phone(rec.phone) if rec.phone else False

    @api.depends("name", "phone", "status")
    def _compute_display_name(self):
        for rec in self:
            name = " · ".join(filter(None, (rec.name, rec.phone_display)))
            # A number deleted on Hubz keeps its history, and may come back under the same name: tell the two apart.
            rec.display_name = _("%s (deleted)", name) if rec.status == "deleted" else name

    @api.model
    def _upsert(self, account):
        """account: an item of GET /v1/accounts. Returns the record."""
        vals = {"hubz_id": account["id"], "name": account.get("name") or account["id"], "phone": account.get("phone") or False,
                "status": account.get("status") if account.get("status") in dict(self._fields["status"].selection) else False}
        if "departments" in account:
            vals["departments"] = ", ".join(account["departments"]) or False
        rec = self.sudo().with_context(active_test=False).search([("hubz_id", "=", account["id"])], limit=1)
        if rec:
            changed = {k: v for k, v in vals.items() if rec[k] != v}
            if changed:
                rec.write(changed)
            return rec
        return self.sudo().create(vals)

    @api.model
    def _for_hubz_id(self, hubz_id, account=None):
        """The connection with this Hubz id (created from what is known when Odoo has not seen the number yet)."""
        if not hubz_id:
            return self.browse()
        rec = self.sudo().with_context(active_test=False).search([("hubz_id", "=", hubz_id)], limit=1)
        if rec or not account:
            return rec
        return self._upsert(dict(account, id=hubz_id))

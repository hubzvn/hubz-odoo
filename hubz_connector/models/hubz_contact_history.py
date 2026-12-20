# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
from odoo import api, fields, models

KINDS = [
    ("sync", "From Hubz"),
    ("push", "To Hubz"),
    ("link", "Linked"),
    ("unlink", "Unlinked"),
    ("main", "Main Hubz Contact"),
    ("check", "Duplicate check"),
]


class HubzContactHistory(models.Model):
    """What happened to a Hubz Contact: copied / updated from Hubz (which fields), linked, unlinked or moved to another
    Odoo contact, made main, edits sent to Hubz, duplicate checks. Row menu › "Sync history"."""
    _name = "hubz.contact.history"
    _description = "Hubz Contact history"
    _order = "id desc"

    hubz_contact_id = fields.Many2one("hubz.contact", required=True, ondelete="cascade", index=True)
    kind = fields.Selection(KINDS, required=True)
    summary = fields.Char(required=True)
    details = fields.Text()
    partner_id = fields.Many2one("res.partner", "Odoo contact", ondelete="set null")
    user_id = fields.Many2one("res.users", "By", default=lambda self: self.env.uid)

    @api.model
    def _log(self, contacts, kind, summary, details=None, partner=None):
        if not contacts:
            return
        self.sudo().create([{
            "hubz_contact_id": rec.id, "kind": kind, "summary": summary, "details": details or False,
            "partner_id": (partner if partner is not None else rec.partner_id).id or False,
        } for rec in contacts])

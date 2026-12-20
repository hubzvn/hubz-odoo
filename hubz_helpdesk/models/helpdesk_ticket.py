# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
from odoo import fields, models


class HelpdeskTicket(models.Model):
    _name = "helpdesk.ticket"
    _inherit = ["helpdesk.ticket", "hubz.mixin"]

    hubz_conversation_id = fields.Char("Zalo conversation", copy=False, index=True, readonly=True,
                                       help="Hubz conversation this ticket was opened from.")

    def _hubz_phones(self):
        self.ensure_one()
        if self.partner_id:
            return self.partner_id._hubz_phones()
        return [self.partner_phone] if self.partner_phone else []

    def _hubz_partner_to_link(self):
        """A ticket without customer: reuse the only contact with the same phone, otherwise create the customer."""
        self.ensure_one()
        if not self.partner_id and self.partner_phone:
            found = self.env["res.partner"]._hubz_find_by_phone(self.partner_phone)
            self.partner_id = found if len(found) == 1 else self.env["res.partner"].create({
                "name": self.partner_name or self.partner_phone, "phone": self.partner_phone, "email": self.partner_email,
            })
        return self.partner_id

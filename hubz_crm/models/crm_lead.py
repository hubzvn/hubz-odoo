# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
from odoo import models


class CrmLead(models.Model):
    _name = "crm.lead"
    _inherit = ["crm.lead", "hubz.mixin"]

    def _hubz_phones(self):
        self.ensure_one()
        if self.partner_id:
            return self.partner_id._hubz_phones()
        return [self[n] for n in ("phone", "mobile") if n in self._fields and self[n]]

    def _hubz_partner_to_link(self):
        """A lead without customer: reuse the only contact with the same phone, otherwise create the customer from the lead."""
        self.ensure_one()
        if not self.partner_id:
            phones = self._hubz_phones()
            found = self.env["res.partner"]._hubz_find_by_phone(phones[0]) if phones else self.env["res.partner"]
            if len(found) == 1:
                self.partner_id = found
            elif phones:
                self._handle_partner_assignment(create_missing=True)
        return self.partner_id

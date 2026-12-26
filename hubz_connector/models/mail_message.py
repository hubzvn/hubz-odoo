# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
from odoo import api, fields, models
from odoo.fields import Domain


class MailMessage(models.Model):
    _inherit = "mail.message"

    # Company Zalo number of a Zalo note written by Hubz (chatter of a contact, a Hubz Contact, a ticket…). Whoever opens
    # the record in Odoo would otherwise read which numbers the customer writes to and when, whatever their rights on
    # Hubz: the access restriction hides the note from people who may not see that number on Hubz (accounting does not
    # read the sales channel). Empty on every other message.
    hubz_account_id = fields.Char("Zalo number on Hubz", index=True, readonly=True, copy=False)
    # Odoo 20: ir.access domains cannot read the user's fields; the rights per number go through this searchable field.
    # Only internal users are limited, Odoo administrators see every Zalo note.
    hubz_visible = fields.Boolean("Zalo note visible to me", compute="_compute_hubz_visible", search="_search_hubz_visible")

    def _hubz_visible_domain(self):
        user = self.env.user
        if user._is_superuser() or user._is_system() or not user._is_internal():
            return Domain.TRUE
        mine = [i for i in (user.sudo().hubz_account_ids or "").split(",") if i]
        return Domain("hubz_account_id", "=", False) | Domain("hubz_account_id", "in", mine)

    @api.depends_context("uid")
    def _compute_hubz_visible(self):
        visible = self.sudo().filtered_domain(self._hubz_visible_domain())
        for rec in self:
            rec.hubz_visible = rec in visible

    def _search_hubz_visible(self, operator, value):
        if operator not in ("=", "!=") or not isinstance(value, bool):
            return NotImplemented
        domain = self._hubz_visible_domain()
        return domain if (operator == "=") == value else ~domain

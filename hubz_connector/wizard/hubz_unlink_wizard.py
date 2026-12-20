# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class HubzUnlinkWizard(models.TransientModel):
    """"Unlink Hubz Contact?": says what is kept (the Hubz Contact, the Odoo contact, the messages on Hubz) so nobody
    thinks they delete a customer. Unlinking the main Hubz Contact asks for the new main one (or none)."""
    _name = "hubz.unlink.wizard"
    _description = "Unlink a Hubz Contact"

    hubz_contact_id = fields.Many2one("hubz.contact", required=True, ondelete="cascade")
    partner_id = fields.Many2one(related="hubz_contact_id.partner_id")
    is_main = fields.Boolean(compute="_compute_is_main")
    other_ids = fields.Many2many("hubz.contact", compute="_compute_is_main")
    new_main_id = fields.Many2one("hubz.contact", "New main Hubz Contact",
                                  domain="[('id', 'in', other_ids)]",
                                  help="Empty: the contact has no main Hubz Contact until one is chosen.")

    @api.depends("hubz_contact_id")
    def _compute_is_main(self):
        for wiz in self:
            rec = wiz.hubz_contact_id
            wiz.is_main = rec.is_main
            wiz.other_ids = rec.partner_id.sudo().hubz_contact_ids - rec

    @api.model_create_multi
    def create(self, vals_list):
        wizards = super().create(vals_list)
        for wiz in wizards:
            if wiz.is_main and len(wiz.other_ids) == 1:
                wiz.new_main_id = wiz.other_ids
        return wizards

    def action_confirm(self):
        self.ensure_one()
        rec, partner = self.hubz_contact_id, self.partner_id
        if not partner:
            return {"type": "ir.actions.act_window_close"}
        if self.new_main_id and self.new_main_id.partner_id != partner:
            raise UserError(_("The new main Hubz Contact must be linked to %s.", partner.display_name))
        was_main = rec.is_main
        rec.partner_id = False
        if was_main:
            partner.sudo().with_context(hubz_sync=True)._hubz_set_main(self.new_main_id)
        return {"type": "ir.actions.act_window_close"}

# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
from odoo import fields, models


class MailMessage(models.Model):
    _inherit = "mail.message"

    # Company Zalo number of a Zalo note written by Hubz (chatter of a contact, a Hubz Contact, a ticket…). Whoever opens
    # the record in Odoo would otherwise read which numbers the customer writes to and when, whatever their rights on
    # Hubz: the record rule hides the note from people who may not see that number on Hubz (accounting does not read the
    # sales channel). Empty on every other message.
    hubz_account_id = fields.Char("Zalo number on Hubz", index=True, readonly=True, copy=False)

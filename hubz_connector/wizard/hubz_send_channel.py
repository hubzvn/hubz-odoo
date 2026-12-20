# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
from odoo import fields, models


class HubzSendChannel(models.TransientModel):
    """"Send by Zalo" on a document when the user may send to the customer from several Zalo channels (e.g. a manager
    who sees both the accounting and the sales number): the user picks the channel, the document goes through it."""
    _name = "hubz.send.channel"
    _description = "Send by Zalo: choose the channel"

    res_model = fields.Char(required=True)
    res_id = fields.Integer(required=True)
    line_ids = fields.One2many("hubz.send.channel.line", "wizard_id")


class HubzSendChannelLine(models.TransientModel):
    _name = "hubz.send.channel.line"
    _description = "Send by Zalo: a channel"
    _order = "last_message_at desc, id"

    wizard_id = fields.Many2one("hubz.send.channel", required=True, ondelete="cascade")
    conversation_id = fields.Char(required=True)
    account_name = fields.Char("Zalo channel")
    account_phone = fields.Char("Number")
    departments = fields.Char("Department")
    last_message = fields.Char("Last message")
    last_message_at = fields.Datetime("At")

    def action_send(self):
        self.ensure_one()
        record = self.env[self.wizard_id.res_model].browse(self.wizard_id.res_id)
        return record.with_context(hubz_conversation_id=self.conversation_id).action_hubz_send()

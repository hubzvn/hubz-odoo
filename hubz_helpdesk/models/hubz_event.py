# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
from odoo import _, api, models

from odoo.addons.hubz_connector.models.common import get_param


class HubzEvent(models.Model):
    _inherit = "hubz.event"

    @api.model
    def _on_message_created(self, data):
        super()._on_message_created(data)
        self._hubz_ticket_message(data)

    @api.model
    def _hubz_ticket_message(self, data):
        """A customer message opens a ticket in the team watching that Zalo number; the messages of the conversation,
        both ways, then go into the ticket chatter until the ticket is closed (folded stage)."""
        conv = data.get("conversation") or {}
        msg = data.get("message") or {}
        contact = data.get("contact") or {}
        if not conv.get("id") or conv.get("threadType") == "group":
            return
        since = get_param(self.env, "connected_at")
        if since and (msg.get("createdAt") or "") < since:
            return
        Ticket = self.env["helpdesk.ticket"].sudo()
        ticket = Ticket.search([("hubz_conversation_id", "=", conv["id"]), ("stage_id.fold", "=", False)],
                               order="id desc", limit=1)
        if not ticket:
            if msg.get("direction") != "in":
                return
            team = self.env["helpdesk.team"]._hubz_team_for(conv.get("accountId"))
            if not team:
                return
            partner = self._partner_for(contact)
            text = (msg.get("text") or "").strip()
            who = contact.get("name") or contact.get("phone") or _("Customer")
            ticket = Ticket.create({
                "name": (text.splitlines()[0][:80] if text else "") or _("Zalo message from %s", who),
                "team_id": team.id,
                "partner_id": partner.id or False,
                "partner_name": partner.name if partner else who,
                "partner_phone": (partner and partner.phone) or contact.get("phone") or False,
                "hubz_conversation_id": conv["id"],
            })
        line = self.env["hubz.chat.log"]._line(contact, msg)
        note = ticket.message_post(body=line, message_type="comment", subtype_xmlid="mail.mt_note")
        # Same rule as the contact's chatter: people who may not see this Zalo number on Hubz do not see the line.
        if conv.get("accountId"):
            note.sudo().hubz_account_id = conv["accountId"]
        return ticket

# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
import base64

from markupsafe import Markup, escape

from odoo import _, models
from odoo.exceptions import UserError

from .common import error_text, is_configured
from .hubz_client import HubzError
from .hubz_utils import hubz_time


class HubzMixin(models.AbstractModel):
    """Zalo panel and "send by Zalo" for any record that has a customer (lead, order, invoice, ticket…).

    The Zalo side always lives on the customer (res.partner): the record only says which partner it is about.
    Bridge modules inherit this mixin and add their model to HUBZ_MODELS in JavaScript.
    """
    _name = "hubz.mixin"
    _description = "Hubz: Zalo for a record with a customer"

    def _hubz_partner(self):
        """Customer of this record on the Zalo side. Override when the field is not partner_id."""
        self.ensure_one()
        return self["partner_id"] if "partner_id" in self._fields else self.env["res.partner"]

    def _hubz_partner_to_link(self):
        """Customer to link when the user presses "Link by phone number". May create it (a lead without customer)."""
        return self._hubz_partner()

    def _hubz_phones(self):
        partner = self._hubz_partner()
        return partner._hubz_phones() if partner else []

    def hubz_panel(self, conversation_id=None):
        self.ensure_one()
        if not is_configured(self.env):
            return {"configured": False}
        partner = self._hubz_partner()
        if not partner:
            return self.env["res.partner"]._hubz_unlinked_panel(self._hubz_phones())
        return partner.hubz_panel(conversation_id)

    def hubz_start_chat(self, hubz_id):
        self.ensure_one()
        partner = self._hubz_partner()
        if not partner:
            raise UserError(_("Set a customer with a phone number first."))
        return partner.hubz_start_chat(hubz_id)

    def hubz_start_chat_phone(self, account_id, phone):
        self.ensure_one()
        partner = self._hubz_partner_to_link()
        if not partner:
            raise UserError(_("Set a customer with a phone number first."))
        return partner.hubz_start_chat_phone(account_id, phone)

    def action_hubz_link(self):
        self.ensure_one()
        partner = self._hubz_partner_to_link()
        if not partner:
            raise UserError(_("Set a customer with a phone number first."))
        return partner.action_hubz_link()

    def action_hubz_unlink(self):
        self.ensure_one()
        partner = self._hubz_partner()
        return partner.action_hubz_unlink() if partner else True

    # ---------- Send a document by Zalo ----------
    def _hubz_channels(self, partner):
        """(client, channels the current user may send this customer's documents through). One per company Zalo number
        the customer talks to that the user may reply from on Hubz: an accountant gets the accounting channel only, a
        manager may get several."""
        if not partner.sudo().hubz_contact_ids:
            raise UserError(_("%s is not linked to a Zalo customer on Hubz. Open the Hubz panel and link by phone number first.",
                              partner.display_name))
        client = partner._hubz_client()
        try:
            convs = partner._hubz_conversations(client)
        except HubzError as e:
            raise UserError(_("Hubz: %s", error_text(e))) from e
        if not convs:
            raise UserError(_("No Zalo conversation with %s that you can see yet.", partner.display_name))
        usable = [c for c in convs if c["usable"]]
        if not usable:
            raise UserError(_("You may not send to %(name)s from any of their Zalo channels (%(channels)s): they belong to "
                              "another department, are view only for you, or are disconnected.",
                              name=partner.display_name, channels=", ".join(c["accountName"] for c in convs)))
        return client, usable

    def _hubz_conversation(self, partner):
        """Zalo channel to send through: the one chosen (context hubz_conversation_id, from the channel picker), else the
        only one the user may send from. Never a "default" number: with several, the user chooses."""
        client, usable = self._hubz_channels(partner)
        chosen = self.env.context.get("hubz_conversation_id")
        if chosen:
            conv = next((c for c in usable if c["id"] == chosen), None)
            if not conv:
                raise UserError(_("You may not send from this Zalo channel."))
            return client, conv
        if len(usable) > 1:
            raise UserError(_("%s talks to several of your Zalo channels: choose the channel to send from.", partner.display_name))
        return client, usable[0]

    def _hubz_pick_channel(self):
        """Before sending a document: None when it can go right away (one channel, or already chosen), else the window
        asking which Zalo channel to send it from (one line per channel the user may send from, with its department)."""
        self.ensure_one()
        if self.env.context.get("hubz_conversation_id"):
            return None
        partner = self._hubz_partner()
        if not partner:
            return None  # _hubz_send_report says what is missing
        _client, usable = self._hubz_channels(partner)
        if len(usable) == 1:
            return None
        wizard = self.env["hubz.send.channel"].create({
            "res_model": self._name, "res_id": self.id,
            "line_ids": [(0, 0, {
                "conversation_id": c["id"], "account_name": c["accountName"], "account_phone": c["accountPhone"],
                "departments": ", ".join(c["departments"]), "last_message": c["lastMessagePreview"] or False,
                "last_message_at": hubz_time(c["lastMessageAt"]) if c["lastMessageAt"] else False,
            }) for c in usable],
        })
        return {"type": "ir.actions.act_window", "res_model": wizard._name, "res_id": wizard.id, "views": [(False, "form")],
                "target": "new", "name": _("Send by Zalo from which channel?")}

    def _hubz_send_report(self, report_ref, text):
        """Render the record's PDF and send it with a short text into the customer's Zalo conversation.
        Returns the Hubz conversation id; logs a note in the record's chatter."""
        self.ensure_one()
        if not is_configured(self.env):
            raise UserError(_("Hubz is not connected. An administrator connects Odoo to Hubz in Settings › Hubz."))
        partner = self._hubz_partner()
        if not partner:
            raise UserError(_("Set a customer first."))
        client, conv = self._hubz_conversation(partner)
        pdf, _fmt = self.env["ir.actions.report"].sudo()._render_qweb_pdf(report_ref, self.ids)
        name = "%s.pdf" % (self._get_report_base_filename() if hasattr(self, "_get_report_base_filename") else self.display_name)
        name = name.replace("/", "_")
        try:
            client.send(conv["id"], text=text, file_name=name, file_mime="application/pdf",
                        file_base64=base64.b64encode(pdf).decode())
        except HubzError as e:
            raise UserError(_("Hubz: %s", error_text(e))) from e
        if hasattr(self, "message_post"):
            attachment = self.env["ir.attachment"].create({
                "name": name, "raw": pdf, "res_model": self._name, "res_id": self.id,
            })
            # Posted from code: Odoo must not try to import the PDF as invoice data (Odoo 19+ does on invoices).
            self.with_context(disable_attachment_import=True).message_post(
                body=Markup("%s<br/>%s") % (_("Sent by Zalo to %(name)s via %(number)s.", name=partner.display_name,
                                              number=" · ".join(filter(None, (conv["accountName"], conv["accountPhone"])))),
                                            escape(text or "")),
                attachment_ids=attachment.ids, message_type="comment", subtype_xmlid="mail.mt_note",
            )
        return conv["id"]

    def _hubz_notify_sent(self):
        return {"type": "ir.actions.client", "tag": "display_notification",
                "params": {"type": "success", "message": _("Sent by Zalo."),
                           "next": {"type": "ir.actions.client", "tag": "soft_reload"}}}

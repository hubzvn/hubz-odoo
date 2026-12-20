# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
import logging
from datetime import datetime, timedelta

import pytz
from markupsafe import Markup, escape

from odoo import _, api, fields, models

from .common import get_param, hubz_client, hubz_lang, is_configured, set_param
from .hubz_client import HubzError

_logger = logging.getLogger(__name__)

# Zalo messages less than 30 minutes apart go into the same chatter note instead of one note per message.
SESSION_GAP = timedelta(minutes=30)


class HubzEvent(models.Model):
    """Hubz events already handled. Webhook (real time) and the polling job (safety net) may deliver the same event:
    the unique event id makes handling idempotent."""
    _name = "hubz.event"
    _description = "Hubz event"
    _order = "event_id desc"

    event_id = fields.Integer(required=True, index=True)
    type = fields.Char()

    # Odoo 19: _sql_constraints is ignored, constraints are declared with models.Constraint.
    _event_uniq = models.Constraint("unique(event_id)", "Hubz event already handled.")

    @api.model
    def _process(self, event):
        eid = int(event.get("id") or 0)
        if not eid:
            return False  # ping
        # Webhook and polling job have no user language: write chatter notes (and tickets…) in the company's.
        self = self.with_context(lang=hubz_lang(self.env))
        self.env.cr.execute(
            """INSERT INTO hubz_event (event_id, type, create_uid, write_uid, create_date, write_date)
               VALUES (%s, %s, %s, %s, now() at time zone 'UTC', now() at time zone 'UTC')
               ON CONFLICT (event_id) DO NOTHING RETURNING id""",
            (eid, event.get("type"), self.env.uid, self.env.uid),
        )
        if not self.env.cr.fetchone():
            return False
        data = event.get("data") or {}
        if event.get("type") == "message.created":
            self._on_message_created(data)
        elif event.get("type") == "message.updated":
            self._on_message_updated(data)
        return True

    @api.model
    def _hubz_contact_for(self, contact):
        """Hubz Contact of the customer of a message (created from Hubz if Odoo does not have it yet), and the Odoo contact
        it is linked to. An Odoo contact is never created here; with "Link customers by phone automatically" on, a new
        Hubz Contact is linked to the one Odoo contact with the same phone."""
        Contact = self.env["hubz.contact"].sudo()
        if not contact.get("id"):
            return Contact
        rec = Contact.search([("hubz_id", "=", contact["id"])], limit=1)
        if not rec:
            try:
                full = hubz_client(self.env).contact(contact["id"])
            except HubzError as e:
                _logger.warning("Hubz: customer %s not copied into Odoo yet: %s", contact.get("id"), e)
                full = dict(contact)
            rec = Contact._upsert(full)
            self.env["hubz.contact.sync"]._auto_link(rec)
        return rec

    @api.model
    def _partner_for(self, contact):
        """Odoo contact linked to this Hubz customer (empty when not linked)."""
        return self._hubz_contact_for(contact).partner_id

    @api.model
    def _on_message_created(self, data):
        msg = data.get("message") or {}
        if get_param(self.env, "log_chatter") != "True" or data.get("conversation", {}).get("threadType") == "group":
            return
        # Only log messages sent after Odoo was connected to Hubz; do not copy old history into the chatter.
        since = get_param(self.env, "connected_at")
        if since and (msg.get("createdAt") or "") < since:
            return
        rec = self._hubz_contact_for(data.get("contact") or {})
        if not rec:
            return
        at = self.env["hubz.chat.log"]._msg_time(msg).astimezone(pytz.utc).replace(tzinfo=None)
        if not rec.last_message_at or at > rec.last_message_at:
            rec.last_message_at = at
        # Linked: in the Odoo contact's chatter; not linked yet: in the Hubz Contact's own chatter.
        target = rec.partner_id or rec
        via = rec.connection_id.display_name if rec.connection_id else None
        account = rec.connection_id.hubz_id or data.get("conversation", {}).get("accountId")
        self.env["hubz.chat.log"].sudo()._append(target, data.get("conversation", {}).get("id"), data.get("contact") or {}, msg,
                                                 via=via, account_id=account)

    @api.model
    def _on_message_updated(self, data):
        """A message sent from Odoo or Hubz is logged when created, before Zalo answers. When Zalo refuses it (e.g. the
        customer blocks messages from strangers) the chatter line says so; when it goes out on retry, back to "replied"
        (UAT 25/11/2026: a failed message stayed "replied" in the chatter)."""
        msg = data.get("message") or {}
        if msg.get("direction") != "out" or get_param(self.env, "log_chatter") != "True"                 or data.get("conversation", {}).get("threadType") == "group":
            return
        rec = self.env["hubz.contact"].sudo().search([("hubz_id", "=", (data.get("contact") or {}).get("id"))], limit=1)
        if rec:
            self.env["hubz.chat.log"].sudo()._set_status(rec.partner_id or rec, data.get("conversation", {}).get("id"),
                                                         data.get("contact") or {}, msg)

    @api.model
    def _cron_poll(self):
        """Pull events Hubz could not push (Odoo behind NAT, webhook down). Cheap when there is nothing new."""
        if not is_configured(self.env) or not get_param(self.env, "connected"):
            return
        after = get_param(self.env, "last_event_id", "0")
        try:
            res = hubz_client(self.env).events(after=after, limit=200)
        except HubzError as e:
            if e.status == 403:  # key without the "events" scope
                return
            _logger.warning("Hubz: cannot pull events: %s", e)
            return
        for event in res.get("events", []):
            self._process(event)
        if res.get("next"):
            set_param(self.env, "last_event_id", res["next"])

    @api.autovacuum
    def _gc_events(self):
        self.search([("create_date", "<", fields.Datetime.now() - timedelta(days=14))]).unlink()


class HubzChatLog(models.Model):
    """Current chatter note of a Zalo conversation on an Odoo contact (or on a Hubz Contact not linked yet), to append
    messages of the same session."""
    _name = "hubz.chat.log"
    _description = "Zalo session in chatter"

    partner_id = fields.Many2one("res.partner", ondelete="cascade", index=True)
    hubz_contact_rec_id = fields.Many2one("hubz.contact", ondelete="cascade", index=True)
    conversation_id = fields.Char(required=True, index=True)
    mail_message_id = fields.Many2one("mail.message", ondelete="cascade")
    last_at = fields.Datetime()
    lines = fields.Integer()

    @staticmethod
    def _msg_time(msg):
        """Message time as an aware UTC datetime (now if missing)."""
        try:
            return datetime.fromisoformat(msg["createdAt"].replace("Z", "+00:00"))
        except (KeyError, ValueError, AttributeError):
            return datetime.now(pytz.utc)

    def _line(self, contact, msg):
        tz = pytz.timezone(self.env.user.tz or "Asia/Ho_Chi_Minh")
        at = self._msg_time(msg).astimezone(tz).strftime("%H:%M")
        who = contact.get("name") or _("Customer") if msg.get("direction") == "in" else (msg.get("sentBy") or {}).get("name") or _("Staff")
        failed = msg.get("direction") == "out" and msg.get("status") == "failed"
        if get_param(self.env, "log_content") != "True":
            # Everyone who can open the contact in Odoo reads its chatter, whatever their rights on Hubz: by default only
            # who wrote when, through which channel; the text is read in the Hubz panel, which follows each person's
            # rights per number (accounting does not read the sales channel).
            what = _("wrote") if msg.get("direction") == "in" else _("replied, not delivered") if failed else _("replied")
            return Markup("<p>%s <b>%s</b> %s</p>") % (at, who, what)
        if msg.get("text"):
            what = msg["text"]
        elif msg.get("file"):
            what = _("[File] %s", msg["file"].get("name"))
        else:
            what = "[%s]" % (msg.get("kind") or "?")
        if failed:
            return Markup("<p>%s <b>%s:</b> %s <i>(%s)</i></p>") % (at, who, escape(what), _("not delivered"))
        return Markup("<p>%s <b>%s:</b> %s</p>") % (at, who, escape(what))

    @api.model
    def _set_status(self, record, conversation_id, contact, msg):
        """Rewrite the chatter line of a message sent earlier when Hubz reports it failed (or went out on retry). The
        line is found again from the message itself (time, sender, text); a line already rewritten is left as it is."""
        key = "partner_id" if record._name == "res.partner" else "hubz_contact_rec_id"
        log = self.search([(key, "=", record.id), ("conversation_id", "=", conversation_id)], limit=1)
        if not log.mail_message_id:
            return False
        now = self._line(contact, msg)
        before = self._line(contact, dict(msg, status="sent" if msg.get("status") == "failed" else "failed"))
        body = str(log.mail_message_id.body or "")
        if str(before) not in body or str(now) == str(before):
            return False
        log.mail_message_id.sudo().body = Markup(body.replace(str(before), str(now), 1))
        return True

    @api.model
    def _append(self, record, conversation_id, contact, msg, via=None, account_id=None):
        # Group by the time the message was sent (not when Odoo received it), so late pulled events land in the right note.
        now = self._msg_time(msg).astimezone(pytz.utc).replace(tzinfo=None)
        line = self._line(contact, msg)
        key = "partner_id" if record._name == "res.partner" else "hubz_contact_rec_id"
        log = self.search([(key, "=", record.id), ("conversation_id", "=", conversation_id)], limit=1)
        if log and log.mail_message_id and log.last_at and abs(now - log.last_at) < SESSION_GAP:
            log.mail_message_id.body = Markup(log.mail_message_id.body or "") + line
            log.write({"last_at": now, "lines": log.lines + 1})
            return log
        # Which company Zalo number the customer talks to: one person may write to several of them.
        header = (Markup("<p><b>%s</b> · %s</p>") % (_("Zalo conversation"), _("via %s", via)) if via
                  else Markup("<p><b>%s</b></p>") % _("Zalo conversation"))
        # Webhook events run as the public user: the note is written by OdooBot, as for events pulled by the scheduled job.
        message = record.message_post(body=header + line, message_type="comment", subtype_xmlid="mail.mt_note",
                                      author_id=self.env.ref("base.partner_root").id)
        if account_id:
            message.sudo().hubz_account_id = account_id
        vals = {"mail_message_id": message.id, "last_at": now, "lines": 1}
        if log:
            log.write(vals)
            return log
        return self.create(dict(vals, conversation_id=conversation_id, **{key: record.id}))

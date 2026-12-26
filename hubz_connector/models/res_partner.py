# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
import json
from datetime import datetime

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .common import base_url, error_text, hubz_client, is_configured
from .hubz_client import HubzError, phone_digits
from .hubz_utils import vn_sort_key

EXTERNAL_TYPE = "res.partner"
# Editing one of these on a contact with a main Hubz Contact sends the change to that Hubz customer on the next contact
# sync (tags = Hubz labels, salesperson = person in charge on Hubz). Hubz never changes an Odoo contact.
HUBZ_WATCHED = ("name", "phone", "email", "comment", "category_id", "user_id")


class ResPartner(models.Model):
    _inherit = "res.partner"

    # Hubz Contacts linked to this contact: one per company Zalo number the person talks to (and per Zalo account).
    hubz_contact_ids = fields.One2many("hubz.contact", "partner_id", "Hubz Contacts", copy=False)
    main_hubz_contact_id = fields.Many2one(
        "hubz.contact", "Main Hubz Contact", copy=False, index=True, ondelete="set null",
        domain="[('partner_id', '=', id)]",
        help="The Hubz Contact this contact's edits (name, phone, email, notes, tags, salesperson) go to on Hubz, and whose "
             "Zalo profile is shown here. It is a reference only: a Zalo message always goes out through the conversation "
             "that is open.")
    # Kept for the bridge modules and older data: Hubz id of the main Hubz Contact. Setting it links that Hubz customer.
    hubz_contact_id = fields.Char("Hubz customer", compute="_compute_hubz_contact_id", inverse="_inverse_hubz_contact_id",
                                  store=True, index=True, copy=False)
    hubz_contact_count = fields.Integer("Number of Hubz Contacts", compute="_compute_hubz_counts")
    hubz_duplicate_count = fields.Integer("To check", compute="_compute_hubz_counts",
                                          help="Hubz Contacts that may be the same person as the linked ones (same Zalo account, "
                                               "same UID or same phone). Confirm or dismiss them in the Hubz tab.")
    hubz_duplicate_ids = fields.Many2many("hubz.contact", string="Possible duplicates", compute="_compute_hubz_counts")
    hubz_channels_label = fields.Char("Zalo channels", compute="_compute_hubz_counts",
                                      help="Company Zalo numbers this customer talks to (with their departments) that you may see on Hubz.")
    # The main Hubz Contact's Zalo profile, shown on the contact (read only).
    hubz_zalo_name = fields.Char("Zalo", compute="_compute_hubz_zalo_name",
                                 help="Name in the phonebook of the company Zalo number, or the customer's Zalo name (main Hubz Contact).")
    hubz_gender = fields.Selection(related="main_hubz_contact_id.gender", store=True, string="Gender (Zalo)")
    hubz_birthday = fields.Date(related="main_hubz_contact_id.birthday", store=True, string="Birthday (Zalo)")
    hubz_birthday_text = fields.Char(related="main_hubz_contact_id.birthday_text", string="Birthday on Zalo")
    hubz_birthday_month = fields.Integer("Birth month (Zalo)", compute="_compute_hubz_birthday_month", store=True, index=True)
    hubz_kind = fields.Selection(related="main_hubz_contact_id.kind", string="On Hubz as")
    hubz_owner_email = fields.Char(related="main_hubz_contact_id.owner_email", string="Person in charge on Hubz")
    hubz_main_image = fields.Image(related="main_hubz_contact_id.image_128", string="Zalo picture")
    hubz_main_zalo_name = fields.Char(related="main_hubz_contact_id.zalo_name", string="Zalo name")
    hubz_main_alias = fields.Char(related="main_hubz_contact_id.zalo_alias", string="Name in phonebook")
    hubz_main_phone = fields.Char(related="main_hubz_contact_id.phone", string="Phone (Zalo)")
    hubz_main_uid = fields.Char(related="main_hubz_contact_id.zalo_uid", string="UID")
    hubz_main_channel_id = fields.Many2one(related="main_hubz_contact_id.connection_id", string="Zalo channel")
    hubz_main_is_friend = fields.Boolean(related="main_hubz_contact_id.is_friend", string="Friends")
    hubz_main_last_active_at = fields.Datetime(related="main_hubz_contact_id.last_active_at", string="Active on Zalo")
    hubz_main_last_message_at = fields.Datetime(related="main_hubz_contact_id.last_message_at", string="Last message")
    hubz_main_tags = fields.Char(related="main_hubz_contact_id.tags", string="Labels on Hubz")
    hubz_main_note = fields.Text(related="main_hubz_contact_id.note", string="Notes on Hubz")
    hubz_main_updated_at = fields.Datetime(related="main_hubz_contact_id.hubz_updated_at", string="Changed on Hubz")
    # Odoo → Hubz: what changed in Odoo since the last upload to the main Hubz Contact.
    hubz_dirty = fields.Boolean("To send to Hubz", copy=False, readonly=True, index=True)
    hubz_dirty_fields = fields.Char(copy=False, readonly=True)
    hubz_local_at = fields.Datetime("Changed in Odoo", copy=False, readonly=True)
    hubz_pushed_tags = fields.Char(copy=False, readonly=True, help="Tags of the contact when they were last sent to Hubz (JSON).")
    hubz_sync_error = fields.Char("Hubz sync error", copy=False, readonly=True)
    # Vietnamese alphabetical order of contacts (the database sorts by byte: "Bùi" before "Bảo", "Đ…" after "Z…").
    hubz_sort_name = fields.Char("Sort key (contact name)", compute="_compute_hubz_sort_name", store=True, index=True)
    _HUBZ_VN_SORTED = ("complete_name", "name", "display_name")

    @api.depends("complete_name", "name")
    def _compute_hubz_sort_name(self):
        for partner in self:
            partner.hubz_sort_name = vn_sort_key(partner.complete_name or partner.name)

    def _order_to_sql(self, order, query, alias=None, reverse=False):
        """Sorting contacts by name (default order, list headers, contacts shown in other lists) follows the
        Vietnamese alphabet: a ă â b c d đ e ê … o ô ơ … u ư v x y."""
        if order:
            items = []
            for item in order.split(","):
                words = item.split()
                if words and words[0] in self._HUBZ_VN_SORTED:
                    words[0] = "hubz_sort_name"
                items.append(" ".join(words))
            order = ", ".join(items)
            if "hubz_sort_name" in order:
                # Odoo flushes the fields of the order it was given (complete_name), not this key.
                self.env["res.partner"].flush_model(["hubz_sort_name"])
        return super()._order_to_sql(order, query, alias, reverse)

    # ------------------------------------------------------------------------------------------ computes
    @api.depends("main_hubz_contact_id.hubz_id")
    def _compute_hubz_contact_id(self):
        for partner in self:
            partner.hubz_contact_id = partner.main_hubz_contact_id.hubz_id or False

    def _inverse_hubz_contact_id(self):
        """Setting the Hubz id (Link by phone, bridge modules, older data): that Hubz customer becomes a Hubz Contact of
        this contact, and its main one."""
        Contact = self.env["hubz.contact"].sudo()
        for partner in self:
            if not partner.hubz_contact_id:
                if partner.main_hubz_contact_id:
                    partner.main_hubz_contact_id.with_context(hubz_sync=True).partner_id = False
                continue
            rec = Contact.search([("hubz_id", "=", partner.hubz_contact_id)], limit=1) or Contact.with_context(
                mail_create_nolog=True).create({"hubz_id": partner.hubz_contact_id, "name": partner.name})
            if rec.partner_id != partner:
                rec.with_context(hubz_sync=True).partner_id = partner
            partner.with_context(hubz_sync=True)._hubz_set_main(rec)

    @api.depends("hubz_contact_ids", "main_hubz_contact_id")
    def _compute_hubz_counts(self):
        # hubz_contact_ids follows the record rule: only the channels the current user may see on Hubz.
        for partner in self:
            links = partner.hubz_contact_ids
            partner.hubz_contact_count = len(links)
            partner.hubz_channels_label = " · ".join(
                "%s (%s)" % (l.connection_id.name, l.departments) if l.departments else (l.connection_id.name or _("Zalo"))
                for l in links.sorted(lambda l: l.last_message_at or datetime.min, reverse=True)) or False
            dups = self.env["hubz.contact"]
            for link in links:
                dups |= link.duplicate_ids
            dups = dups.filtered(lambda d: d.partner_id != partner)
            partner.hubz_duplicate_ids = dups
            partner.hubz_duplicate_count = len(dups)

    @api.depends("main_hubz_contact_id.zalo_alias", "main_hubz_contact_id.zalo_name")
    def _compute_hubz_zalo_name(self):
        # The main Hubz Contact may be a channel this user does not see on Hubz (customer pool, rights per number):
        # reading it would raise an access error on the whole Contacts list. Show the main one when visible, else the
        # first channel the user may see (hubz_contact_ids follows the record rule).
        for partner in self:
            visible = partner.hubz_contact_ids
            main = partner.sudo().main_hubz_contact_id
            pick = (main if main.id in visible.ids else visible[:1]).sudo()
            partner.hubz_zalo_name = pick.zalo_alias or pick.zalo_name or False

    @api.depends("hubz_birthday")
    def _compute_hubz_birthday_month(self):
        for partner in self:
            partner.hubz_birthday_month = partner.hubz_birthday.month if partner.hubz_birthday else 0

    @api.constrains("main_hubz_contact_id")
    def _check_main_hubz_contact(self):
        for partner in self:
            if partner.main_hubz_contact_id and partner.main_hubz_contact_id.partner_id != partner:
                raise ValidationError(_("The main Hubz Contact must be one of the Hubz Contacts linked to %s.", partner.display_name))

    # ------------------------------------------------------------------------------------------ Odoo → Hubz
    def _hubz_set_main(self, contact):
        """Make this Hubz Contact the main one. Only edits made in Odoo after that go to Hubz (never Odoo's current values
        all at once): linking never overwrites the customer on Hubz."""
        self.ensure_one()
        if self.main_hubz_contact_id == contact:
            return
        old = self.main_hubz_contact_id
        History = self.env["hubz.contact.history"]
        if old and old.partner_id == self:
            History._log(old, "main", _("No longer the main Hubz Contact of %s", self.display_name), partner=self)
        if contact:
            History._log(contact, "main", _("Main Hubz Contact of %s", self.display_name), partner=self)
        self.with_context(hubz_sync=True).write({
            "main_hubz_contact_id": contact.id if contact else False,
            "hubz_dirty": False, "hubz_dirty_fields": False, "hubz_sync_error": False,
            "hubz_pushed_tags": json.dumps(self.category_id.mapped("name")),
        })

    def write(self, vals):
        watched = [f for f in HUBZ_WATCHED if f in vals]
        if self.env.context.get("hubz_sync") or not watched:
            return super().write(vals)
        res = super().write(vals)
        now = fields.Datetime.now()
        for partner in self.filtered("main_hubz_contact_id"):
            # Edited in Odoo: sent to the main Hubz Contact on the next contact sync (only the fields edited).
            done = set(filter(None, (partner.hubz_dirty_fields or "").split(",")))
            super(ResPartner, partner.with_context(hubz_sync=True)).write({
                "hubz_dirty": True, "hubz_local_at": now, "hubz_dirty_fields": ",".join(sorted(done | set(watched))),
            })
        return res

    # ------------------------------------------------------------------------------------------ helpers
    def _hubz_phones(self):
        self.ensure_one()
        names = [n for n in ("phone", "mobile") if n in self._fields]
        return [self[n] for n in names if self[n]]

    def _hubz_client(self):
        return hubz_client(self.env, as_user=self.env.user._hubz_email())

    def _hubz_url(self):
        # Odoo 17: form view addressed by URL fragment (Odoo 18 uses /odoo/contacts/<id>).
        return "%s/web#id=%s&model=res.partner&view_type=form" % (base_url(self.env), self.id)

    @api.model
    def _hubz_find_by_phone(self, phone, limit=2):
        """Partners whose phone or mobile is the same number, whatever the formatting (last 9 digits)."""
        digits = phone_digits(phone)
        if len(digits) < 9:
            return self.browse()
        cols = [c for c in ("phone", "mobile") if c in self._fields]
        where = " OR ".join("regexp_replace(coalesce(%s, ''), '\\D', '', 'g') LIKE %%s" % c for c in cols)
        self.env.cr.execute(
            "SELECT id FROM res_partner WHERE active AND (%s) ORDER BY id LIMIT %%s" % where,
            tuple("%" + digits[-9:] for _c in cols) + (limit,),
        )
        return self.browse([r[0] for r in self.env.cr.fetchall()])

    def _hubz_contacts_ordered(self):
        """Linked Hubz Contacts (all of them: Hubz itself says which ones the user may see), main first."""
        self.ensure_one()
        links = self.sudo().hubz_contact_ids
        main = self.sudo().main_hubz_contact_id
        return main | (links - main).sorted("id")

    def _hubz_conversations(self, client, hidden=None):
        self.ensure_one()
        return self.env["hubz.contact"]._conversations(client, self._hubz_contacts_ordered(), hidden)

    # ------------------------------------------------------------------------------------------ actions
    def action_hubz_link_this(self):
        """Hubz Contact form › "Odoo contacts with this phone" › Link to this contact."""
        self.ensure_one()
        rec = self.env["hubz.contact"].browse(self.env.context.get("hubz_contact_to_link")).exists()
        if not rec:
            raise UserError(_("Open the Hubz Contact to link first."))
        return rec.with_context(hubz_link_to=self.id).action_link_to_context_partner()

    def action_hubz_open_contacts(self):
        self.ensure_one()
        return {"type": "ir.actions.act_window", "name": _("Hubz Contacts"), "res_model": "hubz.contact",
                "views": [(False, "list"), (False, "form")], "domain": [("partner_id", "=", self.id)],
                "context": {"default_partner_id": self.id, "create": False}}

    def action_hubz_link(self):
        """Zalo panel › "Link by phone number": the Hubz customers with this contact's phone become its Hubz Contacts."""
        self.ensure_one()
        if not is_configured(self.env):
            raise UserError(_("Hubz is not connected. An administrator connects Odoo to Hubz in Settings › Hubz."))
        phones = self._hubz_phones()
        if not phones:
            raise UserError(_("Add a phone number to this contact first."))
        client = self._hubz_client()
        try:
            found = []
            for p in phones:
                found = client.find_contacts(phone=p)
                if found:
                    break
        except HubzError as e:
            raise UserError(_("Hubz: %s", error_text(e))) from e
        if not found:
            raise UserError(_("No Zalo customer with %s on Hubz yet. They appear after messaging one of your Zalo numbers.",
                              ", ".join(phones)))
        Contact = self.env["hubz.contact"]
        for contact in found:
            rec = Contact._upsert(contact)
            if rec.partner_id and rec.partner_id != self:
                continue  # belongs to another Odoo contact: the user decides there
            rec.partner_id = self
        return True

    def action_hubz_unlink(self):
        """Zalo panel › "Unlink": all Hubz Contacts of this contact (Hubz data is kept)."""
        self.ensure_one()
        self.sudo().hubz_contact_ids.write({"partner_id": False})
        return True

    def hubz_panel(self, conversation_id=None):
        """Data for the Zalo panel in the chatter: the customer's Zalo channels the user may see (one card per company
        number, with its department), and the chat of the one opened. Messages go out through the channel open: with a
        single channel it opens right away, with several the user picks the card (e.g. a manager sees both the
        accounting and the sales channel; each department sees only its own)."""
        self.ensure_one()
        if not is_configured(self.env):
            return {"configured": False}
        if not self.sudo().hubz_contact_ids:
            return self._hubz_unlinked_panel(self._hubz_phones())
        data = self.env["hubz.contact"]._panel(self._hubz_client(), self._hubz_contacts_ordered(), conversation_id, can_unlink=True)
        data["contact"] = {"name": self.name, "phone": self.phone}
        return data

    @api.model
    def _hubz_unlinked_panel(self, phones):
        """Zalo panel of a record not linked to a Zalo customer yet: link by phone number, or message that phone number
        on Zalo from a company number the user may reply from (Hubz finds the Zalo user by phone)."""
        data = {"configured": True, "linked": False, "hasPhone": bool(phones), "phones": phones, "accounts": []}
        if phones:
            # Say why "Message on Zalo" is missing instead of hiding it (UAT 25/11/2026: an Odoo user whose Hubz email is
            # not staff on that Hubz company saw nothing at all).
            try:
                accounts = hubz_client(self.env, as_user=self.env.user._hubz_email()).accounts()
            except HubzError as e:
                data["accountsError"] = error_text(e)
                return data
            data["accounts"] = [
                {"id": a["id"], "name": a.get("name") or "", "phone": a.get("phone") or "", "departments": a.get("departments") or []}
                for a in accounts if a.get("canReply") and a.get("status") == "connected"]
            if not data["accounts"]:
                data["accountsError"] = _("You cannot message from any connected company Zalo number on Hubz. Ask the business "
                                          "owner to give your department or team a number with the Reply right (Hubz › "
                                          "Permissions), or to reconnect the number.")
        return data

    def hubz_start_chat(self, hubz_id):
        """Zalo panel › "Start chatting" with a linked Hubz Contact that has no conversation yet."""
        self.ensure_one()
        return self.env["hubz.contact"]._start_chat(self._hubz_client(), self._hubz_contacts_ordered(), hubz_id)

    def hubz_start_chat_phone(self, account_id, phone):
        """Zalo panel › "Message on Zalo" for a contact not on Hubz yet: Hubz finds the Zalo user with this contact's
        phone through the chosen company number, saves them and opens the chat; the new Hubz Contact is linked here."""
        self.ensure_one()
        if not is_configured(self.env):
            raise UserError(_("Hubz is not connected. An administrator connects Odoo to Hubz in Settings › Hubz."))
        if phone not in self._hubz_phones():
            raise UserError(_("Use a phone number of this contact."))
        client = self._hubz_client()
        try:
            res = client.direct_by_phone(account_id, phone)
            contact = client.contact(res["contactId"])
        except HubzError as e:
            raise UserError(_("Hubz: %s", error_text(e))) from e
        rec = self.env["hubz.contact"]._upsert(contact, client=client)
        if rec.partner_id and rec.partner_id != self:
            raise UserError(_("This Zalo account is already linked to %s. Open that contact to chat.", rec.partner_id.display_name))
        rec.partner_id = self
        # The person now talks to this customer, so Hubz lets them see it (customer pool): do not wait for the next sync.
        user = self.env.user
        if user.hubz_contacts_limited and rec not in user.sudo().hubz_visible_contact_ids:
            user.sudo().hubz_visible_contact_ids = [(4, rec.id)]
            self.env.registry.clear_cache()
        return {"conversationId": res["conversationId"], "created": bool(res.get("created"))}

    # ------------------------------------------------------------------------------------------ "Hubz links" tab
    def hubz_links_data(self):
        """Everything the "Hubz links" tab shows: counts, the linked Hubz Contacts (main first) and the possible duplicates
        to check (each with the linked record it looks like and why). Only what the user may see on Hubz."""
        self.ensure_one()
        links = self.hubz_contact_ids  # record rule: the user's channels only
        main = self.main_hubz_contact_id
        ordered = (links & main) | (links - main).sorted(lambda l: l.last_message_at or datetime.min, reverse=True)
        checks = []
        seen = set()
        for link in ordered:
            for other, why in link._duplicate_candidates().items():
                if other.partner_id == self or (other.id, link.id) in seen or not other._filter_access_rules("read"):
                    continue
                seen.add((link.id, other.id))
                checks.append({"linked": link._card(), "other": other._card(), "reason": why})
        synced = [l.synced_at for l in ordered if l.synced_at]
        return {
            "syncedAt": fields.Datetime.to_string(max(synced)) if synced else False,
            "partner": {"id": self.id, "name": self.display_name, "ref": self.ref or "#%s" % self.id,
                        "phone": self.phone or "", "active": self.active},
            "count": len(ordered), "hasMain": bool(main), "mainId": main.id or False,
            "links": [l._card() for l in ordered],
            "checks": checks,
        }

    def hubz_set_main_contact(self, contact_id):
        """"Main Hubz Contact" of the Hubz links tab: one of the linked Hubz Contacts, or none."""
        self.ensure_one()
        contact = self.env["hubz.contact"].browse(contact_id).exists() if contact_id else self.env["hubz.contact"]
        if contact and contact.partner_id != self:
            raise UserError(_("The main Hubz Contact must be one of the Hubz Contacts linked to %s.", self.display_name))
        self._hubz_set_main(contact)
        return True

    # ------------------------------------------------------------------------------------------ quick message
    def action_hubz_quick_message(self):
        """"Zalo message" button of the contact: a small window to message the customer right away."""
        self.ensure_one()
        return {"type": "ir.actions.client", "tag": "hubz_connector.quick_message", "target": "new",
                "name": _("Zalo message to %s", self.display_name), "params": {"partner_id": self.id}}

    @staticmethod
    def _hubz_message_line(msg):
        if msg.get("text"):
            text = msg["text"]
        elif msg.get("file"):
            text = "📎 %s" % (msg["file"].get("name") or _("File"))
        else:
            text = "[%s]" % (msg.get("kind") or _("message"))
        return {"id": msg.get("id"), "out": msg.get("direction") == "out", "text": text, "at": msg.get("createdAt"),
                "by": (msg.get("sentBy") or {}).get("name") or msg.get("senderName") or "",
                "failed": msg.get("status") == "failed", "recalled": bool(msg.get("recalled"))}

    def hubz_quick_data(self, conversation_id=None, limit=8):
        """Quick message window: the customer's Zalo channels the user may see (Hubz rights per number) and the last
        messages of the one chosen. With one channel the user may send from, it is chosen; with several the user picks
        one (there is no default number for the customer)."""
        self.ensure_one()
        if not is_configured(self.env):
            return {"configured": False}
        client = self._hubz_client()
        hidden = []
        try:
            convs = self._hubz_conversations(client, hidden)
        except HubzError as e:
            raise UserError(_("Hubz: %s", error_text(e))) from e
        usable = [c for c in convs if c["usable"]]
        current = next((c for c in convs if c["id"] == conversation_id), None)
        if not current and len(usable) == 1:
            current = usable[0]
        messages = []
        if current:
            try:
                rows = client.messages(current["id"]) or []
            except HubzError as e:
                raise UserError(_("Hubz: %s", error_text(e))) from e
            rows = sorted(rows, key=lambda m: m.get("createdAt") or "")[-limit:]
            messages = [self._hubz_message_line(m) for m in rows]
        cards = {c.hubz_id: c for c in self.sudo().hubz_contact_ids}
        for c in convs:
            rec = cards.get(c["contactId"])
            c["hubzContactId"] = rec.id if rec else False
        return {"configured": True, "linked": bool(self.sudo().hubz_contact_ids), "noAccess": bool(hidden and not convs),
                "partner": {"id": self.id, "name": self.display_name}, "channels": convs, "current": current,
                "messages": messages}

    def hubz_quick_send(self, conversation_id, text):
        """Send a text through one of the customer's Zalo channels, checked again as the current user."""
        self.ensure_one()
        text = (text or "").strip()
        if not text:
            raise UserError(_("Type a message first."))
        client = self._hubz_client()
        try:
            conv = next((c for c in self._hubz_conversations(client) if c["id"] == conversation_id), None)
        except HubzError as e:
            raise UserError(_("Hubz: %s", error_text(e))) from e
        if not conv:
            raise UserError(_("This Zalo channel is not one of this customer's, or you cannot see it on Hubz."))
        if not conv["usable"]:
            raise UserError(_("You may not send from %s: the number is disconnected or view only for you.", conv["accountName"]))
        try:
            client.send(conversation_id, text=text)
        except HubzError as e:
            raise UserError(_("Hubz: %s", error_text(e))) from e
        return self.hubz_quick_data(conversation_id)

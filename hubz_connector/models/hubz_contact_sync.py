# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
"""Contact sync between Hubz and Odoo.

- Hubz → Odoo: every Hubz customer the key can see (customers, Zalo phonebook friends, walk-ins; not Zalo groups) is a
  Hubz Contact in Odoo (hubz.contact), created or updated here, with its company Zalo number (hubz.connection). Odoo's
  contacts are never created or changed by the sync: people link Hubz Contacts to them (Hubz tab of a contact).
- Odoo → Hubz: what people edit on an Odoo contact (name, phone, email, notes, tags, salesperson) goes to its main Hubz
  Contact, only the fields edited, and only edits made after it was linked. Tags = Hubz labels (added / removed ones);
  salesperson = person in charge on Hubz, matched by the user's Hubz email.
- With "Link customers by phone automatically" on, a Hubz Contact not linked yet is linked to the one Odoo contact with
  the same phone (never created, never merged).
"""
import json
import logging
from datetime import datetime

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import html2plaintext

from .common import error_text, get_param, hubz_client, is_configured, set_param
from .hubz_client import HubzError

_logger = logging.getLogger(__name__)

EXTERNAL_TYPE = "res.partner"
PAGE = 200
MAX_PAGES = 25  # 5,000 Hubz customers per run; the next run continues from the saved cursor


def _note_text(html):
    return (html2plaintext(html or "") or "").strip()


class HubzContactSync(models.AbstractModel):
    _name = "hubz.contact.sync"
    _description = "Hubz contact sync"

    @api.model
    def _enabled(self):
        return is_configured(self.env) and get_param(self.env, "sync_contacts") == "True"

    @api.model
    def _client(self):
        return hubz_client(self.env)

    @api.model
    def _owner_user(self, email):
        """Internal Odoo user whose Hubz account has this email (Users › Hubz email, else email, else login)."""
        Users = self.env["res.users"]
        if not email:
            return Users
        email = email.strip().lower()
        found = Users.sudo().search([("share", "=", False), "|", "|", ("hubz_email", "=ilike", email),
                                     ("email", "=ilike", email), ("login", "=ilike", email)])
        return found.filtered(lambda u: (u._hubz_email() or "").strip().lower() == email)[:1]

    # ---------------------------------------------------------------- Hubz → Odoo (Hubz Contacts only)
    @api.model
    def _auto_link(self, rec):
        """"Link customers by phone automatically": a Hubz Contact not linked yet goes to the one Odoo contact with the same
        phone. Two or more contacts with that phone: nothing (the person decides)."""
        if rec.partner_id or not rec.phone or get_param(self.env, "auto_link") != "True":
            return False
        excluded = rec._excluded_partner_ids()
        found = self.env["res.partner"].sudo()._hubz_find_by_phone(rec.phone, limit=5).filtered(
            lambda p: p.id not in excluded and not p.is_company)
        if len(found) == 1:
            rec.partner_id = found  # also tells Hubz which Odoo contact it is
            return True
        return False

    @api.model
    def _apply(self, contact, integration_id, stats, accounts=None, client=None):
        """One Hubz customer: its Hubz Contact is created or updated; the Odoo contact it is linked to is not changed."""
        Contact = self.env["hubz.contact"].sudo()
        exists = Contact.search_count([("hubz_id", "=", contact["id"])])
        rec = Contact._upsert(contact, accounts, client)
        stats["updated" if exists else "created"] += 1
        if self._auto_link(rec):
            stats["linked"] += 1
        elif rec.partner_id:
            # Hubz shows which Odoo contact the customer is (link from its chat page).
            links = contact.get("links") or []
            if not any(l.get("integrationId") == integration_id and l.get("externalType") == EXTERNAL_TYPE
                       and l.get("externalId") == str(rec.partner_id.id) for l in links):
                try:
                    (client or self._client()).link(contact["id"], EXTERNAL_TYPE, rec.partner_id.id, rec.partner_id._hubz_url())
                except HubzError as e:
                    _logger.info("Hubz: customer %s not linked on Hubz: %s", contact["id"], e)
        return rec

    @api.model
    def _pull(self, stats, accounts, client):
        integration_id = (client.me().get("integration") or {}).get("id")
        after, after_id = get_param(self.env, "contacts_after"), get_param(self.env, "contacts_after_id")
        for _page in range(MAX_PAGES):
            res = client.contact_changes(after=after, after_id=after_id, limit=PAGE)
            for contact in res.get("contacts", []):
                self._apply(contact, integration_id, stats, accounts, client)
                stats["seen"] += 1
            cursor = res.get("next") or res.get("cursor")
            if cursor:
                after, after_id = cursor.get("after"), cursor.get("afterId")
                set_param(self.env, "contacts_after", after or "")
                set_param(self.env, "contacts_after_id", after_id or "")
            if not res.get("next"):
                break

    # ---------------------------------------------------------------- Odoo → Hubz (main Hubz Contact)
    @api.model
    def _hubz_fields(self, partner):
        """What was edited in Odoo since the last upload, as Hubz fields."""
        main = partner.main_hubz_contact_id
        dirty = set(filter(None, (partner.hubz_dirty_fields or "").split(",")))
        data = {}
        if "name" in dirty:
            data["name"] = partner.name
        if "phone" in dirty:
            data["phone"] = partner.phone or None
        if "email" in dirty:
            data["email"] = partner.email or None
        if "comment" in dirty:
            data["note"] = _note_text(partner.comment) or None
        if "category_id" in dirty:
            # Only the tags added / removed in Odoo: labels added on Hubz meanwhile stay.
            before = {n.lower() for n in json.loads(partner.hubz_pushed_tags or "[]")}
            now = partner.category_id.mapped("name")
            removed = before - {n.lower() for n in now}
            on_hubz = [t.strip() for t in (main.tags or "").split(",") if t.strip()]
            kept = [t for t in on_hubz if t.lower() not in removed]
            known = {t.lower() for t in kept}
            data["tags"] = kept + [n for n in now if n.lower() not in known]
        if "user_id" in dirty:
            user = partner.user_id
            if user and not user.share:
                data["ownerEmail"] = user._hubz_email()
            elif not user and not (main.owner_email and not self._owner_user(main.owner_email)):
                # No salesperson: clear the person in charge on Hubz, unless it is someone Odoo has no user for.
                data["ownerEmail"] = None
        return data

    @api.model
    def _send(self, call, data):
        """Call Hubz with all fields; if it refuses only the labels / person in charge (person not on Hubz, key's staff
        account may not create labels or assign others), send the rest anyway. Returns (result, refusal or None)."""
        try:
            return call(data), None
        except HubzError as e:
            extra = {"tags", "ownerEmail"} & set(data)
            if e.status not in (400, 403) or not extra:
                raise
            rest = {k: v for k, v in data.items() if k not in extra}
            res = call(rest) if rest else None
            _logger.info("Hubz: labels / person in charge not synced: %s", e)
            return res, str(e)[:250]

    @api.model
    def _push(self, stats, client):
        Partner = self.env["res.partner"].sudo().with_context(hubz_sync=True)
        for partner in Partner.search([("hubz_dirty", "=", True), ("main_hubz_contact_id", "!=", False)], limit=1000):
            main = partner.main_hubz_contact_id
            data = self._hubz_fields(partner)
            refused = None
            try:
                if data:
                    contact, refused = self._send(lambda d: client.update_contact(main.hubz_id, **d), data)
                    if contact and contact.get("id"):
                        main._upsert(contact, client=client)
                    stats["pushed"] += 1
                    labels = {"name": _("Name"), "phone": _("Phone"), "email": _("Email"), "note": _("Notes"),
                              "tags": _("Tags"), "ownerEmail": _("Salesperson")}
                    self.env["hubz.contact.history"]._log(main, "push", _("Edits of %(contact)s sent to Hubz: %(fields)s",
                                                                       contact=partner.display_name,
                                                                       fields=", ".join(labels.get(k, k) for k in data)), partner=partner)
            except HubzError as e:
                if e.status in (400, 404, 409):
                    _logger.info("Hubz: contact %s not sent: %s", partner.id, e)
                    partner.write({"hubz_dirty": False, "hubz_dirty_fields": False, "hubz_sync_error": str(e)[:250]})
                    stats["errors"] += 1
                    continue
                raise
            partner.write({"hubz_dirty": False, "hubz_dirty_fields": False, "hubz_sync_error": refused or False,
                           "hubz_pushed_tags": json.dumps(partner.category_id.mapped("name"))})

    # ---------------------------------------------------------------- entry points
    @api.model
    def _run(self):
        stats = dict(seen=0, created=0, updated=0, pushed=0, linked=0, errors=0)
        client = self._client()
        try:
            # Company numbers with their departments (the key's account sees them all).
            try:
                accounts = {a["id"]: a for a in client.accounts()}
            except HubzError:
                accounts = {}
            for account in accounts.values():
                self.env["hubz.connection"]._upsert(account)
            self._push(stats, client)
            self._pull(stats, accounts, client)
            # Who may see which company number on Hubz: Hubz Contacts in Odoo follow it.
            self.env["res.users"]._hubz_refresh_access()
        except HubzError as e:
            set_param(self.env, "contacts_stats", json.dumps({"error": str(e), "at": fields.Datetime.now().isoformat()}))
            raise
        stats["at"] = fields.Datetime.now().isoformat()
        set_param(self.env, "contacts_stats", json.dumps(stats))
        return stats

    @api.model
    def _status(self):
        """Last sync result in the current user's language (the cron stores numbers, not text)."""
        try:
            stats = json.loads(get_param(self.env, "contacts_stats") or "{}")
        except ValueError:
            stats = {}
        if not stats:
            return _("Not synced yet")
        at = fields.Datetime.context_timestamp(self, datetime.fromisoformat(stats["at"])).strftime("%H:%M %d/%m/%Y")
        if stats.get("error"):
            return _("Contact sync failed at %(at)s: %(error)s", at=at, error=stats["error"])
        Contact = self.env["hubz.contact"].sudo()
        return _(
            "%(total)s Hubz Contacts, %(linked)s linked to Odoo contacts · last sync %(at)s (from Hubz: %(created)s new, "
            "%(updated)s updated; to Hubz: %(pushed)s contacts updated)",
            total=Contact.search_count([]), linked=Contact.search_count([("partner_id", "!=", False)]), at=at,
            created=stats.get("created", 0), updated=stats.get("updated", 0), pushed=stats.get("pushed", 0))

    @api.model
    def action_sync_now(self, full=False):
        """Gear menu › Sync contacts from Hubz: run the sync now (also when the 5-minute job is off).
        full=True goes through every Hubz customer again instead of only the changed ones."""
        if not self.env.user.has_group("base.group_system"):
            raise UserError(_("Only an administrator can sync contacts with Hubz."))
        if not is_configured(self.env):
            raise UserError(_("Hubz is not connected. An administrator connects Odoo to Hubz in Settings › Hubz."))
        if full:
            self._reset_cursor()
        try:
            self._run()
        except HubzError as e:
            raise UserError(_("Hubz: %s", error_text(e))) from e
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {"title": _("Contacts synced from Hubz"), "message": self._status(), "type": "success",
                       "next": {"type": "ir.actions.client", "tag": "soft_reload"}},
        }

    @api.model
    def _cron_sync(self):
        if not self._enabled():
            return
        try:
            self._run()
        except HubzError as e:
            _logger.warning("Hubz: contact sync failed: %s", e)

    @api.model
    def _reset_cursor(self):
        """Sync everything again from the start (after turning sync on, or changing the Hubz key)."""
        set_param(self.env, "contacts_after", "")
        set_param(self.env, "contacts_after_id", "")

# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
"""Hubz Contacts: the customers of Hubz, copied into Odoo by the contact sync, apart from Odoo's contacts.

Hubz keeps one customer per (company Zalo number, Zalo account of the customer): Mr. A writing to the accounting number
and to the sales number is two Hubz Contacts, each with its own UID (Zalo gives every company number another UID for
the same person); only the Zalo "global id" is the same. The sync creates and updates Hubz Contacts only: it never
creates or changes an Odoo contact. People link Hubz Contacts to an Odoo contact themselves (one Odoo contact, many Hubz
Contacts; one Hubz Contact, at most one Odoo contact) and choose the main one.
"""
import logging

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Domain
from odoo.tools import BinaryBytes

from .common import error_text, hubz_client, is_configured
from .hubz_client import HubzError, phone_digits
from .hubz_utils import hubz_time, plain_name, pretty_phone, vn_sort_key

_logger = logging.getLogger(__name__)

EXTERNAL_TYPE = "res.partner"
# Fields whose changes from Hubz are written in the Hubz Contact's sync history.
TRACKED = ("name", "zalo_name", "zalo_alias", "phone", "email", "connection_id", "zalo_uid", "gender", "birthday", "tags")
KINDS = [("customer", "Customer"), ("friend", "Zalo phonebook"), ("visitor", "Walk-in")]


class HubzContact(models.Model):
    _name = "hubz.contact"
    _inherit = ["mail.thread"]
    _description = "Hubz contact"
    _order = "sort_name, id"
    _rec_names_search = ["search_any"]

    hubz_id = fields.Char("Hubz id", required=True, index=True, readonly=True, copy=False)
    code = fields.Char("Code", compute="_compute_code")
    name = fields.Char("Hubz Contact", readonly=True, help="Name of the customer on Hubz.")
    zalo_name = fields.Char("Zalo name", readonly=True, help="Name the customer uses on Zalo.")
    zalo_alias = fields.Char("Name in phonebook", readonly=True,
                             help="Name saved for the customer in the phonebook of the company Zalo number.")
    phone = fields.Char("Phone", readonly=True)
    email = fields.Char("Email", readonly=True)
    note = fields.Text("Notes on Hubz", readonly=True)
    tags = fields.Char("Labels on Hubz", readonly=True)
    owner_email = fields.Char("Person in charge on Hubz", readonly=True)
    connection_id = fields.Many2one("hubz.connection", "Zalo channel", readonly=True, index=True, ondelete="set null",
                                    help="Company Zalo number this customer talks to.")
    departments = fields.Char(related="connection_id.departments")
    zalo_uid = fields.Char("UID", readonly=True, index=True,
                           help="Customer id seen from this company number. Each company number sees another UID for the same person.")
    zalo_global_id = fields.Char("Zalo global id", readonly=True, index=True,
                                 help="Same for every company number: two Hubz Contacts with the same global id are the same Zalo account.")
    is_friend = fields.Boolean("Friends", readonly=True)
    kind = fields.Selection(KINDS, string="On Hubz as", readonly=True)
    gender = fields.Selection([("male", "Male"), ("female", "Female")], string="Gender (Zalo)", readonly=True)
    birthday = fields.Date("Birthday (Zalo)", readonly=True)
    birthday_text = fields.Char("Birthday on Zalo", readonly=True)
    last_active_at = fields.Datetime("Active on Zalo", readonly=True)
    last_message_at = fields.Datetime("Last message", readonly=True)
    hubz_updated_at = fields.Datetime("Changed on Hubz", readonly=True)
    synced_at = fields.Datetime("Synced", readonly=True)
    # Odoo 20: ir.access domains cannot read the user's fields; the rights per customer (customer pool on Hubz) go
    # through this searchable field: the customers Hubz shows the person, or every customer of the numbers they may see.
    hubz_visible = fields.Boolean("Visible to me on Hubz", compute="_compute_hubz_visible", search="_search_hubz_visible")
    image_128 = fields.Image("Zalo picture", max_width=128, max_height=128, readonly=True, attachment=True)
    avatar_key = fields.Char(readonly=True, copy=False)

    partner_id = fields.Many2one("res.partner", "Odoo contact", index=True, ondelete="set null", tracking=True, copy=False,
                                 help="Odoo contact this Hubz Contact is linked to (at most one).")
    is_main = fields.Boolean("Main Hubz Contact", compute="_compute_is_main",
                             help="The main Hubz Contact of the Odoo contact: edits of the Odoo contact go to it on Hubz. "
                                  "Messages always go out through the conversation that is open, not through the main one.")
    link_state = fields.Selection([("linked", "Linked"), ("unlinked", "Not linked")], compute="_compute_link_state",
                                  store=True, string="Link")
    not_duplicate_ids = fields.Many2many("hubz.contact", "hubz_contact_not_duplicate_rel", "a_id", "b_id",
                                         string="Confirmed as different", copy=False)
    duplicate_ids = fields.Many2many("hubz.contact", string="Possible duplicates", compute="_compute_duplicates")
    duplicate_count = fields.Integer("Number of possible duplicates", compute="_compute_duplicates")
    duplicate_reason = fields.Char("Why", compute="_compute_duplicate_reason")
    duplicate_label = fields.Char("Check", compute="_compute_duplicates",
                                  help="Possible duplicates to check (same Zalo account or same phone on another Odoo contact).")
    # Vietnamese alphabetical order (the database sorts by byte: "Đức" would come after "Zalo").
    sort_name = fields.Char("Sort key (name)", compute="_compute_sort_name", store=True, index=True)
    partner_sort = fields.Char("Sort key (Odoo contact)", compute="_compute_partner_sort", store=True, index=True)
    # Search by name (with or without accents: "Hang" finds "Hằng"), phone (any format) or UID.
    search_text = fields.Char(compute="_compute_search_text", store=True, index="trigram")
    search_any = fields.Char("Name, phone or UID", compute="_compute_search_any", search="_search_any")
    history_ids = fields.One2many("hubz.contact.history", "hubz_contact_id", "Sync history")
    main_state = fields.Selection([("yes", "Main"), ("no", "Secondary"), ("only", "Only one"), ("none", "Not linked")], "Link role",
                                  compute="_compute_main_state",
                                  help="Main: the main Hubz Contact of an Odoo contact linked to several. Secondary: another Hubz "
                                       "Contact of that Odoo contact. Only one: the Odoo contact has just this Hubz Contact.")
    matching_partner_ids = fields.Many2many("res.partner", string="Odoo contacts with this phone",
                                            compute="_compute_matching_partner_ids")

    _hubz_id_uniq = models.Constraint("unique(hubz_id)", "This Hubz customer is already in Odoo.")

    # ------------------------------------------------------------------------------------------ computes
    def _compute_code(self):
        for rec in self:
            rec.code = "HZ-%05d" % rec.id if rec.id else _("New")

    def _hubz_visible_domain(self):
        user = self.env.user.sudo()
        if user.hubz_contacts_limited:
            return [("id", "in", user.hubz_visible_contact_ids.ids)]
        return [("connection_id.hubz_id", "in", self.env["hubz.connection"]._hubz_my_account_ids())]

    @api.depends_context("uid")
    def _compute_hubz_visible(self):
        visible = self.sudo().filtered_domain(self._hubz_visible_domain())
        for rec in self:
            rec.hubz_visible = rec in visible

    def _search_hubz_visible(self, operator, value):
        if operator not in ("=", "!=") or not isinstance(value, bool):
            return NotImplemented
        domain = Domain(self._hubz_visible_domain())
        return domain if (operator == "=") == value else ~domain

    @api.depends("name", "connection_id.name", "phone")
    def _compute_display_name(self):
        for rec in self:
            parts = [rec.name or rec.zalo_name or _("Zalo customer")]
            if rec.connection_id:
                parts.append(rec.connection_id.name)
            if rec.phone:
                parts.append(pretty_phone(rec.phone))
            rec.display_name = " · ".join(parts)

    @api.depends("partner_id.main_hubz_contact_id")
    def _compute_is_main(self):
        for rec in self:
            rec.is_main = bool(rec.partner_id) and rec.partner_id.main_hubz_contact_id == rec

    @api.depends("partner_id.main_hubz_contact_id", "partner_id.hubz_contact_ids")
    def _compute_main_state(self):
        for rec in self:
            partner = rec.partner_id.sudo()
            rec.main_state = ("none" if not partner else "only" if len(partner.hubz_contact_ids) == 1
                              else "yes" if partner.main_hubz_contact_id == rec else "no")

    @api.depends("partner_id")
    def _compute_link_state(self):
        for rec in self:
            rec.link_state = "linked" if rec.partner_id else "unlinked"

    def _duplicate_candidates(self):
        """{other Hubz Contact: reason} for this one, following the rules agreed with the business:
        same UID on the same company number → same Zalo identity (should not happen: Hubz has two records for one);
        same Zalo global id → same Zalo account through another company number; same phone with another UID → maybe the
        same person. A name alone never counts. Pairs confirmed as different, or already linked to the same Odoo
        contact, are not reported. Nothing is ever merged or linked automatically."""
        self.ensure_one()
        Contact = self.sudo().with_context(active_test=False)
        found = {}
        if self.zalo_uid and self.connection_id:
            for rec in Contact.search([("zalo_uid", "=", self.zalo_uid), ("connection_id", "=", self.connection_id.id),
                                       ("id", "!=", self.id)], limit=10):
                found[rec] = _("Same UID on the same Zalo channel")
        if self.zalo_global_id:
            for rec in Contact.search([("zalo_global_id", "=", self.zalo_global_id), ("id", "!=", self.id)], limit=10):
                found.setdefault(rec, _("Same Zalo account, another Zalo channel"))
        digits = phone_digits(self.phone) if self.phone else ""
        if len(digits) >= 9:
            for rec in Contact.search([("phone", "like", digits[-9:]), ("id", "!=", self.id)], limit=10):
                if phone_digits(rec.phone) == digits and rec.zalo_uid != self.zalo_uid:
                    found.setdefault(rec, _("Same phone number"))
        different = self.sudo().not_duplicate_ids | Contact.search([("not_duplicate_ids", "in", self.id)])
        return {rec: why for rec, why in found.items()
                if rec not in different and not (self.partner_id and rec.partner_id == self.partner_id)}

    def _compute_duplicates(self):
        for rec in self:
            found = rec._duplicate_candidates() if rec.id else {}
            # Only what the user may see (record rules follow Hubz rights per number).
            visible = self.with_context(active_test=False).search([("id", "in", [r.id for r in found])]) if found else self.browse()
            rec.duplicate_ids = visible
            rec.duplicate_count = len(visible)
            rec.duplicate_label = _("Possible duplicate (%s)", len(visible)) if visible else False

    @api.depends_context("hubz_duplicate_of", "hubz_duplicate_partner")
    def _compute_duplicate_reason(self):
        """Why this record is shown as a possible duplicate of the Hubz Contact (or of the linked contacts of the Odoo
        contact) in the context."""
        of = self.browse(self.env.context.get("hubz_duplicate_of") or [])
        partner = self.env["res.partner"].browse(self.env.context.get("hubz_duplicate_partner") or [])
        refs = of | partner.sudo().hubz_contact_ids
        reasons = {}
        for ref in refs:
            for rec, why in ref._duplicate_candidates().items():
                reasons.setdefault(rec.id, "%s (%s)" % (why, ref.code) if partner else why)
        for rec in self:
            rec.duplicate_reason = reasons.get(rec.id, False)

    # Sorting by name or by Odoo contact (list column headers) uses the Vietnamese alphabetical keys.
    _VN_SORTED = {"name": "sort_name", "partner_id": "partner_sort"}

    def _order_to_sql(self, table, order, reverse=False):  # Odoo 20 signature
        if order:
            items = []
            for item in order.split(","):
                words = item.split()
                if words and words[0] in self._VN_SORTED:
                    words[0] = self._VN_SORTED[words[0]]
                items.append(" ".join(words))
            order = ", ".join(items)
            # Odoo flushes the fields of the order it was given, not these keys.
            self.env["hubz.contact"].flush_model(["sort_name", "partner_sort"])
        return super()._order_to_sql(table, order, reverse)

    @api.depends("name", "zalo_name")
    def _compute_sort_name(self):
        for rec in self:
            rec.sort_name = vn_sort_key(rec.name or rec.zalo_name)

    @api.depends("partner_id.name")
    def _compute_partner_sort(self):
        for rec in self:
            # Not linked: after every linked one.
            rec.partner_sort = vn_sort_key(rec.partner_id.name) if rec.partner_id else "\uffff"

    @api.depends("name", "zalo_name", "zalo_alias", "phone", "zalo_uid")
    def _compute_search_text(self):
        for rec in self:
            phone = phone_digits(rec.phone) if rec.phone else ""
            rec.search_text = " | ".join(filter(None, (plain_name(rec.name), plain_name(rec.zalo_name), plain_name(rec.zalo_alias),
                                                       phone, rec.zalo_uid)))

    def _compute_search_any(self):
        for rec in self:
            rec.search_any = False

    def _search_any(self, operator, value):
        if operator not in ("ilike", "like", "=") or not isinstance(value, str):
            return [("name", operator, value)]
        term = plain_name(value)
        digits = phone_digits(value) if any(c.isdigit() for c in value) else ""
        domain = [("search_text", "ilike", term)]
        if len(digits) >= 6 and digits != term:
            domain = ["|", ("search_text", "ilike", digits[-9:])] + domain
        return domain

    def _compute_matching_partner_ids(self):
        Partner = self.env["res.partner"]
        excluded = None
        for rec in self:
            found = Partner.browse()
            if rec.phone and not rec.partner_id:
                if excluded is None:
                    excluded = self._excluded_partner_ids()
                found = Partner._hubz_find_by_phone(rec.phone, limit=5).filtered(lambda p: p.id not in excluded and not p.is_company)
            rec.matching_partner_ids = found

    @api.model
    def _excluded_partner_ids(self):
        """People of this database (users) and its companies: never Hubz customers."""
        users = self.env["res.users"].sudo().with_context(active_test=False).search([]).partner_id
        companies = self.env["res.company"].sudo().search([]).partner_id
        return set((users | companies).ids)

    # ------------------------------------------------------------------------------------------ from Hubz
    @api.model
    def _vals_from_hubz(self, contact, accounts=None):
        """Values of a Hubz Contact from a Hubz customer (API v1). ``accounts`` ({id: /v1/accounts item}) adds the
        company number's departments."""
        phone = contact.get("phone") or contact.get("zaloPhone")
        account = dict(contact.get("account") or {})
        acc_id = account.get("id") or contact.get("accountId")
        if accounts and acc_id in accounts:
            account.update(accounts[acc_id])
        owner = contact.get("owner") or {}
        vals = {
            "hubz_id": contact["id"],
            "name": contact.get("name") or contact.get("zaloName") or False,
            "zalo_name": contact.get("zaloName") or False,
            "zalo_alias": contact.get("zaloAlias") or False,
            # Zalo gives numbers as 84xxxxxxxxx: store them the way people type them (0xxxxxxxxx).
            "phone": (phone_digits(phone) or phone) if phone else False,
            "email": contact.get("email") or False,
            "note": contact.get("note") or False,
            "tags": ", ".join(contact.get("tags") or []) or False,
            "owner_email": owner.get("email") or False,
            "is_friend": bool(contact.get("isFriend")),
            "kind": contact.get("kind") if contact.get("kind") in dict(KINDS) else False,
            "gender": contact.get("gender") if contact.get("gender") in ("male", "female") else False,
            "birthday": contact.get("birthday") or False,
            "birthday_text": contact.get("birthdayText") or False,
            "hubz_updated_at": hubz_time(contact.get("updatedAt")),
            "synced_at": fields.Datetime.now(),
        }
        if acc_id:
            vals["connection_id"] = self.env["hubz.connection"]._for_hubz_id(acc_id, account if account.get("name") else None).id or False
        for key, field in (("zaloUid", "zalo_uid"), ("zaloGlobalId", "zalo_global_id")):
            if key in contact:  # Hubz since 20/11/2026
                vals[field] = contact[key] or False
        if "lastActiveAt" in contact:
            vals["last_active_at"] = hubz_time(contact["lastActiveAt"])
        return vals

    @api.model
    def _upsert(self, contact, accounts=None, client=None):
        """Create or update the Hubz Contact of a Hubz customer. Never touches an Odoo contact."""
        vals = self._vals_from_hubz(contact, accounts)
        rec = self.sudo().with_context(active_test=False, mail_create_nolog=True, tracking_disable=True).search(
            [("hubz_id", "=", contact["id"])], limit=1)
        History = self.env["hubz.contact.history"]
        if rec:
            changed = [f for f in TRACKED if f in vals and rec._history_value(f) != rec._history_value(f, vals[f])]
            details = "\n".join("%s: %s → %s" % (rec._fields[f].get_description(self.env)["string"], rec._history_value(f) or "—",
                                                rec._history_value(f, vals[f]) or "—") for f in changed)
            rec.write(vals)
            if changed:
                History._log(rec, "sync", _("Updated from Hubz: %s", ", ".join(
                    rec._fields[f].get_description(self.env)["string"] for f in changed)), details)
        else:
            rec = self.sudo().with_context(mail_create_nolog=True, tracking_disable=True).create(vals)
            History._log(rec, "sync", _("Copied from Hubz"))
        rec._sync_avatar(contact, client)
        return rec

    def _history_value(self, field, value=None):
        """Readable value of a field (the record's, or a value about to be written)."""
        if value is None:
            value = self[field]
            if self._fields[field].type == "many2one":
                return value.display_name or ""
        elif self._fields[field].type == "many2one":
            return self.env[self._fields[field].comodel_name].browse(value).display_name if value else ""
        return str(value or "")

    def _sync_avatar(self, contact, client=None):
        """The customer's Zalo picture, kept up to date (downloaded only when Hubz says it changed)."""
        self.ensure_one()
        key = contact.get("avatarKey")
        if not key or key == self.avatar_key:
            return
        try:
            data = (client or hubz_client(self.env)).avatar(contact["id"])
        except HubzError as e:
            _logger.info("Hubz: no picture for customer %s: %s", contact["id"], e)
            return
        self.sudo().write({"image_128": BinaryBytes(data), "avatar_key": key})  # Odoo 20: raw bytes in a BinaryBytes

    # ------------------------------------------------------------------------------------------ linking
    def write(self, vals):
        if "partner_id" not in vals:
            return super().write(vals)
        before = {rec: rec.partner_id for rec in self}
        res = super().write(vals)
        for rec in self:
            rec._after_partner_change(before[rec])
        return res

    def _after_partner_change(self, old):
        """Keep the main Hubz Contact of both Odoo contacts right, and tell Hubz which Odoo contact it is."""
        new = self.partner_id
        if old == new:
            return
        History = self.env["hubz.contact.history"]
        label = lambda p: "%s (%s)" % (p.display_name, p.ref or "#%s" % p.id)
        if old and new:
            History._log(self, "link", _("Moved from %(old)s to %(new)s", old=label(old), new=label(new)), partner=new)
        elif new:
            History._log(self, "link", _("Linked to %s", label(new)), partner=new)
        else:
            History._log(self, "unlink", _("Unlinked from %s", label(old)), partner=old)
        sync = self.env.context.get("hubz_sync")
        if old and old.main_hubz_contact_id == self:
            # The main one left: the other linked Hubz Contact (if only one) becomes main, else none until chosen.
            rest = old.sudo().hubz_contact_ids - self
            old.sudo().with_context(hubz_sync=True).main_hubz_contact_id = rest if len(rest) == 1 else False
        if new and not new.main_hubz_contact_id:
            new.sudo().with_context(hubz_sync=True)._hubz_set_main(self)
        if sync or not is_configured(self.env):
            return
        client = hubz_client(self.env)
        try:
            if old:
                client.unlink(self.hubz_id, EXTERNAL_TYPE, old.id)
            if new:
                client.link(self.hubz_id, EXTERNAL_TYPE, new.id, new._hubz_url())
        except HubzError as e:
            # The next contact sync links it on Hubz anyway.
            _logger.info("Hubz: link of customer %s not updated on Hubz yet: %s", self.hubz_id, e)

    def _check_link_rights(self):
        if not self.env.user.has_group("hubz_connector.group_hubz_user"):
            raise UserError(_("You do not have access to Hubz."))

    def action_link_to_context_partner(self):
        """"Add a link" dialog of an Odoo contact › Link: this Hubz Contact goes to that contact."""
        self._check_link_rights()
        partner = self.env["res.partner"].browse(self.env.context.get("hubz_link_to")).exists()
        if not partner:
            raise UserError(_("Open the Odoo contact, then add the link from its Hubz tab."))
        for rec in self:
            if rec.partner_id and rec.partner_id != partner and not self.env.context.get("hubz_move_confirmed"):
                raise UserError(_("%(code)s is linked to %(other)s. Unlink it there first: a Hubz Contact belongs to one Odoo "
                                  "contact at a time.", code=rec.code, other=rec.partner_id.display_name))
        self.write({"partner_id": partner.id})
        return {"type": "ir.actions.act_window_close"}

    def action_open_partner(self):
        """Odoo contact of this Hubz Contact (its personal details, sales, invoices, "Hubz links" tab)."""
        self.ensure_one()
        return {"type": "ir.actions.act_window", "res_model": "res.partner", "res_id": self.partner_id.id,
                "views": [[False, "form"]], "target": "current"}

    def action_set_main(self):
        self.ensure_one()
        self._check_link_rights()
        if not self.partner_id:
            raise UserError(_("Link %s to an Odoo contact first.", self.code))
        self.partner_id._hubz_set_main(self)
        return True

    def action_unlink_partner(self):
        """"Unlink": asks first (it never deletes the Hubz Contact, the Odoo contact or the messages)."""
        self.ensure_one()
        self._check_link_rights()
        if not self.partner_id:
            return True
        wizard = self.env["hubz.unlink.wizard"].create({"hubz_contact_id": self.id})
        return {"type": "ir.actions.act_window", "res_model": wizard._name, "res_id": wizard.id, "views": [(False, "form")],
                "target": "new", "name": _("Unlink Hubz Contact?")}

    def action_create_partner(self):
        """Create an Odoo contact from this Hubz Contact (name, phone, email, Zalo picture) and link it as main."""
        self._check_link_rights()
        partners = self.env["res.partner"]
        for rec in self.filtered(lambda r: not r.partner_id):
            # Same Zalo account already linked through another company number: same person, no second Odoo contact.
            twin = rec.zalo_global_id and self.sudo().search(
                [("zalo_global_id", "=", rec.zalo_global_id), ("partner_id", "!=", False), ("id", "!=", rec.id)], limit=1)
            if twin:
                rec.partner_id = twin.partner_id
                self.env["hubz.contact.history"]._log(rec, "link", _("Linked to %s: same Zalo account as %s",
                                                                       twin.partner_id.display_name, twin.code))
                partners |= twin.partner_id
                continue
            partner = self.env["res.partner"].with_context(hubz_sync=True).create({
                "name": rec.name or rec.zalo_name or _("Zalo customer"), "phone": rec.phone or False,
                "email": rec.email or False, "image_1920": rec.image_128 or False,
            })
            rec.partner_id = partner
            partners |= partner
        if len(self) == 1:
            return {"type": "ir.actions.act_window", "res_model": "res.partner", "res_id": self.partner_id.id,
                    "views": [(False, "form")], "target": "current"}
        return True

    def action_link_matching_partner(self):
        """Hubz Contact form › "Odoo contacts with this phone" › Link."""
        self.ensure_one()
        partner = self.env["res.partner"].browse(self.env.context.get("hubz_link_to")).exists()
        if not partner:
            raise UserError(_("Choose the Odoo contact to link."))
        return self.with_context(hubz_link_to=partner.id).action_link_to_context_partner()

    # ------------------------------------------------------------------------------------------ duplicates
    def _context_ref(self):
        ref = self.browse(self.env.context.get("hubz_duplicate_of") or []).exists()
        partner = self.env["res.partner"].browse(self.env.context.get("hubz_duplicate_partner") or []).exists()
        return ref, partner

    def action_confirm_same(self):
        """"Same person": link this Hubz Contact to the Odoo contact of the record it was compared with."""
        self.ensure_one()
        self._check_link_rights()
        ref, partner = self._context_ref()
        partner = partner or ref.partner_id
        if not partner:
            raise UserError(_("Link %s to an Odoo contact first, then confirm the others are the same person.", ref.code or ""))
        if self.partner_id and self.partner_id != partner:
            raise UserError(_("%(code)s is linked to %(other)s. Unlink it there first: a Hubz Contact belongs to one Odoo "
                              "contact at a time.", code=self.code, other=self.partner_id.display_name))
        self.partner_id = partner
        self.env["hubz.contact.history"]._log(self, "check", _("Confirmed as the same person as %s", partner.display_name))
        return True

    def action_mark_different(self):
        """"Two different records": never reported as a possible duplicate of it again."""
        self.ensure_one()
        self._check_link_rights()
        ref, partner = self._context_ref()
        refs = ref or partner.sudo().hubz_contact_ids.filtered(lambda r: self in r._duplicate_candidates())
        for other in refs:
            other.sudo().not_duplicate_ids = [(4, self.id)]
            self.env["hubz.contact.history"]._log(self | other, "check", _("%(a)s and %(b)s confirmed as two different records",
                                                                            a=self.code, b=other.code))
        return True

    # ------------------------------------------------------------------------------------------ Zalo panel
    @api.model
    def _conversations(self, client, contacts, hidden=None):
        """The Zalo channels of these Hubz Contacts (one person) that the current user may see: one per company Zalo number.

        Hubz decides per user and per number (asked with X-Hubz-User = this Odoo user's Hubz account): numbers the user
        has no access to do not appear at all (e.g. the accounting number for sales staff), view-only numbers appear but
        cannot be sent from, managers see every number. A message always goes out through the conversation that is
        open: the main Hubz Contact is never used as a default sending number. Channels the user can send from come
        first, the one the customer wrote to last first. ``hidden`` (a list) gets the Hubz customers the user cannot see."""
        try:
            accounts = {a["id"]: a for a in client.accounts()}
            self.env.user._hubz_remember_access(accounts)
        except HubzError:
            accounts = {}
        convs = []
        for rec in contacts.sudo():
            try:
                contact = client.contact(rec.hubz_id)
            except HubzError as e:
                if e.status == 404:
                    if hidden is not None:
                        hidden.append(rec.hubz_id)
                    continue
                raise
            for c in contact.get("conversations") or []:
                acc = accounts.get(c.get("accountId")) or {}
                acc_info = c.get("account") or {}
                status = acc.get("status") or "connected"
                can_reply = bool(c.get("canReply", acc.get("canReply", True)))
                convs.append({
                    "id": c["id"], "contactId": rec.hubz_id, "code": rec.code, "isMain": rec.is_main,
                    "customerName": rec.zalo_alias or rec.zalo_name or rec.name or "",
                    "accountName": acc.get("name") or acc_info.get("name") or rec.connection_id.name or _("Zalo"),
                    "accountPhone": pretty_phone(acc.get("phone") or acc_info.get("phone") or rec.connection_id.phone or ""),
                    "departments": acc.get("departments") or ([d.strip() for d in rec.departments.split(",")] if rec.departments else []),
                    "accountStatus": status, "canReply": can_reply, "status": c.get("status"),
                    "lastMessageAt": c.get("lastMessageAt"), "lastMessagePreview": c.get("lastMessagePreview"),
                    "usable": can_reply and status == "connected",
                })
            last = max((c.get("lastMessageAt") or "" for c in contact.get("conversations") or []), default="")
            if last and hubz_time(last) != rec.last_message_at:
                rec.last_message_at = hubz_time(last)
        convs.sort(key=lambda c: (c["usable"], c["lastMessageAt"] or ""), reverse=True)
        return convs

    @api.model
    def _panel(self, client, contacts, conversation_id=None, can_unlink=False):
        """Data for the Zalo panel: one card per channel, the chat of the one opened (opens right away when there is one)."""
        hidden = []
        try:
            convs = self._conversations(client, contacts, hidden)
        except HubzError as e:
            return {"configured": True, "linked": True, "canUnlink": can_unlink, "error": error_text(e)}
        if not convs and hidden and len(hidden) >= len(contacts):
            return {"configured": True, "linked": True, "canUnlink": can_unlink, "visible": False,
                    "error": _("You cannot see this customer on Hubz (no access to their Zalo number).")}
        current = next((c for c in convs if c["id"] == conversation_id), None)
        # Channels with no conversation yet (the customer is known on another company number): "Start chatting" cards.
        start = self._startable(client, contacts, convs, hidden)
        if not current and len(convs) == 1 and not start:
            current = convs[0]
        embed = None
        if current:
            try:
                embed = client.embed_token(current["id"])["url"]
            except HubzError as e:
                return {"configured": True, "linked": True, "canUnlink": can_unlink, "error": error_text(e)}
        return {"configured": True, "linked": True, "canUnlink": can_unlink, "visible": True,
                "conversations": convs, "conversationId": current and current["id"], "current": current, "embedUrl": embed,
                "startable": start}

    @api.model
    def _startable(self, client, contacts, convs, hidden):
        """Zalo channels of these Hubz Contacts with no conversation yet that the user may see: the panel shows a
        "Start chatting" button for each (Hubz opens the 1-1 chat and checks the user may reply from that number)."""
        talking = {c["contactId"] for c in convs}
        todo = [r for r in contacts.sudo() if r.hubz_id not in talking and r.hubz_id not in hidden and r.zalo_uid]
        if not todo:
            return []
        try:
            accounts = {a["id"]: a for a in client.accounts()}
        except HubzError:
            return []
        out = []
        for rec in todo:
            acc = accounts.get(rec.connection_id.hubz_id)
            if not acc:
                continue  # the user has no access to this number
            out.append({
                "contactId": rec.hubz_id, "code": rec.code, "isMain": rec.is_main,
                "customerName": rec.zalo_alias or rec.zalo_name or rec.name or "",
                "accountName": acc.get("name") or rec.connection_id.name or _("Zalo"),
                "accountPhone": pretty_phone(acc.get("phone") or rec.connection_id.phone or ""),
                "departments": acc.get("departments") or [], "accountStatus": acc.get("status") or "connected",
                "canReply": bool(acc.get("canReply")),
            })
        out.sort(key=lambda c: (c["canReply"] and c["accountStatus"] == "connected", c["isMain"]), reverse=True)
        return out

    @api.model
    def _start_chat(self, client, contacts, hubz_id):
        """Open (or create) the 1-1 chat with one of these Hubz Contacts. Only a Hubz Contact of the record is accepted;
        Hubz checks the user may reply from its Zalo number."""
        if not hubz_id or hubz_id not in contacts.sudo().mapped("hubz_id"):
            raise UserError(_("This Zalo customer is not linked to this record."))
        try:
            res = client.direct(hubz_id)
        except HubzError as e:
            raise UserError(_("Hubz: %s", error_text(e))) from e
        return {"conversationId": res["conversationId"], "created": bool(res.get("created"))}

    def hubz_panel(self, conversation_id=None):
        """Zalo panel in the chatter of a Hubz Contact (also when it is not linked to an Odoo contact)."""
        self.ensure_one()
        if not is_configured(self.env):
            return {"configured": False}
        client = hubz_client(self.env, as_user=self.env.user._hubz_email())
        return self._panel(client, self, conversation_id)

    def hubz_start_chat(self, hubz_id):
        """Zalo panel › "Start chatting" on a Hubz Contact with no conversation yet."""
        self.ensure_one()
        client = hubz_client(self.env, as_user=self.env.user._hubz_email())
        return self._start_chat(client, self, hubz_id)

    def action_hubz_link(self):
        return True

    def action_hubz_unlink(self):
        return True

    @api.constrains("partner_id")
    def _check_partner(self):
        users = self.env["res.users"].sudo().with_context(active_test=False).search([]).partner_id
        for rec in self:
            if rec.partner_id in users:
                raise ValidationError(_("%s is a user of this database, not a customer.", rec.partner_id.display_name))

    # ------------------------------------------------------------------------------------------ API of the link screens
    def _card(self):
        """What the link screens show about a Hubz Contact."""
        self.ensure_one()
        conn = self.connection_id
        return {
            "id": self.id, "code": self.code, "name": self.name or self.zalo_name or _("Zalo customer"),
            "zaloName": self.zalo_name or "", "alias": self.zalo_alias or "", "uid": self.zalo_uid or "",
            "phone": pretty_phone(self.phone) if self.phone else "",
            "channel": conn.name or "", "channelPhone": conn.phone_display or "",
            "channelStatus": conn.status or "", "departments": [d.strip() for d in (conn.departments or "").split(",") if d.strip()],
            "isMain": self.is_main, "image": bool(self.image_128),
            "partner": {"id": self.partner_id.id, "name": self.partner_id.display_name} if self.partner_id else None,
            "lastMessageAt": fields.Datetime.to_string(self.last_message_at) if self.last_message_at else "",
            "gender": dict(self._fields["gender"].selection).get(self.gender, "") if self.gender else "",
            "birthday": self.birthday.strftime("%d/%m/%Y") if self.birthday else (self.birthday_text or ""),
            "isFriend": self.is_friend,
        }

    def hubz_card(self):
        self.ensure_one()
        return self._card()

    @api.model
    def hubz_search_for_link(self, partner_id, term="", limit=20):
        """"Add a link" popup: synced Hubz Contacts matching a name (accents optional), a phone or a UID; the ones not
        linked yet first. Each result says whether it can be linked to this Odoo contact."""
        partner = self.env["res.partner"].browse(partner_id).exists()
        domain = [("search_any", "ilike", term)] if term and term.strip() else []
        found = self.search(domain, limit=200)
        found = found.sorted(lambda r: (bool(r.partner_id), -(r.last_message_at.timestamp() if r.last_message_at else 0)))[:limit]
        out = []
        for rec in found:
            card = rec._card()
            card["state"] = ("here" if rec.partner_id == partner else "other" if rec.partner_id else "free")
            out.append(card)
        return {"results": out, "total": len(found)}

    def hubz_link(self, partner_id, make_main=False):
        """Link to an Odoo contact (also from another contact: "Change Odoo contact"). make_main: it becomes the main one,
        the previous main one is no longer main (a contact has at most one)."""
        self._check_link_rights()
        partner = self.env["res.partner"].browse(partner_id).exists()
        if not partner:
            raise UserError(_("This Odoo contact no longer exists."))
        for rec in self:
            if rec.partner_id != partner:
                rec.partner_id = partner
            if make_main:
                partner._hubz_set_main(rec)
        return True

    def hubz_unlink(self, new_main_id=False):
        """Unlink from its Odoo contact (keeps the Hubz Contact, the Odoo contact and the messages). Unlinking the main one:
        new_main_id becomes main (one of the contact's other Hubz Contacts), or none."""
        self.ensure_one()
        self._check_link_rights()
        partner = self.partner_id
        if not partner:
            return True
        new_main = self.browse(new_main_id).exists() if new_main_id else self.browse()
        if new_main and new_main.partner_id != partner:
            raise UserError(_("The new main Hubz Contact must be linked to %s.", partner.display_name))
        was_main = self.is_main
        self.partner_id = False
        if was_main:
            partner.sudo().with_context(hubz_sync=True)._hubz_set_main(new_main)
        return True

    def hubz_set_main(self):
        self.ensure_one()
        return self.action_set_main()

    def hubz_confirm_same(self, ref_id):
        """Warning area › "Same person": link this Hubz Contact to the Odoo contact of the one it was compared with."""
        return self.with_context(hubz_duplicate_of=ref_id).action_confirm_same()

    def hubz_mark_different(self, ref_id):
        return self.with_context(hubz_duplicate_of=ref_id).action_mark_different()

    def hubz_history(self):
        """Row menu › "Sync history": newest first."""
        self.ensure_one()
        kinds = dict(self.env["hubz.contact.history"]._fields["kind"].selection)
        rows = self.env["hubz.contact.history"].sudo().search([("hubz_contact_id", "=", self.id)], limit=100)
        return {
            "card": self._card(),
            "events": [{
                "id": h.id, "kind": h.kind, "kindLabel": kinds.get(h.kind, h.kind), "summary": h.summary, "details": h.details or "",
                "at": fields.Datetime.to_string(h.create_date), "by": h.user_id.name or "",
            } for h in rows],
        }

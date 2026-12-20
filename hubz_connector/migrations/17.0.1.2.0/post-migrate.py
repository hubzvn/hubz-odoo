# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
"""17.0.1.2.0: Hubz customers live in their own table (hubz.contact), apart from Odoo's contacts.

Every Odoo contact linked to Hubz before keeps its link: its Hubz customer becomes a Hubz Contact linked to it, and its
main one. Nothing is sent to Hubz by the upgrade; the next contact sync fills in the Zalo details (company number, UID,
picture…) and the Hubz customers not linked to any contact.
"""
import json

from odoo import SUPERUSER_ID, api


def _columns(cr, table):
    cr.execute("SELECT column_name FROM information_schema.columns WHERE table_name = %s", (table,))
    return {r[0] for r in cr.fetchall()}


def migrate(cr, version):
    if not version:
        return
    partner_cols = _columns(cr, "res_partner")
    # Zalo details 17.0.1.1.0 kept on the contact (when the column is there).
    copy = [(dst, src) for dst, src in (("zalo_alias", "hubz_zalo_name"), ("kind", "hubz_kind"), ("gender", "hubz_gender"),
                                         ("birthday", "hubz_birthday"), ("birthday_text", "hubz_birthday_text"),
                                         ("owner_email", "hubz_owner_email"), ("hubz_updated_at", "hubz_updated_at"))
            if src in partner_cols]
    cr.execute("""
        INSERT INTO hubz_contact (hubz_id, name, partner_id, link_state, %s create_uid, write_uid, create_date, write_date)
        SELECT p.hubz_old_contact_id, p.name, p.id, 'linked', %s 1, 1, now() AT TIME ZONE 'UTC', now() AT TIME ZONE 'UTC'
          FROM res_partner p
         WHERE p.hubz_old_contact_id IS NOT NULL
        ON CONFLICT (hubz_id) DO NOTHING
    """ % ("".join("%s, " % d for d, _s in copy), "".join("p.%s, " % s for _d, s in copy)))
    # Development builds between 17.0.1.1.0 and 17.0.1.2.0 kept extra Zalo lines per contact: keep their links too.
    if _columns(cr, "hubz_zalo_link"):
        cr.execute("""
            INSERT INTO hubz_contact (hubz_id, name, partner_id, link_state, zalo_name, zalo_alias, zalo_uid, zalo_global_id,
                                      create_uid, write_uid, create_date, write_date)
            SELECT l.hubz_contact_id, p.name, l.partner_id, 'linked', l.zalo_name, l.zalo_alias, l.zalo_uid, l.zalo_global_id,
                   1, 1, now() AT TIME ZONE 'UTC', now() AT TIME ZONE 'UTC'
              FROM hubz_zalo_link l JOIN res_partner p ON p.id = l.partner_id
            ON CONFLICT (hubz_id) DO NOTHING
        """)
    # The Hubz customer the contact was linked to is its main Hubz Contact.
    cr.execute("""
        UPDATE res_partner p SET main_hubz_contact_id = c.id
          FROM hubz_contact c WHERE c.hubz_id = p.hubz_old_contact_id AND c.partner_id = p.id
    """)
    # Stored fields that follow the main Hubz Contact (set above in SQL, so not recomputed by the ORM).
    cr.execute("""
        UPDATE res_partner p SET hubz_contact_id = c.hubz_id, hubz_gender = c.gender, hubz_birthday = c.birthday,
                                 hubz_birthday_month = COALESCE(EXTRACT(MONTH FROM c.birthday)::int, 0)
          FROM hubz_contact c WHERE c.id = p.main_hubz_contact_id
    """)
    cr.execute("UPDATE res_partner SET hubz_contact_id = NULL WHERE main_hubz_contact_id IS NULL AND hubz_contact_id IS NOT NULL")
    env = api.Environment(cr, SUPERUSER_ID, {})
    partners = env["res.partner"].with_context(active_test=False).search([("main_hubz_contact_id", "!=", False)])
    for partner in partners:
        # Only edits made from now on go to Hubz (the upgrade never overwrites the customers on Hubz).
        cr.execute("UPDATE res_partner SET hubz_dirty = FALSE, hubz_dirty_fields = NULL, hubz_pushed_tags = %s WHERE id = %s",
                   (json.dumps(partner.category_id.mapped("name")), partner.id))
    # Keys stored on the Hubz Contacts (Vietnamese order by name / Odoo contact, search text): the links above were made
    # in SQL, so the ORM never recomputed them.
    contacts = env["hubz.contact"].with_context(active_test=False).search([])
    contacts._compute_sort_name()
    contacts._compute_partner_sort()
    contacts._compute_search_text()
    contacts.flush_model(["sort_name", "partner_sort", "search_text"])
    # Pull every Hubz customer again: company number, UID, Zalo picture, and the ones not linked to a contact.
    cr.execute("""UPDATE ir_config_parameter SET value = ''
                   WHERE key IN ('hubz_connector.contacts_after', 'hubz_connector.contacts_after_id')""")

# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
"""17.0.1.1.0: contact sync also carries tags both ways, salesperson = person in charge, gender / birthday from Zalo."""


def migrate(cr, version):
    if not version:
        return
    # Pull every Hubz customer again: gender, birthday and person in charge were not sent before.
    cr.execute("""UPDATE ir_config_parameter SET value = ''
                   WHERE key IN ('hubz_connector.contacts_after', 'hubz_connector.contacts_after_id')""")
    # Linked contacts with a salesperson, or tags Hubz does not have (added in Odoo): send them on the next sync.
    cr.execute("""
        UPDATE res_partner p SET hubz_dirty = TRUE, hubz_local_at = now() AT TIME ZONE 'UTC'
         WHERE p.hubz_contact_id IS NOT NULL
           AND (p.user_id IS NOT NULL OR EXISTS (
                SELECT 1 FROM res_partner_res_partner_category_rel r
                 WHERE r.partner_id = p.id
                   AND r.category_id NOT IN (SELECT h.category_id FROM hubz_partner_tag_rel h WHERE h.partner_id = p.id)))
    """)

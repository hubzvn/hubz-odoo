# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
"""20.0.1.2.0: res.partner.hubz_contact_id becomes "Hubz id of the main Hubz Contact" (computed). Keep the links of
20.0.1.1.0 for the post-migration, which turns them into Hubz Contacts."""


def migrate(cr, version):
    if not version:
        return
    cr.execute("ALTER TABLE res_partner ADD COLUMN IF NOT EXISTS hubz_old_contact_id varchar")
    cr.execute("UPDATE res_partner SET hubz_old_contact_id = hubz_contact_id WHERE hubz_contact_id IS NOT NULL")

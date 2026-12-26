# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
"""17.0.1.3.0: Zalo notes in the chatter remember their company Zalo number (mail.message.hubz_account_id), so people
who may not see that number on Hubz do not see the note. Fill it for the notes written before."""


def migrate(cr, version):
    if not version:
        return
    # Not linked yet: the note is on the Hubz Contact, whose number is known.
    cr.execute(r"""
        UPDATE mail_message m SET hubz_account_id = c.hubz_id
          FROM hubz_chat_log l JOIN hubz_contact h ON h.id = l.hubz_contact_rec_id JOIN hubz_connection c ON c.id = h.connection_id
         WHERE m.id = l.mail_message_id AND m.hubz_account_id IS NULL""")
    # On an Odoo contact: the header names the number ("… · via <name> · <phone>"); the longest matching name wins.
    cr.execute(r"""
        UPDATE mail_message m SET hubz_account_id = (
            SELECT c.hubz_id FROM hubz_connection c
             WHERE m.body::text LIKE '%%' || c.name || '%%'
               AND (c.phone IS NULL OR regexp_replace(m.body::text, '\D', '', 'g') LIKE '%%' || regexp_replace(c.phone, '\D', '', 'g') || '%%')
             ORDER BY length(c.name) DESC LIMIT 1)
          FROM hubz_chat_log l
         WHERE m.id = l.mail_message_id AND m.hubz_account_id IS NULL AND l.partner_id IS NOT NULL""")
    # Older notes have no header: the contact's only company number, when all its Hubz Contacts use the same one.
    cr.execute(FILL_FROM_SINGLE_NUMBER)


FILL_FROM_SINGLE_NUMBER = r"""
    UPDATE mail_message m SET hubz_account_id = one.hubz_id
      FROM hubz_chat_log l
      JOIN (SELECT h.partner_id, min(c.hubz_id) AS hubz_id FROM hubz_contact h JOIN hubz_connection c ON c.id = h.connection_id
             WHERE h.partner_id IS NOT NULL GROUP BY h.partner_id HAVING count(DISTINCT c.hubz_id) = 1) one ON one.partner_id = l.partner_id
     WHERE m.id = l.mail_message_id AND m.hubz_account_id IS NULL"""

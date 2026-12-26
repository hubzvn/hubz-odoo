# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
"""What each person sees of Hubz in Odoo follows what they may see on Hubz (UAT 25/11/2026):

- Zalo notes in the chatter: only for people who may see that company number (A09).
- Hubz Contacts: staff in customer pool see the customers Hubz shows them, not every customer of the number (A08).
- Not staff on Hubz: a sentence saying which email and who fixes it, not "X-Hubz-User …" (A07).
- Numbers deleted on Hubz say so (B03); notes written by the polling job use the administrator's language (B05).
"""
from unittest.mock import patch

from odoo.tests import new_test_user, tagged

from ..models.common import error_text, hubz_lang
from ..models.hubz_client import HubzError
from .test_hubz import message_event
from .test_hubz_contacts import ACCOUNTING, CLIENT, SALES, HANG_ACC, HANG_SALES, HubzCase


@tagged("post_install", "-at_install")
class TestHubzRights(HubzCase):
    def setUp(self):
        super().setUp()
        self.sync(HANG_ACC, HANG_SALES)
        self.hang = self.Partner.create({"name": "Trần Thị Hằng"})
        self.link(self.hc("h-acc"), self.hang)
        self.sales_staff = new_test_user(self.env, login="sales", groups="base.group_user")
        self.sales_staff.hubz_account_ids = SALES["id"]

    def zalo_notes(self, user):
        return self.env["mail.message"].with_user(user).search(
            [("model", "=", "res.partner"), ("res_id", "=", self.hang.id), ("hubz_account_id", "!=", False)])

    def test_zalo_note_follows_number_rights(self):
        self.env["hubz.event"]._process(message_event(1, contact_id="h-acc"))
        note = self.env["mail.message"].search([("model", "=", "res.partner"), ("res_id", "=", self.hang.id),
                                                ("hubz_account_id", "=", ACCOUNTING["id"])])
        self.assertEqual(len(note), 1, "the note remembers the accounting number")
        self.assertFalse(self.zalo_notes(self.sales_staff), "sales staff do not read the accounting number's notes")
        self.sales_staff.hubz_account_ids = "%s,%s" % (ACCOUNTING["id"], SALES["id"])
        self.env.transaction.invalidate_access_cache()
        self.assertEqual(self.zalo_notes(self.sales_staff), note, "with the accounting number they do")
        other = self.env["mail.message"].with_user(self.sales_staff).search([("model", "=", "res.partner"), ("res_id", "=", self.hang.id),
                                                                             ("hubz_account_id", "=", False)])
        self.assertTrue(other, "ordinary messages (link history…) are not touched")

    def test_pool_staff_see_hubz_contacts_hubz_shows_them(self):
        page = {"contacts": [{"id": "h-sales"}], "next": None}
        with patch(CLIENT + ".contact_changes", return_value=page), \
                patch(CLIENT + ".me", return_value={"user": {"role": "agent"}}), \
                patch(CLIENT + ".accounts", return_value=[ACCOUNTING, SALES]):
            self.env["res.users"]._hubz_refresh_access()
        self.assertTrue(self.sales_staff.hubz_contacts_limited)
        seen = self.Contact.with_user(self.sales_staff).search([("connection_id", "!=", False)])
        self.assertEqual(seen.mapped("hubz_id"), ["h-sales"], "only the customer Hubz shows them, though both numbers are theirs")
        with patch(CLIENT + ".me", return_value={"user": {"role": "supervisor"}}), \
                patch(CLIENT + ".accounts", return_value=[ACCOUNTING, SALES]):
            self.env["res.users"]._hubz_refresh_access()
        self.assertFalse(self.sales_staff.hubz_contacts_limited, "supervisors see every customer of their numbers")
        seen = self.Contact.with_user(self.sales_staff).search([("connection_id", "!=", False)])
        self.assertEqual(sorted(seen.mapped("hubz_id")), ["h-acc", "h-sales"])

    def test_not_staff_message(self):
        e = HubzError("X-Hubz-User không phải nhân viên đang làm việc của công ty", 403, as_user="nam@example.com")
        self.assertTrue(e.not_staff)
        text = error_text(e)
        self.assertIn("nam@example.com", text)
        self.assertNotIn("X-Hubz-User", text)
        self.assertEqual(error_text(HubzError("Khóa tích hợp không đúng", 401)), "Khóa tích hợp không đúng", "other errors unchanged")

    def test_deleted_number_says_so(self):
        gone = self.env["hubz.connection"]._upsert(dict(ACCOUNTING, id="a-old", status="deleted"))
        self.assertTrue(gone.display_name.endswith("(deleted)"))
        self.assertFalse(self.hc("h-acc").connection_id.display_name.endswith("(deleted)"))

    def test_events_use_admin_language(self):
        seen = []
        with patch.object(type(self.env["hubz.event"]), "_on_message_created", lambda rec, data: seen.append(rec.env.lang)):
            self.env["hubz.event"].with_context(lang=None)._process(message_event(2, contact_id="h-acc"))
        self.assertEqual(seen, [hubz_lang(self.env)])
        self.assertEqual(hubz_lang(self.env), self.env.ref("base.user_admin").lang)

    # ---- UAT Hubz thật 25/11/2026 (liên hệ mới, nhắn theo số điện thoại)
    def test_failed_message_says_so_in_chatter(self):
        """A message logged as "replied" when created is marked not delivered when Zalo refuses it, and back on retry."""
        icp = self.env["ir.config_parameter"].sudo()
        icp.set_str("hubz_connector.log_chatter", "True")
        icp.set_str("hubz_connector.log_content", "False")
        created = message_event(10, contact_id="h-acc", direction="out", text="[TC05]")
        created["data"]["message"]["status"] = "queued"
        self.env["hubz.event"]._process(created)
        log = self.env["hubz.chat.log"].search([("partner_id", "=", self.hang.id)])
        Log = self.env["hubz.chat.log"]
        contact = created["data"]["contact"]
        sent_line = str(Log._line(contact, dict(created["data"]["message"], status="sent")))
        failed_line = str(Log._line(contact, dict(created["data"]["message"], status="failed")))
        self.assertNotEqual(sent_line, failed_line)
        self.assertIn(sent_line, str(log.mail_message_id.body))

        def updated(eid, status):
            ev = dict(created, id=str(eid), type="message.updated")
            ev["data"] = dict(created["data"], message=dict(created["data"]["message"], status=status))
            return ev

        self.env["hubz.event"]._process(updated(11, "failed"))
        self.assertIn(failed_line, str(log.mail_message_id.body), "Zalo refused it: the chatter says not delivered")
        self.assertNotIn(sent_line, str(log.mail_message_id.body))
        self.env["hubz.event"]._process(updated(12, "sent"))
        self.assertIn(sent_line, str(log.mail_message_id.body), "sent again: back to replied")
        self.assertEqual(log.lines, 1, "no extra line, the same one is rewritten")

    def test_message_by_phone_explains_why_not_offered(self):
        """Contact not on Hubz yet: "Message on Zalo" is not offered silently; the panel says why."""
        new = self.Partner.create({"name": "KH mới", "phone": "0900000321"})
        not_staff = HubzError("X-Hubz-User không phải nhân viên đang làm việc của công ty", 403, as_user="admin@example.com")
        with patch(CLIENT + ".accounts", side_effect=not_staff):
            data = new.hubz_panel()
        self.assertFalse(data["accounts"])
        self.assertIn("admin@example.com", data["accountsError"], "which Hubz email is not staff")
        with patch(CLIENT + ".accounts", return_value=[dict(SALES, canReply=False, status="connected")]):
            data = new.hubz_panel()
        self.assertFalse(data["accounts"])
        self.assertTrue(data["accountsError"], "no number to reply from: says so")
        with patch(CLIENT + ".accounts", return_value=[dict(SALES, canReply=True, status="connected")]):
            data = new.hubz_panel()
        self.assertEqual(len(data["accounts"]), 1)
        self.assertNotIn("accountsError", data)

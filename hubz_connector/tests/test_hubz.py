# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
import json
from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests import HttpCase, TransactionCase, tagged

from ..models.hubz_client import HubzClient, phone_digits, sign, verify_signature

CLIENT = "odoo.addons.hubz_connector.models.hubz_client.HubzClient"


def message_event(eid, contact_id="c1", text="Xin chào", direction="in", phone=None, created="2026-11-05T03:24:00Z", conv="v1"):
    return {
        "id": str(eid), "type": "message.created", "version": 1, "createdAt": created,
        "data": {
            "accountId": "a1",
            "message": {"id": "m%s" % eid, "conversationId": conv, "direction": direction, "kind": "text", "text": text,
                        "file": None, "sentBy": {"id": "u1", "name": "Thu Hà"} if direction == "out" else None, "createdAt": created},
            "conversation": {"id": conv, "accountId": "a1", "threadType": "user", "status": "open", "assigneeId": None},
            "contact": {"id": contact_id, "name": "Phạm Quốc Bảo", "phone": phone},
            "firstInbound": True,
        },
    }


@tagged("post_install", "-at_install")
class TestHubzClient(TransactionCase):
    def test_signature(self):
        body = b'{"id":"1"}'
        header = sign("whsec_x", body, ts=1_700_000_000)
        self.assertTrue(verify_signature("whsec_x", header, body, now=1_700_000_010))
        self.assertFalse(verify_signature("whsec_y", header, body, now=1_700_000_010), "wrong secret")
        self.assertFalse(verify_signature("whsec_x", header, b'{"id":"2"}', now=1_700_000_010), "tampered body")
        self.assertFalse(verify_signature("whsec_x", header, body, now=1_700_001_000), "too old")
        self.assertFalse(verify_signature("", header, body), "no secret configured")

    def test_phone_digits(self):
        self.assertEqual(phone_digits("+84 912-345-678"), "0912345678")
        self.assertEqual(phone_digits("0912 345 678"), "0912345678")
        self.assertEqual(phone_digits("84912345678"), "0912345678")


@tagged("post_install", "-at_install")
class TestHubzInstall(TransactionCase):
    def test_post_init_keeps_existing_settings(self):
        from .. import _post_init
        icp = self.env["ir.config_parameter"].sudo()
        icp.set_param("hubz_connector.url", "http://hubz.local")
        icp.set_param("hubz_connector.log_chatter", False)
        _post_init(self.env)
        self.assertEqual(icp.get_param("hubz_connector.url"), "http://hubz.local", "reinstall must not reset the API address")
        self.assertEqual(icp.get_param("hubz_connector.log_chatter"), "True", "missing setting gets its default")


@tagged("post_install", "-at_install")
class TestHubzEvents(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        icp = cls.env["ir.config_parameter"].sudo()
        icp.set_param("hubz_connector.api_key", "hbz_live_test")
        icp.set_param("hubz_connector.log_chatter", "True")
        icp.set_param("hubz_connector.auto_link", "True")
        icp.set_param("hubz_connector.log_content", "True")  # these tests read the text in the note
        cls.env.user.tz = "Asia/Ho_Chi_Minh"
        cls.partner = cls.env["res.partner"].create({"name": "Phạm Quốc Bảo", "hubz_contact_id": "c1"})
        cls.Event = cls.env["hubz.event"].sudo()

    def notes(self, partner):
        return partner.message_ids.filtered(lambda m: "Zalo" in (m.body or ""))

    def test_message_logged_and_grouped(self):
        self.assertTrue(self.Event._process(message_event(10, text="Lớp IELTS khai giảng ngày nào?")))
        self.assertTrue(self.Event._process(message_event(11, text="Dạ 09/12 anh ạ", direction="out")))
        notes = self.notes(self.partner)
        self.assertEqual(len(notes), 1, "messages of one session go into one note")
        self.assertIn("Lớp IELTS khai giảng ngày nào?", notes.body)
        self.assertIn("Thu Hà", notes.body)
        self.assertIn("10:24", notes.body, "time shown in Vietnam time")

    def test_sessions_follow_message_time(self):
        self.Event._process(message_event(80, text="Sáng", created="2026-11-05T01:00:00Z"))
        self.Event._process(message_event(81, text="Chiều", created="2026-11-05T08:00:00Z"))
        self.assertEqual(len(self.notes(self.partner)), 2, "messages hours apart: two notes even if pulled together")

    def test_history_before_connecting_not_logged(self):
        self.env["ir.config_parameter"].sudo().set_param("hubz_connector.connected_at", "2026-11-05T05:00:00")
        self.Event._process(message_event(82, text="Tin cũ", created="2026-11-04T09:00:00Z"))
        self.Event._process(message_event(83, text="Tin mới", created="2026-11-05T06:00:00Z"))
        body = "".join(self.notes(self.partner).mapped("body"))
        self.assertNotIn("Tin cũ", body)
        self.assertIn("Tin mới", body)

    def test_duplicate_event_ignored(self):
        self.assertTrue(self.Event._process(message_event(20)))
        self.assertFalse(self.Event._process(message_event(20)), "same event from webhook and polling")
        self.assertEqual(self.notes(self.partner).body.count("Xin chào"), 1)

    def test_text_escaped(self):
        self.Event._process(message_event(30, text="<script>alert(1)</script>"))
        self.assertNotIn("<script>", self.notes(self.partner).body)

    def test_disabled_logging(self):
        self.env["ir.config_parameter"].sudo().set_param("hubz_connector.log_chatter", "False")
        self.Event._process(message_event(40))
        self.assertFalse(self.notes(self.partner))

    def test_auto_link_by_phone(self):
        other = self.env["res.partner"].create({"name": "Lê Hoàng Phúc", "phone": "0987 654 321"})
        with patch(CLIENT + ".link") as link:
            self.Event._process(message_event(50, contact_id="c2", phone="+84987654321"))
        self.assertEqual(other.hubz_contact_id, "c2")
        link.assert_called_once()
        self.assertTrue(self.notes(other))

    def test_auto_link_skips_ambiguous_phone(self):
        a = self.env["res.partner"].create({"name": "A", "phone": "0911 111 111"})
        b = self.env["res.partner"].create({"name": "B", "mobile": "+84911111111"} if "mobile" in a._fields else {"name": "B", "phone": "+84911111111"})
        with patch(CLIENT + ".link") as link:
            self.Event._process(message_event(60, contact_id="c3", phone="0911111111"))
        self.assertFalse(a.hubz_contact_id or b.hubz_contact_id, "two contacts with the same number: do not guess")
        link.assert_not_called()

    def test_poll(self):
        events = {"events": [message_event(70), message_event(71, text="Còn chỗ không?")], "next": "71"}
        self.env["ir.config_parameter"].sudo().set_param("hubz_connector.connected", "1")
        with patch(CLIENT + ".events", return_value=events) as ev:
            self.Event._cron_poll()
        ev.assert_called_once()
        self.assertEqual(self.env["ir.config_parameter"].sudo().get_param("hubz_connector.last_event_id"), "71")
        self.assertIn("Còn chỗ không?", self.notes(self.partner).body)


@tagged("post_install", "-at_install")
class TestHubzPartner(TransactionCase):
    def setUp(self):
        super().setUp()
        self.env["ir.config_parameter"].sudo().set_param("hubz_connector.api_key", "hbz_live_test")

    def test_link_by_phone(self):
        p = self.env["res.partner"].create({"name": "Ngô Thanh Vân", "phone": "0903 000 111"})
        with patch(CLIENT + ".find_contacts", return_value=[{"id": "c9", "name": "Vân"}]) as find, patch(CLIENT + ".link") as link:
            p.action_hubz_link()
        find.assert_called_with(phone="0903 000 111")
        self.assertEqual(link.call_args.args[:3], ("c9", "res.partner", p.id))
        self.assertEqual(p.hubz_contact_id, "c9")

    def test_link_not_found(self):
        p = self.env["res.partner"].create({"name": "Không có Zalo", "phone": "0903 000 222"})
        with patch(CLIENT + ".find_contacts", return_value=[]), self.assertRaises(UserError):
            p.action_hubz_link()

    def test_link_needs_phone(self):
        with self.assertRaises(UserError):
            self.env["res.partner"].create({"name": "Không số"}).action_hubz_link()

    def test_panel_acts_as_current_user(self):
        p = self.env["res.partner"].create({"name": "Bảo", "hubz_contact_id": "c1"})
        self.env.user.hubz_email = "ha@example.com"
        contact = {"id": "c1", "name": "Bảo", "phone": "0912345678", "conversations": [{"id": "v1", "accountId": "a1", "status": "open"}]}
        seen = []

        def fake_init(client, base_url, api_key, as_user=None, session=None):
            seen.append(as_user)
            client.base_url, client.api_key, client.as_user, client.session = base_url, api_key, as_user, session

        with patch(CLIENT + ".__init__", fake_init), patch(CLIENT + ".contact", return_value=contact), \
                patch(CLIENT + ".accounts", return_value=[{"id": "a1", "name": "Tư vấn tuyển sinh"}]), \
                patch(CLIENT + ".embed_token", return_value={"url": "https://app.hubz.vn/embed/v1#token=x"}):
            data = p.hubz_panel()
        self.assertEqual(seen[0], "ha@example.com", "Hubz sees the Odoo user's own staff account")
        self.assertEqual(data["conversations"][0]["accountName"], "Tư vấn tuyển sinh")
        self.assertTrue(data["embedUrl"].startswith("https://app.hubz.vn/embed/v1"))

    def test_panel_not_configured(self):
        self.env["ir.config_parameter"].sudo().set_param("hubz_connector.api_key", False)
        p = self.env["res.partner"].create({"name": "X"})
        self.assertEqual(p.hubz_panel(), {"configured": False})

    def test_app_opens_whole_hubz_as_current_user(self):
        self.env.user.hubz_email = "ha@example.com"
        seen = []

        def fake_init(client, base_url, api_key, as_user=None, session=None):
            seen.append(as_user)
            client.base_url, client.api_key, client.as_user, client.session = base_url, api_key, as_user, session

        res = {"url": "https://app.hubz.vn/embed/app#token=t1", "token": "t1"}
        with patch(CLIENT + ".__init__", fake_init), patch(CLIENT + ".embed_token", return_value=res) as tok:
            data = self.env["res.users"].hubz_app()
        tok.assert_called_with(app=True)
        self.assertEqual(seen[0], "ha@example.com", "the Hubz app runs as the Odoo user's own staff account")
        self.assertEqual(data, {"configured": True, "url": res["url"], "token": "t1", "origin": "https://app.hubz.vn"})

    def test_app_not_configured(self):
        self.env["ir.config_parameter"].sudo().set_param("hubz_connector.api_key", False)
        data = self.env["res.users"].hubz_app()
        self.assertFalse(data["configured"])
        self.assertTrue(data["isAdmin"], "an administrator is offered the Settings button")

    def test_app_needs_hubz_group(self):
        # Every internal user has Hubz (base.group_user implies it); portal users do not.
        user = self.env["res.users"].create({"name": "Khách cổng", "login": "portal@example.com", "group_ids": [(6, 0, [self.env.ref("base.group_portal").id])]})
        data = self.env["res.users"].with_user(user).hubz_app()
        self.assertEqual(data["configured"], False)
        self.assertIn("error", data)

    def test_app_menu_is_an_application(self):
        menu = self.env.ref("hubz_connector.menu_hubz_root")
        self.assertFalse(menu.parent_id, "Hubz is an app on the Odoo home screen")
        self.assertEqual(menu.action.tag, "hubz_connector.app")


@tagged("post_install", "-at_install")
class TestHubzWebhook(HttpCase):
    def setUp(self):
        super().setUp()
        icp = self.env["ir.config_parameter"].sudo()
        icp.set_param("hubz_connector.webhook_secret", "whsec_test")
        icp.set_param("hubz_connector.log_chatter", "True")
        self.partner = self.env["res.partner"].create({"name": "Webhook", "hubz_contact_id": "cw"})

    def post(self, event, secret="whsec_test"):
        body = json.dumps(event).encode()
        return self.url_open("/hubz/webhook", data=body, headers={"Content-Type": "application/json", "X-Hubz-Signature": sign(secret, body)})

    def test_rejects_bad_signature(self):
        self.assertEqual(self.post(message_event(90, contact_id="cw"), secret="whsec_wrong").status_code, 401)

    def test_accepts_signed_event(self):
        self.env["ir.config_parameter"].sudo().set_param("hubz_connector.log_content", "True")
        res = self.post(message_event(91, contact_id="cw", text="Từ webhook"))
        self.assertEqual(res.status_code, 200)
        self.assertIn("Từ webhook", "".join(self.partner.message_ids.mapped("body")))

    def test_client_without_key(self):
        with self.assertRaises(Exception):
            HubzClient("https://api.hubz.vn", "").me()

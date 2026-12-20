# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
from unittest.mock import patch

from odoo.tests import TransactionCase, tagged

CLIENT = "odoo.addons.hubz_connector.models.hubz_client.HubzClient"


@tagged("post_install", "-at_install")
class TestHubzHelpdesk(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        icp = cls.env["ir.config_parameter"].sudo()
        icp.set_param("hubz_connector.url", "http://hubz.test")
        icp.set_param("hubz_connector.api_key", "hbz_live_test")
        cls.env["helpdesk.team"].search([]).write({"hubz_create_tickets": False})
        cls.team = cls.env["helpdesk.team"].create({"name": "CSKH Zalo", "hubz_create_tickets": True, "sequence": 10})
        cls.partner = cls.env["res.partner"].create({"name": "Phạm Quốc Bảo", "phone": "0912345678", "hubz_contact_id": "c1"})
        cls.n = 0

    def _event(self, text="Máy lạnh không chạy", direction="in", conv="v1", account="a1", thread="user", contact=None):
        TestHubzHelpdesk.n += 1
        return self.env["hubz.event"]._process({"id": 9000 + self.n, "type": "message.created", "data": {
            "conversation": {"id": conv, "accountId": account, "threadType": thread},
            "contact": contact or {"id": "c1", "name": "Phạm Quốc Bảo", "phone": "0912345678"},
            "message": {"direction": direction, "text": text, "createdAt": "2026-11-06T03:00:00Z",
                        "sentBy": {"name": "Lan"} if direction == "out" else None},
        }})

    def _tickets(self, conv="v1"):
        return self.env["helpdesk.ticket"].search([("hubz_conversation_id", "=", conv)])

    def _zalo_notes(self, ticket):
        return ticket.message_ids.filtered(lambda m: m.subtype_id == self.env.ref("mail.mt_note") and "<b>" in (m.body or ""))

    def test_customer_message_opens_ticket(self):
        self._event("Máy lạnh không chạy\nNhà tôi ở Quận 3")
        ticket = self._tickets()
        self.assertEqual(len(ticket), 1)
        self.assertEqual(ticket.name, "Máy lạnh không chạy", "first line of the message")
        self.assertEqual(ticket.team_id, self.team)
        self.assertEqual(ticket.partner_id, self.partner, "linked Hubz customer")
        self.assertEqual(len(self._zalo_notes(ticket)), 1)

    def test_next_messages_go_into_open_ticket(self):
        self._event("Máy lạnh không chạy")
        self._event("Dạ em gửi kỹ thuật qua ạ", direction="out")
        self._event("Cảm ơn em")
        ticket = self._tickets()
        self.assertEqual(len(ticket), 1)
        notes = self._zalo_notes(ticket)
        self.assertEqual(len(notes), 3)
        self.assertTrue(any("Lan" in m.body for m in notes), "staff reply logged under the staff name")

    def test_closed_ticket_then_new_one(self):
        self._event("Lần 1")
        first = self._tickets()
        folded = self.team.stage_ids.filtered("fold")[:1] or self.env["helpdesk.stage"].create(
            {"name": "Đã xong", "fold": True, "team_ids": [(4, self.team.id)]})
        first.stage_id = folded
        self._event("Lần 2")
        self.assertEqual(len(self._tickets()), 2)

    def test_staff_message_alone_opens_nothing(self):
        self._event("Chào anh", direction="out")
        self.assertFalse(self._tickets())

    def test_group_chat_ignored(self):
        self._event(thread="group")
        self.assertFalse(self._tickets())

    def test_unknown_customer(self):
        self._event("Cho hỏi giá", contact={"id": "c7", "name": "Thu Hà", "phone": "0987654321"})
        ticket = self._tickets()
        self.assertFalse(ticket.partner_id)
        self.assertEqual(ticket.partner_name, "Thu Hà")
        self.assertEqual(ticket.partner_phone, "0987654321")
        # Not linked yet: link by phone, or message that phone on Zalo from a number the user may reply from.
        with patch(CLIENT + ".accounts", return_value=[{"id": "a1", "name": "Zalo Kinh doanh", "phone": "0961111111", "departments": [], "status": "connected", "canReply": True},
                                                       {"id": "a2", "name": "Zalo chỉ xem", "phone": "0972222222", "departments": [], "status": "connected", "canReply": False}]):
            data = ticket.hubz_panel()
        self.assertEqual({k: data[k] for k in ("configured", "linked", "hasPhone")}, {"configured": True, "linked": False, "hasPhone": True})
        self.assertEqual(data["phones"], [ticket.partner_phone if "partner_phone" in ticket._fields else ticket.phone])
        self.assertEqual([a["id"] for a in data["accounts"]], ["a1"], "view-only numbers cannot start a chat")
        with patch(CLIENT + ".find_contacts", return_value=[{"id": "c7", "name": "Thu Hà"}]), patch(CLIENT + ".link"):
            ticket.action_hubz_link()
        self.assertEqual(ticket.partner_id.hubz_contact_id, "c7", "customer created from the ticket and linked")

    def test_routing_by_zalo_number(self):
        Account = self.env["hubz.zalo.account"]
        Account._hubz_sync([{"id": "a1", "name": "Bán hàng", "phone": "0901"}, {"id": "a2", "name": "Bảo hành"}])
        warranty = self.env["helpdesk.team"].create({
            "name": "Bảo hành", "hubz_create_tickets": True, "sequence": 20,
            "hubz_account_ids": [(6, 0, Account.search([("hubz_id", "=", "a2")]).ids)],
        })
        self._event(conv="v1", account="a1")
        self._event(conv="v2", account="a2")
        self.assertEqual(self._tickets("v1").team_id, self.team, "team without a list takes the other numbers")
        self.assertEqual(self._tickets("v2").team_id, warranty, "team listing the number wins")

    def test_no_team_no_ticket(self):
        self.team.hubz_create_tickets = False
        self._event()
        self.assertFalse(self._tickets())

    def test_load_accounts(self):
        with patch(CLIENT + ".accounts", return_value=[{"id": "a1", "name": "Bán hàng", "phone": "0901"}]):
            self.team.action_hubz_load_accounts()
        with patch(CLIENT + ".accounts", return_value=[{"id": "a1", "name": "Sale 1", "phone": "0901"}]):
            self.team.action_hubz_load_accounts()
        acc = self.env["hubz.zalo.account"].search([("hubz_id", "=", "a1")])
        self.assertEqual(len(acc), 1)
        self.assertEqual(acc.display_name, "Sale 1 · 0901")

    def test_panel_follows_customer(self):
        ticket = self.env["helpdesk.ticket"].create({"name": "Hỏi bảo hành", "team_id": self.team.id, "partner_id": self.partner.id})
        contact = {"id": "c1", "name": "Phạm Quốc Bảo", "conversations": [{"id": "v1", "accountId": "a1", "status": "open"}]}
        with patch(CLIENT + ".contact", return_value=contact), patch(CLIENT + ".accounts", return_value=[]), \
                patch(CLIENT + ".embed_token", return_value={"url": "http://app/embed?t=x"}):
            self.assertEqual(ticket.hubz_panel()["conversationId"], "v1")

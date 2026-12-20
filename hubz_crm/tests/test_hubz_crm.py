# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
from unittest.mock import patch

from odoo.tests import TransactionCase, tagged

CLIENT = "odoo.addons.hubz_connector.models.hubz_client.HubzClient"


@tagged("post_install", "-at_install")
class TestHubzCrm(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        icp = cls.env["ir.config_parameter"].sudo()
        icp.set_param("hubz_connector.url", "http://hubz.test")
        icp.set_param("hubz_connector.api_key", "hbz_live_test")

    def test_panel_follows_customer(self):
        partner = self.env["res.partner"].create({"name": "Phạm Quốc Bảo", "phone": "0912 345 678", "hubz_contact_id": "c1"})
        lead = self.env["crm.lead"].create({"name": "Cơ hội", "partner_id": partner.id})
        contact = {"id": "c1", "name": "Phạm Quốc Bảo", "phone": "0912345678",
                   "conversations": [{"id": "v1", "accountId": "a1", "status": "open"}]}
        with patch(CLIENT + ".contact", return_value=contact), patch(CLIENT + ".accounts", return_value=[{"id": "a1", "name": "Sale 1"}]), \
                patch(CLIENT + ".embed_token", return_value={"url": "http://app/embed?t=x"}):
            data = lead.hubz_panel()
        self.assertTrue(data["linked"])
        self.assertEqual(data["conversationId"], "v1")
        self.assertEqual(data["embedUrl"], "http://app/embed?t=x")

    def test_lead_without_customer(self):
        lead = self.env["crm.lead"].create({"name": "Khách hỏi giá", "contact_name": "Nguyễn Thu Hà", "phone": "0987 654 321"})
        # Not linked yet: link by phone, or message that phone on Zalo from a number the user may reply from.
        with patch(CLIENT + ".accounts", return_value=[{"id": "a1", "name": "Zalo Kinh doanh", "phone": "0961111111", "departments": [], "status": "connected", "canReply": True},
                                                       {"id": "a2", "name": "Zalo chỉ xem", "phone": "0972222222", "departments": [], "status": "connected", "canReply": False}]):
            data = lead.hubz_panel()
        self.assertEqual({k: data[k] for k in ("configured", "linked", "hasPhone")}, {"configured": True, "linked": False, "hasPhone": True})
        self.assertEqual(data["phones"], [lead.partner_phone if "partner_phone" in lead._fields else lead.phone])
        self.assertEqual([a["id"] for a in data["accounts"]], ["a1"], "view-only numbers cannot start a chat")
        with patch(CLIENT + ".find_contacts", return_value=[{"id": "c9", "name": "Thu Hà"}]), patch(CLIENT + ".link") as link:
            lead.action_hubz_link()
        self.assertTrue(lead.partner_id, "customer created from the lead")
        self.assertEqual(lead.partner_id.hubz_contact_id, "c9")
        self.assertEqual(link.call_args.args[:2], ("c9", "res.partner"))

    def test_lead_reuses_contact_with_same_phone(self):
        partner = self.env["res.partner"].create({"name": "Thu Hà", "phone": "+84 987 654 321"})
        lead = self.env["crm.lead"].create({"name": "Khách cũ", "phone": "0987654321"})
        with patch(CLIENT + ".find_contacts", return_value=[{"id": "c9", "name": "Thu Hà"}]), patch(CLIENT + ".link"):
            lead.action_hubz_link()
        self.assertEqual(lead.partner_id, partner)

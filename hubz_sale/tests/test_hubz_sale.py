# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
import base64
from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

from odoo.addons.hubz_connector.models.hubz_client import HubzError

CLIENT = "odoo.addons.hubz_connector.models.hubz_client.HubzClient"
CONTACT = {"id": "c1", "name": "Phạm Quốc Bảo", "conversations": [{"id": "v1", "accountId": "a1", "status": "open"}]}


@tagged("post_install", "-at_install")
class TestHubzSale(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        icp = cls.env["ir.config_parameter"].sudo()
        icp.set_param("hubz_connector.url", "http://hubz.test")
        icp.set_param("hubz_connector.api_key", "hbz_live_test")
        cls.partner = cls.env["res.partner"].create({"name": "Phạm Quốc Bảo", "phone": "0912345678", "hubz_contact_id": "c1"})
        product = cls.env["product.product"].create({"name": "Bàn họp", "list_price": 1500000})
        cls.order = cls.env["sale.order"].create({
            "partner_id": cls.partner.id,
            "order_line": [(0, 0, {"product_id": product.id, "product_uom_qty": 2})],
        })

    def test_send_quotation_by_zalo(self):
        with patch(CLIENT + ".contact", return_value=CONTACT), patch(CLIENT + ".send", return_value=[]) as send:
            self.order.action_hubz_send()
        args, kw = send.call_args
        self.assertEqual(args[0], "v1", "most recent conversation of the customer")
        self.assertTrue(kw["file_name"].endswith(".pdf"))
        self.assertEqual(kw["file_mime"], "application/pdf")
        self.assertTrue(base64.b64decode(kw["file_base64"]), "rendered report (HTML instead of PDF in test mode)")
        self.assertIn(self.order.name, kw["text"])
        self.assertEqual(self.order.state, "sent", "draft quotation is marked as sent")
        note = self.order.message_ids.filtered(lambda m: "Zalo" in (m.body or ""))
        self.assertEqual(len(note), 1)
        self.assertEqual(len(note.attachment_ids), 1)

    def test_text_in_customer_language(self):
        self.env["res.lang"]._activate_lang("vi_VN")
        self.env["ir.module.module"]._load_module_terms(["hubz_sale"], ["vi_VN"])
        self.partner.lang = "vi_VN"
        with patch(CLIENT + ".contact", return_value=CONTACT), patch(CLIENT + ".send", return_value=[]) as send:
            self.order.action_hubz_send()
        self.assertTrue(send.call_args.kwargs["text"].startswith("Báo giá %s" % self.order.name), send.call_args.kwargs["text"])

    def test_send_needs_linked_customer(self):
        self.partner.hubz_contact_id = False
        with self.assertRaises(UserError):
            self.order.action_hubz_send()
        self.assertEqual(self.order.state, "draft")

    def test_send_needs_conversation(self):
        with patch(CLIENT + ".contact", return_value={**CONTACT, "conversations": []}), self.assertRaises(UserError):
            self.order.action_hubz_send()

    def test_panel(self):
        with patch(CLIENT + ".contact", return_value=CONTACT), patch(CLIENT + ".accounts", return_value=[]), \
                patch(CLIENT + ".embed_token", return_value={"url": "http://app/embed?t=x"}):
            self.assertEqual(self.order.hubz_panel()["conversationId"], "v1")

    def test_send_through_the_channel_of_the_department(self):
        """Mr. A writes to the accounting and to the sales number. Sales staff (only the sales channel on Hubz) send the
        quotation right away through it; a manager (both channels) is asked which channel to send from."""
        self.env["hubz.contact"].sudo().create({"hubz_id": "c2", "name": "Phạm Quốc Bảo", "partner_id": self.partner.id})
        convs = {"c1": {**CONTACT, "conversations": [{"id": "v1", "accountId": "a1", "status": "open", "canReply": True}]},
                 "c2": {"id": "c2", "conversations": [{"id": "v2", "accountId": "a2", "status": "open", "canReply": True}]}}
        accounts = [{"id": "a1", "name": "Zalo Kế toán", "phone": "0961111111", "status": "connected", "canReply": True, "departments": ["Kế toán"]},
                    {"id": "a2", "name": "Zalo Kinh doanh", "phone": "0972222222", "status": "connected", "canReply": True, "departments": ["Kinh doanh"]}]

        def sales_only(cid):
            if cid == "c1":
                raise HubzError("Không tìm thấy khách", 404)
            return convs[cid]
        with patch(CLIENT + ".contact", side_effect=sales_only), patch(CLIENT + ".accounts", return_value=accounts[1:]), \
                patch(CLIENT + ".send", return_value=[]) as send:
            self.order.action_hubz_send()
        self.assertEqual(send.call_args.args[0], "v2", "sales staff: their only channel, no question asked")

        with patch(CLIENT + ".contact", side_effect=lambda cid: convs[cid]), patch(CLIENT + ".accounts", return_value=accounts), \
                patch(CLIENT + ".send", return_value=[]) as send:
            action = self.order.action_hubz_send()
            send.assert_not_called()
            wizard = self.env[action["res_model"]].browse(action["res_id"])
            self.assertEqual(set(wizard.line_ids.mapped("account_name")), {"Zalo Kế toán", "Zalo Kinh doanh"})
            self.assertEqual(wizard.line_ids.filtered(lambda l: l.conversation_id == "v1").departments, "Kế toán")
            wizard.line_ids.filtered(lambda l: l.conversation_id == "v1").action_send()
        self.assertEqual(send.call_args.args[0], "v1", "manager: sent from the channel they chose")
        note = self.order.message_ids.filtered(lambda m: "Zalo Kế toán" in (m.body or ""))
        self.assertTrue(note, "the note says which channel it went through")

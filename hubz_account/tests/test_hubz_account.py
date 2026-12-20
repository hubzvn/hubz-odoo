# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
import base64
from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon

CLIENT = "odoo.addons.hubz_connector.models.hubz_client.HubzClient"
CONTACT = {"id": "c1", "name": "Phạm Quốc Bảo", "conversations": [{"id": "v1", "accountId": "a1", "status": "open"}]}


@tagged("post_install", "-at_install")
class TestHubzAccount(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        icp = cls.env["ir.config_parameter"].sudo()
        icp.set_param("hubz_connector.url", "http://hubz.test")
        icp.set_param("hubz_connector.api_key", "hbz_live_test")
        cls.partner_a.write({"phone": "0912345678", "hubz_contact_id": "c1"})
        cls.invoice = cls.init_invoice("out_invoice", partner=cls.partner_a, amounts=[1500000])

    def test_draft_invoice_not_sent(self):
        with self.assertRaises(UserError):
            self.invoice.action_hubz_send()

    def test_send_invoice_by_zalo(self):
        self.invoice.action_post()
        with patch(CLIENT + ".contact", return_value=CONTACT), patch(CLIENT + ".send", return_value=[]) as send:
            self.invoice.action_hubz_send()
        args, kw = send.call_args
        self.assertEqual(args[0], "v1")
        self.assertTrue(base64.b64decode(kw["file_base64"]), "rendered report (HTML instead of PDF in test mode)")
        self.assertIn(self.invoice.name, kw["text"])
        self.assertTrue(self.invoice.is_move_sent)

    def test_sent_pdf_not_imported_as_invoice_data(self):
        """The PDF logged in the chatter must not be decoded back into the invoice ("already contains lines")."""
        self.invoice.action_post()
        Move = type(self.invoice)
        if not hasattr(Move, "_extend_with_attachments"):
            self.skipTest("this Odoo version does not import chatter attachments")
        with patch(CLIENT + ".contact", return_value=CONTACT), patch(CLIENT + ".send", return_value=[]),                 patch.object(Move, "_extend_with_attachments", autospec=True) as extend:
            self.invoice.action_hubz_send()
        extend.assert_not_called()

    def test_vendor_bill_not_sent(self):
        bill = self.init_invoice("in_invoice", partner=self.partner_a, amounts=[100], post=True)
        with self.assertRaises(UserError):
            bill.action_hubz_send()

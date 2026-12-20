# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
from odoo import _, models
from odoo.tools.misc import format_amount


class SaleOrder(models.Model):
    _name = "sale.order"
    _inherit = ["sale.order", "hubz.mixin"]

    def _hubz_zalo_text(self):
        """Line sent with the PDF, in the language of the record's environment (the customer's)."""
        title = _("Quotation %s", self.name) if self.state in ("draft", "sent") else _("Order %s", self.name)
        return "%s · %s" % (title, format_amount(self.env, self.amount_total, self.currency_id))

    def action_hubz_send(self):
        """Send the quotation / order PDF into the customer's Zalo conversation; a draft quotation becomes Sent."""
        self.ensure_one()
        # Several Zalo channels the user may send from (e.g. a manager): ask which one; one channel: send right away.
        pick = self._hubz_pick_channel()
        if pick:
            return pick
        text = self.with_context(lang=self.partner_id.lang or self.env.lang)._hubz_zalo_text()
        self._hubz_send_report("sale.action_report_saleorder", text)
        if self.state == "draft":
            self.action_quotation_sent()
        return self._hubz_notify_sent()

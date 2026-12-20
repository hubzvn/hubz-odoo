# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
from odoo import _, models
from odoo.exceptions import UserError
from odoo.tools.misc import format_amount


class AccountMove(models.Model):
    _name = "account.move"
    _inherit = ["account.move", "hubz.mixin"]

    def _hubz_zalo_text(self):
        """Line sent with the PDF, in the language of the record's environment (the customer's)."""
        title = _("Credit note %s", self.name) if self.move_type == "out_refund" else _("Invoice %s", self.name)
        text = "%s · %s" % (title, format_amount(self.env, self.amount_total, self.currency_id))
        if self.move_type == "out_invoice" and self.invoice_date_due:
            text += " · " + _("due %s", self.invoice_date_due.strftime("%d/%m/%Y"))
        return text

    def action_hubz_send(self):
        """Send the posted customer invoice / credit note PDF into the customer's Zalo conversation."""
        self.ensure_one()
        if self.state != "posted" or self.move_type not in ("out_invoice", "out_refund"):
            raise UserError(_("Only posted customer invoices and credit notes can be sent by Zalo."))
        # Several Zalo channels the user may send from (e.g. a manager): ask which one; one channel: send right away.
        pick = self._hubz_pick_channel()
        if pick:
            return pick
        text = self.with_context(lang=self.partner_id.lang or self.env.lang)._hubz_zalo_text()
        self._hubz_send_report("account.account_invoices", text)
        self.is_move_sent = True
        return self._hubz_notify_sent()

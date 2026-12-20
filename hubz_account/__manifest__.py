# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
{
    "name": "Hubz – Send Invoices by Zalo",
    "summary": "Send posted invoices and credit notes by Zalo in one click, and chat with the customer from the invoice.",
    "description": "Adds the Hubz Zalo panel to customer invoices and credit notes, and sends the invoice PDF into the "
                   "customer's Zalo conversation. Installs itself with Hubz and Invoicing.",
    "version": "17.0.1.0.0",
    "category": "Accounting/Accounting",
    "author": "Hubz",
    "website": "https://hubz.vn",
    "support": "hotro@hubz.vn",
    "license": "LGPL-3",
    "images": ["static/description/banner.png"],
    "depends": ["hubz_connector", "account"],
    "data": ["views/account_move_views.xml"],
    "assets": {"web.assets_backend": ["hubz_account/static/src/*"]},
    "auto_install": True,
    "installable": True,
}

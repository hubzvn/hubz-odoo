# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
{
    "name": "Hubz – Send Quotations by Zalo",
    "summary": "Send the quotation PDF by Zalo in one click, and chat with the customer from the quotation or order.",
    "description": "Adds the Hubz Zalo panel to quotations and sales orders, and sends the quotation PDF into the "
                   "customer's Zalo conversation. Installs itself with Hubz and Sales.",
    "version": "19.0.1.0.0",
    "category": "Sales/Sales",
    "author": "Hubz",
    "website": "https://hubz.vn",
    "support": "hotro@hubz.vn",
    "license": "LGPL-3",
    "images": ["static/description/banner.png"],
    "depends": ["hubz_connector", "sale"],
    "data": ["views/sale_order_views.xml"],
    "assets": {"web.assets_backend": ["hubz_sale/static/src/*"]},
    "auto_install": True,
    "installable": True,
}

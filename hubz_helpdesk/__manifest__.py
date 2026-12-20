# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
{
    "name": "Hubz – Zalo Helpdesk Tickets",
    "summary": "Customers' Zalo messages open helpdesk tickets; reply on Zalo from the ticket.",
    "description": "Adds the Hubz Zalo panel to helpdesk tickets. A helpdesk team can create a ticket when a customer writes "
                   "to one of its Zalo numbers; later messages of the conversation go into that ticket until it is closed. "
                   "Installs itself with Hubz and Helpdesk (Odoo Enterprise).",
    "version": "20.0.1.0.0",
    "category": "Services/Helpdesk",
    "author": "Hubz",
    "website": "https://hubz.vn",
    "support": "hotro@hubz.vn",
    "license": "LGPL-3",
    "images": ["static/description/banner.png"],
    "depends": ["hubz_connector", "helpdesk"],
    "data": [
        "security/ir.access.csv",  # Odoo 20: ir.access thay cho ir.model.access
        "views/helpdesk_views.xml",
    ],
    "assets": {"web.assets_backend": ["hubz_helpdesk/static/src/*"]},
    "auto_install": True,
    "installable": True,
}

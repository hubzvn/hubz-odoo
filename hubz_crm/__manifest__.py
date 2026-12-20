# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
{
    "name": "Hubz – Zalo in CRM",
    "summary": "Zalo chat with the customer in the lead and opportunity chatter.",
    "description": "Adds the Hubz Zalo panel to CRM leads and opportunities. Installs itself with Hubz and CRM.",
    "version": "18.0.1.0.0",
    "category": "Sales/CRM",
    "author": "Hubz",
    "website": "https://hubz.vn",
    "support": "hotro@hubz.vn",
    "license": "LGPL-3",
    "images": ["static/description/banner.png"],
    "depends": ["hubz_connector", "crm"],
    "assets": {"web.assets_backend": ["hubz_crm/static/src/*"]},
    "auto_install": True,
    "installable": True,
}

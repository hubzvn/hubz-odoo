# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
{
    "name": "Hubz – Zalo for Odoo",
    "summary": "Your team's personal Zalo accounts in one shared inbox, inside Odoo: Zalo chat in the contact chatter, messages logged automatically.",
    "description": "Connects Odoo to Hubz, the shared Zalo inbox for companies. Free; needs a Hubz account.",
    "version": "20.0.1.3.0",
    "category": "Productivity/Discuss",
    "author": "Hubz",
    "website": "https://hubz.vn",
    "support": "hotro@hubz.vn",
    "license": "LGPL-3",
    "images": ["static/description/banner.png"],
    "depends": ["base", "mail", "contacts", "base_setup"],  # merging contacts uses base's partner merge tool
    "external_dependencies": {"python": ["requests"]},
    "data": [
        "security/hubz_security.xml",
        "security/ir.access.csv",  # Odoo 20: ir.access thay cho ir.model.access
        "data/hubz_data.xml",
        "views/res_config_settings_views.xml",
        "views/hubz_contact_views.xml",
        "views/res_partner_views.xml",
        "views/hubz_send_channel_views.xml",
        "views/hubz_menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "hubz_connector/static/src/hubz_chat/*",
            "hubz_connector/static/src/hubz_app/*",
            "hubz_connector/static/src/hubz_sync/*",
            "hubz_connector/static/src/hubz_links/*",
        ],
    },
    "post_init_hook": "_post_init",
    "application": True,
    "installable": True,
}

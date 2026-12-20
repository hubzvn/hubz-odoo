# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
from . import models
from . import controllers
from . import wizard


def _post_init(env):
    """Default settings, written only when missing: reinstalling or upgrading never overwrites a company's settings."""
    icp = env["ir.config_parameter"].sudo()
    for key, value in (("hubz_connector.url", "https://api.hubz.vn"), ("hubz_connector.log_chatter", "True"),
                       ("hubz_connector.auto_link", "True")):
        if not icp.get_param(key):
            icp.set_param(key, value)

# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
from urllib.parse import urlsplit

from odoo import _

from .hubz_client import DEFAULT_URL, HubzClient

PARAM = "hubz_connector."


def get_param(env, name, default=None):
    return env["ir.config_parameter"].sudo().get_param(PARAM + name, default)


def set_param(env, name, value):
    env["ir.config_parameter"].sudo().set_param(PARAM + name, value)


def is_configured(env):
    return bool(get_param(env, "api_key"))


def hubz_client(env, as_user=None):
    """Client for the configured Hubz account, acting as the given Hubz staff email (X-Hubz-User)."""
    return HubzClient(get_param(env, "url", DEFAULT_URL), get_param(env, "api_key"), as_user=as_user)


def base_url(env):
    return env["ir.config_parameter"].sudo().get_param("web.base.url", "").rstrip("/")


def origin(url):
    parts = urlsplit(url)
    return "%s://%s" % (parts.scheme, parts.netloc) if parts.scheme and parts.netloc else ""


def error_text(e):
    """What to show the user for a failed Hubz call. "X-Hubz-User ..." is Hubz talking to programs: say instead which
    email is missing on Hubz and who fixes it."""
    if getattr(e, "not_staff", False):
        return _("Your Hubz email (%s) is not an active staff member of the company on Hubz. Ask the business owner to "
                 "add it in Hubz › Staff, or change the Hubz email of your user in Odoo (Settings › Users › Hubz tab).",
                 e.as_user)
    return str(e)


def hubz_lang(env):
    """Language of chatter notes and records made from Hubz events (webhook and polling job run without a user
    language): the administrator's. The company's own partner usually keeps the install default (en_US), even in a
    company working in Vietnamese."""
    admin = env.ref("base.user_admin", raise_if_not_found=False)
    return (admin and admin.lang) or env.company.partner_id.lang or "en_US"

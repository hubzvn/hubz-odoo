# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
from urllib.parse import urlsplit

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

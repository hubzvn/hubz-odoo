# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
import json
import logging

from odoo import http
from odoo.http import request

from ..models.common import get_param
from ..models.hubz_client import verify_signature

_logger = logging.getLogger(__name__)


class HubzWebhook(http.Controller):
    """Hubz pushes events here in real time. Only requests signed with the shared secret are accepted."""

    @http.route("/hubz/webhook", type="http", auth="public", methods=["POST"], csrf=False, save_session=False)
    def webhook(self, **_kw):
        body = request.httprequest.get_data()
        secret = get_param(request.env, "webhook_secret")
        if not verify_signature(secret, request.httprequest.headers.get("X-Hubz-Signature"), body):
            return request.make_json_response({"error": "invalid signature"}, status=401)
        try:
            event = json.loads(body)
        except ValueError:
            return request.make_json_response({"error": "invalid JSON"}, status=400)
        request.env["hubz.event"].sudo()._process(event)
        return request.make_json_response({"ok": True})

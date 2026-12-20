# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
import logging

from odoo import _, fields, models

from .common import base_url, get_param, hubz_client, origin, set_param
from .hubz_client import DEFAULT_URL, HubzError

_logger = logging.getLogger(__name__)


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    hubz_url = fields.Char("Hubz API address", config_parameter="hubz_connector.url", default=DEFAULT_URL)
    hubz_api_key = fields.Char("Integration key", config_parameter="hubz_connector.api_key")
    hubz_log_chatter = fields.Boolean("Log Zalo messages in chatter", config_parameter="hubz_connector.log_chatter")
    hubz_log_content = fields.Boolean("Also log the message text", config_parameter="hubz_connector.log_content")
    hubz_auto_link = fields.Boolean("Link customers by phone automatically", config_parameter="hubz_connector.auto_link")
    hubz_status = fields.Char("Hubz status", compute="_compute_hubz_status")
    hubz_sync_contacts = fields.Boolean("Sync contacts with Hubz", config_parameter="hubz_connector.sync_contacts")
    hubz_contacts_status = fields.Char("Contact sync status", compute="_compute_hubz_status")

    def _compute_hubz_status(self):
        status = get_param(self.env, "status") or _("Not connected")
        contacts = self.env["hubz.contact.sync"]._status()
        for rec in self:
            rec.hubz_status = status
            rec.hubz_contacts_status = contacts

    def set_values(self):
        old_key = get_param(self.env, "api_key")
        old_url = get_param(self.env, "url")
        old_sync = get_param(self.env, "sync_contacts") == "True"
        super().set_values()
        if self.hubz_sync_contacts and (not old_sync or self.hubz_api_key != old_key or self.hubz_url != old_url):
            # Turned on, or another Hubz account: go through every Hubz customer again.
            self.env["hubz.contact.sync"]._reset_cursor()
        if self.hubz_api_key and (self.hubz_api_key != old_key or self.hubz_url != old_url or not get_param(self.env, "connected")):
            self._hubz_setup()

    def _hubz_setup(self):
        """Check the key, then register this Odoo with Hubz: webhook for real-time events and the page origin for the
        embedded chat. If Hubz cannot call this Odoo (private network, localhost) the scheduled job pulls events every
        minute instead."""
        env = self.env
        client = hubz_client(env)
        try:
            me = client.me()
        except HubzError as e:
            set_param(env, "connected", "")
            set_param(env, "status", _("Cannot connect: %s", e))
            return False
        set_param(env, "connected", "1")
        if not get_param(env, "connected_at"):
            set_param(env, "connected_at", fields.Datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
        url = base_url(env)
        try:
            if origin(url):
                client.add_embed_origins([origin(url)])
        except HubzError as e:
            _logger.warning("Hubz: cannot register embed origin %s: %s", url, e)
        mode = _("syncing every minute")
        if "events" in me.get("integration", {}).get("scopes", []):
            try:
                res = client.register_webhook(url + "/hubz/webhook", rotate_secret=not get_param(env, "webhook_secret"))
                if res.get("secret"):
                    set_param(env, "webhook_secret", res["secret"])
                mode = _("real time (webhook)")
            except HubzError as e:
                _logger.info("Hubz: webhook not registered (%s), falling back to polling", e)
                mode = _("syncing every minute (Hubz cannot reach %s)", url)
        set_param(env, "status", _("Connected to %(company)s as %(user)s · %(mode)s",
                                   company=me["company"]["name"], user=me["user"]["name"], mode=mode))
        return True

    def action_hubz_test(self):
        self.ensure_one()
        self.set_values()
        ok = self._hubz_setup()
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Hubz"),
                "message": get_param(self.env, "status"),
                "type": "success" if ok else "danger",
                "next": {"type": "ir.actions.client", "tag": "reload"},
            },
        }

    def action_hubz_sync_contacts(self):
        """Sync contacts now (also runs every 5 minutes while the option is on)."""
        self.ensure_one()
        self.set_values()
        try:
            self.env["hubz.contact.sync"]._run()
            ok = True
        except HubzError:
            ok = False
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Hubz contacts"),
                "message": self.env["hubz.contact.sync"]._status(),
                "type": "success" if ok else "danger",
                "next": {"type": "ir.actions.client", "tag": "reload"},
            },
        }

# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
"""Hubz API v1 client.

Pure Python (only ``requests``), no Odoo imports, so the same file is shared by every Odoo branch
(17.0, 18.0, 19.0, 20.0). Odoo-specific code lives in the models that use it.
API reference: https://hubz.vn/docs/api-v1 (docs/api-v1.yaml in the Hubz repository).
"""
import hashlib
import hmac
import json
import time

import requests

DEFAULT_URL = "https://api.hubz.vn"
TIMEOUT = 15


class HubzError(Exception):
    """An API call failed. ``status`` is the HTTP status (0 = could not connect)."""

    def __init__(self, message, status=0, as_user=None):
        super().__init__(message)
        self.status = status
        # Staff email the call was made as (X-Hubz-User): a 403 then usually means that email is not staff on Hubz.
        self.as_user = as_user

    @property
    def not_staff(self):
        """Hubz refused the X-Hubz-User email: not an active staff member of the company."""
        return self.status == 403 and bool(self.as_user) and "X-Hubz-User" in str(self)


class HubzClient:
    def __init__(self, base_url, api_key, as_user=None, session=None):
        self.base_url = (base_url or DEFAULT_URL).rstrip("/")
        self.api_key = api_key or ""
        self.as_user = as_user
        self.session = session or requests

    # -- low level -------------------------------------------------------------------------------
    def _request(self, method, path, params=None, body=None):
        if not self.api_key:
            raise HubzError("Hubz API key is not configured", 0)
        headers = {"Authorization": "Bearer %s" % self.api_key, "Accept": "application/json"}
        if self.as_user:
            headers["X-Hubz-User"] = self.as_user
        try:
            res = self.session.request(
                method, self.base_url + path, params=params, json=body, headers=headers, timeout=TIMEOUT,
                allow_redirects=False,
            )
        except requests.RequestException as e:
            raise HubzError("Cannot reach Hubz at %s: %s" % (self.base_url, e), 0) from e
        if res.status_code >= 400:
            try:
                msg = res.json().get("error") or res.text
            except ValueError:
                msg = res.text
            raise HubzError(msg or ("HTTP %s" % res.status_code), res.status_code, as_user=self.as_user)
        if res.status_code == 302:
            return {"location": res.headers.get("Location")}
        return res.json() if res.content else None

    # -- API v1 ----------------------------------------------------------------------------------
    def me(self):
        return self._request("GET", "/v1/me")

    def accounts(self):
        return self._request("GET", "/v1/accounts")

    def find_contacts(self, phone=None, q=None, limit=20):
        params = {"limit": limit}
        if phone:
            params["phone"] = phone
        if q:
            params["q"] = q
        return self._request("GET", "/v1/contacts", params=params)

    def contact_changes(self, after=None, after_id=None, limit=200):
        """Contacts (not Zalo groups) changed after a cursor, oldest first: {"contacts": [...], "next": {...} or None}."""
        params = {"limit": limit}
        if after:
            params.update(after=after, afterId=after_id)
        return self._request("GET", "/v1/contacts/changes", params=params)

    def update_contact(self, contact_id, **fields):
        """Change name / phone / email / note / tags (full list of label names) / ownerEmail (person in charge) of a Hubz
        customer. Only the given fields change; None clears one."""
        return self._request("PUT", "/v1/contacts/%s" % contact_id, body=fields)

    def create_contact(self, name, phone=None, email=None, note=None, **extra):
        """Add a customer on Hubz (extra: tags, ownerEmail). Same phone as an existing customer: returns that one
        ({"created": False, ...}, extra fields not applied)."""
        return self._request("POST", "/v1/contacts", body=dict({"name": name, "phone": phone, "email": email, "note": note}, **extra))

    def contact(self, contact_id):
        return self._request("GET", "/v1/contacts/%s" % contact_id)

    def avatar(self, contact_id):
        """Zalo profile picture of a Hubz customer (bytes), as Hubz stored it. HubzError 404 when there is none."""
        if not self.api_key:
            raise HubzError("Hubz API key is not configured", 0)
        headers = {"Authorization": "Bearer %s" % self.api_key}
        if self.as_user:
            headers["X-Hubz-User"] = self.as_user
        try:
            res = self.session.request("GET", "%s/v1/contacts/%s/avatar" % (self.base_url, contact_id), headers=headers,
                                       timeout=TIMEOUT, allow_redirects=False)
        except requests.RequestException as e:
            raise HubzError("Cannot reach Hubz at %s: %s" % (self.base_url, e), 0) from e
        if res.status_code >= 400 or not (res.headers.get("Content-Type") or "").startswith("image/"):
            raise HubzError("No profile picture (HTTP %s)" % res.status_code, res.status_code)
        return res.content

    def link(self, contact_id, external_type, external_id, external_url=None):
        body = {"externalType": external_type, "externalId": str(external_id)}
        if external_url:
            body["externalUrl"] = external_url
        return self._request("PUT", "/v1/contacts/%s/links" % contact_id, body=body)

    def unlink(self, contact_id, external_type, external_id):
        return self._request("DELETE", "/v1/contacts/%s/links" % contact_id,
                             params={"externalType": external_type, "externalId": str(external_id)})

    def linked(self, external_type, external_id):
        return self._request("GET", "/v1/links", params={"externalType": external_type, "externalId": str(external_id)})

    def conversation(self, conversation_id):
        return self._request("GET", "/v1/conversations/%s" % conversation_id)

    def messages(self, conversation_id, before=None):
        return self._request("GET", "/v1/conversations/%s/messages" % conversation_id,
                             params={"before": before} if before else None)

    def send(self, conversation_id, text=None, file_name=None, file_mime=None, file_base64=None):
        body = {}
        if text:
            body["text"] = text
        if file_base64:
            body["file"] = {"name": file_name, "mime": file_mime or "application/octet-stream", "base64": file_base64}
        return self._request("POST", "/v1/conversations/%s/messages" % conversation_id, body=body)

    def events(self, after=0, limit=100):
        return self._request("GET", "/v1/events", params={"after": after, "limit": limit})

    def register_webhook(self, url, rotate_secret=False):
        return self._request("PUT", "/v1/webhook", body={"url": url, "rotateSecret": bool(rotate_secret)})

    def test_webhook(self):
        return self._request("POST", "/v1/webhook/test")

    def direct(self, contact_id):
        """Open the 1-1 conversation with a Hubz customer, creating it when there is none yet (needs the "send" scope)."""
        return self._request("POST", "/v1/contacts/%s/direct" % contact_id)

    def direct_by_phone(self, account_id, phone):
        """Find a Zalo user by phone number through a company Zalo number, save them on Hubz and open the 1-1 chat."""
        return self._request("POST", "/v1/accounts/%s/direct" % account_id, body={"phone": phone})

    def embed_token(self, conversation_id=None, app=False):
        """Embed address for one conversation, or (app=True) for the whole Hubz app of the acting staff member."""
        body = {"app": True} if app else {"conversationId": conversation_id}
        return self._request("POST", "/v1/embed-token", body=body)

    def add_embed_origins(self, origins):
        return self._request("PUT", "/v1/embed-origins", body={"origins": list(origins)})


def verify_signature(secret, header, body, tolerance=300, now=None):
    """Check ``X-Hubz-Signature: t=<unix>,v1=<hex>`` = HMAC-SHA256(secret, "<t>.<body>")."""
    if not secret or not header:
        return False
    parts = dict(p.split("=", 1) for p in header.split(",") if "=" in p)
    try:
        ts = int(parts.get("t", ""))
    except ValueError:
        return False
    if abs((now or time.time()) - ts) > tolerance:
        return False
    raw = body if isinstance(body, bytes) else body.encode()
    expected = hmac.new(secret.encode(), b"%d." % ts + raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, parts.get("v1", ""))


def sign(secret, body, ts=None):
    """Build a signature header (used by tests)."""
    ts = int(ts or time.time())
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    return "t=%d,v1=%s" % (ts, hmac.new(secret.encode(), b"%d." % ts + raw, hashlib.sha256).hexdigest())


def phone_digits(phone):
    """Digits only, Vietnamese 84xxxxxxxxx → 0xxxxxxxxx (same rule as Hubz)."""
    d = "".join(c for c in (phone or "") if c.isdigit())
    if d.startswith("84") and len(d) in (11, 12):
        d = "0" + d[2:]
    return d

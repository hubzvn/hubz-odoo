# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
"""Hubz Contacts (synced from Hubz, apart from Odoo's contacts) and their links to Odoo contacts.

Example used throughout: Mr. Hằng writes to the accounting number and to the sales number of the company. Hubz has two
customers for him (one per company number, each with its own UID, same Zalo global id); Odoo has one contact.
"""
import base64
from unittest.mock import patch

from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, tagged

from ..models.hubz_client import HubzError
from .test_hubz import message_event

CLIENT = "odoo.addons.hubz_connector.models.hubz_client.HubzClient"
ACCOUNTING = {"id": "a1", "name": "Zalo Kế toán", "phone": "0961111111", "departments": ["Kế toán"], "status": "connected", "canReply": True}
SALES = {"id": "a2", "name": "Zalo Kinh doanh", "phone": "0972222222", "departments": ["Kinh doanh"], "status": "connected", "canReply": True}
NOT_FOUND = HubzError("Không tìm thấy khách hoặc khóa không có quyền xem", 404)
TINY_PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="


def hubz(cid, name, account, uid, gid=None, phone=None, **more):
    """A Hubz customer as GET /v1/contacts/changes returns it."""
    return dict({
        "id": cid, "type": "person", "name": name, "zaloName": name, "zaloAlias": None, "phone": phone, "zaloPhone": None,
        "email": None, "note": None, "kind": "customer", "tags": [], "updatedAt": "2026-11-20T04:00:00.000Z", "links": [],
        "accountId": account["id"], "account": {k: account[k] for k in ("id", "name", "phone")}, "isFriend": False,
        "zaloUid": uid, "zaloGlobalId": gid, "lastActiveAt": "2026-11-20T03:00:00.000Z", "gender": "male",
        "birthday": "1988-03-06", "birthdayText": None, "owner": None, "avatarKey": None,
    }, **more)


HANG_ACC = hubz("h-acc", "Trần Thị Hằng", ACCOUNTING, "uid-1", "GID-HANG", phone="84900000123", zaloAlias="Chị Hằng")
HANG_SALES = hubz("h-sales", "Tran Thi Hang", SALES, "uid-2", "GID-HANG")


class HubzCase(TransactionCase):
    def setUp(self):
        super().setUp()
        icp = self.env["ir.config_parameter"].sudo()
        for key, value in (("api_key", "hbz_live_test"), ("sync_contacts", "True"), ("log_chatter", "True"), ("auto_link", "False")):
            icp.set_param("hubz_connector." + key, value)
        self.Contact = self.env["hubz.contact"]
        self.Partner = self.env["res.partner"]
        self.mocks = {}
        for name, kw in (("me", {"return_value": {"integration": {"id": "i1"}}}), ("link", {}), ("unlink", {}),
                         ("accounts", {"return_value": [ACCOUNTING, SALES]})):
            p = patch(CLIENT + "." + name, **kw)
            self.mocks[name] = p.start()
            self.addCleanup(p.stop)

    def sync(self, *contacts):
        page = {"contacts": list(contacts), "next": None, "cursor": {"after": "c", "afterId": "d"}}
        with patch(CLIENT + ".contact_changes", return_value=page), \
                patch(CLIENT + ".update_contact", side_effect=lambda cid, **kw: dict(hubz(cid, kw.get("name", "x"), ACCOUNTING, "u"), **kw)) as upd:
            self.update = upd
            return self.env["hubz.contact.sync"]._run()

    def hc(self, hubz_id):
        return self.Contact.search([("hubz_id", "=", hubz_id)])

    def link(self, rec, partner):
        return rec.with_context(hubz_link_to=partner.id).action_link_to_context_partner()


@tagged("post_install", "-at_install")
class TestHubzContactSync(HubzCase):
    def test_sync_fills_hubz_contacts_only(self):
        partners = self.Partner.search_count([])
        stats = self.sync(HANG_ACC, HANG_SALES)
        self.assertEqual(self.Partner.search_count([]), partners, "the sync never creates an Odoo contact")
        self.assertEqual(stats["created"], 2)
        acc, sales = self.hc("h-acc"), self.hc("h-sales")
        self.assertEqual((acc.zalo_uid, sales.zalo_uid), ("uid-1", "uid-2"), "one Hubz Contact per company number, own UID")
        self.assertEqual(acc.zalo_global_id, sales.zalo_global_id)
        self.assertEqual(acc.phone, "0900000123", "Zalo's 84… numbers stored as 0…")
        self.assertEqual(acc.zalo_alias, "Chị Hằng")
        self.assertEqual(acc.connection_id.name, "Zalo Kế toán")
        self.assertEqual(acc.departments, "Kế toán", "department of the company number")
        self.assertEqual((acc.gender, str(acc.birthday)), ("male", "1988-03-06"))
        self.assertFalse(acc.partner_id)
        self.assertEqual(sorted(self.env["hubz.connection"].search([]).mapped("hubz_id")), ["a1", "a2"])
        find = lambda term: self.Contact.search([("search_any", "ilike", term)])
        self.assertEqual(find("hang"), acc | sales, "without accents")
        self.assertEqual(find("0900 000 123"), acc, "phone in any format")
        self.assertEqual(find("uid-2"), sales)
        self.assertEqual(self.Contact.name_search("Thi Hang")[0][0] in (acc | sales).ids, True)

    def test_linked_odoo_contact_never_changed_by_the_sync(self):
        self.sync(HANG_ACC)
        hang = self.Partner.create({"name": "Chị Hằng (khách VIP)", "phone": "0909 000 000"})
        self.link(self.hc("h-acc"), hang)
        self.sync(dict(HANG_ACC, name="Tên khác trên Hubz", phone="0911222333"))
        self.assertEqual((hang.name, hang.phone), ("Chị Hằng (khách VIP)", "0909 000 000"))
        self.assertEqual(self.hc("h-acc").name, "Tên khác trên Hubz", "the Hubz Contact follows Hubz")
        self.update.assert_not_called()

    def test_zalo_picture(self):
        with patch(CLIENT + ".avatar", return_value=base64.b64decode(TINY_PNG)) as avatar:
            self.sync(dict(HANG_ACC, avatarKey="k/1.jpg"))
            self.sync(dict(HANG_ACC, avatarKey="k/1.jpg"))
        self.assertEqual(avatar.call_count, 1, "downloaded only when Hubz says it changed")
        self.assertTrue(self.hc("h-acc").image_128)

    def test_auto_link_by_phone_only_when_on_and_unambiguous(self):
        hang = self.Partner.create({"name": "Hằng", "phone": "0900 000 123"})
        self.sync(HANG_ACC)
        self.assertFalse(self.hc("h-acc").partner_id, "setting off: nothing linked")
        self.env["ir.config_parameter"].sudo().set_param("hubz_connector.auto_link", "True")
        self.sync(HANG_ACC)
        self.assertEqual(self.hc("h-acc").partner_id, hang)
        self.assertEqual(hang.main_hubz_contact_id, self.hc("h-acc"))
        twin = hubz("h-twin", "Ai đó", SALES, "uid-9", phone="0911111111")
        self.Partner.create({"name": "A", "phone": "0911 111 111"})
        self.Partner.create({"name": "B", "phone": "+84911111111"})
        self.sync(twin)
        self.assertFalse(self.hc("h-twin").partner_id, "two Odoo contacts with that phone: the person decides")


@tagged("post_install", "-at_install")
class TestHubzLinks(HubzCase):
    def setUp(self):
        super().setUp()
        self.sync(HANG_ACC, HANG_SALES)
        self.acc, self.sales = self.hc("h-acc"), self.hc("h-sales")
        self.hang = self.Partner.create({"name": "Trần Thị Hằng"})

    def test_add_link_popup_and_main(self):
        found = self.Contact.hubz_search_for_link(self.hang.id, "tran thi hang")["results"]
        self.assertEqual({c["code"] for c in found}, {self.acc.code, self.sales.code}, "search without accents, no UID typed")
        self.assertEqual({c["state"] for c in found}, {"free"}, "both can be linked")
        self.acc.hubz_link(self.hang.id)
        self.assertEqual(self.hang.main_hubz_contact_id, self.acc, "the first Hubz Contact linked becomes main")
        self.assertEqual(self.mocks["link"].call_args.args[:3], ("h-acc", "res.partner", self.hang.id), "Hubz is told")
        self.link(self.sales, self.hang)
        self.assertEqual(self.hang.hubz_contact_ids, self.acc | self.sales, "one Odoo contact, several Hubz Contacts")
        self.assertEqual(self.hang.main_hubz_contact_id, self.acc, "main unchanged")
        self.sales.action_set_main()
        self.assertTrue(self.sales.is_main)
        self.assertEqual(self.hang.hubz_contact_id, "h-sales", "Hubz id of the main one (bridge modules)")
        self.assertEqual(self.hang.hubz_zalo_name, "Tran Thi Hang")
        self.assertIn("Zalo Kế toán (Kế toán)", self.hang.hubz_channels_label)
        other = self.Contact.sudo().create({"hubz_id": "h-other", "name": "Khác"})
        with self.assertRaises(ValidationError):
            self.hang.main_hubz_contact_id = other

    def test_one_odoo_contact_at_a_time(self):
        self.link(self.acc, self.hang)
        someone = self.Partner.create({"name": "Người khác"})
        with self.assertRaisesRegex(UserError, "Unlink it there first"):
            self.link(self.acc, someone)
        with self.assertRaises(ValidationError):
            self.link(self.sales, self.env.user.partner_id)

    def test_unlink_keeps_everything_and_asks_for_new_main(self):
        self.link(self.acc, self.hang)
        self.link(self.sales, self.hang)
        action = self.acc.action_unlink_partner()
        wizard = self.env[action["res_model"]].browse(action["res_id"])
        self.assertTrue(wizard.is_main)
        self.assertEqual(wizard.new_main_id, self.sales, "the only other Hubz Contact is proposed as the new main")
        wizard.action_confirm()
        self.assertFalse(self.acc.partner_id)
        self.assertTrue(self.acc.exists() and self.hang.exists(), "unlinking deletes nothing")
        self.assertEqual(self.hang.main_hubz_contact_id, self.sales)
        self.mocks["unlink"].assert_called_with("h-acc", "res.partner", self.hang.id)
        action = self.sales.action_unlink_partner()
        self.env[action["res_model"]].browse(action["res_id"]).action_confirm()
        self.assertFalse(self.hang.main_hubz_contact_id)

    def test_create_odoo_contact_from_hubz_contact(self):
        action = self.acc.action_create_partner()
        partner = self.Partner.browse(action["res_id"])
        self.assertEqual((partner.name, partner.phone), ("Trần Thị Hằng", "0900000123"))
        self.assertEqual(partner.main_hubz_contact_id, self.acc)

    def test_odoo_edits_go_to_the_main_hubz_contact_only_what_was_edited(self):
        self.acc.sudo().tags = "Phụ huynh, Khách mới"
        self.link(self.acc, self.hang)
        self.link(self.sales, self.hang)
        self.sync()
        self.update.assert_not_called()  # linking never overwrites the customer on Hubz
        vip = self.env["res.partner.category"].create({"name": "VIP"})
        self.hang.write({"name": "Trần Thị Hằng (VIP)", "category_id": [(4, vip.id)]})
        self.sync()
        self.update.assert_called_once()
        self.assertEqual(self.update.call_args.args[0], "h-acc", "the main Hubz Contact, not the other one")
        sent = self.update.call_args.kwargs
        self.assertEqual(set(sent), {"name", "tags"}, "only the fields edited")
        self.assertEqual(sent["tags"], ["Phụ huynh", "Khách mới", "VIP"], "labels on Hubz kept, the Odoo tag added")
        self.assertFalse(self.hang.hubz_dirty)
        self.acc.sudo().tags = "Phụ huynh, Khách mới, VIP"
        self.hang.write({"category_id": [(3, vip.id)]})
        self.sync()
        self.assertEqual(self.update.call_args.kwargs["tags"], ["Phụ huynh", "Khách mới"], "the tag removed in Odoo goes away")


@tagged("post_install", "-at_install")
class TestHubzDuplicates(HubzCase):
    def test_same_zalo_account_through_two_channels(self):
        self.sync(HANG_ACC, HANG_SALES)
        acc, sales = self.hc("h-acc"), self.hc("h-sales")
        hang = self.Partner.create({"name": "Hằng"})
        self.link(acc, hang)
        self.env.invalidate_all()  # a new request, as when the contact is opened
        self.assertEqual(hang.hubz_duplicate_count, 1)
        self.assertEqual(hang.hubz_duplicate_ids, sales)
        reason = sales.with_context(hubz_duplicate_partner=hang.id).duplicate_reason
        self.assertIn("Same Zalo account", reason)
        self.assertFalse(sales.partner_id, "never linked automatically")
        sales.with_context(hubz_duplicate_partner=hang.id).action_confirm_same()
        self.assertEqual(sales.partner_id, hang)
        hang.invalidate_recordset()
        self.assertEqual(hang.hubz_duplicate_count, 0, "same Odoo contact: no longer a duplicate")

    def test_same_phone_other_uid_can_be_dismissed(self):
        self.sync(HANG_ACC, hubz("h-x", "Người dùng chung số", SALES, "uid-x", phone="0900000123"))
        acc, other = self.hc("h-acc"), self.hc("h-x")
        self.assertIn("Same phone", other.with_context(hubz_duplicate_of=acc.id).duplicate_reason)
        other.with_context(hubz_duplicate_of=acc.id).action_mark_different()
        acc.invalidate_recordset()
        self.assertFalse(acc.duplicate_ids, "two different records: not reported again")

    def test_same_uid_same_channel_and_name_alone(self):
        self.sync(HANG_ACC, hubz("h-again", "Trần Thị Hằng", ACCOUNTING, "uid-1"),
                  hubz("h-name", "Trần Thị Hằng", SALES, "uid-77"))
        self.env.invalidate_all()
        acc = self.hc("h-acc")
        self.assertIn(self.hc("h-again"), acc.duplicate_ids)
        self.assertIn("Same UID", self.hc("h-again").with_context(hubz_duplicate_of=acc.id).duplicate_reason)
        self.assertNotIn(self.hc("h-name"), acc.duplicate_ids, "the same name alone is never a duplicate")


@tagged("post_install", "-at_install")
class TestHubzChannels(HubzCase):
    """Accounting and sales each work their own Zalo channel; managers see both. Messages go out through the
    conversation that is open, never through the main Hubz Contact by default."""

    def setUp(self):
        super().setUp()
        self.sync(HANG_ACC, HANG_SALES)
        self.hang = self.Partner.create({"name": "Trần Thị Hằng"})
        self.link(self.hc("h-acc"), self.hang)
        self.link(self.hc("h-sales"), self.hang)
        self.hubz = {
            "h-acc": [{"id": "v-acc", "accountId": "a1", "status": "open", "canReply": True,
                       "lastMessageAt": "2026-11-20T01:00:00.000Z", "lastMessagePreview": "Anh gửi hóa đơn giúp em nhé"}],
            "h-sales": [{"id": "v-sales", "accountId": "a2", "status": "open", "canReply": True,
                         "lastMessageAt": "2026-11-20T02:00:00.000Z", "lastMessagePreview": "Anh gửi báo giá cho em nhé"}],
        }

    def as_hubz_user(self, sees, view_only=()):
        accounts = [dict(a, canReply=a["id"] not in view_only) for a in (ACCOUNTING, SALES) if a["id"] in sees]
        acc_of = {"h-acc": "a1", "h-sales": "a2"}

        def contact(cid):
            if acc_of[cid] not in sees:
                raise NOT_FOUND
            return {"id": cid, "conversations": [dict(c, canReply=acc_of[cid] not in view_only) for c in self.hubz[cid]]}
        return [patch(CLIENT + ".contact", side_effect=contact), patch(CLIENT + ".accounts", return_value=accounts),
                patch(CLIENT + ".embed_token", side_effect=lambda cid: {"url": "https://app.hubz.vn/embed/v1#" + cid})]

    def panel(self, sees, conversation_id=None, view_only=(), record=None):
        patches = self.as_hubz_user(sees, view_only)
        for p in patches:
            p.start()
        try:
            return (record or self.hang).hubz_panel(conversation_id)
        finally:
            for p in patches:
                p.stop()

    def test_manager_sees_both_channels_and_opens_one(self):
        data = self.panel({"a1", "a2"})
        self.assertIsNone(data["current"], "several channels: the user opens one, no default number")
        cards = {c["accountName"]: c for c in data["conversations"]}
        self.assertEqual(set(cards), {"Zalo Kế toán", "Zalo Kinh doanh"})
        self.assertTrue(cards["Zalo Kế toán"]["isMain"], "the main one is marked, as a reference")
        self.assertEqual(cards["Zalo Kế toán"]["departments"], ["Kế toán"])
        opened = self.panel({"a1", "a2"}, "v-sales")
        self.assertEqual(opened["current"]["accountName"], "Zalo Kinh doanh", "sending from the conversation open, not the main one")
        self.assertTrue(opened["embedUrl"].endswith("v-sales"))

    def test_department_staff_see_only_their_channel(self):
        data = self.panel({"a2"})
        self.assertEqual([c["accountName"] for c in data["conversations"]], ["Zalo Kinh doanh"])
        self.assertEqual(data["current"]["id"], "v-sales", "their only channel opens right away")
        self.assertEqual(self.panel({"a2"}, "v-acc")["current"]["id"], "v-sales", "never another department's conversation")
        self.assertFalse(self.panel({"a2"}, view_only={"a2"})["current"]["usable"], "view only: not sendable")
        data = self.panel(set())
        self.assertFalse(data["visible"])
        self.assertIn("cannot see this customer", data["error"])
        self.assertEqual(self.panel({"a1"}, record=self.hc("h-acc"))["current"]["id"], "v-acc", "panel of a Hubz Contact too")

    def test_hubz_contacts_in_odoo_follow_hubz_rights(self):
        accountant = self.env["res.users"].create({
            "name": "Kế toán viên", "login": "ketoan@example.com", "email": "ketoan@example.com",
            "group_ids": [(6, 0, [self.env.ref("base.group_user").id])],
        })
        patches = self.as_hubz_user({"a1"})
        for p in patches:
            p.start()
        try:
            self.env["res.users"]._hubz_refresh_access()
        finally:
            for p in patches:
                p.stop()
        self.assertEqual(accountant.hubz_account_ids, "a1")
        self.env.invalidate_all()
        seen = self.env["hubz.contact"].with_user(accountant).search([("partner_id", "=", self.hang.id)])
        self.assertEqual(seen.mapped("connection_id.name"), ["Zalo Kế toán"], "the sales channel is hidden from accounting")
        self.assertEqual(len(self.hang.hubz_contact_ids), 2, "administrators see every channel")

    def test_message_note_in_the_right_chatter(self):
        self.env["ir.config_parameter"].sudo().set_param("hubz_connector.log_content", "True")
        Event = self.env["hubz.event"].sudo()
        Event._process(message_event(900, contact_id="h-acc", text="Anh gửi hóa đơn giúp em", created="2026-11-20T01:03:00Z"))
        note = self.hang.message_ids.filtered(lambda m: "hóa đơn" in (m.body or ""))
        self.assertIn("Zalo Kế toán · 0961 111 111", note.body, "linked: in the Odoo contact's chatter, with the channel")
        loose = hubz("h-loose", "Khách lạ", SALES, "uid-loose")
        self.sync(loose)
        Event._process(message_event(901, contact_id="h-loose", text="Cho em hỏi giá", created="2026-11-20T01:04:00Z"))
        self.assertTrue(self.hc("h-loose").message_ids.filtered(lambda m: "Cho em hỏi giá" in (m.body or "")),
                        "not linked: in the Hubz Contact's own chatter")


@tagged("post_install", "-at_install")
class TestHubzCompat(HubzCase):
    def test_hubz_id_on_contact_links_it(self):
        """Older data and bridge modules set the Hubz id on the contact: it becomes its main Hubz Contact."""
        p = self.Partner.create({"name": "Bảo", "hubz_contact_id": "c1"})
        self.assertEqual(p.main_hubz_contact_id.hubz_id, "c1")
        self.assertEqual(p.hubz_contact_ids.hubz_id, "c1")
        p.hubz_contact_id = False
        self.assertFalse(p.hubz_contact_ids)
        self.assertTrue(self.hc("c1"), "the Hubz Contact stays")


@tagged("post_install", "-at_install")
class TestHubzLinkScreens(HubzCase):
    """The "Hubz links" tab and its popups: one Odoo contact, many Hubz Contacts, at most one main."""

    def setUp(self):
        super().setUp()
        self.sync(HANG_ACC, HANG_SALES, hubz("h-third", "Trần Thị Hằng", SALES, "uid-3", "GID-OTHER"))
        self.acc, self.sales, self.third = self.hc("h-acc"), self.hc("h-sales"), self.hc("h-third")
        self.hang = self.Partner.create({"name": "Trần Thị Hằng"})

    def test_three_records_one_contact_one_main(self):
        (self.acc | self.sales | self.third).hubz_link(self.hang.id)
        self.assertEqual(self.hang.hubz_contact_ids, self.acc | self.sales | self.third, "all three point to the contact")
        self.assertEqual(self.hang.main_hubz_contact_id, self.acc)
        self.third.hubz_link(self.hang.id, make_main=True)
        self.assertEqual(self.hang.main_hubz_contact_id, self.third, "the new main one…")
        self.assertEqual((self.acc | self.sales | self.third).mapped("main_state"), ["no", "no", "yes"], "…and the old one is no longer main")
        data = self.hang.hubz_links_data()
        self.assertEqual(data["count"], 3)
        self.assertEqual(data["links"][0]["code"], self.third.code, "main first")
        self.assertEqual(sum(1 for c in data["links"] if c["isMain"]), 1, "never two main ones")
        self.assertEqual(data["links"][1]["departments"] + data["links"][2]["departments"], ["Kế toán", "Kinh doanh"] if data["links"][1]["channel"] == "Zalo Kế toán" else ["Kinh doanh", "Kế toán"])

    def test_change_contact_and_unlink_from_the_menu(self):
        (self.acc | self.sales).hubz_link(self.hang.id)
        other = self.Partner.create({"name": "Trần Thị Hằng (trùng)"})
        self.sales.hubz_link(other.id)
        self.assertEqual(self.sales.partner_id, other, "Change Odoo contact moves the link")
        self.assertEqual(self.hang.hubz_contact_ids, self.acc)
        self.assertTrue(any("Moved from" in e["summary"] for e in self.sales.hubz_history()["events"]))
        self.acc.hubz_unlink()
        self.assertFalse(self.hang.main_hubz_contact_id or self.hang.hubz_contact_ids)
        self.assertTrue(self.acc.exists(), "the Hubz Contact stays")

    def test_unlink_main_with_new_main(self):
        (self.acc | self.sales | self.third).hubz_link(self.hang.id)
        self.acc.hubz_unlink(new_main_id=self.third.id)
        self.assertEqual(self.hang.main_hubz_contact_id, self.third)
        with self.assertRaises(UserError):
            self.third.hubz_unlink(new_main_id=self.acc.id)  # not linked to this contact any more

    def test_duplicates_in_the_tab_and_decisions(self):
        self.acc.hubz_link(self.hang.id)
        self.env.invalidate_all()
        data = self.hang.hubz_links_data()
        self.assertEqual([(c["linked"]["code"], c["other"]["code"]) for c in data["checks"]], [(self.acc.code, self.sales.code)],
                         "same Zalo account through another channel: shown above the list")
        self.sales.hubz_confirm_same(self.acc.id)
        self.assertEqual(self.sales.partner_id, self.hang)
        self.env.invalidate_all()
        self.assertFalse(self.hang.hubz_links_data()["checks"])

    def test_sync_history(self):
        self.acc.hubz_link(self.hang.id)
        self.sync(dict(HANG_ACC, phone="0911222333"))
        events = self.acc.hubz_history()["events"]
        kinds = [e["kind"] for e in events]
        self.assertEqual(kinds[0], "sync")
        self.assertIn("0911222333", events[0]["details"], "which field changed, old → new")
        self.assertIn("link", kinds)
        self.assertIn("main", kinds)
        self.assertEqual(kinds[-1], "sync", "first: copied from Hubz")


@tagged("post_install", "-at_install")
class TestHubzQuickMessage(TestHubzChannels):
    """Odoo contact = quick messaging (pick a channel, last messages, send); Hubz Contact = the whole conversation."""

    def quick(self, sees, method, *args, **kw):
        patches = self.as_hubz_user(sees) + [
            patch(CLIENT + ".messages", return_value=[
                {"id": "m2", "direction": "out", "text": "Dạ em gửi anh ngay", "createdAt": "2026-11-20T01:05:00Z", "sentBy": {"name": "Thu Hà"}},
                {"id": "m1", "direction": "in", "text": "Anh gửi hóa đơn giúp em", "createdAt": "2026-11-20T01:00:00Z"}]),
            patch(CLIENT + ".send", return_value={"id": "m3"})]
        mocks = [p.start() for p in patches]
        try:
            return getattr(self.hang, method)(*args, **kw), mocks[-1]
        finally:
            for p in patches:
                p.stop()

    def test_manager_picks_a_channel_then_sends(self):
        data, _send = self.quick({"a1", "a2"}, "hubz_quick_data")
        self.assertEqual(len(data["channels"]), 2)
        self.assertIsNone(data["current"], "several channels: no default number, the user picks one")
        data, _send = self.quick({"a1", "a2"}, "hubz_quick_data", "v-acc")
        self.assertEqual(data["current"]["accountName"], "Zalo Kế toán")
        self.assertEqual([m["text"] for m in data["messages"]], ["Anh gửi hóa đơn giúp em", "Dạ em gửi anh ngay"], "oldest first")
        self.assertTrue(data["messages"][1]["out"])
        _data, send = self.quick({"a1", "a2"}, "hubz_quick_send", "v-acc", "  Dạ anh  ")
        send.assert_called_once_with("v-acc", text="Dạ anh")

    def test_department_staff_send_only_through_their_channel(self):
        data, _send = self.quick({"a2"}, "hubz_quick_data")
        self.assertEqual(data["current"]["id"], "v-sales", "their only channel is chosen")
        with self.assertRaisesRegex(UserError, "not one of this customer's"):
            self.quick({"a2"}, "hubz_quick_send", "v-acc", "Chào anh")
        with self.assertRaisesRegex(UserError, "view only"):
            patches = self.as_hubz_user({"a2"}, view_only={"a2"}) + [patch(CLIENT + ".send")]
            for p in patches:
                p.start()
            try:
                self.hang.hubz_quick_send("v-sales", "Chào anh")
            finally:
                for p in patches:
                    p.stop()
        with self.assertRaises(UserError):
            self.quick({"a2"}, "hubz_quick_send", "v-sales", "   ")


@tagged("post_install", "-at_install")
class TestHubzSort(HubzCase):
    def test_vietnamese_alphabetical_order(self):
        names = ["Đức", "Zalo", "Ánh", "Anh", "Đàm", "Dũng", "Ơn", "Ôn", "Bích", "Ưng", "Út"]
        self.sync(*[hubz("s%d" % i, n, ACCOUNTING, "su%d" % i) for i, n in enumerate(names)])
        found = self.Contact.search([("hubz_id", "in", ["s%d" % i for i in range(len(names))])]).mapped("name")
        self.assertEqual(found, ["Anh", "Ánh", "Bích", "Dũng", "Đàm", "Đức", "Ôn", "Ơn", "Út", "Ưng", "Zalo"])

    def test_column_sort_follows_the_vietnamese_alphabet(self):
        names = ["Đức", "Ánh", "Dũng", "Zalo"]
        self.sync(*[hubz("c%d" % i, n, ACCOUNTING, "cu%d" % i) for i, n in enumerate(names)])
        recs = self.Contact.search([("hubz_id", "in", ["c0", "c1", "c2", "c3"])], order="name desc")
        self.assertEqual(recs.mapped("name"), ["Zalo", "Đức", "Dũng", "Ánh"], "the list header (order=name) too")

    def test_odoo_contacts_sorted_in_vietnamese_too(self):
        names = ["Bùi Hiền", "Bảo An", "Đức", "Zalo", "Ánh", "Ân"]
        partners = self.Partner.create([{"name": "Sort %s" % n} for n in names])
        self.assertEqual(self.Partner.search([("id", "in", partners.ids)]).mapped("name"),
                         ["Sort Ánh", "Sort Ân", "Sort Bảo An", "Sort Bùi Hiền", "Sort Đức", "Sort Zalo"])
        self.assertEqual(self.Partner.search([("id", "in", partners.ids)], order="name desc")[0].name, "Sort Zalo")


@tagged("post_install", "-at_install")
class TestHubzStartChat(HubzCase):
    """Zalo panel: message a customer with no conversation yet ("Start chatting"), or a phone number not on Hubz yet."""

    def setUp(self):
        super().setUp()
        self.sync(HANG_ACC, HANG_SALES)
        self.hang = self.Partner.create({"name": "Hằng", "phone": "0900 000 123"})
        self.link(self.hc("h-acc"), self.hang)
        self.link(self.hc("h-sales"), self.hang)

    def panel(self, convs_by_contact, conversation_id=None):
        detail = lambda cid: dict(hubz(cid, "x", ACCOUNTING, "u"), conversations=convs_by_contact.get(cid, []))
        with patch(CLIENT + ".contact", side_effect=detail), patch(CLIENT + ".embed_token", return_value={"url": "https://hubz/embed"}):
            return self.hang.hubz_panel(conversation_id)

    def test_no_conversation_offers_each_channel(self):
        data = self.panel({})
        self.assertEqual(data["conversations"], [])
        self.assertFalse(data["current"])
        self.assertEqual(sorted(s["contactId"] for s in data["startable"]), ["h-acc", "h-sales"])
        self.assertTrue(all(s["canReply"] and s["accountStatus"] == "connected" for s in data["startable"]))

    def test_start_chat_opens_the_new_conversation(self):
        with patch(CLIENT + ".direct", return_value={"conversationId": "v-new", "created": True}) as direct:
            res = self.hang.hubz_start_chat("h-sales")
        direct.assert_called_once_with("h-sales")
        self.assertEqual(res, {"conversationId": "v-new", "created": True})
        conv = {"id": "v-new", "accountId": "a2", "status": "open", "canReply": True, "lastMessageAt": None}
        data = self.panel({"h-sales": [conv]}, "v-new")
        self.assertEqual(data["current"]["id"], "v-new", "the chat opens right away")
        self.assertEqual(data["embedUrl"], "https://hubz/embed")
        self.assertEqual([s["contactId"] for s in data["startable"]], ["h-acc"], "the other channel can still be started")

    def test_single_conversation_opens_only_when_nothing_else_to_start(self):
        conv = {"id": "v1", "accountId": "a1", "status": "open", "canReply": True, "lastMessageAt": None}
        self.assertFalse(self.panel({"h-acc": [conv]})["current"], "a second channel to start: show the cards")
        self.hc("h-sales").partner_id = False
        self.assertEqual(self.panel({"h-acc": [conv]})["current"]["id"], "v1")

    def test_start_chat_only_for_hubz_contacts_of_the_record(self):
        with patch(CLIENT + ".direct") as direct, self.assertRaises(UserError):
            self.hang.hubz_start_chat("h-of-someone-else")
        direct.assert_not_called()

    def test_hubz_refusal_is_shown(self):
        with patch(CLIENT + ".direct", side_effect=HubzError("Bạn chưa có quyền trả lời với số Zalo này", 403)),                 self.assertRaisesRegex(UserError, "quyền trả lời"):
            self.hang.hubz_start_chat("h-acc")

    def test_message_a_phone_number_not_on_hubz_yet(self):
        ha = self.Partner.create({"name": "Thu Hà", "phone": "0900 000 456"})
        data = ha.hubz_panel()
        self.assertEqual((data["linked"], data["phones"]), (False, ["0900 000 456"]))
        self.assertEqual([a["id"] for a in data["accounts"]], ["a1", "a2"])
        found = hubz("h-new", "Thu Hà Zalo", SALES, "uid-9", phone=None, zaloPhone="0900000456")
        with patch(CLIENT + ".direct_by_phone", return_value={"contactId": "h-new", "conversationId": "v9", "created": True}) as by_phone,                 patch(CLIENT + ".contact", return_value=found):
            res = ha.hubz_start_chat_phone("a2", "0900 000 456")
        by_phone.assert_called_once_with("a2", "0900 000 456")
        self.assertEqual(res["conversationId"], "v9")
        self.assertEqual(self.hc("h-new").partner_id, ha, "the new Zalo customer is linked to this contact")

    def test_message_by_phone_only_with_the_contact_phone(self):
        ha = self.Partner.create({"name": "Thu Hà", "phone": "0900 000 456"})
        with patch(CLIENT + ".direct_by_phone") as by_phone, self.assertRaises(UserError):
            ha.hubz_start_chat_phone("a2", "0999 999 999")
        by_phone.assert_not_called()


@tagged("post_install", "-at_install")
class TestHubzSamePerson(HubzCase):
    """One Zalo account seen through two company numbers is one person: one Odoo contact, one main Hubz Contact."""

    def test_create_odoo_contact_reuses_the_same_zalo_account(self):
        self.sync(HANG_ACC, HANG_SALES)
        acc, sales = self.hc("h-acc"), self.hc("h-sales")
        acc.action_create_partner()
        partners = self.Partner.search_count([])
        sales.action_create_partner()
        self.assertEqual(self.Partner.search_count([]), partners, "no second Odoo contact for the same Zalo account")
        self.assertEqual(sales.partner_id, acc.partner_id)
        self.assertEqual((acc.main_state, sales.main_state), ("yes", "no"), "one main Hubz Contact")

    def test_main_state_says_only_one_when_alone(self):
        self.sync(HANG_ACC, HANG_SALES)
        acc = self.hc("h-acc")
        self.assertEqual(acc.main_state, "none")
        hang = self.Partner.create({"name": "Hằng"})
        self.link(acc, hang)
        self.assertEqual(acc.main_state, "only", "a single Hubz Contact is not shown as 'main' among others")

    def test_split_person_is_flagged_in_the_list(self):
        self.sync(HANG_ACC, HANG_SALES)
        self.link(self.hc("h-acc"), self.Partner.create({"name": "Tran Thi Hang"}))
        self.link(self.hc("h-sales"), self.Partner.create({"name": "Trần Thị Hằng"}))
        self.assertTrue(self.hc("h-acc").duplicate_label, "same Zalo account on two Odoo contacts: to check")
        self.hc("h-sales").partner_id = self.hc("h-acc").partner_id
        self.env.invalidate_all()  # computed on the fly: a new page load recomputes it
        self.assertFalse(self.hc("h-acc").duplicate_label, "linked to the same Odoo contact: nothing to check")

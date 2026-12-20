# -*- coding: utf-8 -*-
# Copyright (c) 2026 BMS Technology
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0)
"""Small helpers shared by the Hubz models."""
import unicodedata
from datetime import datetime

from .hubz_client import phone_digits


def hubz_time(value):
    """Hubz ISO time ("2026-11-18T04:38:49.801Z") as a naive UTC datetime, like Odoo stores them."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def plain_name(name):
    """Name without accents, case or extra spaces: "Trần  Thị Hằng" and "Tran Thi Hang" compare equal."""
    text = (name or "").replace("đ", "d").replace("Đ", "D")
    text = "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")
    return " ".join(text.lower().split())


def pretty_phone(phone):
    """0900000789 → 0900 000 789 (Zalo's 84… numbers shown as 0…)."""
    digits = phone_digits(phone) if phone else ""
    if len(digits) == 10:
        return "%s %s %s" % (digits[:4], digits[4:7], digits[7:])
    return digits or (phone or "")


# Vietnamese alphabetical order: a ă â b c d đ e ê g h i k l m n o ô ơ p q r s t u ư v x y (f j w z kept for foreign names).
_VN_ALPHABET = "aăâbcdđeêfghijklmnoôơpqrstuưvwxyz"
_VN_RANK = {c: i for i, c in enumerate(_VN_ALPHABET)}
_KEEP_MARKS = {"̆", "̂", "̛"}  # breve, circumflex, horn: letters of their own (ă â ê ô ơ ư); tones are not


def vn_sort_key(text):
    """Key that sorts names in Vietnamese alphabetical order whatever the database collation: "Ánh" with "Anh" under A,
    "Đạt" after every D, "Ơn" after "Ôn". Tones only break ties. Leading brackets / punctuation are ignored."""
    letters, tones = [], []
    for ch in (text or "").strip().lower():
        base = unicodedata.normalize("NFD", ch)
        kept = unicodedata.normalize("NFC", base[0] + "".join(m for m in base[1:] if m in _KEEP_MARKS))
        tone = "".join(m for m in base[1:] if m not in _KEEP_MARKS)
        if kept in _VN_RANK:
            # Characters above U+00FF are 2-byte UTF-8, after digits and spaces, in the same order as _VN_ALPHABET.
            letters.append(chr(0x100 + _VN_RANK[kept]))
            tones.append(str(" ̣̀́̃̉".find(tone[:1]) if tone else 0))
        elif kept.isdigit() or kept == " ":
            letters.append(kept)
        elif letters and kept.isalpha():
            letters.append(chr(0x200) + kept)
    return ("".join(letters).strip() + "|" + "".join(tones))[:200]

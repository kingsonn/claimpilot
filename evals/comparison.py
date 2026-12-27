"""Shared comparison for cached and HTTP field evaluations."""
import re
import unicodedata
from decimal import Decimal


def normal(value):
    if value is None or (isinstance(value, str) and not value.strip()):
        return ("missing", None)
    text = unicodedata.normalize("NFKC", str(value)).casefold().strip()
    number = re.fullmatch(r"(?:₹|inr|rs\.?)?\s*([+-]?(?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3})(?:\.\d+)?)", text)
    if number:
        return ("number", Decimal(number[1].replace(",", "")))
    letters = "".join(c for c in text if unicodedata.category(c)[0] in "LMN")
    return ("text", letters) if letters else None


def same(a, b):
    left = normal(a)
    return left is not None and left == normal(b)

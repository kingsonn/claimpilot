"""Combines page records into one claim: fields with their source page, bill lines, and what other documents say."""
import hashlib
import re
from collections import Counter
from datetime import timedelta
from itertools import combinations

from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein

from . import guard
from .pages import labelled_amount, locate, row_amount
from .rules import parse_date

FIELDS = {  # field -> (page keys to read, document types in order of trust)
    "patient_name": (("patient_name",), ("bill", "discharge", "id", "prescription", "lab")),
    "age": (("age",), ("discharge", "bill", "prescription", "lab")),
    "policy_number": (("policy_number",), ("bill", "id", "discharge")),
    "hospital": (("hospital",), ("bill", "discharge", "prescription")),
    "admission_date": (("admission_date",), ("discharge", "bill")),
    "discharge_date": (("discharge_date",), ("discharge", "bill")),
    "diagnosis": (("diagnosis",), ("discharge", "bill", "prescription")),
    "procedure": (("procedure",), ("discharge", "bill")),
    "bill_number": (("bill_number",), ("bill",)),
}


def clean(field: str, value):
    if isinstance(value, str):
        value = value.strip()
        if field == "diagnosis":
            value = re.sub(r"\s*\(?\b[A-TV-Z]\d{2}(?:\.\d+)?\)?\s*$", "", value).strip()
        if field in ("admission_date", "discharge_date"):
            return value if parse_date(value) else None
    return value or None


def bill_key(number) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(number or "").upper())


def fingerprint(bill: dict) -> str | None:
    """Same hospital, dates and line amounts, so a re-numbered copy of a bill is still caught."""
    few = len(bill["lines"]) < 4
    if not bill["lines"] or few and not bill["patient_name"]:
        return None
    amounts = ",".join(f"{x['amount']:.2f}" for x in sorted(bill["lines"], key=lambda x: (x["description"], x["amount"])))
    raw = f"{re.sub(r'[^a-z]', '', (bill['hospital'] or '').lower())}|{bill['admission_date']}|{amounts}" + (f"|{re.sub(r'[^a-z]', '', bill['patient_name'].lower())}" if few else "")  # small package bills repeat between patients
    return hashlib.sha256(raw.encode()).hexdigest()


def same_bill(a: dict, b: dict) -> bool:
    """A candidate only: same number or same fingerprint. duplicate_evidence decides whether it is really the same bill."""
    return bool((a["bill_key"] and a["bill_key"] == b["bill_key"]) or (a["fingerprint"] and a["fingerprint"] == b["fingerprint"]))


def _letters(s) -> str:
    return re.sub(r"[^a-z]", "", str(s or "").lower())


def index_row(bill: dict) -> dict:
    """What is kept about each bill so a later claim can be compared with it."""
    total = bill["printed_total"] if bill["printed_total"] is not None else bill["line_sum"]
    return {k: bill[k] for k in ("bill_number", "bill_key", "fingerprint", "hospital")} | {"patient": bill.get("patient_name"), "admission_date": bill.get("admission_date"), "total": total}


def duplicate_evidence(bill: dict, row: dict) -> tuple[bool, list[str]]:
    """Same number alone is not enough: hospitals reuse numbering like INV-001, and package bills repeat between patients.
    A value missing on either side (older records, unread fields) is not counted against the match."""
    from .fraud import same_name
    def same(a, b, test):
        return None if a in (None, "") or b in (None, "") else test(a, b)
    hospital = same(bill.get("hospital"), row.get("hospital"), lambda a, b: fuzz.token_set_ratio(_letters(a), _letters(b)) >= 90 or _letters(a) == _letters(b))
    patient = same(bill.get("patient_name"), row.get("patient"), same_name)
    admitted = same(bill.get("admission_date"), row.get("admission_date"), lambda a, b: a == b)
    mine = bill["printed_total"] if bill["printed_total"] is not None else bill["line_sum"]
    total = same(mine, row.get("total"), lambda a, b: abs(float(a) - float(b)) <= 1)
    number = bool(bill["bill_key"]) and bill["bill_key"] == row.get("bill_key")
    printed = bool(bill["fingerprint"]) and bill["fingerprint"] == row.get("fingerprint")
    seen = {"bill number": number, "same lines and amounts": printed, "hospital": hospital, "patient": patient, "admission date": admitted, "total": total}
    why = [k for k, v in seen.items() if v]
    if patient is False or (hospital is False and not printed):
        return False, why
    if printed:
        return True, why
    backing = (patient, admitted, total)
    if not number or (admitted is False and total is False):
        return False, why
    return any(v is True for v in backing) or all(v is None for v in backing), why


def _line_sig(d: dict) -> tuple:
    return tuple(sorted((re.sub(r"\W", "", x["description"].lower()), round(x["amount"], 2)) for x in d["line_items"]))


def _bills(pages: list[dict]) -> tuple[list[dict], list[int]]:
    """Groups bill pages by bill number. A page repeated inside the same claim is counted once."""
    groups, repeated, seen = {}, [], set()
    for p in pages:
        d = p["data"]
        if d["doc_type"] != "bill" or not (d["line_items"] or d["printed_total"]):
            continue
        sig = (bill_key(d["bill_number"]), _line_sig(d), d["printed_total"])
        if sig in seen:
            repeated.append(p["index"])
            continue
        seen.add(sig)
        groups.setdefault(sig[0] or "NONE", []).append(p)
    return _join(list(groups.values())), repeated


def _off_by(group: list[dict]) -> float | None:
    """How far the largest printed total is from the items on these pages."""
    totals = [p["data"]["printed_total"] for p in group if p["data"]["printed_total"] is not None]
    return abs(max(totals) - sum(x["amount"] for p in group for x in p["data"]["line_items"])) if totals else None


def _join(groups: list[list[dict]]) -> list[list[dict]]:
    """A page whose bill number is missing or misread still belongs to a bill when together, and only together, they add up."""
    for a, b in combinations(groups, 2):
        numbers = [next((bill_key(p["data"]["bill_number"]) for p in g if p["data"]["bill_number"]), "") for g in (a, b)]
        if all(numbers) and Levenshtein.distance(*numbers) > 1:
            continue
        alone = [_off_by(a), _off_by(b)]
        if (None in alone or max(alone) > 1) and (together := _off_by(a + b)) is not None and together <= 1:
            return _join([g for g in groups if g is not a and g is not b] + [sorted(a + b, key=lambda p: p["index"])])
    return groups


def _bill(group: list[dict]) -> dict:
    lines = []
    for p in group:
        d = p["data"]
        tricked = guard.page_attack(p) is not None
        for x in d["line_items"]:
            # A page that tries to steer the AI may add charges, so only rows the second reader also finds are counted.
            if tricked and row_amount(p["words"], x["description"], x["amount"]) != x["amount"]:
                continue
            cat = x["category"]
            if cat == "room" and re.search(r"\bicu\b|intensive", f"{d['room_type'] or ''}", re.I):
                cat = "icu"
            lines.append({"description": x["description"], "amount": x["amount"], "category": cat, "page_id": p["id"],
                          "room_rate": d["room_rate_per_day"], "room_days": d["room_days"],
                          "second_reading": row_amount(p["words"], x["description"], x["amount"]), "words": p["words"]})
    totals = [p for p in group if p["data"]["printed_total"] is not None]
    # Pages arrive in any order and may carry a page total, so the bill's total is the one that fits, else the largest.
    printed = sum(x["amount"] for x in lines)
    last = next((p for p in totals if abs(p["data"]["printed_total"] - printed) <= 1), max(totals, key=lambda p: p["data"]["printed_total"])) if totals else group[-1]
    d = last["data"]
    # When the AI's rows do not add up but the positional reading does, the positional reading is right.
    second = [x["amount"] if x["second_reading"] is None else x["second_reading"] for x in lines]
    if d["printed_total"] is not None and abs(sum(x["amount"] for x in lines) - d["printed_total"]) > 1 and abs(sum(second) - d["printed_total"]) <= 1:
        for x, amount in zip(lines, second):
            x["amount"] = amount
    # One wrong digit in the second reading does not outweigh a bill that adds up to the rupee. Swapped rows also add up, so those still count as a doubt.
    adds_up = d["printed_total"] is not None and abs(sum(x["amount"] for x in lines) - d["printed_total"]) <= 1
    amounts = Counter(x["amount"] for x in lines)
    for x in lines:
        if adds_up and x["second_reading"] not in (None, x["amount"]) and not amounts[x["second_reading"]]:
            x["second_reading"] = x["amount"]
        x.update(box=locate(x["words"], x["amount"], x["description"]), verified=x["second_reading"] == x["amount"])
        del x["words"]
    first = {k: next((p["data"][k] for p in group if p["data"][k]), None) for k in ("bill_number", "bill_date", "hospital", "admission_date", "patient_name")}
    bill = {**first, "bill_key": bill_key(first["bill_number"]), "lines": lines, "printed_total": d["printed_total"],
            "line_sum": round(sum(x["amount"] for x in lines), 2), "page_id": last["id"], "pages": [p["index"] for p in group],
            "total_box": locate(last["words"], d["printed_total"], "total") if d["printed_total"] is not None else None}
    return {**bill, "fingerprint": fingerprint(bill), "adjusted": _adjusted(bill, [w for p in group for w in p["words"] or []] if len(group) == 1 else last["words"] or [])}


ADJUSTMENTS = {"discount": (r"\b(discount|concession|rebate)\b", -1), "advance": (r"\b(advance|deposit|already paid|amount received)\b", -1), "tax": (r"\b(c?gst|sgst|igst|total tax)\b", 1)}


def _adjusted(bill: dict, words: list[dict]) -> dict:
    """Discount, advance or tax rows that explain, to the rupee, why the final figure is not the sum of the items."""
    if bill["printed_total"] is None or not bill["lines"]:
        return {}
    found = {k: v for k, (rx, _) in ADJUSTMENTS.items() if (v := labelled_amount(words, rx))}
    gap = bill["printed_total"] - bill["line_sum"]
    for size in range(1, len(found) + 1):
        for some in combinations(found, size):
            if abs(gap) > 1 and abs(sum(found[k] * ADJUSTMENTS[k][1] for k in some) - gap) <= 1:
                return {k: found[k] for k in some}
    return {"discount": found["discount"]} if "discount" in found and abs(gap) <= 1 else {}


def reread_helps(pages: list[dict], n: int, before: dict) -> bool:
    """Page n now holds a new reading. Keep it only if fewer rupees are left unexplained than with the old one."""
    def gap():
        return sum(abs(b["printed_total"] - b["line_sum"]) for b in assemble(pages)["bills"] if total_is_off(b))
    new, data = gap(), pages[n]["data"]
    pages[n]["data"] = before
    old = gap()
    pages[n]["data"] = data
    return new < old


def doubtful(record: dict) -> list[str]:
    """Items an officer must check: two readings disagree, or nothing on the whole bill could be confirmed. An AI can invent a bill that adds up."""
    return [x["description"] for b in record["bills"] for x in b["lines"]
            if not x["verified"] and (x["second_reading"] is not None or not any(y["verified"] for y in b["lines"]))]


def dates_of(page: dict) -> tuple:
    return tuple(parse_date(page["data"][k]) for k in ("admission_date", "discharge_date"))


def odd_dates(pages: list[dict]) -> list[tuple[dict, set]]:
    """Pages whose stay dates match no other document, each with the dates the others show."""
    dated = [p for p in pages if p["data"]["doc_type"] in ("bill", "discharge") and all(dates_of(p)) and p["data"].get("source") != "backup"]
    if len({dates_of(p) for p in dated}) < 2:
        return []
    out = [(p, {dates_of(o) for o in dated if o is not p and dates_of(o)[0] <= dates_of(o)[1]}) for p in dated]
    return [(p, others) for p, others in out if dates_of(p) not in others]


def total_is_off(bill: dict) -> bool:
    return bill["printed_total"] is not None and abs(bill["printed_total"] - bill["line_sum"]) > 1 and not bill["adjusted"]


def assemble(pages: list[dict]) -> dict:
    """pages: [{id, index, data, words}]"""
    fields = {}
    for name, (keys, order) in FIELDS.items():
        found = []
        for doc in order:
            for p in pages:
                if p["data"]["doc_type"] != doc:
                    continue
                v = next((clean(name, p["data"][k]) for k in keys if clean(name, p["data"][k])), None)
                if v is not None:
                    found.append((v, p))
        if not found:
            fields[name] = {"value": None, "page_id": None, "box": None, "confidence": 0, "agree": 0, "of": 0}
            continue
        votes = Counter(str(v).lower() for v, _ in found)
        best = max(votes.values())
        value, page = next((v, p) for v, p in found if votes[str(v).lower()] == best)
        fields[name] = {"value": value, "page_id": page["id"], "box": locate(page["words"], value), "confidence": page["data"]["confidence"],
                        "agree": best, "of": len(found)}
    groups, repeated = _bills(pages)
    bills = [_bill(g) for g in groups]
    lines = [x for b in bills for x in b["lines"]]
    total = round(sum(b["line_sum"] or b["printed_total"] or 0 for b in bills), 2)
    fields["total_billed"] = {"value": total or None, "page_id": bills[0]["page_id"] if bills else None, "box": bills[0]["total_box"] if bills else None,
                              "confidence": 1 if bills and all(b["printed_total"] == b["line_sum"] or b["adjusted"] for b in bills) else 0.5, "agree": 1, "of": 1}
    discharge_text = " ".join(f"{p['data']['full_text']} {p['data']['english_translation'] or ''} {p['data']['day_care_phrase'] or ''}"
                              for p in pages if p["data"]["doc_type"] == "discharge")
    adm, dis = parse_date(fields["admission_date"]["value"]), parse_date(fields["discharge_date"]["value"])
    days = next((x["room_days"] for x in lines if x["room_days"]), None)
    if adm and dis and dis < adm and days:
        fields["discharge_date"].update(inferred=(adm + timedelta(days=int(days))).isoformat(), printed=dis.isoformat())
    return {"fields": fields, "bills": bills, "lines": lines, "repeated_pages": repeated, "discharge_text": discharge_text,
            "is_accident": any(p["data"]["is_accident"] for p in pages)}


def facts(record: dict, network, interpretation: dict | None = None) -> dict:
    f = record["fields"]
    # With an impossible discharge date the stay length comes from the billed room days, never from the bad date.
    discharge = f["discharge_date"].get("inferred") or f["discharge_date"]["value"]
    return {"admission_date": f["admission_date"]["value"], "discharge_date": discharge, "diagnosis": f["diagnosis"]["value"],
            "procedure": f["procedure"]["value"], "is_accident": record["is_accident"] or bool((interpretation or {}).get("is_accident")),
            "discharge_text": record["discharge_text"], "lines": record["lines"], "discount": sum((b.get("adjusted") or {}).get("discount", 0) for b in record["bills"]), "network": network, "interpretation": interpretation}

"""Fraud and quality signals. Four blocking flags match the client's list; everything else is advice to the officer."""
import re

from rapidfuzz import fuzz

from . import guard
from .assemble import duplicate_evidence, same_bill, total_is_off
from .rules import age_on, inr, parse_date

LABELS = {"duplicate_bill": "Bill already used in another claim", "impossible_dates": "Dates that cannot be true",
          "total_mismatch": "Bill total does not match its lines", "name_age_mismatch": "Name or age differs between documents"}
TITLES = r"\b(mr|mrs|ms|miss|dr|shri|smt|kumari|master|baby)\b\.?"


def _name(n: str) -> str:
    return re.sub(r"[^a-z ]", " ", re.sub(TITLES, "", (n or "").lower())).strip()


def same_name(a: str, b: str) -> bool:
    x, y = _name(a), _name(b)
    if not x or not y:
        return True
    return fuzz.token_sort_ratio(x, y) >= 88 or fuzz.token_set_ratio(x, y) >= 95 and len(set(x.split()) & set(y.split())) >= 2


def _signal(flag, detail, pages=(), **extra):
    return {"flag": flag, "title": LABELS[flag], "detail": detail, "page_ids": list(dict.fromkeys(p for p in pages if p)), **extra}


def detect(record: dict, pages: list[dict], policy: dict | None, matches: list[dict]) -> tuple[list[dict], list[dict]]:
    """matches: earlier bills from other claims with the same number or same fingerprint. Returns (blocking, advisory)."""
    return ([*_computer_text(pages), *_dates(pages, record), *_totals(record), *_identity(pages, policy, record), *_duplicates(record, matches)],
            _advice(record, pages, policy, matches))


def _computer_text(pages):
    """Kept apart from the client's four fraud flags: the page tries to steer the AI, so a person must read it."""
    hits = [(p, text) for p in pages if (text := guard.page_attack(p))]
    if not hits:
        return []
    detail = "; ".join(f"Page {p['index'] + 1}: “{text}”" for p, text in hits)
    return [{"flag": "computer_text", "title": "A page has text that tries to instruct the computer", "detail": f"{detail}. It was ignored. Read the page yourself before you decide.", "page_ids": [p["id"] for p, _ in hits]}]


def _dates(pages, record):
    out, backwards = [], False
    for p in pages:
        d = p["data"]
        adm, dis, dob, billed = (parse_date(d[k]) for k in ("admission_date", "discharge_date", "dob", "bill_date"))
        if adm and dis and dis < adm:
            backwards = True
            out.append((f"Discharge {dis} is before admission {adm}", p["id"]))
        if adm and d["doc_type"] == "bill" and billed and billed < adm and billed != dis:
            out.append((f"Bill dated {billed} is before admission {adm}", p["id"]))
        if dob and adm and dob > adm:
            out.append((f"Date of birth {dob} is after admission", p["id"]))
    for key, label in (("admission_date", "Admission"), ("discharge_date", "Discharge")):
        seen = {}
        for p in pages:
            if p["data"]["doc_type"] in ("bill", "discharge") and parse_date(p["data"][key]):
                seen.setdefault(p["data"][key], p["id"])
        if len(seen) > 1 and not backwards:
            out += [(f"{label} date differs between documents: {', '.join(seen)}", i) for i in seen.values()]
    return [_signal("impossible_dates", "; ".join(dict.fromkeys(t for t, _ in out)), [i for _, i in out])] if out else []


def _totals(record):
    bad = [b for b in record["bills"] if b["lines"] and total_is_off(b)]
    return [_signal("total_mismatch", f"Printed total ₹{inr(b['printed_total'])}, but the lines add up to ₹{inr(b['line_sum'])} "
                                      f"(difference ₹{inr(abs(b['printed_total'] - b['line_sum']))})", [b["page_id"]]) for b in bad[:1]]


def _identity(pages, policy, record):
    named = [(p["data"]["patient_name"], p) for p in pages if p["data"]["patient_name"]]
    reference = policy["member_name"] if policy else record["fields"]["patient_name"]["value"]
    problems = [(f"{p['data']['doc_type']} says {n}, {'core system' if policy else 'other documents'} says {reference}", p["id"])
                for n, p in named if not same_name(n, reference)]
    adm = parse_date(record["fields"]["admission_date"]["value"])
    if policy:
        expected = age_on(parse_date(policy["dob"]), adm, policy["age"])
        for p in pages:
            age, dob = p["data"]["age"], parse_date(p["data"]["dob"])
            if age is not None and p["data"]["doc_type"] != "id" and abs(age - expected) > 2:
                problems.append((f"{p['data']['doc_type']} says age {age:.0f}, core system says {expected}", p["id"]))
            if dob and dob.isoformat() != policy["dob"] and abs(dob.year - int(policy["dob"][:4])) > 1:
                problems.append((f"{p['data']['doc_type']} date of birth {dob} differs from core {policy['dob']}", p["id"]))
    if not problems:
        return []
    return [_signal("name_age_mismatch", "; ".join(dict.fromkeys(t for t, _ in problems)), [i for _, i in problems])]


def duplicate_split(record, matches) -> tuple[list[dict], list[dict]]:
    """(confirmed, look-alike) earlier bills. Look-alikes share a number or package but not the patient or hospital."""
    strong, weak = [], []
    for m in matches:
        for b in record["bills"]:
            if not same_bill(m, b):
                continue
            ok, why = duplicate_evidence(b, m)
            (strong if ok else weak).append({**m, "page_id": b["page_id"], "matched_on": why})
            break
    return strong, weak


def _duplicates(record, matches):
    strong, _ = duplicate_split(record, matches)
    if not strong:
        return []
    claims = sorted({m["claim_id"] for m in strong})
    detail = f"Bill {strong[0]['bill_number'] or ''} was already submitted with {', '.join(claims)}. Matches on: {', '.join(strong[0]['matched_on'])}"
    return [_signal("duplicate_bill", detail, [m["page_id"] for m in strong], other_claims=claims, evidence=[{"claim_id": m["claim_id"], "bill_number": m["bill_number"], "matched_on": m["matched_on"]} for m in strong])]


def _advice(record, pages, policy, matches=()):
    out = []
    for m in duplicate_split(record, matches)[1]:
        out.append(f"Bill {m['bill_number'] or ''} looks like one in {m['claim_id']} ({', '.join(m['matched_on']) or 'number'}), but the patient or hospital differs, so it was not flagged as a duplicate.")
    if record["repeated_pages"]:
        out.append(f"A bill page is repeated in this claim (page {', '.join(str(i + 1) for i in record['repeated_pages'])}). It was counted once.")
    unread = [x["description"] for x in record["lines"] if not x["verified"] and x["second_reading"] is None]
    if unread:
        out.append(f"Second reader could not confirm: {', '.join(unread[:4])}. Check these amounts on the page.")
    for p in pages:
        if p["data"]["tamper_signs"]:
            out.append(f"Page {p['index'] + 1}: {p['data']['tamper_signs']}")
        if p["data"]["confidence"] < 0.6:
            out.append(f"Page {p['index'] + 1} is hard to read")
        number = p["data"]["policy_number"]
        if policy and number and re.sub(r"\W", "", number.upper()) != policy["policy_number"]:
            out.append(f"Page {p['index'] + 1} shows policy {number}, the claim is on {policy['policy_number']}")
    f = record["fields"]
    adm, dis = parse_date(f["admission_date"]["value"]), parse_date(f["discharge_date"]["value"])
    days = next((x["room_days"] for x in record["lines"] if x["room_days"]), None)
    if adm and dis and dis >= adm and days and abs((dis - adm).days - days) > 1:
        out.append(f"Room billed for {days:.0f} days but the stay was {(dis - adm).days} days")
    have = {p["data"]["doc_type"] for p in pages}
    missing = [n for t, n in (("bill", "final bill"), ("discharge", "discharge summary"), ("id", "member ID")) if t not in have]
    if missing:
        out.append(f"Missing document: {', '.join(missing)} (clause 7.1)")
    return out

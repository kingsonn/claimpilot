"""What happens when the AI is down or refuses a page: a plain-code reader and plain-code answers. An officer always checks the result."""
import re

from .rules import NON_PAYABLE, categorise, inr, parse_date

LABELS = {"billno": "bill_number", "invoiceno": "bill_number", "billdate": "bill_date", "patient": "patient_name", "patientname": "patient_name", "name": "patient_name", "member": "patient_name",
          "membername": "patient_name", "age": "age", "agesex": "age", "policyno": "policy_number", "policynumber": "policy_number", "admitted": "admission_date", "dateofadmission": "admission_date",
          "admission": "admission_date", "admissiondate": "admission_date", "discharged": "discharge_date", "dateofdischarge": "discharge_date", "discharge": "discharge_date", "dischargedate": "discharge_date",
          "room": "room_type", "diagnosis": "diagnosis", "procedure": "procedure", "dob": "dob", "dateofbirth": "dob", "plan": "plan", "treatingdoctor": "doctor", "doctor": "doctor", "consultant": "doctor", "sex": "sex"}
KNOWN_ITEMS = ["Room rent", "ICU charges", "Nursing charges", "Doctor visit charges", "Surgeon fees", "Anaesthetist fees", "OT charges", "Implants", "Pharmacy", "Diagnostics", "Consumables", "Attendant charges",
               "Documentation charges", "Admission kit", "Telephone charges", "Diet charges for attendant", "Cosmetic charges", "Toiletries", "Gloves", *(k.capitalize() for k in NON_PAYABLE)]
ITEMS = {re.sub(r"\W", "", k.lower()): k for k in KNOWN_ITEMS}
AMOUNT = re.compile(r"(?:rs\.?|inr|₹)?\s*(\d[\d,]*(?:\.\d{1,2})?)", re.I)
TERMS = [("road traffic", r"roadtraffic"), ("inguinal hernia", r"inguinalhernia"), ("knee replacement", r"kneereplacement"), ("kidney stones", r"kidneystones?"), ("day care", r"day-?care")]


def _squash(s: str) -> str:
    return re.sub(r"[\W_]", "", s.lower())


def _space(s: str) -> str:
    """The local reader drops spaces: 'ArvindChauhan', 'Fractureofradius'."""
    s = re.sub(r"(?<=[a-z.)])(?=[A-Z])", " ", s.strip())
    s = re.sub(r"(?<=[a-z]{4})(of|with)(?=[a-z]{4})", r" \1 ", s)
    for good, rx in TERMS:
        s = re.sub(rf"{rx}(?![a-z]*\s)", good, s, flags=re.I)
    return re.sub(r"\s+", " ", s)


def _date(s: str) -> str | None:
    if m := re.search(r"\d{4}-\d{2}-\d{2}", s):
        return m[0] if parse_date(m[0]) else None
    if m := re.search(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", s):
        value = f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}"
        return value if parse_date(value) else None
    return None


def rows_of(words: list[dict]) -> list[list[dict]]:
    rows = []
    for w in sorted(words, key=lambda w: (w["box"][1] + w["box"][3]) / 2):
        mid = (w["box"][1] + w["box"][3]) / 2
        if rows and mid - rows[-1][0] < (w["box"][3] - w["box"][1]) * 0.6:
            rows[-1][1].append(w)
        else:
            rows.append([mid, [w]])
    return [sorted(r, key=lambda w: w["box"][0]) for _, r in rows]


def _kind(text: str) -> str:
    t = _squash(text)
    for kind, rx in (("discharge", r"dischargesummary"), ("bill", r"finalbill|invoice|billno"), ("id", r"starrhealthinsurance|membercard|suminsured"), ("lab", r"labreport|laborator|pathology|testreport|investigationreport"),
                     ("prescription", r"prescription|^rx|tab\w+mg")):
        if re.search(rx, t):
            return kind
    return "other"


def read_page(words: list[dict], why: str) -> dict:
    """Same shape as the AI's page record, built from word positions only. Low confidence on purpose."""
    rows = [[w["text"] for w in r] for r in rows_of(words)]
    text = "\n".join(_space(" ".join(r)) for r in rows)
    d = {k: None for k in ("hospital", "patient_name", "age", "sex", "dob", "policy_number", "plan", "sum_insured", "bill_number", "bill_date", "document_date", "admission_date", "discharge_date",
                           "diagnosis", "procedure", "doctor", "room_type", "room_rate_per_day", "room_days", "printed_total", "day_care_phrase", "english_translation", "tamper_signs")}
    d |= {"doc_type": _kind(text), "line_items": [], "is_accident": bool(re.search(r"road ?traffic|accident", text, re.I)), "language": "other", "handwritten": False, "full_text": text, "confidence": 0.4,
          "source": "backup", "backup_reason": why}
    in_table = False
    for r in rows:
        joined = _squash(" ".join(r))
        if joined.startswith(("particulars", "description")) or joined.endswith("amountrs"):
            in_table = True
            continue
        last = AMOUNT.fullmatch(r[-1].strip())
        if last and re.match(r"(?:grand)?total|netpayable", joined):
            d["printed_total"], in_table = float(last[1].replace(",", "")), False
            continue
        if in_table and last and len(r) > 1:
            label = " ".join(r[:-1])
            d["line_items"].append({"description": ITEMS.get(_squash(label), _space(label)), "amount": float(last[1].replace(",", "")), "category": categorise(label)})
            continue
        for i, cell in enumerate(r):
            head, _, tail = cell.partition(":")
            key = LABELS.get(_squash(head))
            value = tail.strip() or (r[i + 1] if i + 1 < len(r) else "")
            if key and value and d[key] is None and (tail or cell.strip().endswith(":") or _squash(head) in ("dob",)):
                _put(d, key, value)
    if rows and d["doc_type"] in ("bill", "discharge"):
        d["hospital"] = _space(rows[0][0])
    return d


def _put(d: dict, key: str, value: str):
    if key.endswith("_date") or key == "dob":
        d[key] = _date(value)
    elif key == "age":
        m = re.match(r"\d{1,3}", value)
        d["age"] = int(m[0]) if m else None
    elif key == "policy_number":
        d[key] = re.sub(r"\W", "", value.upper())
    elif key == "bill_number":
        d[key] = value.replace(" ", "")
    elif key == "room_type":
        d[key] = _space(value.split("@")[0])
        if m := re.search(r"@\s*(?:rs\.?)?\s*([\d,]+)\s*/\s*day\s*x\s*(\d+)", value, re.I):
            d["room_rate_per_day"], d["room_days"] = float(m[1].replace(",", "")), int(m[2])
    else:
        d[key] = re.sub(r"\s*\(?[A-TV-Z]\d{2}(?:\.\d+)?\)?$", "", _space(value))


DECISION = {"en": {"approve": "Approve", "partial": "Pay part", "reject": "Reject", "query": "Needs a check"},
            "hi": {"approve": "स्वीकृत करें", "partial": "कुछ हिस्सा दें", "reject": "अस्वीकार करें", "query": "जाँच ज़रूरी"}}


def answer(claim: dict, question: str, why: str) -> dict:
    """Chat without the AI: the facts an officer asks for most, straight from the rules result."""
    from .hindi import reason_hi
    r, f = claim["result"], claim["record"]["fields"]
    hindi = bool(re.search(r"[\u0900-\u097F]", question))
    decision, billed, paid = DECISION["hi" if hindi else "en"][r["decision"]], inr(r["billed_from_lines"]), inr(r["payable_amount"])
    why_list = [s["title"] for s in claim["signals"]] + r["queries"] + [x for x in r["reasons"] if "7.4" not in x]
    if hindi:
        text = f"{why} नियमों के अनुसार: {decision}। बिल ₹{billed}, देय ₹{paid}। " + " ".join(f"{(reason_hi(x) or x).rstrip('।')}।" for x in dict.fromkeys(why_list))
    else:
        text = (f"{why} From the rules result: {decision}. Billed ₹{billed}, payable ₹{paid}. " + " ".join(f"{x.rstrip('.')}." for x in dict.fromkeys(why_list))
                + f" Diagnosis: {f['diagnosis']['value'] or 'not found'}. Stay: {f['admission_date']['value'] or 'not found'} to {f['discharge_date'].get('inferred') or f['discharge_date']['value'] or 'not found'}.")
    return {"answer": text, "found": True, "citations": [{"kind": "engine", "ref": "result", "quote": ""}], "unverified": False, "fallback": True, "usage": {"cost_inr": 0}}

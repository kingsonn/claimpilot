"""Deterministic adjudication. No AI, no I/O: same facts in, same rupees out.

Every rule reads its numbers from a dated Ruleset, chosen by the admission date of the claim.
"""
import re
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

D = Decimal
ASSOCIATED = {"nursing", "doctor_visit", "surgeon", "anaesthetist", "ot"}
ELIGIBILITY_CHECKS = "2026-12-27-context-v2"  # day-care procedure evidence; a quality check, separate from the dated financial rulesets
APPROVE_RATIO = D("0.95")


@dataclass(frozen=True)
class Plan:
    code: str
    name: str
    room_limit: D | None
    icu_limit: D | None
    room_pct: D | None
    icu_pct: D | None
    cataract_limit: D
    copay_pct: D
    copay_from_age: int


PLANS = {
    "SMART": Plan("SMART", "Starr Smart Health", None, None, D(1), D(2), D(40000), D(10), 61),
    "FAMILY": Plan("FAMILY", "Starr Family Floater", D(6000), D(12000), None, None, D(35000), D(0), 0),
    "SENIOR": Plan("SENIOR", "Starr Senior Care", D(5000), D(10000), None, None, D(30000), D(20), 0),
}


@dataclass(frozen=True)
class Ruleset:
    version: str
    effective_from: date
    day_care: bool = False
    non_network_copay_pct: D = D(0)
    copay_cap_pct: D = D(100)
    plans: dict = field(default_factory=lambda: PLANS)
    initial_wait_days: int = 30
    specific_wait_months: int = 24


RULESETS = [
    Ruleset("2026.1", date(2000, 1, 1)),
    Ruleset("2027.1", date(2027, 1, 1), day_care=True, non_network_copay_pct=D(15), copay_cap_pct=D(30)),
]

NON_PAYABLE = {
    "admission kit": r"admission kit|welcome kit",
    "toiletries": r"toiletr",
    "attendant charges": r"attendant(?!.*diet)|bystander",
    "documentation charges": r"documentation|\bmrd\b|medical record|file charge",
    "gloves": r"glove",
    "diet charges for attendant": r"diet.*attendant|attendant.*diet",
    "telephone charges": r"telephone|\bphone",
    "cosmetic charges": r"cosmetic",
}
SPECIFIC_WAIT = {
    "cataract": r"cataract|phaco",
    "inguinal hernia": r"inguinal\s+hernia|hernia.*inguinal",
    "knee replacement": r"knee\s+(?:joint\s+)?(?:replacement|arthroplasty)|\btk[ra]\b",
    "hysterectomy": r"hysterectomy",
    "kidney stones": r"kidney stone|renal (?:calcul|stone)|nephrolithiasis|urolithiasis|ureteric (?:calcul|stone)|ureterolithiasis|lithotripsy|\beswl\b",
}
ACCIDENT = r"accident|fracture|trauma|\bfall\b|injur|burn|dislocation"
EXCLUDED = r"self[- ]inflicted|cosmetic (?:surgery|treatment|procedure)|liposuction|hair transplant"
DAY_CARE_LIST = r"cataract|phaco|dialysis|chemotherap|lithotripsy|\beswl\b|kidney stone|renal calcul|tonsil|endoscop|colonoscop|gastroscop|bronchoscop|cystoscop"
# Words that show a listed day-care procedure was done. A diagnosis alone (tonsillitis, kidney stones, cataract) is not proof.
DAY_CARE_PROCEDURES = {
    "cataract surgery": r"phaco\w*|cataract\s+(?:surgery|extraction|operation)|\b(?:m?sics|ecce)\b|\biol\b|intra-?ocular lens",
    "dialysis": r"(?:haemo|hemo|peritoneal\s+)?dialysis",
    "chemotherapy": r"chemotherap\w*|chemo\s*(?:cycle|session|infusion)",
    "lithotripsy": r"lithotri\w*|\beswl\b|\brirs\b",
    "tonsillectomy": r"(?:adeno)?tonsillectomy",
    "endoscopy": r"endoscop\w*|colonoscop\w*|gastroscop\w*|bronchoscop\w*|cystoscop\w*|sigmoidoscop\w*|\b(?:ogd|egd|ercp)\b",
}
# What a sentence says about a procedure it names. The last cue in the sentence wins, so "planned but later cancelled" is cancelled
# and "postponed yesterday and completed today" is performed. A bare "no" only counts straight before the procedure ("no dialysis").
PROCEDURE_CUES = [
    ("not_done", r"\bnot\s+(?:a\s+)?candidate\b|\bincomplete\w*\b|\b(?:not|never)\s+(?:been\s+|be\s+)?(?:completed|done|performed|given|administered|carried\s+out|undertaken|started|required|indicated|needed|necessary|possible|feasible|undergo\w*)\b|\bcould\s*n[o']t\b|\bunable\s+to\b|\bruled\s+out\b|\brefus\w*|\bdeclin\w*|\bwithheld\b|\babandon\w*|\bcontra-?indicated\b|\bomitted\b"),
    ("cancelled", r"\bcancel+\w*|\bcalled\s+off\b|\bpostpon\w*|\bdeferr?\w*"),
    ("planned", r"\b(?:may|might|could|possibly|potentially|if needed)\b|\b(?:advis|recommend|plann?|schedul|propos|suggest|consider|refer)\w*|\bto\s+be\s+(?:done|given|started|performed)\b|\bwill\s+(?:undergo|need|require)\b|\bawait\w*|\bnext\s+(?:week|month|visit|cycle|session)\b|\bfor\s+future\b"),
    ("historical", r"\bhistory\s+of\b|\bh/o\b|\bk/c/o\b|\bknown\s+case\s+of\b|\bprevious(?:ly)?\b|\bprior\b|\bin\s+the\s+past\b|\bearlier\s+(?:had|underwent)\b"),
    ("performed", r"\b(?:performed|done|completed|underwent|undergone|given|administered|carried\s+out|uneventful|successful\w*|tolerated)\b"),
]
DONE_BEFORE = re.compile(r"\b(?:after|following|post)[\s-]*$", re.I)
NO_BEFORE = re.compile(r"\b(?:no|nil|without)\s+$", re.I)
SENTENCE = re.compile(r"[^.;\n]+")


def _cues(text: str) -> list[tuple[int, int, str]]:
    return [(c.start(), c.end(), kind) for kind, rx in PROCEDURE_CUES for c in re.finditer(rx, text, re.I)]


def _mention_status(sentence: str, m: re.Match, source: str, tail: str = "") -> str:
    """tail: the comma-separated part after this one when it names no procedure itself ("Dialysis, not done")."""
    # Stop at a new subject, retaining coordinated verbs and explicit later completion.
    boundary = r"\b(?:and|but|while|then)\s+(?!(?:was |is |later |subsequently )?(?:completed|performed|done|administered|given)\b)"
    rest = sentence[m.end():]
    cut = re.search(boundary, rest, re.I)
    if cut and not re.search(r"\b(?:session|cycle|procedure)\b", rest[cut.end():], re.I):
        sentence = sentence[:m.end() + cut.start()]
    found = _cues(sentence)
    if re.search(r"\b(?:planned|scheduled|advised)\s+(?:on admission|initially|at intake)\b", sentence, re.I):
        return "initial_plan" if not any(k != "planned" for _, _, k in found) else max(found)[2]
    if not found and tail and re.match(r"\s*(?:not|never|done|performed|given|completed|administered|cancel\w*|deferred|postponed|refused|withheld|planned|scheduled)\b", tail, re.I):
        found = [(len(sentence) + a, len(sentence) + b, kind) for a, b, kind in _cues(tail)]
    negated = [(a, b) for a, b, kind in found if kind in ("not_done", "planned", "historical")]
    cues = [(a, kind) for a, b, kind in found if kind != "performed" or not any(x <= a and a - y <= 12 for x, y in negated)]  # "not ... given", "could not be given"
    before = sentence[:m.start()]
    if DONE_BEFORE.search(before):
        cues.append((m.start(), "performed"))
    if NO_BEFORE.search(before):
        cues.append((m.start(), "not_done"))
    if cues:
        return max(cues)[1]
    if source in ("procedure", "bill") and not re.search(r"\b(?:consult|evaluation|assessment|discussion|counselling|advice|workup)\w*", sentence, re.I):
        return "documented"
    if re.search(r"\bphaco\w*\s+with\s+iol\b", sentence, re.I):
        return "documented"
    return "mentioned"


def procedure_evidence(facts: dict) -> dict:
    """Per listed day-care procedure, what the procedure field, the discharge summary and the bill lines say about it.
    done: shown as performed and nothing says it was not. conflict: one place says done, another says not done or cancelled."""
    sources = [("procedure", facts.get("procedure") or ""), ("discharge", facts.get("discharge_text") or ""),
               *(("bill", ln.get("description") or "") for ln in facts.get("lines") or [])]
    seen = {}
    for name, rx in DAY_CARE_PROCEDURES.items():
        for source, text in sources:
            for sentence in SENTENCE.findall(text):
                parts = re.split(r",|\b(?:and|but|while)\s+(?=(?:" + "|".join(DAY_CARE_PROCEDURES.values()) + r"))", sentence, flags=re.I)
                for i, part in enumerate(parts):
                    following = parts[i + 1] if i + 1 < len(parts) else ""
                    tail = "" if any(re.search(r, following, re.I) for r in DAY_CARE_PROCEDURES.values()) else following
                    for m in re.finditer(rx, part, re.I):
                        seen.setdefault(name, []).append(_mention_status(part, m, source, tail))
    for name, states in seen.items():
        done = {"performed", "documented"} & set(states)
        against = {"not_done", "cancelled"} & set(states)
        if "performed" not in states:
            against |= {"historical", "planned"} & set(states)
        if done and against:
            return {"procedure": name, "done": False, "conflict": True, "states": sorted(set(states))}
        if done:
            return {"procedure": name, "done": True, "conflict": False, "states": sorted(set(states))}
    first = next(iter(seen.items()), None)
    return {"procedure": first[0] if first else None, "done": False, "conflict": False, "states": sorted(set(first[1])) if first else []}


def day_care_procedure(facts: dict) -> str | None:
    ev = procedure_evidence(facts)
    return ev["procedure"] if ev["done"] else None


def _not_done_reason(ev: dict) -> str:
    if ev["conflict"]:
        return f"Papers disagree on whether {ev['procedure']} was done: one place shows it done, another says it was not done or was cancelled. Confirm before paying (clause 1.1)"
    if ev["procedure"]:
        word = {"not_done": "not done", "cancelled": "cancelled or postponed", "planned": "only planned or advised", "historical": "only past history"}
        said = ", ".join(word[s] for s in ev["states"] if s in word) or "not shown as done"
        return f"Papers name {ev['procedure']} but say it was {said}. Confirm against Annexure II that a listed day-care procedure was done before paying (clause 1.1)"
    return ""


CATEGORY_WORDS = [
    ("icu", r"\bicu\b|intensive care|\biccu\b|\bnicu\b"),
    ("nursing", r"nursing"),
    ("anaesthetist", r"an(?:a)?esth"),
    ("surgeon", r"surgeon|surgery fee|surgical fee"),
    ("ot", r"\bo\.?t\.?\b|operation theat|operating theat|theatre"),
    ("doctor_visit", r"doctor|consult|physician|\bvisit"),
    ("implants", r"implant|\biol\b|stent|prosthe"),
    ("pharmacy", r"pharmac|medicine|\bdrug"),
    ("consumables", r"consumable|disposable|syringe"),
    ("diagnostics", r"diagnos|\blab|patholog|radiolog|investigat|x-?ray|\bmri\b|\bct\b|scan|ultraso"),
    ("room", r"room|\bbed\b|\bward\b"),
]


def first_rules_date() -> date:
    return min(r.effective_from for r in RULESETS)


def ruleset_for(admission: date | None) -> Ruleset:
    if admission is None or admission < first_rules_date():
        return RULESETS[0]
    return max((r for r in RULESETS if r.effective_from <= admission), key=lambda r: r.effective_from)


def iso_date(value, stay: bool = False) -> str | None:
    """Indian dates as printed (30/12/26, 05.04.2027, 02-Apr-2027) to YYYY-MM-DD. A hospital stay in 1926 is a two-digit year read wrongly."""
    text = str(value or "").strip()
    day = parse_date(text) if re.fullmatch(r"\d{4}-\d\d-\d\d.*", text) else None
    for form in ("%d/%m/%Y", "%d/%m/%y", "%d/%b/%Y", "%d/%b/%y", "%d/%B/%Y"):
        try:
            day = day or datetime.strptime(re.sub(r"[\s.,-]+", "/", text), form).date()
        except ValueError:
            pass
    if day is None:
        return value or None
    if stay and day.year < 1950:
        day = day.replace(year=day.year + 100)
    if not stay and day > date.today():
        day = day.replace(year=day.year - 100) if len(re.split(r"[\s./-]+", text)[-1]) == 2 else day
    return day.isoformat()


def parse_date(value) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def rupees(value: D) -> int:
    return int(value.quantize(D(1), rounding=ROUND_HALF_UP))


def inr(n) -> str:
    """Indian digit grouping: 1,39,300."""
    s = str(int(round(n)))
    head, tail = s[:-3], s[-3:]
    while len(head) > 2:
        tail, head = f"{head[-2:]},{tail}", head[:-2]
    return f"{head},{tail}" if head else tail


def pct(value: D) -> str:
    return format(value.normalize(), "f")


def match(table: dict, text: str) -> str | None:
    return next((k for k, rx in table.items() if re.search(rx, text or "", re.I)), None)


def categorise(description: str, suggested: str = "other") -> str:
    if match(NON_PAYABLE, description):
        return "non_payable"
    for cat, rx in CATEGORY_WORDS:
        if re.search(rx, description, re.I):
            return cat
    return "other" if suggested == "non_payable" else suggested


def age_on(dob: date | None, on: date | None, fallback=None) -> int | None:
    if dob and on:
        return on.year - dob.year - ((on.month, on.day) < (dob.month, dob.day))
    return int(fallback) if fallback not in (None, "") else None


def add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    for day in (d.day, 30, 29, 28):
        try:
            return date(d.year + y, m + 1, day)
        except ValueError:
            continue
    raise ValueError(d)


def says_day_care(text: str) -> bool:
    return bool(re.search(r"(?<!not a )(?<!not )(?<!non-)\bday[\s-]?care\b", text or "", re.I))


def claim_type(facts: dict, rules: Ruleset) -> str:
    if not rules.day_care:
        return "inpatient"
    adm, dis = parse_date(facts.get("admission_date")), parse_date(facts.get("discharge_date"))
    return "daycare" if says_day_care(facts.get("discharge_text")) or (adm and adm == dis) else "inpatient"


def adjudicate(facts: dict, policy: dict, rules: Ruleset | None = None, approve_ratio: D = APPROVE_RATIO) -> dict:
    """facts: admission_date, discharge_date, diagnosis, procedure, is_accident, discharge_text, room_rate, room_days,
    lines[{description, amount, category}], network, interpretation{waiting_condition, non_payable{desc: item}}."""
    adm = parse_date(facts.get("admission_date"))
    rules = rules or ruleset_for(adm)
    plan = rules.plans[policy["plan"]]
    ctype = claim_type(facts, rules)
    interp = facts.get("interpretation") or {}
    condition_text = f"{facts.get('diagnosis') or ''} {facts.get('procedure') or ''}"
    reasons, clauses, queries, notes, steps = [], set(), [], [], []
    lines = _lines(facts, plan, D(str(policy["sum_insured"])), ctype, interp, clauses)
    billed = sum((D(str(x["billed"])) for x in lines), D(0))
    payable = sum((D(str(x["payable"])) for x in lines), D(0))
    steps.append({"label": "Bill lines added up", "amount": float(billed), "clause": "2.1"})
    for clause, label in (("5.1", "Less non-payable items"), ("4.1", "Less room rent above the limit"), ("4.2", "Less proportionate deduction")):
        cut = sum((D(str(x["deduction"])) for x in lines if x["clause"] == clause), D(0))
        if cut:
            steps.append({"label": label, "amount": float(-cut), "clause": clause})
            reasons.append(f"{label[5:].capitalize()}: ₹{inr(cut)} deducted (clause {clause})")

    discount = D(str(facts.get("discount") or 0))
    if discount and payable and billed > discount:
        cut = payable * discount / billed
        steps.append({"label": f"Less this claim's share of the hospital's ₹{inr(discount)} discount", "amount": float(-cut), "clause": "2.1"})
        reasons.append(f"Share of the hospital discount: ₹{inr(cut)} deducted (clause 2.1)")
        payable -= cut
    exclusion = _exclusion(facts, policy, rules, interp, condition_text, adm)
    if exclusion:
        clause, reason = exclusion
        clauses = {clause}
        steps.append({"label": reason, "amount": float(-payable), "clause": clause})
        reasons, payable = [reason], D(0)
        for x in lines:
            x.update(payable=0, deduction=x["billed"], clause=clause, reason=reason)
    elif re.search(SPECIFIC_WAIT["cataract"], condition_text, re.I):
        eyes = 2 if re.search(r"bilateral|both eyes", condition_text, re.I) else 1
        cap = plan.cataract_limit * eyes
        if payable > cap:
            steps.append({"label": f"Cataract sub-limit ₹{inr(cap)}", "amount": float(cap - payable), "clause": "4.3"})
            reasons.append(f"Cataract sub-limit ₹{inr(cap)} (clause 4.3)")
            clauses.add("4.3")
            payable = cap

    age = age_on(parse_date(policy.get("dob")), adm, policy.get("age"))
    copay = {"age_pct": 0.0, "non_network_pct": 0.0, "total_pct": 0.0, "capped": False}
    if payable > 0:
        payable = _copay(payable, plan, rules, age, facts.get("network"), copay, steps, reasons, clauses, queries)
        cap = D(str(policy["sum_insured"]))
        if payable > cap:
            steps.append({"label": "Sum insured limit", "amount": float(cap - payable), "clause": "1.3"})
            reasons.append(f"Limited to the sum insured ₹{inr(cap)} (clause 1.3)")
            clauses.add("1.3")
            payable = cap

    kind = ["In-patient claim"] if rules.day_care else []
    if ctype == "daycare":
        if not exclusion:
            clauses.add("CR-2027.1")
        kind = ["Day-care claim: no 24-hour stay needed, room-rent capping not applied"]
        ev = procedure_evidence(facts)
        if ev["done"]:
            kind.append(f"Day-care procedure shown as done: {ev['procedure']}")
        elif not exclusion and ev["procedure"]:
            queries.append(_not_done_reason(ev))
        elif not exclusion:
            queries.append("Day-care claim, but the papers do not show a listed day-care procedure being done (cataract surgery, dialysis, chemotherapy, lithotripsy, "
                           "tonsillectomy, endoscopy). Confirm the procedure against Annexure II before paying (clause 1.1)")
    elif adm and adm == parse_date(facts.get("discharge_date")):
        ev = procedure_evidence(facts)
        if ev["done"]:
            notes.append(f"Same-day stay for {ev['procedure']}, a listed day-care procedure (clause 1.1). Annexure II was not in the policy pack, so confirm it is listed.")
        elif not exclusion and ev["procedure"]:
            queries.append(_not_done_reason(ev))
        elif not exclusion:
            queries.append("Stay is under a day and no listed day-care procedure is shown as done, so it may not be hospitalisation (clause 1.1). Confirm before paying")
    if adm is None:
        queries.append("Admission date could not be read")
    elif adm < first_rules_date():
        queries.append(f"Admission date {adm} is before the first policy rules ({first_rules_date()}). Check the date on the page")
    if not lines:
        queries.append("No bill lines could be read")

    paid = rupees(payable)
    if queries:
        decision = "query"
    elif paid <= 0:
        decision = "reject"
    else:
        decision = "approve" if D(paid) >= billed * D(approve_ratio) else "partial"
    return {"rules_version": rules.version, "claim_type": ctype, "decision": decision, "payable_amount": paid, "approve_share_pct": float(D(approve_ratio) * 100), "eligibility_checks": ELIGIBILITY_CHECKS,
            "billed_from_lines": float(billed), "lines": lines, "steps": steps, "copay": copay, "age_at_admission": age,
            "reasons": kind + (reasons or ["Payable as per policy (clause 2.1)"]), "clauses": sorted(clauses), "queries": queries, "notes": notes}


def _lines(facts, plan, sum_insured, ctype, interp, clauses) -> list[dict]:
    limits = {"room": plan.room_limit or sum_insured * plan.room_pct / 100, "icu": plan.icu_limit or sum_insured * plan.icu_pct / 100}
    ratios, rows = {}, []
    for ln in facts.get("lines") or []:
        cat = categorise(ln["description"], ln.get("category") or "other")
        if cat == "room" and ln.get("category") == "icu":
            cat = "icu"
        rows.append((ln, cat))
        if cat in limits and ctype != "daycare":
            rate = _room_rate(ln, facts)
            if rate and rate > limits[cat]:
                ratios[cat] = limits[cat] / rate
    associated = min(ratios.values(), default=D(1))
    out = []
    for ln, cat in rows:
        amount = D(str(ln["amount"]))
        paid, clause, reason = amount, "2.1", "Covered in-patient expense"
        item = match(NON_PAYABLE, ln["description"]) or (interp.get("non_payable") or {}).get(ln["description"])
        if ctype == "daycare":
            reason = "Covered day-care expense"
        if item:
            cat, paid, clause, reason = "non_payable", D(0), "5.1", f"Not payable: {item}"
        elif cat in ratios:
            paid, clause = amount * ratios[cat], "4.1"
            reason = f"Paid up to ₹{inr(limits[cat])} a day"
        elif cat in ASSOCIATED and associated < 1:
            paid, clause = amount * associated, "4.2"
            reason = f"Paid at {float(associated * 100):.1f}%, same share as the room limit"
        elif cat == "other":
            reason = "Covered; item type not recognised, please check"
        paid = paid.quantize(D(1), rounding=ROUND_HALF_UP) if paid != amount else paid
        if clause != "2.1":
            clauses.add(clause)
        out.append({"description": ln["description"], "category": cat, "billed": float(amount), "payable": float(round(paid, 2)),
                    "deduction": float(round(amount - paid, 2)), "clause": clause, "reason": reason,
                    "page_id": ln.get("page_id"), "box": ln.get("box"), "verified": ln.get("verified")})
    return out


def _room_rate(line: dict, facts: dict) -> D | None:
    m = re.search(r"@\s*(?:rs\.?|inr|₹)?\s*([\d,]+)", line["description"], re.I)
    if m:
        return D(m[1].replace(",", ""))
    rate, days, amount = line.get("room_rate") or facts.get("room_rate"), line.get("room_days") or facts.get("room_days"), D(str(line["amount"]))
    own = re.search(r"(?:x\s*|\()(\d+)\s*(?:days?|\)|$)", line["description"], re.I)
    if own and int(own[1]):
        return amount / int(own[1])
    if rate and (not days or abs(D(str(rate)) * D(str(days)) - amount) <= 1):
        return D(str(rate))
    if days:
        return amount / D(str(days))
    adm, dis = parse_date(facts.get("admission_date")), parse_date(facts.get("discharge_date"))
    if adm and dis and dis > adm:
        return amount / (dis - adm).days
    return D(str(rate)) if rate else None


def _exclusion(facts, policy, rules, interp, text, adm):
    if re.search(EXCLUDED, text, re.I):
        return "5.2", "Treatment is excluded (clause 5.2)"
    start = parse_date(policy.get("start_date"))
    if not (adm and start):
        return None
    accident = facts.get("is_accident") or re.search(ACCIDENT, text, re.I)
    if adm < start:
        return "3.1", "Admitted before the policy started (clause 3.1)"
    if (adm - start).days < rules.initial_wait_days and not accident:
        return "3.1", f"Within the {rules.initial_wait_days}-day initial waiting period (clause 3.1)"
    condition = match(SPECIFIC_WAIT, text) or interp.get("waiting_condition")
    if condition and adm < add_months(start, rules.specific_wait_months):
        return "3.2", f"{condition.capitalize()} is within the {rules.specific_wait_months}-month waiting period (clause 3.2)"
    return None


def _copay(payable, plan, rules, age, network, copay, steps, reasons, clauses, queries) -> D:
    base = plan.copay_pct if (plan.copay_from_age == 0 or (age is not None and age >= plan.copay_from_age)) else D(0)
    extra = D(0)
    if rules.non_network_copay_pct:
        if network is False:
            extra = rules.non_network_copay_pct
        elif network is None:
            queries.append("Set whether the hospital is in Starr's network (it changes the co-pay)")
    total = min(base + extra, rules.copay_cap_pct)
    copay.update(age_pct=float(base), non_network_pct=float(extra), total_pct=float(total), capped=base + extra > rules.copay_cap_pct)
    if not total:
        return payable
    if base:
        clauses.add("6.1")
    if extra:
        clauses.add("CR-2027.2")
    parts = ([f"{pct(base)}% plan co-pay (clause 6.1)"] if base else []) + ([f"{pct(extra)}% non-network co-pay (2027 rule)"] if extra else [])
    text = f"Co-pay {pct(total)}%: " + " + ".join(parts) + (f", capped at {pct(rules.copay_cap_pct)}%" if copay["capped"] else "")
    cut = payable * total / 100
    steps.append({"label": text, "amount": float(-cut), "clause": "6.1" if base else "CR-2027.2"})
    reasons.append(text)
    return payable - cut


def what_if(rules: Ruleset, changes: dict) -> Ruleset:
    """Ruleset with some numbers changed, for the policy simulator."""
    plans = dict(rules.plans)
    for code, plan in plans.items():
        plans[code] = replace(plan, **{k: D(str(v)) for k, v in (changes.get("plans", {}).get(code) or {}).items() if v is not None})
    keys = ("initial_wait_days", "specific_wait_months") + (("non_network_copay_pct", "copay_cap_pct") if rules.non_network_copay_pct else ())
    top = {k: (int(changes[k]) if k.startswith(("initial", "specific")) else D(str(changes[k]))) for k in keys if changes.get(k) is not None}
    if changes.get("day_care") is not None:
        top["day_care"] = bool(changes["day_care"])
    return replace(rules, plans=plans, version=f"{rules.version}+simulated", **top)

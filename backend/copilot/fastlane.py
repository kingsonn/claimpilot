"""Which claims are clean enough for a quick sign-off. A person still signs every one. Plain rules, no AI."""
import hashlib

BILL_LIMIT = 100_000
MIN_LEGIBLE = 0.8
FULL_CHECK_ONE_IN = 20
AGREE = {"patient_name": "patient name", "admission_date": "admission date", "discharge_date": "discharge date", "diagnosis": "diagnosis"}


def picked_for_full_check(cid: str) -> bool:
    return int(hashlib.sha256(cid.encode()).hexdigest(), 16) % FULL_CHECK_ONE_IN == 0


def blocks(claim: dict, out: dict, rows: list[dict]) -> list[str]:
    """Everything that keeps this claim out of the fast lane. Empty means it may go in."""
    r, record = out["result"], out["record"]
    why = []
    if r["decision"] not in ("approve", "partial"):
        why.append("The suggestion is not to pay" if r["decision"] == "reject" else "The claim needs a check")
    if out["signals"] or out["cleared_signals"]:
        why.append("It has or had a fraud or quality warning")
    if out["advice"] or r["notes"]:
        why.append("There is a note to read")
    if r["billed_from_lines"] > BILL_LIMIT:
        why.append("The bill is over ₹1,00,000")
    if any(not x["verified"] for x in r["lines"]):
        why.append("An amount was not confirmed by the second reading")
    if any(x["category"] == "other" for x in r["lines"]):
        why.append("A bill item was not recognised")
    if off := [label for k, label in AGREE.items() if not record["fields"][k]["value"] or record["fields"][k]["agree"] < record["fields"][k]["of"]]:
        why.append(f"Documents do not fully agree on: {', '.join(off)}")
    if any(p["data"]["confidence"] < MIN_LEGIBLE for p in rows):
        why.append("A page is hard to read")
    if [x for x in out["missing_papers"] if x["key"] not in ("prescription", "lab")]:
        why.append("The bill, discharge summary or member ID is missing")
    if claim["corrections"]:
        why.append("An officer changed a value")
    if not why and picked_for_full_check(claim["_id"]):
        why.append(f"Picked for a full check (1 in {FULL_CHECK_ONE_IN})")
    return why

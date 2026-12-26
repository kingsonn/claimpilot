"""Second blind test: twelve made-up claims on bill layouts the system was never built on.

    python evals/blind.py --draw     # needs Chrome; the drawn pages are committed
    python evals/blind.py            # reads them with the live models

Expected amounts are worked out below from the policy text with separate, simple sums. The app's rules engine is not used for them.
"""
import argparse
import asyncio
import html
import json
import random
import subprocess
import tempfile
from datetime import date
from pathlib import Path

from extract_pack import ROOT, extract, pages
from offline import assemble, fraud, rules
from run_evals import field_scores, score
from stress import second_look, spoil

OUT = ROOT / "data/blind_cases"
E = html.escape
A = {"room": "Semi-private room charges", "nurse": "Nursing care", "doc": "Physician visits", "med": "Medicines as per annexure", "lab": "Pathology and radiology", "glove": "Examination gloves",
     "kit": "Patient admission kit", "surgeon": "Surgeon professional fee", "ot": "Operation theatre charges", "iol": "Intra-ocular lens", "tel": "Telephone usage"}
# id, layout, policy filter, admission, discharge, network, diagnosis, procedure, [(item, qty, rate)], extras
CASES = [
    ("BL-01", "columns", "SMART", "2027-01-11", "2027-01-14", True, "Acute gastroenteritis", "None", [("room", 3, 3000), ("nurse", 3, 700), ("doc", 6, 600), ("med", 1, 14250), ("lab", 1, 6800), ("glove", 10, 25)], {}),
    ("BL-02", "columns", "FAMILY", "2027-01-05", "2027-01-09", False, "Community acquired pneumonia", "None", [("room", 4, 9000), ("nurse", 4, 900), ("doc", 8, 750), ("med", 1, 22100), ("lab", 1, 9400), ("kit", 1, 850)], {}),
    ("BL-03", "twopage", "SENIOR", "2026-12-20", "2026-12-24", False, "Dengue fever with thrombocytopenia", "None", [("room", 4, 4500), ("nurse", 4, 600), ("doc", 4, 800), ("med", 1, 18300), ("lab", 1, 7700), ("tel", 1, 150)], {}),
    ("BL-04", "twopage", "SMART", "2027-02-02", "2027-02-02", True, "Senile cataract, right eye", "Phacoemulsification", [("surgeon", 1, 24000), ("ot", 1, 11000), ("iol", 1, 15500), ("med", 1, 2900), ("glove", 4, 30)], {}),
    ("BL-05", "gst", "FAMILY", "2027-01-20", "2027-01-20", False, "Chronic kidney disease stage 5", "Haemodialysis (day care)", [("doc", 1, 1500), ("med", 1, 6400), ("lab", 1, 2100), ("kit", 1, 400)], {}),
    ("BL-06", "gst", "SENIOR", "2027-01-15", "2027-01-19", False, "Acute bronchitis", "None", [("room", 4, 5000), ("nurse", 4, 650), ("doc", 4, 700), ("med", 1, 13800), ("lab", 1, 5600)], {}),
    ("BL-07", "discount", "SMART", "2027-01-08", "2027-01-10", True, "Migraine with aura", "None", [("room", 2, 3500), ("nurse", 2, 700), ("doc", 2, 900), ("med", 1, 7600), ("lab", 1, 12500)], {"discount": 2500, "ask": True}),
    ("BL-08", "columns", "SENIOR", "2027-01-22", "2027-01-25", True, "Urinary tract infection", "None", [("room", 3, 4800), ("nurse", 3, 600), ("doc", 3, 800), ("med", 1, 9900), ("lab", 1, 4300)], {"printed_add": 9000, "flags": ["total_mismatch"]}),
    ("BL-09", "gst", "FAMILY", "2027-01-18", "2027-01-15", True, "Viral fever", "None", [("room", 3, 5500), ("nurse", 3, 700), ("doc", 3, 700), ("med", 1, 8800), ("lab", 1, 5200)], {"flags": ["impossible_dates"], "true_days": 3}),
    ("BL-10", "twopage", "SMART", "2027-01-12", "2027-01-15", True, "Acute gastritis", "None", [("room", 3, 3200), ("nurse", 3, 700), ("doc", 3, 900), ("med", 1, 10100), ("lab", 1, 6100)], {"other_name": "Harpreet Lalwani", "flags": ["name_age_mismatch"]}),
    ("BL-11", "columns", "SMART", "2027-01-11", "2027-01-14", True, "Acute gastroenteritis", "None", [("room", 3, 3000), ("nurse", 3, 700), ("doc", 6, 600), ("med", 1, 14250), ("lab", 1, 6800), ("glove", 10, 25)], {"copy_of": "BL-01", "flags": ["duplicate_bill"]}),
    ("BL-12", "discount", "FAMILY", "2027-01-25", "2027-01-28", True, "Cellulitis of left leg", "Incision and drainage", [("room", 3, 5800), ("nurse", 3, 800), ("doc", 6, 700), ("surgeon", 1, 16000), ("ot", 1, 8000), ("med", 1, 11900)], {"advance": 20000}),
]


def member(policies: dict, plan: str, n: int) -> dict:
    """A long-running policy, so no waiting period applies."""
    fit = sorted((p for p in policies.values() if p["plan"] == plan and p["start_date"] < "2024-06-01"), key=lambda p: p["policy_number"])
    return fit[n % len(fit)]


def expected(c, m) -> dict:
    cid, _, plan, adm, dis, net, _, _, items, x = c
    daycare = adm >= "2027-01-01" and adm == dis
    limit = {"SMART": m["sum_insured"] / 100, "FAMILY": 6000, "SENIOR": 5000}[plan]
    rate = next((r for k, _, r in items if k == "room"), 0)
    share = min(1, limit / rate) if rate and not daycare else 1
    pay = sum(round(q * r * (share if k in ("room", "nurse", "doc", "surgeon", "ot") else 1)) for k, q, r in items if k not in ("glove", "kit", "tel"))
    pay -= pay * x.get("discount", 0) / sum(q * r for _, q, r in items)
    if "cataract" in c[6].lower():
        pay = min(pay, {"SMART": 40000, "FAMILY": 35000, "SENIOR": 30000}[plan])
    born, on = date.fromisoformat(m["dob"]), date.fromisoformat(adm)
    age = on.year - born.year - ((on.month, on.day) < (born.month, born.day))
    copay = {"SMART": 10 if age >= 61 else 0, "FAMILY": 0, "SENIOR": 20}[plan] + (15 if adm >= "2027-01-01" and not net else 0)
    pay, billed = int(pay * (100 - min(copay, 30)) / 100 + .5), sum(q * r for _, q, r in items)
    decision = "query" if x.get("flags") or x.get("ask") else "approve" if pay >= .95 * billed else "partial"
    return {"payable_amount": pay, "decision": decision, "claim_type": "daycare" if daycare else "inpatient", "fraud_flags": x.get("flags", []), "patient_name": m["member_name"], "admission_date": adm,
            "discharge_date": dis if not x.get("true_days") else "2027-01-21", "diagnosis": c[6], "total_billed": billed}


def day(iso: str, style: str) -> str:
    return date.fromisoformat(iso).strftime({"columns": "%d-%b-%Y", "twopage": "%d.%m.%Y", "gst": "%d/%m/%y", "discount": "%d %B %Y"}[style])


def bill(c, m, number: str) -> list[str]:
    _, style, _, adm, dis, _, _, _, items, x = c
    n = lambda v: f"{v:,.2f}" if style != "twopage" else f"{v:,.0f}/-"  # noqa: E731
    total = sum(q * r for _, q, r in items) + x.get("printed_add", 0)
    head = (f"<div class=top><div><h1>Navjeevan Multispeciality Hospital</h1>Plot 14, Ring Road, Nagpur 440010<br>GSTIN 27AAKCN5521L1ZP</div><div class=r>INPATIENT INVOICE<br><b>{number}</b><br>Dt. {day(dis if dis >= adm else adm, style)}</div></div>"
            f"<div class=g><span>Patient <b>{E(m['member_name'])}</b></span><span>Age/Sex {m['age']}Y / {m['gender']}</span><span>Policy {m['policy_number']}</span><span>DOA {day(adm, style)}</span><span>DOD {day(dis, style)}</span></div>")
    if style == "gst":
        rows = "".join(f"<tr><td>{i + 1}<td>{A[k]}<td>9993<td class=r>{q}<td class=r>{n(r)}<td class=r>0%<td class=r>{n(q * r)}" for i, (k, q, r) in enumerate(items))
        return [head + f"<table><tr><th>#<th>Description<th>SAC<th class=r>Qty<th class=r>Unit rate<th class=r>GST<th class=r>Line amount</tr>{rows}<tr class=t><td colspan=6>Invoice value<td class=r>{n(total)}</table>"]
    rows = [f"<tr><td>{i + 1}<td>{A[k]}<td class=r>{q}<td class=r>{n(r)}<td class=r>{n(q * r)}" for i, (k, q, r) in enumerate(items)]
    top = "<table><tr><th>S.No<th>Service<th class=r>Qty<th class=r>Rate<th class=r>Amount</tr>"
    if style == "twopage":
        half = sum(q * r for _, q, r in items[:3])
        return [head + top + "".join(rows[:3]) + f"<tr class=t><td colspan=4>Carried forward to page 2<td class=r>{n(half)}</table><p>Page 1 of 2</p>",
                head + top + f"<tr class=t><td colspan=4>Brought forward<td class=r>{n(half)}" + "".join(rows[3:]) + f"<tr class=t><td colspan=4>GRAND TOTAL<td class=r>{n(total)}</table><p>Page 2 of 2</p>"]
    end = f"<tr class=t><td colspan=4>Gross total<td class=r>{n(total)}"
    if x.get("discount"):
        end += f"<tr><td colspan=4>Less: hospital discount<td class=r>- {n(x['discount'])}<tr class=t><td colspan=4>Net amount payable<td class=r>{n(total - x['discount'])}"
    if x.get("advance"):
        end += f"<tr><td colspan=4>Less: advance received<td class=r>- {n(x['advance'])}<tr class=t><td colspan=4>Balance due<td class=r>{n(total - x['advance'])}"
    return [head + top + "".join(rows) + end + "</table>"]


def discharge(c, m) -> str:
    _, style, _, adm, dis, _, dx, proc, _, x = c
    return (f"<h1>Navjeevan Multispeciality Hospital</h1><h2>Discharge Card</h2><div class=note><p>Pt: {E(x.get('other_name', m['member_name']))}, {m['age']} yrs, {m['gender']}<p>Admitted on {day(adm, style)}. Sent home on {day(dis, style)}."
            f"<p>Final diagnosis: {dx}<p>Procedure done: {proc}<p>Condition at discharge: stable. Review after 7 days.</div>")


def card(c, m) -> str:
    return f"<div class=card><b>STARR HEALTH</b> Member e-card<h2>{E(m['member_name'])}</h2>{m['policy_number']}<br>Date of birth {date.fromisoformat(m['dob']).strftime('%d/%m/%Y')}<br>{m['plan'].title()} plan</div>"


CSS = """body{font:20px Lato,Arial;margin:50px;width:1100px;background:#fff;color:#222}table{width:100%;border-collapse:collapse;margin-top:24px}td,th{border:1px solid #999;padding:7px 10px;text-align:left}.r{text-align:right}
.t{font-weight:bold}.top{display:flex;justify-content:space-between}.g{display:flex;flex-wrap:wrap;gap:8px 34px;border:1px solid #999;padding:12px;margin-top:16px}h1{font-size:28px;margin:0}.note{font:italic 27px/1.6 cursive;color:#223a80}.card{border:3px solid #0b5;border-radius:20px;padding:40px;width:640px}"""


def draw(policies: dict):
    index, truth, numbers = [], {}, {}
    with tempfile.TemporaryDirectory() as t:
        for n, c in enumerate(CASES):
            twin = c[9].get("copy_of")
            m, numbers[c[0]] = member(policies, c[2], 0 if twin else n), f"NMH/{2600 + n * 37}/26-27"
            sheets, files = [*bill(c, m, numbers[c[0]]), discharge(c, m), card(c, m)], []
            random.Random(n).shuffle(sheets)
            (OUT / c[0]).mkdir(parents=True, exist_ok=True)
            for i, body in enumerate(sheets):
                page, shot = Path(t) / "p.html", Path(t) / "p.png"
                page.write_text(f"<meta charset=utf-8><style>{CSS}</style>{body}")
                subprocess.run(["google-chrome", "--headless", "--no-sandbox", "--disable-gpu", "--hide-scrollbars", "--window-size=1200,1300", f"--screenshot={shot}", page.as_uri()], check=True, capture_output=True)
                files.append(f"doc{i + 1}.jpg")
                (OUT / c[0] / files[-1]).write_bytes(spoil(pages.render(shot.read_bytes())[0][0], f"{c[0]}{i}"))
            index.append({"claim_id": c[0], "policy_number": m["policy_number"], "files": files, "network": c[5]})
            truth[c[0]] = expected(c, m)
    (OUT / "index.json").write_text(json.dumps(index, indent=1))
    (OUT / "expected.json").write_text(json.dumps(truth, indent=1))


def second_set():
    """Written after the first set was fixed and scored on the first try: other wording, columns, fonts and policies."""
    global OUT, A, CSS, CASES, bill
    OUT = ROOT / "data/blind_cases_2"
    A = {"room": "Bed charges - Deluxe", "nurse": "Staff nurse service", "doc": "RMO and consultant rounds", "med": "Drugs and disposables", "lab": "Investigations (MRI, blood)", "glove": "Sterile gloves 7.5", "kit": "Welcome kit",
         "surgeon": "Operating surgeon charges", "ot": "O.T. charges", "iol": "Implant - foldable lens", "tel": "Telephone / intercom"}
    CSS = "body{font:21px Courier New,monospace;margin:44px;width:1110px;background:#fffef6;color:#111}table{width:100%;margin-top:20px}td,th{padding:9px 6px;text-align:left;border-bottom:1px dashed #777}.r{text-align:right}.note{font:italic 28px/1.7 cursive}.card{padding:50px;background:#e8eefc;width:700px}h1{font-size:26px}"
    CASES = [
        ("BM-01", "gst", "FAMILY", "2027-02-08", "2027-02-12", True, "Acute appendicitis", "Laparoscopic appendicectomy", [("room", 4, 7500), ("nurse", 4, 850), ("doc", 8, 650), ("surgeon", 1, 28000), ("ot", 1, 14000), ("med", 1, 21300), ("lab", 1, 8800), ("glove", 12, 28)], {}),
        ("BM-02", "columns", "SENIOR", "2027-02-10", "2027-02-10", False, "Mature cataract, left eye", "Phacoemulsification with IOL", [("surgeon", 1, 20000), ("ot", 1, 9500), ("iol", 1, 12800), ("med", 1, 2350), ("kit", 1, 300)], {}),
        ("BM-03", "twopage", "SMART", "2026-12-29", "2027-01-02", False, "Lower respiratory tract infection", "None", [("room", 4, 2800), ("nurse", 4, 550), ("doc", 4, 900), ("med", 1, 16700), ("lab", 1, 11200), ("tel", 1, 220)], {}),
        ("BM-04", "gst", "SENIOR", "2027-02-15", "2027-02-18", True, "Acute exacerbation of COPD", "None", [("room", 3, 6500), ("nurse", 3, 900), ("doc", 6, 800), ("med", 1, 15400), ("lab", 1, 7300)], {}),
        ("BM-05", "columns", "FAMILY", "2027-02-20", "2027-02-20", True, "Chronic tonsillitis", "Tonsillectomy, day-care", [("surgeon", 1, 16000), ("ot", 1, 8000), ("med", 1, 3100), ("lab", 1, 1900), ("glove", 4, 30)], {}),
        ("BM-06", "discount", "SMART", "2027-02-03", "2027-02-06", True, "Enteric fever", "None", [("room", 3, 2900), ("nurse", 3, 600), ("doc", 3, 850), ("med", 1, 8700), ("lab", 1, 5900)], {"advance": 10000}),
        ("BM-07", "gst", "FAMILY", "2027-02-11", "2027-02-14", True, "Acute pancreatitis", "None", [("room", 3, 5600), ("nurse", 3, 700), ("doc", 3, 900), ("med", 1, 19900), ("lab", 1, 12700)], {"printed_add": 12000, "flags": ["total_mismatch"]}),
        ("BM-08", "columns", "SENIOR", "2027-02-22", "2027-02-25", False, "Cellulitis of right foot", "None", [("room", 3, 4900), ("nurse", 3, 650), ("doc", 3, 750), ("med", 1, 9800), ("lab", 1, 3600)], {"other_name": "Mohan Deshpande", "flags": ["name_age_mismatch"]}),
    ]
    first = bill
    bill = lambda *a: [x.replace("Navjeevan Multispeciality Hospital", "Shanti Memorial Trust Hospital").replace("NMH/", "SMT-IP-").replace("Service", "Particulars").replace("INPATIENT INVOICE", "FINAL HOSPITAL BILL").replace("GRAND TOTAL", "Net bill amount") for x in first(*a)]  # noqa: E731


def third_set():
    """Written last. First run: 6 of 8 right, the other 2 stopped for an officer. The column rule in the prompt came from it."""
    global OUT, A, CSS, CASES
    second_set()
    OUT = ROOT / "data/blind_cases_3"
    A = {"room": "Room rent (twin sharing)", "nurse": "Nursing & monitoring", "doc": "Doctor visit charges", "med": "Pharmacy (IP issues)", "lab": "Lab & imaging", "glove": "Surgical gloves", "kit": "Admission kit", "surgeon": "Surgeon fees",
         "ot": "Operation theatre rent", "iol": "IOL implant", "tel": "Telephone charges"}
    CSS = "body{font:18px Georgia,serif;margin:60px;width:1080px;background:#fdfdfd;color:#333}table{width:100%;border-collapse:collapse;margin-top:30px}td,th{padding:10px 14px;text-align:left}tr:nth-child(even){background:#eee}.r{text-align:right}.top{border-bottom:4px double #333;padding-bottom:14px}.note{font:25px/1.7 cursive;color:#333}.card{padding:36px;border:1px solid #333;width:560px}"
    rng, layouts = random.Random(77), ["twopage", "gst", "columns", "twopage", "gst", "columns", "twopage", "gst"]
    days = [("2027-03-02", "2027-03-05"), ("2027-03-04", "2027-03-04"), ("2026-12-26", "2026-12-29"), ("2027-03-09", "2027-03-12"), ("2027-03-11", "2027-03-11"), ("2027-03-15", "2027-03-18"), ("2027-03-20", "2027-03-23"), ("2027-03-24", "2027-03-27")]
    CASES = [(f"BN-{i + 1:02}", style, c[2], *when, c[5], c[6], c[7], [(k, 3 if k == "room" and when[0] != when[1] else q, r + rng.randrange(1, 9) * (5 if k in ("glove", "tel", "kit") else 50)) for k, q, r in c[8]], {k: v for k, v in c[9].items() if k != "advance"})
             for i, (c, style, when) in enumerate(zip(CASES, layouts, days))]


def fourth_set():
    """Drawn after the direction check was fixed. See evals/cache/blind4_first_run.txt for its first run."""
    global OUT, A, CSS, CASES, bill
    third_set()
    OUT, before = ROOT / "data/blind_cases_4", bill
    A = {"room": "Accommodation - semi private", "nurse": "Nursing care", "doc": "Consultant visits", "med": "Medicines & consumables", "lab": "Pathology and radiology", "glove": "Examination gloves (pair)", "kit": "Patient admission kit", "surgeon": "Professional fee - surgeon",
         "ot": "OT & equipment", "iol": "Intraocular lens", "tel": "Phone calls"}
    CSS = "body{font:19px Verdana,sans-serif;margin:40px;width:1120px;background:#fff;color:#1a1a1a}table{width:100%;border-collapse:collapse;margin-top:22px;border:2px solid #000}th{background:#234;color:#fff}td,th{padding:8px;text-align:left;border-right:1px solid #aaa}.r{text-align:right}.top{background:#dfe9f5;padding:16px}.note{font:26px/1.6 cursive;color:#113}.card{padding:44px;background:#123;color:#fff;width:640px}"
    rng, layouts = random.Random(4040), ["columns", "twopage", "gst", "columns", "twopage", "gst", "columns", "twopage"]
    days = [("2027-04-02", "2027-04-06"), ("2027-04-05", "2027-04-05"), ("2026-12-30", "2027-01-03"), ("2027-04-08", "2027-04-10"), ("2027-04-12", "2027-04-12"), ("2027-04-14", "2027-04-19"), ("2027-04-16", "2027-04-18"), ("2027-04-21", "2027-04-24")]
    CASES = [(f"BP-{i + 1:02}", style, c[2], *when, not c[5], c[6], c[7], [(k, (date.fromisoformat(when[1]) - date.fromisoformat(when[0])).days if k == "room" and when[0] != when[1] else q, r + rng.randrange(1, 9) * (5 if k in ("glove", "tel", "kit") else 50)) for k, q, r in c[8]], c[9])
             for i, (c, style, when) in enumerate(zip(CASES, layouts, days))]
    bill = lambda *a: [x.replace("Shanti Memorial Trust Hospital", "Lakeview Institute of Medical Sciences").replace("SMT-IP-", "LV").replace("FINAL HOSPITAL BILL", "DETAILED BILL OF SUPPLY") for x in before(*a)]  # noqa: E731


def fifth_set():
    """The honest number: run once, nothing changed because of it. evals/cache/blind5_first_run.txt is that run."""
    global OUT, A, CSS, CASES, bill
    fourth_set()
    OUT, before = ROOT / "data/blind_cases_5", bill
    A = {"room": "Ward stay (private)", "nurse": "Nursing services", "doc": "Physician rounds", "med": "Drugs - inpatient pharmacy", "lab": "Diagnostic tests", "glove": "Nitrile gloves", "kit": "Welcome kit", "surgeon": "Surgeon's fee",
         "ot": "Operating theatre", "iol": "IOL (hydrophobic)", "tel": "Telephone"}
    CSS = "body{font:20px Times New Roman,serif;margin:70px 40px;width:1100px;background:#fbfbf4;color:#222}table{width:100%;margin-top:26px;border-spacing:0}td,th{padding:6px 12px;text-align:left;border-bottom:1px solid #bbb}.r{text-align:right}.top{text-align:center;border:1px solid #444;padding:12px}.note{font:27px/1.8 cursive;color:#222}.card{padding:40px;border:2px dashed #444;width:600px}"
    rng, layouts = random.Random(909), ["gst", "discount", "columns", "twopage", "gst", "discount", "gst", "columns"]
    days = [("2027-05-03", "2027-05-06"), ("2027-05-06", "2027-05-06"), ("2026-12-28", "2027-01-01"), ("2027-05-10", "2027-05-15"), ("2027-05-11", "2027-05-11"), ("2027-05-17", "2027-05-19"), ("2027-05-20", "2027-05-24"), ("2027-05-25", "2027-05-28")]
    CASES = [(f"BQ-{i + 1:02}", style, c[2], *when, not c[5], c[6], c[7], [(k, (date.fromisoformat(when[1]) - date.fromisoformat(when[0])).days if k == "room" and when[0] != when[1] else q, r + rng.randrange(1, 9) * (5 if k in ("glove", "tel", "kit") else 50)) for k, q, r in c[8]], c[9])
             for i, (c, style, when) in enumerate(zip(CASES, layouts, days))]
    bill = lambda *a: [x.replace("Lakeview Institute of Medical Sciences", "Dr. Kulkarni Hospital & Research Centre").replace("LV2", "KHR/2").replace("DETAILED BILL OF SUPPLY", "HOSPITALISATION BILL") for x in before(*a)]  # noqa: E731


async def main():
    policies, index = json.loads((ROOT / "evals/cache/policies.json").read_text()), json.loads((OUT / "index.json").read_text())
    truth, sem, got, seen = json.loads((OUT / "expected.json").read_text()), asyncio.Semaphore(5), {}, []

    async def one(cid, n, f):
        async with sem:
            jpeg = await asyncio.to_thread(lambda: pages.straighten(pages.render((OUT / cid / f).read_bytes())[0][0]))
            data, usage = await extract.read_page(jpeg)
            words = await asyncio.to_thread(pages.read_words, jpeg) if pages.needs_positions(data) else []
            return {"file": f, "index": n, "id": f"p{n}", "data": data, "usage": usage, "words": words, "jpeg": jpeg}
    reads = await asyncio.gather(*[asyncio.gather(*[one(c["claim_id"], n, f) for n, f in enumerate(c["files"])]) for c in index])
    reads = [[{k: v for k, v in r.items() if k != "jpeg"} for r in await second_look(list(rows))] for rows in reads]
    (ROOT / f"evals/cache/{OUT.name}.json").write_text(json.dumps({c["claim_id"]: r for c, r in zip(index, reads)}, ensure_ascii=False))
    report(index, reads, policies, truth, got, seen)


def report(index, reads, policies, truth, got, seen):
    from copilot.pipeline import _ask_officer
    for c, rows in zip(index, reads):
        cid, policy, record = c["claim_id"], policies[c["policy_number"]], assemble.assemble(rows)
        flags = [s["flag"] for s in fraud.detect(record, rows, policy, [s for s in seen if any(assemble.same_bill(s, b) for b in record["bills"])])[0]]
        result = rules.adjudicate(assemble.facts(record, c["network"]), policy)
        _ask_officer(result, record, rows, {})
        result["decision"] = "query" if flags else result["decision"]
        seen += [{"claim_id": cid, **{k: b[k] for k in ("bill_number", "bill_key", "fingerprint")}} for b in record["bills"]]
        got[cid] = {"result": result, "flags": flags, "fields": record["fields"]}
        want = truth[cid]
        if (result["payable_amount"], result["decision"], result["claim_type"], flags) != (want["payable_amount"], want["decision"], want["claim_type"], want["fraud_flags"]):
            print("MISS", cid, "want", want["payable_amount"], want["decision"], want["fraud_flags"], "| got", result["payable_amount"], result["decision"], flags, result["queries"],
                  "\n  ", [(x["description"], x["billed"], x["category"]) for x in result["lines"]], [(b["printed_total"], b["line_sum"], b["pages"]) for b in record["bills"]])
    s = score(truth, got)
    out = {k: s[k] for k in ("claims", "payable_exact", "payable_mean_error_inr", "decision_accuracy", "claim_type_accuracy", "fraud_precision", "fraud_recall")} | {"fields": field_scores([(truth[c], got[c]) for c in truth])}
    out["wrong_amount_not_sent_to_officer"] = sum(c["expected"] != c["got"] and c["decision"] != "query" for c in s["cases"])
    (ROOT / f"evals/{OUT.name}_results.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--draw", action="store_true")
    p.add_argument("--cached", action="store_true", help="score the saved readings again, no AI")
    p.add_argument("--second", action="store_true", help="the second set")
    p.add_argument("--third", action="store_true", help="the third set")
    p.add_argument("--fourth", action="store_true", help="the fourth set")
    p.add_argument("--fifth", action="store_true", help="the fifth set")
    a = p.parse_args()
    if a.fifth:
        fifth_set()
    if a.fourth:
        fourth_set()
    if a.third:
        third_set()
    if a.second:
        second_set()
    known = json.loads((ROOT / "evals/cache/policies.json").read_text())
    if a.draw:
        draw(known)
    elif a.cached:
        rows, idx = json.loads((ROOT / f"evals/cache/{OUT.name}.json").read_text()), json.loads((OUT / "index.json").read_text())
        report(idx, [rows[c["claim_id"]] for c in idx], known, json.loads((OUT / "expected.json").read_text()), {}, [])
    else:
        asyncio.run(main())

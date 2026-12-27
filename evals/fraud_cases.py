"""32 labelled fraud and look-alike cases built from page records, run through the real merge and fraud code. Labels are written here by hand.

    python evals/fraud_cases.py [--check]
"""
import json
import sys
from collections import Counter

from offline import ROOT, assemble, fraud

POLICY = {"plan": "SMART", "policy_number": "STH1", "member_name": "Geeta Menon", "dob": "1974-03-09", "age": 52}
BLANK = dict.fromkeys(["hospital", "patient_name", "age", "sex", "dob", "policy_number", "plan", "bill_number", "bill_date", "document_date", "admission_date", "discharge_date", "diagnosis",
                       "procedure", "doctor", "room_type", "room_rate_per_day", "room_days", "printed_total", "day_care_phrase", "english_translation", "tamper_signs"])
FLAGS = list(fraud.LABELS)


def page(i, doc, **k):
    return {"id": f"p{i}", "index": i, "words": [], "data": {**BLANK, "doc_type": doc, "line_items": [], "is_accident": False, "language": "english", "handwritten": False, "full_text": "",
                                                             "confidence": 1, "patient_name": "Geeta Menon", "hospital": "City Care Hospital", **k}}


def bill(total=30000, number="CC/101", adm="2026-11-01", dis="2026-11-03", items=(9000, 12000, 6000, 3000), **k):
    lines = [{"description": f"{d}", "amount": a, "category": "other"} for d, a in zip(("Pharmacy", "Surgeon fees", "Diagnostics", "Nursing charges"), items)]
    return page(0, "bill", bill_number=number, admission_date=adm, discharge_date=dis, bill_date=dis, printed_total=total, line_items=lines, **k)


def discharge(**k):
    return page(1, "discharge", **{"age": 52, "admission_date": "2026-11-01", "discharge_date": "2026-11-03", **k})


def earlier(**k):
    """An earlier claim's index row, built the same way production builds it."""
    record = assemble.assemble([bill(**k)])
    return {"claim_id": "OLD-1", **assemble.index_row(record["bills"][0])}


CASES = [
    ("TM-1", [bill(total=31000), discharge()], [], ["total_mismatch"]), ("TM-2", [bill(total=29000), discharge()], [], ["total_mismatch"]),
    ("TM-3", [bill(total=35000), discharge()], [], ["total_mismatch"]), ("TM-4", [bill(total=30100), discharge()], [], ["total_mismatch"]),
    ("TM-5", [bill(total=3000), discharge()], [], ["total_mismatch"]),
    ("ID-1", [bill(), discharge(discharge_date="2026-10-28")], [], ["impossible_dates"]), ("ID-2", [bill(dis="2026-10-30"), discharge(discharge_date="2026-10-30")], [], ["impossible_dates"]),
    ("ID-3", [bill(adm="2026-11-05"), discharge(admission_date="2026-11-05", discharge_date="2026-11-02")], [], ["impossible_dates"]),
    ("ID-4", [{**bill(), "data": {**bill()["data"], "bill_date": "2026-10-20"}}, discharge()], [], ["impossible_dates"]),
    ("ID-5", [{**bill(), "data": {**bill()["data"], "bill_date": "2026-09-01"}}, discharge()], [], ["impossible_dates"]),
    ("NA-1", [bill(), discharge(patient_name="Rekha Rao")], [], ["name_age_mismatch"]), ("NA-2", [bill(patient_name="Suresh Nair"), discharge()], [], ["name_age_mismatch"]),
    ("NA-3", [bill(), discharge(age=37)], [], ["name_age_mismatch"]), ("NA-4", [bill(), discharge(age=68)], [], ["name_age_mismatch"]),
    ("NA-5", [bill(patient_name="Anil Kumar"), discharge(patient_name="Anil Kumar")], [], ["name_age_mismatch"]),
    ("DU-1", [bill(), discharge()], [earlier()], ["duplicate_bill"]), ("DU-2", [bill(number="CC/999"), discharge()], [earlier()], ["duplicate_bill"]),
    ("DU-3", [bill(), discharge()], [earlier(hospital="CITY CARE HOSPITAL PVT")], ["duplicate_bill"]),
    ("DU-4", [bill(number="CC-101"), discharge()], [earlier(patient_name="Mrs. Geeta Menon")], ["duplicate_bill"]),
    ("DU-5", [bill(), discharge()], [{"claim_id": "OLD-2", "bill_number": "CC/101", "bill_key": "CC101", "fingerprint": None, "hospital": "City Care Hospital"}], ["duplicate_bill"]),
    ("NEG-1", [bill(total=30001), discharge()], [], []), ("NEG-2", [bill(adm="2026-11-01", dis="2026-11-01"), discharge(discharge_date="2026-11-01")], [], []),
    ("NEG-3", [bill(), discharge(patient_name="Mrs. Geeta Menon")], [], []), ("NEG-4", [bill(), discharge(patient_name="Menon Geeta")], [], []),
    ("NEG-5", [bill(), discharge(age=52)], [], []), ("NEG-6", [bill(), discharge()], [earlier(hospital="Fortis Hospital", patient_name="Vikram Shah", total=41000, items=(10000, 15000, 10000, 6000))], []),
    ("NEG-7", [bill(number="CC/555"), discharge()], [earlier(number="CC/444", patient_name="Vikram Shah")], []),
    ("NEG-8", [bill(), discharge()], [earlier(adm="2026-05-01", dis="2026-05-03", total=12000, items=(3000, 4000, 3000, 2000), patient_name="Vikram Shah")], []),
    ("NEG-9", [bill(number="CC/300", adm="2026-12-01", dis="2026-12-04", total=22000, items=(5000, 9000, 6000, 2000)), discharge(admission_date="2026-12-01", discharge_date="2026-12-04")],
     [earlier()], []),
    ("NEG-10", [bill(number="INV-001", hospital="Apollo Hospital"), discharge(hospital="Apollo Hospital")], [earlier(number="INV-001", hospital="Fortis Hospital", patient_name="Ravi Iyer", total=18000, items=(5000, 6000, 4000, 3000))], []),
    ("NEG-11", [bill(), discharge()], [], []), ("NEG-12", [bill(), discharge(patient_name="GEETA MENON")], [], []),
]


def main():
    per, rows, confusion = {f: Counter() for f in FLAGS}, [], Counter()
    for cid, pages_, matches, want in CASES:
        record = assemble.assemble(pages_)
        got = sorted({s["flag"] for s in fraud.detect(record, pages_, POLICY, matches)[0]} & set(FLAGS))
        for f in FLAGS:
            per[f]["tp" if f in got and f in want else "fp" if f in got else "fn" if f in want else "tn"] += 1
        confusion[(",".join(want) or "none", ",".join(got) or "none")] += 1
        rows.append({"id": cid, "want": want, "got": got, "ok": got == sorted(want)})
    stats = {}
    for f, c in per.items():
        p = c["tp"] / (c["tp"] + c["fp"]) if c["tp"] + c["fp"] else 1.0
        r = c["tp"] / (c["tp"] + c["fn"]) if c["tp"] + c["fn"] else 1.0
        stats[f] = {**c, "precision": round(p, 3), "recall": round(r, 3), "f1": round(2 * p * r / (p + r), 3) if p + r else 0.0,
                    "false_positive_rate": round(c["fp"] / (c["fp"] + c["tn"]), 3) if c["fp"] + c["tn"] else 0.0}
    tp, fp, fn = (sum(c[k] for c in per.values()) for k in ("tp", "fp", "fn"))
    report = {"cases": len(rows), "positives": sum(bool(x["want"]) for x in rows), "look_alike_negatives": sum(not x["want"] for x in rows), "per_flag": stats,
              "overall": {"precision": round(tp / (tp + fp), 3) if tp + fp else 1.0, "recall": round(tp / (tp + fn), 3) if tp + fn else 1.0},
              "confusion": {f"{a} -> {b}": n for (a, b), n in sorted(confusion.items())}, "misses": [x for x in rows if not x["ok"]]}
    out = ROOT / "evals/reports/fraud_cases.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, indent=1))
    first = ROOT / "evals/reports/fraud_cases_first_run.json"
    if not first.exists():
        first.write_text(json.dumps(report, indent=1))
    print(f"fraud cases {len(rows) - len(report['misses'])}/{len(rows)} right | overall P/R {report['overall']}")
    for f, s in stats.items():
        print(f"  {f:18} P {s['precision']} R {s['recall']} F1 {s['f1']} FPR {s['false_positive_rate']}")
    for m in report["misses"]:
        print("MISS", m)
    if "--check" in sys.argv and report["misses"]:
        sys.exit(1)


if __name__ == "__main__":
    main()

"""Paid synthetic layout test. Run inside a one-off API container with /checks mounted read-only."""
import asyncio
import json
import sys
import time
from pathlib import Path

import fitz


def render(case, member):
    """Two new layouts for the same facts. Never put expected amounts or decisions on the pages."""
    doc = fitz.open()
    landscape = case["claim_id"] == "CR-05"
    width, height = (842, 595) if landscape else (595, 842)
    for kind in (["Final bill", "Discharge summary"] if landscape else ["Discharge summary", "Final bill"]):
        page = doc.new_page(width=width, height=height)
        page.draw_rect((0, 0, width, 70), fill=(0.07, 0.2, 0.32))
        def text(x, y, value, size=13):
            page.insert_text((x, y), str(value), fontsize=size, color=(1, 1, 1) if y < 70 else (0, 0, 0))
        text(30, 29, case["hospital"], 18)
        text(30, 54, kind.upper() + "     /     SYNTHETIC", 12)
        text(30, 104, f"Patient: {member['member_name']}     Age: {member['age']}     Policy: {case['policy_number']}")
        text(30, 132, f"Admission: {case['admission']}     Discharge: {case['discharge']}")
        if kind == "Final bill":
            text(30, 170, f"Invoice: {case['bill_no']}     {case['room']}")
            for i, (title, amount) in enumerate([*case["lines"], ("TOTAL", sum(v for _, v in case["lines"]))]):
                y = 214 + i * 38
                page.draw_line((30, y+8), (width-30, y+8), color=(0.7, 0.7, 0.7))
                text(30, y, title)
                text(width-150, y, f"INR {amount:,.2f}")
        else:
            text(30, 200, "Diagnosis: " + case["diagnosis"])
            text(30, 245, "Treatment performed: " + case["procedure"])
            text(30, 290, case["course"], 11)
    return doc.tobytes()


async def main():
    from copilot import pipeline, store, hook
    import e2e_hook as ev
    if not store.db.name.startswith("layout_probe_") or await store.db.claims.count_documents({}):
        raise RuntimeError("Use a fresh layout_probe_ database")
    _, _, targets = ev.load("change")
    root = Path("/checks/evals")
    policies = json.loads((root / "cache/policies.json").read_text(encoding="utf-8"))
    specs = json.loads((root / "case_specs.json").read_text(encoding="utf-8"))
    await store.ensure_indexes()
    passed = True
    tasks = pipeline.start()
    try:
        for case in specs[3:5]:
            cid, policy = case["claim_id"], case["policy_number"]
            pdf = render(case, policies[policy])
            blob = await store.put_blob(pdf, "layout.pdf")
            start = time.monotonic()
            job = await pipeline.enqueue("layout-" + cid, policy, "upload", [{"name": "layout.pdf", "blob": blob}], case["network"])
            for _ in range(120):
                current = await store.db.claims.find_one({"_id": job["_id"]})
                if current["status"] in ("ready", "failed"):
                    break
                await asyncio.sleep(2)
            assert current["status"] == "ready", current["status"]
            scored = ev.judge({"status": "ready", "result": hook.hook_result(current)}, targets[cid])
            passed &= scored["ok"]
            print(cid, scored["parts"], scored["fields_right"], scored["got"], current["usage"]["cost_inr"], round(time.monotonic()-start, 1))
        if not passed:
            raise SystemExit("Layout regression")
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


if __name__ == "__main__":
    sys.path.insert(0, "/checks/evals")
    asyncio.run(main())

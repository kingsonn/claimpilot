"""Blind robustness test: spoils the client's gold claims like a bad phone photo and reads them again with the live models.

    python evals/stress.py                                            # the models in use
    python evals/stress.py --vision gpt-6-luna --reasoning gpt-6-luna  # try a replacement; sample claims only
"""
import argparse
import asyncio
import io
import json
import os
import random
import sys

import numpy as np
from PIL import Image, ImageFilter

from extract_pack import ROOT, ai, extract, pages
from offline import assemble, fraud, rules
from run_evals import field_scores, score


def spoil(jpeg: bytes, seed: str) -> bytes:
    """Tilt, soft focus, a shadow, grain, fewer pixels and heavy compression. One page in six is sideways or upside down."""
    rng = random.Random(seed)
    img = Image.open(io.BytesIO(jpeg)).convert("RGB")
    img = img.rotate(rng.uniform(-4, 4), expand=True, fillcolor=(205, 200, 190), resample=Image.BICUBIC)
    img = img.resize((int(img.width * .75), int(img.height * .75)), Image.LANCZOS).filter(ImageFilter.GaussianBlur(rng.uniform(.4, .9)))
    a = np.asarray(img).astype(float)
    shade = np.linspace(rng.uniform(.6, .8), 1.0, a.shape[1])[None, :, None]
    a = a * (shade if rng.random() < .5 else shade[:, ::-1]) + np.random.default_rng(rng.randrange(10**6)).normal(0, 7, a.shape)
    img = Image.fromarray(a.clip(0, 255).astype("uint8"))
    if rng.random() < 1 / 6:
        img = img.rotate(rng.choice([90, 180, 270]), expand=True)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=45)
    return out.getvalue()


async def read(claim: dict, sem: asyncio.Semaphore) -> list[dict]:
    async def one(name, i, jpeg):
        async with sem:
            jpeg = await asyncio.to_thread(lambda: pages.straighten(spoil(jpeg, f"{claim['claim_id']}{name}{i}")))
            data, usage = await extract.read_page(jpeg)
            words = await asyncio.to_thread(pages.read_words, jpeg) if pages.needs_positions(data) else []
            return {"file": name, "data": data, "usage": usage, "words": words, "jpeg": jpeg}
    todo = [one(f, i, p[0]) for f in claim["files"] for i, p in enumerate(pages.render((ROOT / "data/claims" / claim["claim_id"] / f).read_bytes()))]
    rows = [{**r, "index": n, "id": f"p{n}"} for n, r in enumerate(await asyncio.gather(*todo))]
    return await second_look(rows)


async def second_look(rows: list[dict]) -> list[dict]:
    """The live system does the same: a bill that does not add up is read again by the stronger model."""
    for bill in assemble.assemble(rows)["bills"]:
        if assemble.total_is_off(bill):
            for n in bill["pages"]:
                data, _ = await extract.read_page(rows[n]["jpeg"], ai.reasoning_model())
                before = rows[n]["data"]
                rows[n]["data"] = data
                if not assemble.reread_helps(rows, n, before):
                    rows[n]["data"] = before
    for page, others in assemble.odd_dates(rows):
        data, _ = await extract.read_page(page["jpeg"], ai.reasoning_model())
        if assemble.dates_of({"data": data}) in others:
            page["data"].update({k: data[k] for k in ("admission_date", "discharge_date", "bill_date")})
    return rows


async def main(args):
    os.environ["AZURE_VISION_DEPLOYMENT"] = args.vision or os.environ["AZURE_VISION_DEPLOYMENT"]
    os.environ["AZURE_REASONING_DEPLOYMENT"] = args.reasoning or os.environ["AZURE_REASONING_DEPLOYMENT"]
    policies = json.loads((ROOT / "evals/cache/policies.json").read_text())
    gold = {g["claim_id"]: {**g, "claim_type": "inpatient", "fraud_flags": []} for g in json.loads((ROOT / "data/gold_set_20.json").read_text())}
    gold["CLM008"]["fraud_flags"], gold["CLM016"]["fraud_flags"] = ["total_mismatch"], ["impossible_dates"]
    index = [c for c in json.loads((ROOT / "data/claims_index.json").read_text()) if c["claim_id"] in gold]
    sem, got = asyncio.Semaphore(5), {}
    for c, rows in zip(index, await asyncio.gather(*[read(c, sem) for c in index])):
        policy, record = policies[c["policy_number"]], assemble.assemble(rows)
        flags = [s["flag"] for s in fraud.detect(record, rows, policy, [])[0]]
        result = rules.adjudicate(assemble.facts(record, None), policy)
        asks = bool(assemble.doubtful(record))
        result["decision"] = "query" if flags or asks else result["decision"]
        got[c["claim_id"]] = {"result": result, "flags": flags, "fields": record["fields"], "asks": asks, "pages": rows}
    s, usage = score(gold, got), [p["usage"] for g in got.values() for p in g["pages"]]
    wrong = [{k: c[k] for k in ("claim_id", "expected", "got", "expected_decision", "decision", "flags")} for c in s["cases"] if not c["ok"]]
    out = {"vision": ai.vision_model(), "reasoning": ai.reasoning_model(), "pages": len(usage), "fields": field_scores([(g, got[c]) for c, g in gold.items()]),
           **{k: s[k] for k in ("claims", "payable_exact", "payable_mean_error_inr", "decision_accuracy", "fraud_precision", "fraud_recall")},
           "wrong_amount_not_sent_to_officer": sum(c["expected"] != c["got"] and c["decision"] != "query" for c in s["cases"]),
           "tokens_per_claim": sum(u["tokens_in"] + u["tokens_out"] for u in usage) // len(got), "page_seconds_p50": sorted(u["ms"] for u in usage)[len(usage) // 2] / 1000, "misses": wrong}
    file = ROOT / "evals/stress_results.json"
    done = json.loads(file.read_text()) if file.exists() else {}
    file.write_text(json.dumps({**done, f"{out['vision']} + {out['reasoning']}": out}, indent=1))
    readings = {c: [{k: v for k, v in r.items() if k != "jpeg"} for r in g["pages"]] for c, g in got.items()}
    (ROOT / "evals/cache/stress_last.json").write_text(json.dumps(readings, ensure_ascii=False))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--vision")
    p.add_argument("--reasoning")
    sys.exit(asyncio.run(main(p.parse_args())))

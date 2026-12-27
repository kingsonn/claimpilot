"""Loads the client's 60 sample claims and our change-request cases, reusing the cached page readings (no AI reading cost).

    python -m copilot.seed        # from backend/. Safe to run twice: claims already present are skipped.
"""
import argparse
import asyncio
import json
from pathlib import Path

from . import pages as page_tools, pipeline, store

ROOT = Path(__file__).resolve().parents[2]


async def add(entry: dict, folder: Path, cache: Path, fresh: bool):
    cid = entry["claim_id"]
    if await store.db.claims.find_one({"claim_id": cid, "source": "pack"}):
        return False
    files = [{"name": f, "blob": await store.put_blob((folder / cid / f).read_bytes(), f)} for f in entry["files"]]
    batch = "demo-" + cache.name
    if fresh:
        await pipeline.enqueue(cid, entry["policy_number"], "pack", files, entry.get("network"), "system", batch)
        return True
    key = store.new_id()
    readings = json.loads((cache / f"{cid}.json").read_text(encoding="utf8"))
    rendered = {f: await asyncio.to_thread(page_tools.render, (folder / cid / f).read_bytes()) for f in entry["files"]}
    for i, r in enumerate(readings):
        straight = await asyncio.to_thread(page_tools.straighten, rendered[r["file"]][r["page_in_file"]][0])
        row = {"_id": f"{key}-{i}", "claim": key, "index": i, "blob": await store.put_blob(straight, f"{cid}-{i}.jpg"),
               **{k: r[k] for k in ("file", "page_in_file", "width", "height", "data", "usage", "ocr_ms", "words")}}
        await store.db.pages.insert_one(row)
    t, network = store.now(), entry.get("network")
    await store.db.claims.insert_one({
        "_id": key, "claim_id": cid, "policy_number": entry["policy_number"], "source": "pack", "extraction": "cached", "scope": "pack", "batch": batch, "files": files, "network": network, "network_source": "claim" if network is not None else None,
        "status": "queued", "stage": "Waiting", "progress": {"done": len(readings), "total": len(readings)}, "received_at": t, "job": {"run_after": t, "attempts": 0}, "corrections": {},
        "version": 0, "superseded": False, "rendered": True, "bad_files": []})
    await store.audit(key, cid, "system", "claim_received", {"files": entry["files"], "source": "cached extraction", "batch": batch, "network": network})
    return True


async def main():
    await store.ensure_indexes()
    sets = [(ROOT / "data/claims_index.json", ROOT / "data/claims", ROOT / "evals/cache/pack"),
            (ROOT / "data/change_request_cases/index.json", ROOT / "data/change_request_cases", ROOT / "evals/cache/change")]
    parser = argparse.ArgumentParser()
    parser.add_argument("--fresh", action="store_true", help="Run live extraction for missing claims")
    args = parser.parse_args()
    added = []
    for index, folder, cache in sets:
        for entry in json.loads(index.read_text(encoding="utf8")):
            async with store.only_one("seed:" + entry["claim_id"]):
                added.append(await add(entry, folder, cache, args.fresh))
    print("added", sum(added), "of", len(added))
    pipeline.wake.set()


if __name__ == "__main__":
    asyncio.get_event_loop().run_until_complete(main())  # Motor is bound to this loop at import

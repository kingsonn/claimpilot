"""Reads every page of a claims folder once and caches the result, so rule changes can be evaluated without paying for AI again.

    python evals/extract_pack.py
"""
import asyncio
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / "backend/.env")
from copilot import ai, extract, pages  # noqa: E402


async def read_claim(folder: Path, files: list[str], out: Path, sem: asyncio.Semaphore):
    if out.exists():
        return
    result = []
    for name in files:
        t = time.monotonic()
        rendered = await asyncio.to_thread(pages.render, (folder / name).read_bytes())
        render_ms = int((time.monotonic() - t) * 1000)
        for i, (jpeg, w, h) in enumerate(rendered):
            async with sem:
                jpeg = await asyncio.to_thread(pages.straighten, jpeg)
                data, usage = await extract.read_page(jpeg)
                t = time.monotonic()
                words = await asyncio.to_thread(pages.read_words, jpeg) if pages.needs_positions(data) else []
                ocr_ms = int((time.monotonic() - t) * 1000)
            result.append({"file": name, "page_in_file": i, "width": w, "height": h, "data": data, "words": words,
                           "usage": usage, "ocr_ms": ocr_ms, "render_ms": render_ms, "dhash": pages.dhash(jpeg)})
    out.write_text(json.dumps(result, ensure_ascii=False))
    print("read", out.stem, len(result), "pages", flush=True)


async def main(index_file: Path, claims_dir: Path, cache: Path):
    ai._client = None
    cache.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(5)
    index = json.loads(index_file.read_text())
    await asyncio.gather(*[read_claim(claims_dir / c["claim_id"], c["files"], cache / f"{c['claim_id']}.json", sem) for c in index])


if __name__ == "__main__":
    asyncio.run(main(ROOT / "data/claims_index.json", ROOT / "data/claims", ROOT / "evals/cache/pack"))
    cases = ROOT / "data/change_request_cases"
    asyncio.run(main(cases / "index.json", cases, ROOT / "evals/cache/change"))

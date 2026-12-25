"""Standalone worker process for scaling reading separately from the API: python -m copilot.worker"""
import asyncio
import logging

from . import pipeline, store


async def main():
    logging.basicConfig(level=logging.INFO)
    await store.ensure_indexes()
    await asyncio.gather(*pipeline.start())


if __name__ == "__main__":
    asyncio.get_event_loop().run_until_complete(main())  # Motor is bound to this loop at import

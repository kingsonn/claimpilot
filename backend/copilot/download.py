"""Safe download of claim files from links: public http(s) hosts only, size limited, redirects re-checked."""
import asyncio
import ipaddress
import socket
from urllib.parse import urljoin, urlparse

import httpx

MAX_BYTES = 30 * 1024 * 1024


class Refused(ValueError):
    pass


async def _check(url: str):
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise Refused("File link must be http or https")
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(u.hostname, u.port or 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ConnectionError(f"Cannot resolve {u.hostname}") from exc
    if any(not ipaddress.ip_address(i[4][0]).is_global for i in infos):
        raise Refused("File link points to a private address")


async def fetch(url: str, attempts: int = 3) -> bytes:
    last = None
    for attempt in range(attempts):
        try:
            return await _fetch(url)
        except (httpx.HTTPError, ConnectionError) as exc:
            last = exc
            await asyncio.sleep(1.5 * (attempt + 1))
    raise ConnectionError(f"Could not download a claim file ({type(last).__name__})")


async def _fetch(url: str) -> bytes:
    async with httpx.AsyncClient(timeout=httpx.Timeout(40, connect=10)) as http:
        for _ in range(5):
            await _check(url)
            async with http.stream("GET", url) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers["location"])
                    continue
                if r.status_code in (400, 401, 403, 404, 410):
                    raise Refused(f"File link answered HTTP {r.status_code}")
                r.raise_for_status()
                data = bytearray()
                async for chunk in r.aiter_bytes():
                    data += chunk
                    if len(data) > MAX_BYTES:
                        raise Refused("File is larger than 30 MB")
                return bytes(data)
    raise Refused("Too many redirects")

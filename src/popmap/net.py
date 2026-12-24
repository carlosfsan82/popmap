"""The single HTTP module. Every fetch is cached; a cached entry never touches the network."""

import functools
import hashlib
import json
import logging
import time
import zlib
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, TypeVar
from urllib.parse import urlencode

import httpx

from popmap import __version__
from popmap.cache import Cache, default_cache
from popmap.errors import DownloadError
from popmap.settings import PROJECT_URL

log = logging.getLogger(__name__)
T = TypeVar("T")

BACKOFF_S = (1, 2, 4)  # one wait before each of the 3 retries
MAX_RETRY_AFTER_S = 60.0


@functools.cache
def _client() -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": f"popmap/{__version__} (+{PROJECT_URL})"},
        timeout=httpx.Timeout(120.0, connect=30.0),
        follow_redirects=True,
    )


def api_key(url: str, params: dict[str, Any] | None) -> str:
    """Cache key for an API call: a hash of the URL and its sorted query parameters."""
    query = urlencode(sorted((params or {}).items()))
    return hashlib.sha256(f"{url}?{query}".encode()).hexdigest() + ".json"


def get_json(
    url: str,
    params: dict[str, Any] | None = None,
    *,
    kind: str = "api",
    key: str | None = None,
    cache: Cache | None = None,
) -> Any:
    """GET a JSON response, from the cache when present."""
    cache = cache or default_cache()
    key = key or api_key(url, params)
    if (hit := cache.get(kind, key)) is not None:
        return json.loads(hit.read_bytes())
    body = _fetch(url, params, lambda r: r.read())
    data = json.loads(body)  # parse before storing so a bad body is never cached
    cache.put_bytes(kind, key, body)
    return data


def download(
    url: str, *, kind: str, key: str, gunzip: bool = False, cache: Cache | None = None
) -> Path:
    """Stream a file into the cache, decompressing gzip on the way in if asked."""
    cache = cache or default_cache()
    if (hit := cache.get(kind, key)) is not None:
        return hit

    def consume(r: httpx.Response) -> Path:
        log.info("Downloading %s", url)
        chunks = _progress(r, url)
        with cache.put_stream(kind, key) as f:
            for chunk in _gunzip(chunks) if gunzip else chunks:
                f.write(chunk)
        return cache.path(kind, key)

    return _fetch(url, None, consume)


def _fetch(url: str, params: dict[str, Any] | None, consume: Callable[[httpx.Response], T]) -> T:
    """Run one GET and hand the open response to `consume`, retrying transient failures.

    A failure while `consume` reads the body (a dropped connection, a read timeout) retries
    the whole request, so a partial body is never returned.
    """
    problem = ""
    for attempt in range(len(BACKOFF_S) + 1):
        wait: float | None = None
        try:
            with _client().stream("GET", url, params=params) as r:
                if r.status_code == 429 or r.status_code >= 500:
                    problem = f"HTTP {r.status_code}"
                    wait = _retry_after(r)
                elif r.is_error:
                    raise DownloadError(
                        f"{url} returned HTTP {r.status_code}.",
                        "Check the request; this is not a network problem.",
                        status=r.status_code,
                    )
                else:
                    return consume(r)
        except httpx.TransportError as e:  # includes every timeout
            problem = type(e).__name__
        if attempt == len(BACKOFF_S):
            break
        wait = BACKOFF_S[attempt] if wait is None else wait
        log.warning("%s from %s; retrying in %g s", problem, httpx.URL(url).host, wait)
        time.sleep(wait)
    raise DownloadError(
        f"Could not download {url} from {httpx.URL(url).host} after "
        f"{len(BACKOFF_S)} retries ({problem}).",
        "Check your internet connection; cached data is used when available.",
    )


def _retry_after(r: httpx.Response) -> float | None:
    """Seconds from a numeric Retry-After header, capped. HTTP-date values fall back to backoff."""
    try:
        return min(float(r.headers["Retry-After"]), MAX_RETRY_AFTER_S)
    except (KeyError, ValueError):
        return None


def _progress(r: httpx.Response, url: str) -> Iterator[bytes]:
    """Yield the body, logging every 5% of Content-Length (compressed bytes on the wire)."""
    total = int(r.headers.get("Content-Length", 0))
    step = 5
    for chunk in r.iter_bytes(1 << 20):
        yield chunk
        if total and (pct := 100 * r.num_bytes_downloaded // total) >= step:
            log.info("  %d%% of %.1f MB", pct, total / 1e6)
            step = pct // 5 * 5 + 5


def _gunzip(chunks: Iterator[bytes]) -> Iterator[bytes]:
    # ponytail: single gzip member only, which is what Kontur ships; loop on unused_data
    # if a multi-member file ever appears.
    d = zlib.decompressobj(wbits=31)
    for chunk in chunks:
        yield d.decompress(chunk)
    if not d.eof:
        raise httpx.ReadError("gzip stream ended early")  # retried like a dropped connection
    yield d.flush()

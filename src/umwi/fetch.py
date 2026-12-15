"""Async ScrapeOps fetcher with raw gzip store and fetch_log.

The API key is read from the environment and never logged or stored.
"""
from __future__ import annotations

import asyncio
import gzip
import hashlib
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

import httpx
from tenacity import AsyncRetrying, retry_if_exception_type, stop_after_attempt, wait_exponential

from . import db

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"  # overridable with RAW_DIR (set after .env load below)
PROXY = "https://proxy.scrapeops.io/v1/"

# Approximate credit cost multipliers (ScrapeOps proxy aggregator). Plain = 1.
PAID_OPTIONS = {"render_js", "residential", "bypass", "premium"}

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env", override=True)  # .env first, shell as fallback
except Exception:  # pragma: no cover
    pass


if os.environ.get("RAW_DIR"):
    RAW = Path(os.environ["RAW_DIR"])


def default_concurrency() -> int:
    try:
        return max(1, min(int(os.environ.get("CONCURRENCY", "150")), 200))
    except ValueError:
        return 150


def api_key() -> str:
    k = os.environ.get("SCRAPEOPS_API_KEY")
    if not k:
        raise SystemExit("SCRAPEOPS_API_KEY is not set")
    return k


def sha1(s: str) -> str:
    return hashlib.sha1(s.encode()).hexdigest()


@dataclass
class Result:
    url: str
    status: int
    text: str
    credits: int
    error: str | None = None
    from_cache: bool = False


def _bot_wall(text: str) -> bool:
    from .adapters.base import is_bot_wall
    return is_bot_wall(text)


class RetryableStatus(Exception):
    pass


class Fetcher:
    def __init__(self, concurrency: int | None = None, timeout: float = 120.0):
        concurrency = max(1, min(int(concurrency or default_concurrency()), 200))
        self.sem = asyncio.Semaphore(concurrency)
        self.client = httpx.AsyncClient(timeout=timeout)
        self.conn = db.connect(create=True)

    async def close(self):
        await self.client.aclose()

    def raw_path(self, retailer: str, url: str, kind: str) -> Path:
        return RAW / retailer / f"{sha1(url)}.{kind}.gz"

    async def get(self, retailer: str, url: str, kind: str = "html", params: dict | None = None,
                  use_cache: bool = True) -> Result:
        params = dict(params or {})
        bad = set(params) & PAID_OPTIONS
        if bad and not os.environ.get("UMWI_ALLOW_PAID"):
            raise RuntimeError(f"paid option(s) {bad} need explicit approval")
        path = self.raw_path(retailer, url, kind)
        if use_cache and path.exists():
            row = db.last_ok_fetch(self.conn, url)
            if row is not None:
                return Result(url, row["status"], gzip.decompress(path.read_bytes()).decode("utf-8", "replace"),
                              0, from_cache=True)
        credits = 1  # plain request
        status, text, err = 0, "", None
        t0 = time.time()
        async with self.sem:
            try:
                async for attempt in AsyncRetrying(
                    stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=20),
                    retry=retry_if_exception_type((httpx.TransportError, RetryableStatus)), reraise=True,
                ):
                    with attempt:
                        q = {"api_key": api_key(), "url": url, **params}
                        r = await self.client.get(PROXY, params=q)
                        status, text = r.status_code, r.text
                        if status in (429, 500, 502, 503, 504):
                            raise RetryableStatus(str(status))
            except Exception as e:  # noqa: BLE001
                err = f"{type(e).__name__}: {str(e)[:200]}".replace(api_key(), "***")
        ok = 200 <= status < 300
        if ok and _bot_wall(text):
            err, ok = "bot_wall (challenge page returned with 200)", False
            status = 299  # sentinel: HTTP 200 but blocked; credit was still charged
        if ok:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(gzip.compress(text.encode("utf-8")))
        if not ok and not err:
            err = text[:200]
        charged = credits if (ok or status == 299) else 0
        db.log_fetch(self.conn, url=url, retailer=retailer, status=status, credits=charged,
                     elapsed=time.time() - t0, error=err, params=json.dumps(params),
                     raw_path=str(path.relative_to(ROOT)) if ok else None)
        return Result(url, status, text, charged, err)

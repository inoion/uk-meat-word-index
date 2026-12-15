"""Shared adapter interface and HTML helpers."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from selectolax.lexbor import LexborHTMLParser as HTMLParser, LexborNode as Node

BOT_MARKERS = ("awsWafCookieDomainList", "gokuProps", "cf-challenge", "Pardon Our Interruption",
               "Access Denied", "captcha-delivery")


@dataclass
class Listing:
    product_id: str
    url: str
    name: str
    extra: dict = field(default_factory=dict)  # breadcrumbs, labels, price, brand from listing


@dataclass
class Product:
    product_id: str | None
    url: str
    name: str | None = None
    brand: str | None = None
    price: float | None = None
    breadcrumbs: list[str] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    ingredients_text: str | None = None
    ingredients_status: str = "missing"  # ok / missing / parse_error
    allergy_text: str | None = None
    error: str | None = None


class Adapter:
    name: str = ""
    search_kind = "html"

    def search_url(self, term: str, page: int) -> str | None:
        raise NotImplementedError

    def parse_search(self, text: str) -> tuple[list[Listing], dict]:
        """Return listings and meta (e.g. total, has_next)."""
        raise NotImplementedError

    def product_url(self, listing: Listing) -> str:
        return listing.url

    def parse_product(self, text: str, url: str) -> Product:
        raise NotImplementedError


# ---------- helpers ----------

def is_bot_wall(text: str) -> bool:
    head = text[:5000]
    return any(m in head for m in BOT_MARKERS)


def clean(s: str | None) -> str | None:
    if s is None:
        return None
    s = re.sub(r"\s+", " ", s.replace("\xa0", " ")).strip()
    return s or None


def ld_json(tree: HTMLParser) -> list[dict]:
    out = []
    for n in tree.css('script[type="application/ld+json"]'):
        try:
            d = json.loads(n.text())
        except Exception:
            continue
        items = d if isinstance(d, list) else d.get("@graph", [d])
        out.extend(i for i in items if isinstance(i, dict))
    return out


def ld_product(tree: HTMLParser) -> dict | None:
    for i in ld_json(tree):
        if i.get("@type") == "Product":
            return i
    return None


def ld_breadcrumbs(tree: HTMLParser) -> list[str]:
    for i in ld_json(tree):
        if i.get("@type") == "BreadcrumbList":
            names = []
            for e in i.get("itemListElement", []):
                n = e.get("name") or (e.get("item") or {}).get("name")
                if n:
                    names.append(clean(n))
            return [n for n in names if n and n.lower() != "home"]
    return []


def brand_of(p: dict) -> str | None:
    b = p.get("brand")
    if isinstance(b, dict):
        b = b.get("name")
    return clean(b) if isinstance(b, str) else None


def price_of(p: dict) -> float | None:
    o = p.get("offers")
    if isinstance(o, list):
        o = o[0] if o else None
    if isinstance(o, dict):
        try:
            return float(o.get("price"))
        except (TypeError, ValueError):
            return None
    return None


def next_element(n: Node) -> Node | None:
    x = n.next
    while x is not None and x.tag in ("-text", "-comment"):
        x = x.next
    return x


def section_after_heading(tree: HTMLParser, selector: str, heading_rx: str, join_all: bool = False) -> str | None:
    """Find a heading node (selector) whose text matches heading_rx; return text of next sibling element.
    join_all (v4): join every non-empty matching block (multi-component packs list one block per component)."""
    rx = re.compile(heading_rx, re.I)
    found = []
    for h in tree.css(selector):
        if rx.match(clean(h.text()) or ""):
            nxt = next_element(h)
            while nxt is not None and nxt.tag in ("style", "script"):
                nxt = next_element(nxt)
            if nxt is not None:
                for junk in nxt.css("style, script"):
                    junk.decompose()
                v = clean(nxt.text(separator=" "))
                if v and not join_all:
                    return v
                if v and v not in found:
                    found.append(v)
    return " | ".join(found) or None


LABEL_RX = re.compile(
    r"suitable for vegans?|suitable for vegetarians?|\bvegan\b|\bvegetarian\b|plant[- ]based|meat[- ]free|"
    r"meat alternatives?|meat[- ]?free|free from meat|halal|kosher", re.I)


def find_labels(*texts: str | None) -> list[str]:
    found = []
    for t in texts:
        for m in LABEL_RX.finditer(t or ""):
            v = m.group(0).lower()
            if v not in found:
                found.append(v)
    return found


# ---------- async interface used by the pipeline ----------
async def search(adapter: Adapter, fetcher, term: str, page: int):
    url = adapter.search_url(term, page)
    if url is None:
        return None, [], {}
    res = await fetcher.get(adapter.name, url, adapter.search_kind)
    if res.status != 200:
        return res, [], {"error": res.error}
    try:
        listings, meta = adapter.parse_search(res.text)
    except Exception as e:  # noqa: BLE001
        return res, [], {"error": f"parse_search: {e}"}
    return res, listings, meta


async def fetch_product(adapter: Adapter, fetcher, url: str):
    res = await fetcher.get(adapter.name, url, "html")
    if res.status != 200:
        return res, Product(None, url, ingredients_status="parse_error", error=res.error or str(res.status))
    try:
        return res, adapter.parse_product(res.text, url)
    except Exception as e:  # noqa: BLE001
        return res, Product(None, url, ingredients_status="parse_error", error=f"parse_product: {e}")

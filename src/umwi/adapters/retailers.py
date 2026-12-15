"""Retailer adapters: Tesco, Sainsbury's, Morrisons, Asda (Ocado pending decision)."""
from __future__ import annotations

import json
import re
from urllib.parse import quote, quote_plus

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from .base import (Adapter, Listing, Product, brand_of, clean, find_labels, is_bot_wall, ld_breadcrumbs,
                   ld_product, price_of, section_after_heading)


def _strip_ingredients_prefix(s: str | None) -> str | None:
    if not s:
        return None
    s = re.sub(r"^\s*ingredients?\s*[:\-]?\s*", "", s, flags=re.I)
    return clean(s)


def _status(ing: str | None) -> str:
    return "ok" if ing and len(ing) >= 3 else "missing"


def _base_product(tree: HTMLParser, url: str, text: str) -> Product | None:
    if is_bot_wall(text):
        return Product(None, url, ingredients_status="parse_error", error="bot_wall")
    p = ld_product(tree)
    if not p:
        return Product(None, url, ingredients_status="parse_error", error="no_ld_product")
    return Product(product_id=str(p.get("sku") or "") or None, url=url, name=clean(p.get("name")),
                   brand=brand_of(p), price=price_of(p))


# ---------------------------------------------------------------- Tesco
class Tesco(Adapter):
    name = "tesco"
    PAGE_SIZE = 48

    def search_url(self, term, page):
        return f"https://www.tesco.com/shop/en-GB/search?query={quote_plus(term)}&page={page}&count={self.PAGE_SIZE}"

    def parse_search(self, text):
        if is_bot_wall(text):
            raise RuntimeError("bot_wall")
        tree = HTMLParser(text)
        out, seen = [], set()
        for li in tree.css("li[data-testid]"):
            pid = li.attributes.get("data-testid") or ""
            if not pid.isdigit() or pid in seen:
                continue
            a = li.css_first("h2 a, h3 a")
            if a is None:
                continue
            seen.add(pid)
            sponsored = li.css_first('[class*="sponsored-label"]') is not None
            tile = li.text(separator=" ")
            marketplace = "Marketplace seller" in tile or bool(re.match(r"\s*Marketplace\b", tile))
            out.append(Listing(pid, f"https://www.tesco.com/shop/en-GB/products/{pid}", clean(a.text()),
                               {"sponsored": sponsored, "marketplace": marketplace}))
        has_next = f"page=" in text and bool(re.search(r'aria-label="Go to results page"|rel="next"|page=\d+&amp;count', text))
        return out, {"has_next": len(out) >= self.PAGE_SIZE - 6}

    def parse_product(self, text, url):
        tree = HTMLParser(text)
        p = _base_product(tree, url, text)
        if p.error:
            return p
        p.product_id = p.product_id or url.rstrip("/").split("/")[-1]
        p.breadcrumbs = ld_breadcrumbs(tree)
        panel = tree.css_first("#accordion-panel-ingredients-panel")
        ing = None
        if panel is not None:
            ing = section_after_heading(panel, "h3", r"^ingredients$")
        p.ingredients_text = _strip_ingredients_prefix(ing)
        p.ingredients_status = _status(p.ingredients_text)
        p.allergy_text = section_after_heading(tree, "h3", r"^allergy information")
        # dietary / lifestyle info lives in other accordion panels as h3 + div
        diet = []
        for rx in (r"^(dietary information|lifestyle|dietary)", r"^(features|product marketing)"):
            v = section_after_heading(tree, "h3", rx)
            if v:
                diet.append(v)
        p.labels = find_labels(*diet)
        return p


# ---------------------------------------------------------------- Sainsbury's
class Sainsburys(Adapter):
    name = "sainsburys"
    search_kind = "json"
    PAGE_SIZE = 60

    def search_url(self, term, page):
        return ("https://www.sainsburys.co.uk/groceries-api/gol-services/product/v1/product?"
                f"filter[keyword]={quote(term)}&page_number={page}&page_size={self.PAGE_SIZE}"
                "&include[PRODUCT_AD]=citrus")

    def parse_search(self, text):
        d = json.loads(text)
        out = []
        for p in d.get("products", []):
            url = p.get("full_url") or ""
            if url.startswith("://"):
                url = "https" + url
            crumbs = [clean(b.get("label")) for b in p.get("breadcrumbs") or [] if b.get("label")]
            labels = [clean(l.get("text") or l.get("label") or json.dumps(l)) for l in p.get("labels") or []]
            out.append(Listing(str(p.get("product_uid")), url, clean(p.get("name")), {
                "breadcrumbs": crumbs, "labels": labels,
                "price": (p.get("retail_price") or {}).get("price"),
                "categories": [c.get("name") for c in p.get("categories") or []],
                "sponsored": p.get("product_type") == "SPONSORED" or bool(p.get("is_spotlight")),
            }))
        c = d.get("controls", {})
        pg = c.get("page", {})
        return out, {"total": c.get("total_record_count"), "has_next": pg.get("active", 1) < pg.get("last", 1)}

    def parse_product(self, text, url):
        tree = HTMLParser(text)
        p = _base_product(tree, url, text)
        if p.error:
            return p
        item = tree.css_first('[data-testid="accordion-item-ingredients"]')
        ing = None
        if item is not None:
            summ = item.css_first("summary")
            if summ is not None:
                summ.decompose()
            ing = item.text(separator=" ")
        p.ingredients_text = _strip_ingredients_prefix(ing)
        p.ingredients_status = _status(p.ingredients_text)
        p.breadcrumbs = ld_breadcrumbs(tree) or _sainsburys_crumbs(text)
        p.brand = _sainsburys_brand(text, p.product_id) or None  # JSON-LD brand is always "Sainsbury's"
        al = tree.css_first('[data-testid^="accordion-item-allerg"]')
        if al is not None:
            s_ = al.css_first("summary")
            if s_ is not None:
                s_.decompose()
            p.allergy_text = clean(al.text(separator=" "))
        diet = []
        for key in ("lifestyle", "dietary", "description"):
            it = tree.css_first(f'[data-testid="accordion-item-{key}"]')
            if it is not None:
                diet.append(it.text(separator=" "))
        p.labels = find_labels(*diet)
        return p


def _sainsburys_brand(text: str, sku: str | None) -> str | None:
    """attributes.brand of the page's own product (closest to its product_uid; related items also carry one)."""
    hits = [(m.start(), m.group(1)) for m in re.finditer(r'\\"attributes\\":\{\\"brand\\":\[\\"(.*?)\\"', text)]
    if not hits:
        return None
    anchors = [m.start() for m in re.finditer(re.escape(f'\\"product_uid\\":\\"{sku}\\"'), text)] if sku else []
    if not anchors:
        return None
    pos, val = min(hits, key=lambda h: min(abs(h[0] - a) for a in anchors))
    try:
        return json.loads('"' + val + '"')
    except Exception:
        return val


def _sainsburys_crumbs(text: str) -> list[str]:
    """Product breadcrumbs sit in escaped RSC JSON: \\"breadcrumbs\\":[{\\"label\\":\\"Meat \\u0026 fish\\",...}]"""
    i = text.find('\\"breadcrumbs\\":[')
    if i < 0:
        return []
    j = text.find("]", i)
    out = []
    for lab in re.findall(r'\\"label\\":\\"(.*?)\\"', text[i:j]):
        try:
            out.append(json.loads('"' + lab + '"'))
        except Exception:
            out.append(lab)
    return out


# ---------------------------------------------------------------- Morrisons
def _initial_state(text: str) -> dict | None:
    i = text.find("window.__INITIAL_STATE__=")
    if i < 0:
        return None
    try:
        st, _ = json.JSONDecoder().raw_decode(text[i + len("window.__INITIAL_STATE__="):])
        return st
    except Exception:
        return None


class Morrisons(Adapter):
    name = "morrisons"
    SITEMAP = "https://groceries.morrisons.com/sitemaps/sitemap-products-part1.xml"

    def search_url(self, term, page):
        # SSR returns the first 50 products only; `page=` is ignored. Discovery uses the product sitemap.
        return f"https://groceries.morrisons.com/search?q={quote_plus(term)}" if page == 1 else None

    def parse_search(self, text):
        st = _initial_state(text) or {}
        pe = st.get("data", {}).get("products", {}).get("productEntities", {})
        cat = st.get("data", {}).get("search", {}).get("catalogue", {}).get("data", {}) or {}
        out = []
        for e in pe.values():
            rid = str(e.get("retailerProductId"))
            out.append(Listing(rid, f"https://groceries.morrisons.com/products/x/{rid}", clean(e.get("name")),
                               {"brand": e.get("brand"), "breadcrumbs": e.get("categoryPath") or []}))
        return out, {"total": cat.get("totalProducts"), "has_next": False}

    @staticmethod
    def parse_sitemap(xml: str) -> list[Listing]:
        out = []
        for u in re.findall(r"<loc>([^<]+)</loc>", xml):
            m = re.search(r"/products/([^/]+)/(\d+)$", u)
            if m:
                out.append(Listing(m.group(2), u, m.group(1).replace("-", " "), {"from": "sitemap"}))
        return out

    def parse_product(self, text, url):
        tree = HTMLParser(text)
        p = _base_product(tree, url, text)
        if p.error:
            return p
        p.product_id = p.product_id or url.rstrip("/").split("/")[-1]
        ing = section_after_heading(tree, "h2", r"^ingredients")
        p.ingredients_text = _strip_ingredients_prefix(ing)
        p.ingredients_status = _status(p.ingredients_text)
        p.allergy_text = section_after_heading(tree, "h2", r"^(allergy|allergen|dietary & allergy)")
        m = re.search(r'"categoryPath":(\[[^\]]*\])', text)
        if m:
            try:
                p.breadcrumbs = json.loads(m.group(1))
            except Exception:
                pass
        bop = None
        i = text.find('"bopData":')
        if i >= 0:
            try:
                bop, _ = json.JSONDecoder().raw_decode(text[i + len('"bopData":'):])
            except Exception:
                bop = None
        fields = {f.get("title"): f.get("content") for f in (bop or {}).get("fields", []) if isinstance(f, dict)}
        p.labels = find_labels(*(v for k, v in fields.items() if k and re.search(r"diet|lifestyle|feature|marketing|other", k, re.I)))
        if p.ingredients_status != "ok" and fields.get("ingredients"):
            p.ingredients_text = _strip_ingredients_prefix(clean(HTMLParser(fields["ingredients"]).text(separator=" ")))
            p.ingredients_status = _status(p.ingredients_text)
        diet = [section_after_heading(tree, "h2", r"^(dietary|lifestyle|features|other information)")]
        p.labels = list(dict.fromkeys(p.labels + find_labels(*diet)))
        return p


# ---------------------------------------------------------------- Asda
class Asda(Adapter):
    name = "asda"
    SITEMAPS = [f"https://www.asda.com/sitemap-products-{i}.xml" for i in range(1, 7)]

    def search_url(self, term, page):
        return None  # www.asda.com robots.txt disallows */search/* ; discovery via product sitemaps

    @staticmethod
    def parse_sitemap(xml: str) -> list[Listing]:
        out = []
        for u in re.findall(r"<loc>([^<]+)</loc>", xml):
            m = re.search(r"/groceries/product/([^/]+)/([^/]+)/(\d+)$", u)
            if m:
                out.append(Listing(m.group(3), u, m.group(2).replace("-", " "),
                                   {"from": "sitemap", "category_slug": m.group(1)}))
        return out

    def parse_product(self, text, url):
        tree = HTMLParser(text)
        p = _base_product(tree, url, text)
        if p.error:
            return p
        p.product_id = url.rstrip("/").split("/")[-1]
        ing = section_after_heading(tree, "p.chakra-text", r"^ingredients$", join_all=True)
        p.ingredients_text = _strip_ingredients_prefix(ing)
        p.ingredients_status = _status(p.ingredients_text)
        p.allergy_text = section_after_heading(tree, "p, h2, h3", r"^allergy advice$")
        nav = tree.css_first('nav[aria-label="Breadcrumbs section"]')
        if nav is not None:
            for st in nav.css("style"):
                st.decompose()
            p.breadcrumbs = [c for c in (clean(li.text()).strip("/ ") for li in nav.css("li"))
                             if c and c.lower() != "home" and c != p.name]
        m = re.search(r"/groceries/product/([^/]+)/", url)
        if m:  # Asda product pages carry no category trail; the sitemap URL's category slug is the best proxy
            p.breadcrumbs = [m.group(1).replace("-", " ")] + p.breadcrumbs
        diet = [section_after_heading(tree, "p.chakra-text", rx) for rx in (r"^lifestyle$", r"^features$")]
        p.labels = find_labels(*diet)
        return p


ADAPTERS = {a.name: a for a in (Tesco(), Sainsburys(), Morrisons(), Asda())}

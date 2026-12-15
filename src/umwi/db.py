"""SQLite storage: products, fetch_log, classification."""
from __future__ import annotations

import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

DB = Path(__file__).resolve().parents[2] / "data" / "study.db"
MISSING_DB = ("data/study.db not found: run phase1, phase2 and phase2b with your own key first; "
              "this costs credits and gives a new snapshot")

SCHEMA = """
CREATE TABLE IF NOT EXISTS fetch_log (
    id INTEGER PRIMARY KEY,
    url TEXT, retailer TEXT, status INTEGER, credits INTEGER,
    fetched_at TEXT, elapsed REAL, error TEXT, params TEXT, raw_path TEXT
);
CREATE INDEX IF NOT EXISTS ix_fetch_url ON fetch_log(url);
CREATE TABLE IF NOT EXISTS products (
    retailer TEXT, product_id TEXT, url TEXT, name TEXT, brand TEXT, is_own_label INTEGER,
    price REAL, breadcrumbs TEXT, labels TEXT, ingredients_text TEXT, ingredients_status TEXT,
    matched_terms TEXT, matched_term_count INTEGER, flags TEXT, first_seen TEXT, last_fetched TEXT,
    match_source TEXT, listing_name TEXT, listing_category TEXT, listing_terms TEXT,
    name_verified INTEGER, segment TEXT, excluded_reason TEXT,
    PRIMARY KEY (retailer, product_id)
);
CREATE TABLE IF NOT EXISTS search_log (
    retailer TEXT, term TEXT, query TEXT, page INTEGER, url TEXT, results INTEGER, name_matches INTEGER,
    total_reported INTEGER, stopped_reason TEXT, fetched_at TEXT
);
CREATE TABLE IF NOT EXISTS classification (
    retailer TEXT, product_id TEXT, grp TEXT, subtype TEXT, reason TEXT, flags TEXT, method_version TEXT,
    PRIMARY KEY (retailer, product_id)
);
"""


EXTRA_COLUMNS = {"products": ["sku TEXT", "may_contain_text TEXT", "name_has_flavour_word INTEGER",
                             "category_path TEXT", "page_name TEXT", "fetch_status INTEGER", "parse_error TEXT"]}

CATALOGUE = """
CREATE TABLE IF NOT EXISTS tesco_catalogue (
    product_id TEXT PRIMARY KEY, name TEXT, category_path TEXT, segment TEXT, matched_terms TEXT,
    fetch_status INTEGER, checked_at TEXT
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def require_db() -> None:
    """Exit non-zero, without creating anything, when the study database is missing."""
    if not DB.is_file():
        print(MISSING_DB, file=sys.stderr)
        raise SystemExit(2)


def open_existing() -> sqlite3.Connection:
    """Plain connection to an existing database (read/write); never creates the file."""
    require_db()
    return sqlite3.connect(DB)


def connect(create: bool = False) -> sqlite3.Connection:
    """Connection with schema migrations. Only the fetching steps pass create=True."""
    if not create:
        require_db()
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA + CATALOGUE)
    for table, cols in EXTRA_COLUMNS.items():
        have = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
        for col in cols:
            if col.split()[0] not in have:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {col}")
    c.commit()
    return c


def log_fetch(c, **kw):
    c.execute(
        "INSERT INTO fetch_log(url,retailer,status,credits,fetched_at,elapsed,error,params,raw_path)"
        " VALUES(:url,:retailer,:status,:credits,:fetched_at,:elapsed,:error,:params,:raw_path)",
        {**kw, "fetched_at": now()},
    )
    c.commit()


def last_ok_fetch(c, url):
    return c.execute(
        "SELECT * FROM fetch_log WHERE url=? AND status BETWEEN 200 AND 298 ORDER BY id DESC LIMIT 1", (url,)
    ).fetchone()

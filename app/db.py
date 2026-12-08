"""SQLite storage: seen listings, price history (comparables), deals."""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS listings (
    source TEXT, ext_id TEXT, watch TEXT, title TEXT, price REAL,
    seen_at REAL, PRIMARY KEY (source, ext_id)
);
CREATE INDEX IF NOT EXISTS idx_listings_watch ON listings(watch, seen_at);
CREATE TABLE IF NOT EXISTS deals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT, ext_id TEXT, watch TEXT, title TEXT, url TEXT, photo TEXT,
    condition TEXT, brand TEXT, size TEXT,
    buy_price REAL, buy_cost REAL, market_median REAL, resale_est REAL,
    net_margin REAL, lbc_price REAL, lbc_category TEXT,
    status TEXT DEFAULT 'new',          -- new | bought | listed | sold | skipped
    sold_price REAL, created_at REAL, updated_at REAL,
    UNIQUE(source, ext_id)
);
"""


class DB:
    def __init__(self, path: str):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    # --- listings / comparables -------------------------------------------
    def is_seen(self, source: str, ext_id: str) -> bool:
        return self.conn.execute(
            "SELECT 1 FROM listings WHERE source=? AND ext_id=?", (source, ext_id)
        ).fetchone() is not None

    def add_listing(self, source, ext_id, watch, title, price):
        self.conn.execute(
            "INSERT OR IGNORE INTO listings VALUES (?,?,?,?,?,?)",
            (source, ext_id, watch, title, price, time.time()),
        )
        self.conn.commit()

    def recent_prices(self, watch: str, days: int = 30) -> list[float]:
        since = time.time() - days * 86400
        rows = self.conn.execute(
            "SELECT price FROM listings WHERE watch=? AND seen_at>=? AND price>0",
            (watch, since),
        ).fetchall()
        return [r["price"] for r in rows]

    # --- deals ------------------------------------------------------------
    def add_deal(self, d: dict) -> int | None:
        d = {**d, "created_at": time.time(), "updated_at": time.time()}
        cols = ",".join(d)
        q = ",".join("?" * len(d))
        cur = self.conn.execute(f"INSERT OR IGNORE INTO deals ({cols}) VALUES ({q})", tuple(d.values()))
        self.conn.commit()
        return cur.lastrowid if cur.rowcount else None

    def get_deal(self, deal_id: int) -> dict | None:
        r = self.conn.execute("SELECT * FROM deals WHERE id=?", (deal_id,)).fetchone()
        return dict(r) if r else None

    def set_status(self, deal_id: int, status: str, sold_price: float | None = None):
        self.conn.execute(
            "UPDATE deals SET status=?, sold_price=COALESCE(?, sold_price), updated_at=? WHERE id=?",
            (status, sold_price, time.time(), deal_id),
        )
        self.conn.commit()

    def list_deals(self, status: str | None = None, limit: int = 200) -> list[dict]:
        if status:
            rows = self.conn.execute(
                "SELECT * FROM deals WHERE status=? ORDER BY created_at DESC LIMIT ?", (status, limit))
        else:
            rows = self.conn.execute("SELECT * FROM deals ORDER BY created_at DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]

    def stats(self) -> dict:
        r = self.conn.execute("""
            SELECT
              SUM(status='new') AS new, SUM(status='bought') AS bought,
              SUM(status='listed') AS listed, SUM(status='sold') AS sold,
              COALESCE(SUM(CASE WHEN status='sold' THEN sold_price - buy_cost END),0) AS profit,
              COALESCE(SUM(CASE WHEN status IN ('bought','listed') THEN buy_cost END),0) AS stock_value
            FROM deals""").fetchone()
        return {k: (r[k] or 0) for k in r.keys()}

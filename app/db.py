"""SQLite persistence: schema, migrations, and the repository API.

One connection guarded by a lock, WAL mode for crash safety, every write in a
transaction. The database lives in the user's LocalAppData and is the single
source of truth for products, prices, deals and notifications.
"""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

SCHEMA_VERSION = 4

SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    source        TEXT NOT NULL,
    external_id   TEXT NOT NULL,
    match_key     TEXT NOT NULL,
    title         TEXT NOT NULL,
    brand         TEXT,
    model         TEXT,
    category      TEXT,
    watched       INTEGER NOT NULL DEFAULT 1,
    url           TEXT,
    image_url     TEXT,
    first_seen_at TEXT NOT NULL,
    last_seen_at  TEXT NOT NULL,
    UNIQUE(source, external_id)
);
CREATE INDEX IF NOT EXISTS idx_products_match_key ON products(match_key);
CREATE INDEX IF NOT EXISTS idx_products_category  ON products(category);

CREATE TABLE IF NOT EXISTS product_specs (
    product_id INTEGER NOT NULL,
    key        TEXT    NOT NULL,
    value      TEXT,
    PRIMARY KEY (product_id, key)
);

CREATE TABLE IF NOT EXISTS offers (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id    INTEGER NOT NULL,
    source        TEXT    NOT NULL,
    seller        TEXT    NOT NULL,
    price         INTEGER NOT NULL,
    shipping_cost INTEGER DEFAULT 0,
    is_available  INTEGER DEFAULT 1,
    warranty      TEXT,
    url           TEXT,
    observed_at   TEXT    NOT NULL,
    offer_hash    TEXT    NOT NULL UNIQUE
);
CREATE INDEX IF NOT EXISTS idx_offers_product  ON offers(product_id);
CREATE INDEX IF NOT EXISTS idx_offers_observed ON offers(observed_at);

CREATE TABLE IF NOT EXISTS price_snapshots (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id  INTEGER NOT NULL,
    source      TEXT,
    price       INTEGER NOT NULL,
    captured_at TEXT NOT NULL,
    day         TEXT NOT NULL,
    UNIQUE(product_id, source, day)
);
CREATE INDEX IF NOT EXISTS idx_snapshots_product ON price_snapshots(product_id);

CREATE TABLE IF NOT EXISTS deals (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id     INTEGER NOT NULL,
    level          TEXT    NOT NULL,
    discount_pct   REAL,
    current_price  INTEGER,
    reference_price INTEGER,
    lowest_price   INTEGER,
    seller         TEXT,
    evidence_count INTEGER DEFAULT 0,
    reason_fa      TEXT,
    reasons        TEXT,
    match_kind     TEXT,
    created_at     TEXT    NOT NULL,
    fingerprint    TEXT    NOT NULL UNIQUE
);
CREATE INDEX IF NOT EXISTS idx_deals_level ON deals(level, created_at);

CREATE TABLE IF NOT EXISTS notifications (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    deal_id INTEGER,
    channel TEXT NOT NULL,
    title   TEXT,
    sent_at TEXT NOT NULL,
    success INTEGER DEFAULT 0,
    error   TEXT
);
CREATE INDEX IF NOT EXISTS idx_notifications_sent ON notifications(sent_at);

CREATE TABLE IF NOT EXISTS scan_runs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    source      TEXT NOT NULL,
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    status      TEXT,
    items_found INTEGER DEFAULT 0,
    error       TEXT
);
CREATE INDEX IF NOT EXISTS idx_scan_runs_source ON scan_runs(source, started_at);

CREATE TABLE IF NOT EXISTS app_state (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS seller_blocklist (
    seller TEXT PRIMARY KEY,
    reason TEXT
);

CREATE TABLE IF NOT EXISTS logs (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    ts      TEXT NOT NULL,
    level   TEXT NOT NULL,
    source  TEXT,
    message TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_logs_ts ON logs(ts);

"""


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


# Sellers that are really the Digikala shop, whichever comparison site listed them.
_DIGIKALA_SELLERS = {"دیجی کالا", "دیجی‌کالا", "دیجیکالا", "digikala", "digikala.com"}


def _price_source(source: str | None, seller: str | None) -> str:
    """Attribute an offer to the *site* the user asked to compare."""
    site = (source or "").strip().lower()
    shop = (seller or "").replace("\u200c", " ").strip().lower()
    if shop in _DIGIKALA_SELLERS:
        return "digikala"
    return site


class Database:
    """Thread-safe SQLite wrapper used by the whole application."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False, timeout=30)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._migrate()

    # ------------------------------------------------------------------ #
    def _migrate(self) -> None:
        with self._lock, self._conn:
            self._conn.executescript(SCHEMA)
            row = self._conn.execute("SELECT MAX(version) v FROM schema_version").fetchone()
            current = row["v"] if row and row["v"] else 0
            if current < 2:
                self._add_watched_column()
            if current < 3:
                self._reset_deals_for_lowest_reference()
            if current < SCHEMA_VERSION:
                self._conn.execute(
                    "INSERT INTO schema_version(version) VALUES (?)", (SCHEMA_VERSION,)
                )

    def _add_watched_column(self) -> None:
        """Schema v2: the per-product monitoring switch.

        Databases created by v1 get the column added in place; its default of 1
        keeps every existing product monitored until the user says otherwise.
        """
        cols = {r["name"] for r in self._conn.execute("PRAGMA table_info(products)")}
        if "watched" not in cols:
            self._conn.execute(
                "ALTER TABLE products ADD COLUMN watched INTEGER NOT NULL DEFAULT 1"
            )

    def _reset_deals_for_lowest_reference(self) -> None:
        """Schema v3: the discount benchmark is now the cheapest market offer.

        Deals recorded against the old median benchmark (and their accepted
        alerts) are no longer valid; the next scan re-evaluates every product
        against the new reference and records fresh deals.
        """
        self._conn.execute("DELETE FROM deals")

    @contextmanager
    def transaction(self):
        with self._lock, self._conn:
            yield self._conn

    def _exec(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(sql, tuple(params))

    def _many(self, sql: str, rows: Iterable[Iterable[Any]]) -> None:
        with self._lock, self._conn:
            self._conn.executemany(sql, rows)

    def _rows(self, sql: str, params: Iterable[Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, tuple(params)).fetchall()

    def _one(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute(sql, tuple(params)).fetchone()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ------------------------------------------------------------------ #
    # Products
    # ------------------------------------------------------------------ #
    def upsert_product(self, p: dict[str, Any]) -> int:
        ts = utcnow()
        with self._lock, self._conn:
            cur = self._conn.execute(
                """INSERT INTO products
                       (source, external_id, match_key, title, brand, model, category,
                        url, image_url, first_seen_at, last_seen_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(source, external_id) DO UPDATE SET
                       match_key=excluded.match_key,
                       title=excluded.title,
                       brand=excluded.brand,
                       model=excluded.model,
                       category=excluded.category,
                       url=COALESCE(excluded.url, products.url),
                       image_url=COALESCE(excluded.image_url, products.image_url),
                       last_seen_at=excluded.last_seen_at""",
                (
                    p["source"], p["external_id"], p["match_key"], p["title"],
                    p.get("brand"), p.get("model"), p.get("category"),
                    p.get("url"), p.get("image_url"), ts, ts,
                ),
            )
            if cur.rowcount == 0:
                row = self._conn.execute(
                    "SELECT id FROM products WHERE source=? AND external_id=?",
                    (p["source"], p["external_id"]),
                ).fetchone()
                return int(row["id"])
            row = self._conn.execute(
                "SELECT id FROM products WHERE source=? AND external_id=?",
                (p["source"], p["external_id"]),
            ).fetchone()
            return int(row["id"])

    def set_specs(self, product_id: int, specs: dict[str, Any]) -> None:
        if not specs:
            return
        self._many(
            "INSERT OR REPLACE INTO product_specs(product_id, key, value) VALUES (?,?,?)",
            [(product_id, str(k), str(v)) for k, v in specs.items()],
        )

    def product_specs(self, product_id: int) -> list[dict[str, Any]]:
        rows = self._rows(
            "SELECT key, value FROM product_specs WHERE product_id=? ORDER BY key",
            (product_id,),
        )
        return [dict(r) for r in rows]

    def clear_logs(self) -> int:
        with self._lock, self._conn:
            cur = self._conn.execute("DELETE FROM logs")
            return cur.rowcount or 0

    def get_product(self, product_id: int) -> dict[str, Any] | None:
        row = self._one("SELECT * FROM products WHERE id=?", (product_id,))
        return dict(row) if row else None

    def find_product_by_external(self, source: str, external_id: str) -> dict[str, Any] | None:
        row = self._one(
            "SELECT * FROM products WHERE source=? AND external_id=?",
            (source, external_id),
        )
        return dict(row) if row else None

    def set_product_watched(self, product_id: int, watched: bool) -> None:
        """Turn monitoring of one product on or off. Persists across restarts."""
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE products SET watched=? WHERE id=?",
                (1 if watched else 0, int(product_id)),
            )

    def find_products_by_match_key(self, match_key: str) -> list[dict[str, Any]]:
        rows = self._rows("SELECT * FROM products WHERE match_key=?", (match_key,))
        return [dict(r) for r in rows]

    def list_products(
        self,
        search: str = "",
        category: str | None = None,
        source: str | None = None,
        watched: bool | None = None,
        limit: int = 300,
    ) -> list[dict[str, Any]]:
        sql = ["SELECT p.*,",
               " (SELECT COUNT(*) FROM offers o WHERE o.product_id=p.id) AS offer_count,",
               " (SELECT MIN(price) FROM price_snapshots s WHERE s.product_id=p.id) AS min_price,",
               " (SELECT price FROM price_snapshots s WHERE s.product_id=p.id",
               "   ORDER BY captured_at DESC LIMIT 1) AS last_price",
               "FROM products p WHERE 1=1"]
        params: list[Any] = []
        if search:
            sql.append(" AND p.title LIKE ?")
            params.append(f"%{search}%")
        if category:
            sql.append(" AND p.category=?")
            params.append(category)
        if source:
            sql.append(" AND p.source=?")
            params.append(source)
        if watched is not None:
            sql.append(" AND p.watched=?")
            params.append(1 if watched else 0)
        sql.append(" ORDER BY p.last_seen_at DESC LIMIT ?")
        params.append(limit)
        return [dict(r) for r in self._rows(" ".join(sql), params)]

    # ------------------------------------------------------------------ #
    # Offers & history
    # ------------------------------------------------------------------ #
    def add_offers(self, product_id: int, offers: list[dict[str, Any]]) -> int:
        if not offers:
            return 0
        rows = [
            (
                product_id, o["source"], o["seller"], int(o["price"]),
                int(o.get("shipping_cost") or 0),
                1 if o.get("is_available", True) else 0,
                o.get("warranty"), o.get("url"), o.get("observed_at") or utcnow(),
                o["offer_hash"],
            )
            for o in offers
        ]
        with self._lock, self._conn:
            cur = self._conn.executemany(
                """INSERT OR IGNORE INTO offers
                   (product_id, source, seller, price, shipping_cost, is_available,
                    warranty, url, observed_at, offer_hash)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                rows,
            )
            return cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0

    def offers_for_product(self, product_id: int, limit: int = 60) -> list[dict[str, Any]]:
        rows = self._rows(
            """SELECT o.* FROM offers o
               JOIN (
                   SELECT source, seller, MAX(observed_at) AS ts
                   FROM offers WHERE product_id=? GROUP BY source, seller
               ) latest
                 ON latest.source = o.source AND latest.seller = o.seller
                AND latest.ts = o.observed_at
               WHERE o.product_id=?
               ORDER BY o.price ASC LIMIT ?""",
            (product_id, product_id, limit),
        )
        return [dict(r) for r in rows]

    def offers_for_match_key(self, match_key: str, limit: int = 200) -> list[dict[str, Any]]:
        rows = self._rows(
            """SELECT o.* FROM offers o
               JOIN products p ON p.id = o.product_id
               WHERE p.match_key=? ORDER BY o.observed_at DESC LIMIT ?""",
            (match_key, limit),
        )
        return [dict(r) for r in rows]

    def source_prices(self, match_keys: Iterable[str]) -> dict[str, dict[str, int]]:
        """Cheapest known price per site for each matched product group.

        Market offers are the evidence collected from Torob / Technolife /
        Emalls; price snapshots cover the products discovered on Digikala and
        Technolife themselves. The result is keyed by ``match_key`` and then by
        site (``digikala``, ``technolife``, ``torob``, ``emalls`` …).
        """
        keys = [k for k in dict.fromkeys(match_keys or []) if k]
        if not keys:
            return {}
        marks = ",".join("?" * len(keys))
        out: dict[str, dict[str, int]] = {}

        offer_rows = self._rows(
            f"""SELECT p.match_key AS mk, o.source AS source, o.seller AS seller,
                       o.price AS price
                FROM offers o
                JOIN products p ON p.id = o.product_id
                JOIN (
                    SELECT product_id, source, seller, MAX(observed_at) AS ts
                    FROM offers GROUP BY product_id, source, seller
                ) latest
                  ON latest.product_id = o.product_id
                 AND latest.source = o.source
                 AND latest.seller = o.seller
                 AND latest.ts = o.observed_at
                WHERE p.match_key IN ({marks}) AND o.is_available=1 AND o.price>0""",
            keys,
        )
        snap_rows = self._rows(
            f"""SELECT p.match_key AS mk, p.source AS source, NULL AS seller,
                       s.price AS price
                FROM products p
                JOIN price_snapshots s ON s.product_id = p.id
                WHERE p.match_key IN ({marks})
                  AND s.captured_at = (
                      SELECT MAX(x.captured_at) FROM price_snapshots x
                      WHERE x.product_id = p.id)
                """,
            keys,
        )

        for row in list(offer_rows) + list(snap_rows):
            key = _price_source(row["source"], row["seller"])
            price = int(row["price"] or 0)
            if not key or price <= 0:
                continue
            group = out.setdefault(str(row["mk"]), {})
            group[key] = min(group.get(key, price), price)
        return out

    def snapshot_price(self, product_id: int, source: str, price: int, day: str | None = None) -> None:
        ts = utcnow()
        day = day or ts[:10]
        with self._lock, self._conn:
            self._conn.execute(
                """INSERT INTO price_snapshots(product_id, source, price, captured_at, day)
                   VALUES (?,?,?,?,?)
                   ON CONFLICT(product_id, source, day) DO UPDATE SET
                       price=excluded.price, captured_at=excluded.captured_at""",
                (product_id, source, int(price), ts, day),
            )

    def price_history(self, product_id: int, days: int = 365) -> list[dict[str, Any]]:
        cutoff = (now_utc() - timedelta(days=days)).isoformat(timespec="seconds")
        rows = self._rows(
            """SELECT * FROM price_snapshots WHERE product_id=? AND captured_at>=?
               ORDER BY captured_at ASC""",
            (product_id, cutoff),
        )
        return [dict(r) for r in rows]

    def historical_market_median(self, match_key: str, days: int = 90,
                                 before: str | None = None) -> float | None:
        """Median of previously observed *seller offer* prices for a product group.

        This is the application's own historical market reference. It is built
        from marketplace offers, never from a single deal price, so a discount
        cannot inflate or deflate its own reference.
        """
        if not match_key:
            return None
        cutoff = (now_utc() - timedelta(days=days)).isoformat(timespec="seconds")
        sql = [
            "SELECT o.price FROM offers o",
            "JOIN products p ON p.id = o.product_id",
            "WHERE p.match_key = ? AND o.is_available = 1 AND o.price > 0",
            "AND o.observed_at >= ?",
        ]
        params: list[Any] = [match_key, cutoff]
        if before:
            sql.append("AND o.observed_at < ?")
            params.append(before)
        sql.append("ORDER BY o.observed_at DESC LIMIT 40")
        prices = sorted(int(r["price"]) for r in self._rows(" ".join(sql), params))
        if not prices:
            return None
        n = len(prices)
        mid = n // 2
        return float(prices[mid]) if n % 2 else (prices[mid - 1] + prices[mid]) / 2.0

    def historical_median(self, product_id: int, days: int = 90) -> float | None:
        cutoff = (now_utc() - timedelta(days=days)).isoformat(timespec="seconds")
        row = self._one(
            """SELECT AVG(price) AS avg_price, COUNT(*) AS n
               FROM (SELECT price FROM price_snapshots
                     WHERE product_id=? AND captured_at>=? ORDER BY captured_at DESC LIMIT 30)""",
            (product_id, cutoff),
        )
        if not row or not row["n"]:
            return None
        prices = [
            r["price"]
            for r in self._rows(
                """SELECT price FROM price_snapshots WHERE product_id=? AND captured_at>=?
                   ORDER BY captured_at DESC LIMIT 30""",
                (product_id, cutoff),
            )
        ]
        if not prices:
            return None
        prices = sorted(prices)
        n = len(prices)
        mid = n // 2
        return float(prices[mid]) if n % 2 else (prices[mid - 1] + prices[mid]) / 2.0

    # ------------------------------------------------------------------ #
    # Deals & notifications
    # ------------------------------------------------------------------ #
    def save_deal(self, d: dict[str, Any]) -> tuple[int, bool]:
        """Insert a deal; returns (deal_id, is_new). Fingerprint suppresses duplicates."""
        with self._lock, self._conn:
            cur = self._conn.execute(
                """INSERT OR IGNORE INTO deals
                   (product_id, level, discount_pct, current_price, reference_price,
                    lowest_price, seller, evidence_count, reason_fa, reasons,
                    match_kind, created_at, fingerprint)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    d["product_id"], d["level"], d.get("discount_pct"),
                    d.get("current_price"), d.get("reference_price"),
                    d.get("lowest_price"), d.get("seller"), d.get("evidence_count", 0),
                    d.get("reason_fa"), d.get("reasons"), d.get("match_kind"),
                    d.get("created_at") or utcnow(), d["fingerprint"],
                ),
            )
            if cur.rowcount == 0:
                row = self._conn.execute(
                    "SELECT id FROM deals WHERE fingerprint=?", (d["fingerprint"],)
                ).fetchone()
                return (int(row["id"]), False)
            row = self._conn.execute(
                "SELECT id FROM deals WHERE fingerprint=?", (d["fingerprint"],)
            ).fetchone()
            return (int(row["id"]), True)

    def list_deals(
        self,
        level: str | None = None,
        limit: int = 100,
        include_none: bool = False,
        only_watched: bool = True,
    ) -> list[dict[str, Any]]:
        sql = [
            """SELECT d.*, p.title, p.brand, p.model, p.category, p.url, p.image_url,
                      p.source, p.match_key
               FROM deals d JOIN products p ON p.id = d.product_id WHERE 1=1"""
        ]
        params: list[Any] = []
        if level:
            sql.append(" AND d.level=?")
            params.append(level)
        if not include_none:
            sql.append(" AND d.level != 'none'")
        if only_watched:
            sql.append(" AND p.watched = 1")
        sql.append(" ORDER BY d.created_at DESC, d.discount_pct DESC LIMIT ?")
        params.append(limit)
        return [dict(r) for r in self._rows("".join(sql), params)]

    def deal_fingerprint_exists(self, fingerprint: str) -> bool:
        return self._one("SELECT 1 FROM deals WHERE fingerprint=?", (fingerprint,)) is not None

    def add_notification(self, deal_id: int | None, channel: str, title: str,
                         success: bool, error: str | None = None) -> int:
        with self._lock, self._conn:
            cur = self._conn.execute(
                """INSERT INTO notifications(deal_id, channel, title, sent_at, success, error)
                   VALUES (?,?,?,?,?,?)""",
                (deal_id, channel, title, utcnow(), 1 if success else 0, error),
            )
            return int(cur.lastrowid)

    def list_notifications(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self._rows(
            "SELECT * FROM notifications ORDER BY sent_at DESC LIMIT ?", (limit,)
        )
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------ #
    # Scans, state, settings, logs
    # ------------------------------------------------------------------ #
    def start_scan(self, source: str) -> int:
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT INTO scan_runs(source, started_at, status) VALUES (?,?,?)",
                (source, utcnow(), "running"),
            )
            return int(cur.lastrowid)

    def finish_scan(self, scan_id: int, status: str, items: int = 0, error: str | None = None) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                """UPDATE scan_runs SET finished_at=?, status=?, items_found=?, error=?
                   WHERE id=?""",
                (utcnow(), status, items, error, scan_id),
            )

    def close_stale_scans(self, reason: str = "اسکن پیش از پایان متوقف شد") -> int:
        """Close scan rows left in 'running' by a crash or a killed process.

        A scan that was interrupted can never finish, so it would stay
        'running' for ever and make every later report look stuck. Called once
        at startup, before the scheduler starts.
        """
        with self._lock, self._conn:
            cur = self._conn.execute(
                """UPDATE scan_runs SET status='failed', finished_at=?, error=?
                   WHERE status='running'""",
                (utcnow(), reason),
            )
            return int(cur.rowcount or 0)

    def last_scan(self, source: str) -> dict[str, Any] | None:
        row = self._one(
            "SELECT * FROM scan_runs WHERE source=? AND status != 'running' "
            "ORDER BY started_at DESC LIMIT 1",
            (source,),
        )
        return dict(row) if row else None

    def recent_scans(self, limit: int = 40) -> list[dict[str, Any]]:
        rows = self._rows("SELECT * FROM scan_runs ORDER BY started_at DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]

    def running_scan_count(self) -> int:
        """How many scan rows are still marked as running."""
        row = self._one("SELECT COUNT(*) FROM scan_runs WHERE status='running'")
        return int(row[0]) if row and row[0] is not None else 0

    def running_scans(self) -> list[dict[str, Any]]:
        rows = self._rows(
            "SELECT * FROM scan_runs WHERE status='running' ORDER BY started_at"
        )
        return [dict(r) for r in rows]

    def set_state(self, key: str, value: Any) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO app_state(key, value) VALUES (?,?)",
                (key, str(value)),
            )

    def get_state(self, key: str, default: Any = None) -> Any:
        row = self._one("SELECT value FROM app_state WHERE key=?", (key,))
        return row["value"] if row else default

    def set_setting(self, key: str, value: Any) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO settings(key, value) VALUES (?,?)", (key, str(value))
            )

    def get_setting(self, key: str, default: Any = None) -> Any:
        row = self._one("SELECT value FROM settings WHERE key=?", (key,))
        return row["value"] if row else default

    def all_settings(self) -> dict[str, str]:
        return {r["key"]: r["value"] for r in self._rows("SELECT key, value FROM settings")}

    def add_blocked_seller(self, seller: str, reason: str = "") -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO seller_blocklist(seller, reason) VALUES (?,?)",
                (seller, reason),
            )

    def remove_blocked_seller(self, seller: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM seller_blocklist WHERE seller=?", (seller,))

    def blocked_sellers(self) -> dict[str, str]:
        return {r["seller"]: (r["reason"] or "") for r in
                self._rows("SELECT seller, reason FROM seller_blocklist")}

    def add_log(self, level: str, message: str, source: str | None = None) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO logs(ts, level, source, message) VALUES (?,?,?,?)",
                (utcnow(), level, source, message[:4000]),
            )

    def list_logs(self, limit: int = 300, level: str | None = None) -> list[dict[str, Any]]:
        if level:
            rows = self._rows(
                "SELECT * FROM logs WHERE level=? ORDER BY ts DESC LIMIT ?", (level, limit)
            )
        else:
            rows = self._rows("SELECT * FROM logs ORDER BY ts DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]

    def prune_logs(self, keep_days: int = 30) -> int:
        cutoff = (now_utc() - timedelta(days=keep_days)).isoformat(timespec="seconds")
        with self._lock, self._conn:
            cur = self._conn.execute("DELETE FROM logs WHERE ts<=?", (cutoff,))
            return cur.rowcount or 0

    # ------------------------------------------------------------------ #
    def stats(self) -> dict[str, Any]:
        def scalar(sql: str, params: tuple = ()) -> int:
            row = self._one(sql, params)
            return int(row[0]) if row and row[0] is not None else 0

        return {
            "products": scalar("SELECT COUNT(*) FROM products"),
            "unwatched": scalar("SELECT COUNT(*) FROM products WHERE watched=0"),
            "confirmed": scalar("SELECT COUNT(*) FROM deals d JOIN products p "
                                "ON p.id=d.product_id WHERE d.level='confirmed' "
                                "AND p.watched=1"),
            "potential": scalar("SELECT COUNT(*) FROM deals d JOIN products p "
                                "ON p.id=d.product_id WHERE d.level='potential' "
                                "AND p.watched=1"),
            "offers": scalar("SELECT COUNT(*) FROM offers"),
            "snapshots": scalar("SELECT COUNT(*) FROM price_snapshots"),
            "notifications": scalar("SELECT COUNT(*) FROM notifications"),
            "by_source": {
                r["source"]: r["n"]
                for r in self._rows("SELECT source, COUNT(*) n FROM products GROUP BY source")
            },
        }

    def backup_to(self, dest: str | Path) -> Path:
        """Consistent online backup (handles WAL correctly)."""
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            target = sqlite3.connect(str(dest))
            try:
                self._conn.backup(target)
            finally:
                target.close()
        return dest

    def restore_from(self, src: str | Path) -> None:
        src = Path(src)
        if not src.exists():
            raise FileNotFoundError(str(src))
        with self._lock:
            source = sqlite3.connect(str(src))
            try:
                source.backup(self._conn)
            finally:
                source.close()

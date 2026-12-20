from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional

from app.models import (
    STORE_LABELS,
    CategoryCount,
    NormalizedProduct,
    StoreId,
    StoreStats,
    SubcategoryCount,
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


class Database:
    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        self.refresh_existing_normalization()

    def refresh_existing_normalization(self) -> None:
        from app.services.brands import extract_canonical_brand
        from app.services.normalizer import classify_category, fix_mixed_cyrillic

        with self._connect() as conn:
            rows = conn.execute(
                "SELECT store, external_id, title, brand, category_unified, subcategory, category_raw FROM products"
            ).fetchall()
            if not rows:
                return
            updates = []
            for r in rows:
                clean_title = fix_mixed_cyrillic(r["title"])
                clean_raw_brand = fix_mixed_cyrillic(r["brand"]) if r["brand"] else None
                new_brand = extract_canonical_brand(clean_title, clean_raw_brand)
                new_cat, new_subcat = classify_category(r["category_raw"], clean_title)
                if (
                    clean_title != r["title"]
                    or new_brand != r["brand"]
                    or new_cat != r["category_unified"]
                    or new_subcat != r["subcategory"]
                ):
                    search_text = " ".join(
                        p
                        for p in [
                            clean_title,
                            new_brand or "",
                            new_cat,
                            new_subcat,
                            r["category_raw"] or "",
                        ]
                        if p
                    ).lower()
                    updates.append(
                        (
                            clean_title,
                            new_brand,
                            new_cat,
                            new_subcat,
                            search_text,
                            r["store"],
                            r["external_id"],
                        )
                    )
            if updates:
                conn.executemany(
                    """
                    UPDATE products
                    SET title = ?, brand = ?, category_unified = ?, subcategory = ?, search_text = ?
                    WHERE store = ? AND external_id = ?
                    """,
                    updates,
                )

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS products (
                    store TEXT NOT NULL,
                    external_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    brand TEXT,
                    category_raw TEXT,
                    category_unified TEXT NOT NULL,
                    subcategory TEXT NOT NULL DEFAULT 'Інше',
                    price REAL NOT NULL,
                    old_price REAL,
                    discount_pct INTEGER NOT NULL DEFAULT 0,
                    savings_uah REAL NOT NULL DEFAULT 0.0,
                    ratio_hint TEXT,
                    quantity_value REAL NOT NULL,
                    quantity_unit TEXT NOT NULL,
                    quantity_display TEXT NOT NULL,
                    base_unit TEXT NOT NULL,
                    unit_price REAL NOT NULL,
                    old_unit_price REAL,
                    promo_until TEXT,
                    image_url TEXT,
                    product_url TEXT,
                    in_stock INTEGER NOT NULL DEFAULT 1,
                    is_promo INTEGER NOT NULL DEFAULT 1,
                    search_text TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (store, external_id)
                );

                CREATE INDEX IF NOT EXISTS idx_products_store ON products(store);
                CREATE INDEX IF NOT EXISTS idx_products_discount ON products(discount_pct DESC);
                CREATE INDEX IF NOT EXISTS idx_products_unit_price ON products(unit_price ASC);
                CREATE INDEX IF NOT EXISTS idx_products_category ON products(category_unified);

                CREATE TABLE IF NOT EXISTS price_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    store TEXT NOT NULL,
                    external_id TEXT NOT NULL,
                    price REAL NOT NULL,
                    old_price REAL,
                    recorded_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_price_history_item
                    ON price_history(store, external_id, id DESC);

                CREATE TABLE IF NOT EXISTS sync_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    store TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    finished_at TEXT NOT NULL,
                    status TEXT NOT NULL,
                    items_count INTEGER NOT NULL DEFAULT 0,
                    promo_count INTEGER NOT NULL DEFAULT 0,
                    message TEXT NOT NULL DEFAULT ''
                );

                CREATE INDEX IF NOT EXISTS idx_sync_runs_store
                    ON sync_runs(store, id DESC);
                """
            )
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(products)").fetchall()
            }
            if "subcategory" not in cols:
                conn.execute(
                    "ALTER TABLE products ADD COLUMN subcategory TEXT NOT NULL DEFAULT 'Інше'"
                )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_products_cat_subcat ON products(category_unified, subcategory)"
            )

    def upsert_products(self, products: Iterable[NormalizedProduct]) -> int:
        items = list(products)
        if not items:
            return 0
        now = utc_now_iso()
        with self._connect() as conn:
            for item in items:
                updated_at = item.updated_at or now
                search_text = " ".join(
                    part for part in [item.title, item.brand or "", item.category_unified, item.category_raw or ""] if part
                ).lower()

                prev = conn.execute(
                    "SELECT price, old_price FROM products WHERE store = ? AND external_id = ?",
                    (item.store, item.external_id),
                ).fetchone()

                if prev is None or abs(float(prev["price"]) - item.price) > 0.001:
                    conn.execute(
                        """
                        INSERT INTO price_history (store, external_id, price, old_price, recorded_at)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (item.store, item.external_id, item.price, item.old_price, updated_at),
                    )

                conn.execute(
                    """
                    INSERT INTO products (
                        store, external_id, title, brand, category_raw, category_unified, subcategory,
                        price, old_price, discount_pct, savings_uah, ratio_hint,
                        quantity_value, quantity_unit, quantity_display, base_unit,
                        unit_price, old_unit_price, promo_until, image_url, product_url,
                        in_stock, is_promo, search_text, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(store, external_id) DO UPDATE SET
                        title=excluded.title,
                        brand=excluded.brand,
                        category_raw=excluded.category_raw,
                        category_unified=excluded.category_unified,
                        subcategory=excluded.subcategory,
                        price=excluded.price,
                        old_price=excluded.old_price,
                        discount_pct=excluded.discount_pct,
                        savings_uah=excluded.savings_uah,
                        ratio_hint=excluded.ratio_hint,
                        quantity_value=excluded.quantity_value,
                        quantity_unit=excluded.quantity_unit,
                        quantity_display=excluded.quantity_display,
                        base_unit=excluded.base_unit,
                        unit_price=excluded.unit_price,
                        old_unit_price=excluded.old_unit_price,
                        promo_until=excluded.promo_until,
                        image_url=excluded.image_url,
                        product_url=excluded.product_url,
                        in_stock=excluded.in_stock,
                        is_promo=excluded.is_promo,
                        search_text=excluded.search_text,
                        updated_at=excluded.updated_at
                    """,
                    (
                        item.store,
                        item.external_id,
                        item.title,
                        item.brand,
                        item.category_raw,
                        item.category_unified,
                        item.subcategory,
                        item.price,
                        item.old_price,
                        item.discount_pct or 0,
                        item.savings_uah,
                        item.ratio_hint,
                        item.quantity_value,
                        item.quantity_unit,
                        item.quantity_display,
                        item.base_unit,
                        item.unit_price,
                        item.old_unit_price,
                        item.promo_until,
                        item.image_url,
                        item.product_url,
                        1 if item.in_stock else 0,
                        1 if item.is_promo else 0,
                        search_text,
                        updated_at,
                    ),
                )
        return len(items)

    def record_sync_run(
        self,
        store: StoreId,
        started_at: str,
        finished_at: str,
        status: str,
        items_count: int,
        promo_count: int,
        message: str = "",
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO sync_runs (store, started_at, finished_at, status, items_count, promo_count, message)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (store, started_at, finished_at, status, items_count, promo_count, message),
            )

    @staticmethod
    def _row_to_product(row: sqlite3.Row) -> NormalizedProduct:
        store = row["store"]
        return NormalizedProduct(
            store=store,
            store_label=STORE_LABELS.get(store, store),
            external_id=row["external_id"],
            title=row["title"],
            brand=row["brand"],
            category_raw=row["category_raw"],
            category_unified=row["category_unified"],
            subcategory=row["subcategory"] if "subcategory" in row.keys() else "Інше",
            price=float(row["price"]),
            old_price=float(row["old_price"]) if row["old_price"] is not None else None,
            discount_pct=int(row["discount_pct"]),
            savings_uah=float(row["savings_uah"]),
            ratio_hint=row["ratio_hint"],
            quantity_value=float(row["quantity_value"]),
            quantity_unit=row["quantity_unit"],
            quantity_display=row["quantity_display"],
            base_unit=row["base_unit"],
            unit_price=float(row["unit_price"]),
            old_unit_price=float(row["old_unit_price"]) if row["old_unit_price"] is not None else None,
            promo_until=row["promo_until"],
            image_url=row["image_url"],
            product_url=row["product_url"],
            in_stock=bool(row["in_stock"]),
            is_promo=bool(row["is_promo"]),
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _build_search_clauses(
        term_groups: list[list[str]],
        exclude_terms: list[str],
    ) -> tuple[list[str], list[object]]:
        clauses: list[str] = []
        params: list[object] = []
        for group in term_groups:
            cleaned = [t.strip().lower() for t in group if t.strip()]
            if not cleaned:
                continue
            or_parts = ["search_text LIKE ?" for _ in cleaned]
            clauses.append("(" + " OR ".join(or_parts) + ")")
            params.extend(f"%{term}%" for term in cleaned)
        for ex in exclude_terms:
            ex_clean = ex.strip().lower()
            if ex_clean:
                clauses.append("search_text NOT LIKE ?")
                params.append(f"%{ex_clean}%")
        return clauses, params

    def query_discounts(
        self,
        stores: Optional[list[str]] = None,
        category: Optional[str] = None,
        subcategory: Optional[str] = None,
        brand: Optional[str] = None,
        food_only: bool = False,
        exclude_categories: Optional[list[str]] = None,
        base_unit: Optional[str] = None,
        min_discount: int = 0,
        max_price: Optional[float] = None,
        term_groups: Optional[list[list[str]]] = None,
        exclude_terms: Optional[list[str]] = None,
        promo_only: bool = True,
        sort: str = "discount_desc",
        limit: int = 48,
        offset: int = 0,
    ) -> tuple[list[NormalizedProduct], int]:
        from app.services.normalizer import NON_FOOD_CATEGORIES

        where: list[str] = ["in_stock = 1"]
        params: list[object] = []

        if promo_only:
            where.append("(is_promo = 1 OR discount_pct > 0)")
        if stores:
            placeholders = ",".join("?" for _ in stores)
            where.append(f"store IN ({placeholders})")
            params.extend(stores)
        excluded_set = set(exclude_categories or [])
        if food_only:
            excluded_set.update(NON_FOOD_CATEGORIES)
        if excluded_set:
            nf_ph = ",".join("?" for _ in excluded_set)
            where.append(f"category_unified NOT IN ({nf_ph})")
            params.extend(sorted(excluded_set))
        if category:
            where.append("category_unified = ?")
            params.append(category)
        if subcategory:
            where.append("subcategory = ?")
            params.append(subcategory)
        if brand:
            where.append("(brand = ? OR LOWER(COALESCE(brand, '')) = ?)")
            params.extend([brand.strip(), brand.strip().lower()])
        if base_unit:
            where.append("base_unit = ?")
            params.append(base_unit)
        if min_discount > 0:
            where.append("discount_pct >= ?")
            params.append(min_discount)
        if max_price is not None and max_price > 0:
            where.append("price <= ?")
            params.append(max_price)

        if term_groups or exclude_terms:
            s_clauses, s_params = self._build_search_clauses(
                term_groups or [], exclude_terms or []
            )
            where.extend(s_clauses)
            params.extend(s_params)

        order_map = {
            "discount_desc": "discount_pct DESC, savings_uah DESC, unit_price ASC",
            "discount_asc": "discount_pct ASC, unit_price ASC",
            "unit_price_asc": "unit_price ASC, discount_pct DESC",
            "unit_price_desc": "unit_price DESC, discount_pct DESC",
            "price_asc": "price ASC, unit_price ASC",
            "price_desc": "price DESC, discount_pct DESC",
            "savings_desc": "savings_uah DESC, discount_pct DESC",
            "savings_unit_desc": "COALESCE(old_unit_price - unit_price, 0) DESC, discount_pct DESC",
            "title_asc": "search_text ASC, unit_price ASC",
            "brand_asc": "CASE WHEN brand IS NULL OR brand = '' THEN 1 ELSE 0 END ASC, LOWER(COALESCE(brand, '')) ASC, unit_price ASC",
            "updated_desc": "updated_at DESC, discount_pct DESC",
        }
        order_sql = order_map.get(sort, order_map["discount_desc"])
        where_sql = " AND ".join(where)

        with self._connect() as conn:
            total = int(
                conn.execute(
                    f"SELECT COUNT(*) FROM products WHERE {where_sql}", params
                ).fetchone()[0]
            )
            rows = conn.execute(
                f"""
                SELECT * FROM products
                WHERE {where_sql}
                ORDER BY {order_sql}
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ).fetchall()

        return [self._row_to_product(r) for r in rows], total

    def query_top_brands(
        self,
        stores: Optional[list[str]] = None,
        category: Optional[str] = None,
        subcategory: Optional[str] = None,
        food_only: bool = False,
        exclude_categories: Optional[list[str]] = None,
        base_unit: Optional[str] = None,
        min_discount: int = 0,
        max_price: Optional[float] = None,
        term_groups: Optional[list[list[str]]] = None,
        exclude_terms: Optional[list[str]] = None,
        promo_only: bool = True,
        limit: int = 18,
    ) -> list[SubcategoryCount]:
        from app.services.normalizer import NON_FOOD_CATEGORIES

        where: list[str] = ["in_stock = 1", "brand IS NOT NULL", "brand != ''"]
        params: list[object] = []
        if promo_only:
            where.append("(is_promo = 1 OR discount_pct > 0)")
        if stores:
            placeholders = ",".join("?" for _ in stores)
            where.append(f"store IN ({placeholders})")
            params.extend(stores)
        excluded_set = set(exclude_categories or [])
        if food_only:
            excluded_set.update(NON_FOOD_CATEGORIES)
        if excluded_set:
            nf_ph = ",".join("?" for _ in excluded_set)
            where.append(f"category_unified NOT IN ({nf_ph})")
            params.extend(sorted(excluded_set))
        if category:
            where.append("category_unified = ?")
            params.append(category)
        if subcategory:
            where.append("subcategory = ?")
            params.append(subcategory)
        if base_unit:
            where.append("base_unit = ?")
            params.append(base_unit)
        if min_discount > 0:
            where.append("discount_pct >= ?")
            params.append(min_discount)
        if max_price is not None and max_price > 0:
            where.append("price <= ?")
            params.append(max_price)
        if term_groups or exclude_terms:
            s_clauses, s_params = self._build_search_clauses(
                term_groups or [], exclude_terms or []
            )
            where.extend(s_clauses)
            params.extend(s_params)

        where_sql = " AND ".join(where)
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT brand AS name, COUNT(*) AS cnt
                FROM products
                WHERE {where_sql}
                GROUP BY brand
                ORDER BY cnt DESC, name ASC
                LIMIT ?
                """,
                [*params, limit],
            ).fetchall()
        return [SubcategoryCount(name=r["name"], count=int(r["cnt"])) for r in rows]

    def search_for_comparison(
        self,
        term_groups: list[list[str]],
        exclude_terms: list[str],
        stores: Optional[list[str]] = None,
        promo_only: bool = False,
        limit: int = 400,
    ) -> list[NormalizedProduct]:
        where: list[str] = ["in_stock = 1"]
        params: list[object] = []
        if promo_only:
            where.append("(is_promo = 1 OR discount_pct > 0)")
        if stores:
            placeholders = ",".join("?" for _ in stores)
            where.append(f"store IN ({placeholders})")
            params.extend(stores)
        s_clauses, s_params = self._build_search_clauses(term_groups, exclude_terms)
        where.extend(s_clauses)
        params.extend(s_params)

        where_sql = " AND ".join(where)
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM products
                WHERE {where_sql}
                ORDER BY unit_price ASC, price ASC
                LIMIT ?
                """,
                [*params, limit],
            ).fetchall()
        return [self._row_to_product(r) for r in rows]

    def get_stats(self) -> tuple[list[StoreStats], list[CategoryCount], int, int]:
        stores_out: list[StoreStats] = []
        with self._connect() as conn:
            for store_id in ("silpo", "atb", "ekomarket"):
                agg = conn.execute(
                    """
                    SELECT
                        COUNT(*) AS total_items,
                        SUM(CASE WHEN is_promo = 1 OR discount_pct > 0 THEN 1 ELSE 0 END) AS promo_items,
                        COALESCE(MAX(discount_pct), 0) AS max_discount
                    FROM products
                    WHERE store = ? AND in_stock = 1
                    """,
                    (store_id,),
                ).fetchone()
                last_run = conn.execute(
                    """
                    SELECT status, finished_at, message
                    FROM sync_runs
                    WHERE store = ?
                    ORDER BY id DESC
                    LIMIT 1
                    """,
                    (store_id,),
                ).fetchone()
                stores_out.append(
                    StoreStats(
                        store=store_id,
                        store_label=STORE_LABELS[store_id],
                        total_items=int(agg["total_items"] or 0),
                        promo_items=int(agg["promo_items"] or 0),
                        max_discount_pct=int(agg["max_discount"] or 0),
                        last_status=last_run["status"] if last_run else "idle",
                        last_sync_at=last_run["finished_at"] if last_run else None,
                        last_message=last_run["message"] if last_run else "",
                    )
                )

            cat_rows = conn.execute(
                """
                SELECT category_unified AS name, COUNT(*) AS cnt
                FROM products
                WHERE in_stock = 1 AND (is_promo = 1 OR discount_pct > 0)
                GROUP BY category_unified
                ORDER BY cnt DESC, name ASC
                """
            ).fetchall()
            sub_rows = conn.execute(
                """
                SELECT category_unified AS cat, subcategory AS sub, COUNT(*) AS cnt
                FROM products
                WHERE in_stock = 1 AND (is_promo = 1 OR discount_pct > 0)
                GROUP BY category_unified, subcategory
                ORDER BY cnt DESC, sub ASC
                """
            ).fetchall()
            subs_by_cat: dict[str, list[SubcategoryCount]] = {}
            for sr in sub_rows:
                subs_by_cat.setdefault(sr["cat"], []).append(
                    SubcategoryCount(name=sr["sub"], count=int(sr["cnt"]))
                )
            categories = [
                CategoryCount(
                    name=r["name"],
                    count=int(r["cnt"]),
                    subcategories=subs_by_cat.get(r["name"], []),
                )
                for r in cat_rows
            ]

            totals = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_items,
                    SUM(CASE WHEN is_promo = 1 OR discount_pct > 0 THEN 1 ELSE 0 END) AS promo_items
                FROM products
                WHERE in_stock = 1
                """
            ).fetchone()

        return (
            stores_out,
            categories,
            int(totals["total_items"] or 0),
            int(totals["promo_items"] or 0),
        )

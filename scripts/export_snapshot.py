from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from app.config import settings
from app.db import Database
from app.models import NormalizedProduct, STORE_LABELS
from app.services.brands import BRAND_ALIAS_LOOKUP, PRIVATE_LABEL_STORES, extract_canonical_brand
from app.services.diet_matcher import build_budget_cooking
from app.services.matcher import _SYNONYMS
from app.services.normalizer import NON_FOOD_CATEGORIES, classify_category
from app.services.sync import SyncService

DOCS_DIR = BASE_DIR / "docs"
SNAPSHOT_PATH = DOCS_DIR / "data" / "snapshot.json"
STATIC_SRC = BASE_DIR / "app" / "static"

STAPLE_QUERIES = [
    "молоко",
    "масло вершкове",
    "олія соняшникова",
    "кава",
    "Jacobs",
    "Lavazza",
    "чай",
    "яйця",
    "філе куряче",
    "стегно куряче",
    "гомілка куряча",
    "печінка куряча",
    "серце куряче",
    "хек",
    "минтай",
    "тунець у власному соку",
    "йогурт грецький",
    "сир твердий",
    "сир кисломолочний",
    "сметана",
    "кефір",
    "цукор",
    "борошно",
    "крупа гречана",
    "крупа перлова",
    "рис",
    "макарони",
    "вівсяні пластівці",
    "хліб житній",
    "картопля",
    "капуста білоголова",
    "капуста квашена",
    "морква",
    "цибуля ріпчаста",
    "яблуко",
    "ковбаса",
    "сосиски",
    "шоколад",
    "вода",
    "сік",
    "пральний порошок",
]


def _load_previous_items() -> dict[str, list[NormalizedProduct]]:
    if not SNAPSHOT_PATH.exists():
        return {}
    try:
        data = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
        by_store: dict[str, list[NormalizedProduct]] = {}
        for raw in data.get("items") or []:
            item = NormalizedProduct(**raw)
            by_store.setdefault(item.store, []).append(item)
        return by_store
    except Exception:
        return {}


def _kyiv_timestamp() -> str:
    kyiv_now = datetime.now(timezone.utc) + timedelta(hours=2)
    return kyiv_now.strftime("%d.%m.%Y %H:%M")


async def build_snapshot(
    pages: int, include_staples: bool, reclassify_only: bool = False
) -> None:
    prev_by_store = _load_previous_items()
    db_path = BASE_DIR / "data" / "export_temp.db"
    if db_path.exists():
        db_path.unlink()

    db = Database(db_path)
    sync_service = SyncService(db, settings)

    if reclassify_only and prev_by_store:
        print("Reclassifying existing snapshot items into categories & subcategories...")
        reclassified: list[NormalizedProduct] = []
        for items in prev_by_store.values():
            for it in items:
                cat, sub = classify_category(it.category_raw, it.title)
                it.category_unified = cat
                it.subcategory = sub
                it.brand = extract_canonical_brand(it.title, it.brand)
                reclassified.append(it)
        db.upsert_products(reclassified)
        for st_id, items in prev_by_store.items():
            promos = sum(1 for x in items if x.is_promo or (x.discount_pct or 0) > 0)
            db.record_sync_run(
                store=st_id,  # type: ignore[arg-type]
                started_at=_kyiv_timestamp(),
                finished_at=_kyiv_timestamp(),
                status="ok",
                items_count=len(items),
                promo_count=promos,
                message=f"Обновлено {len(items)} товаров ({promos} со скидкой)",
            )
    else:
        print(f"Syncing promotions (max_pages={pages})...")
        results = await sync_service.sync_all(max_pages=pages)
        failed_stores: set[str] = set()
        for r in results:
            print(f"  {r.store_label}: status={r.status}, items={r.items_count}, msg={r.message}")
            if r.status != "ok" or r.items_count == 0:
                failed_stores.add(r.store)

        if include_staples:
            print(f"Fetching regular + promo staples ({len(STAPLE_QUERIES)} queries)...")
            active_stores = [s for s in ("silpo", "atb", "ekomarket") if s not in failed_stores]
            if active_stores:
                for i in range(0, len(STAPLE_QUERIES), 4):
                    batch = STAPLE_QUERIES[i : i + 4]
                    await asyncio.gather(
                        *(
                            sync_service.live_search_all(q, stores=active_stores, limit=40)
                            for q in batch
                        ),
                        return_exceptions=True,
                    )

        # Preserve previous store items if a store was blocked (e.g. Cloudflare on cloud IP)
        for store_id in failed_stores:
            prev_items = prev_by_store.get(store_id) or []
            if prev_items:
                print(f"  Preserving {len(prev_items)} cached items for {STORE_LABELS[store_id]} from previous snapshot.")
                db.upsert_products(prev_items)

    stores_stats, categories, total_items, total_promos = db.get_stats()

    # Read all items from DB
    all_items, _ = db.query_discounts(
        promo_only=False, sort="discount_desc", limit=15000, offset=0
    )

    compact_items = [
        it.model_dump(
            exclude={"category_raw", "ratio_hint", "in_stock"},
            exclude_none=True,
        )
        for it in all_items
    ]

    snapshot = {
        "generated_at": _kyiv_timestamp(),
        "stats": {
            "stores": [s.model_dump() for s in stores_stats],
            "categories": [c.model_dump() for c in categories],
            "total_items": total_items,
            "total_promos": total_promos,
        },
        "synonyms": {k: [v[0], v[1]] for k, v in _SYNONYMS.items()},
        "brands_map": {k: [v[0], v[1]] for k, v in BRAND_ALIAS_LOOKUP.items()},
        "private_labels": list(PRIVATE_LABEL_STORES.keys()),
        "non_food_categories": sorted(NON_FOOD_CATEGORIES),
        "budget_cooking": build_budget_cooking(all_items),
        "items": compact_items,
    }

    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp_snap = SNAPSHOT_PATH.with_suffix(".json.tmp")
    tmp_snap.write_text(
        json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    tmp_snap.replace(SNAPSHOT_PATH)

    # Copy static frontend into docs/ for GitHub Pages with content-hash cache busting
    asset_hashes: dict[str, str] = {}
    for asset in ("styles.css", "app.js", "manifest.json"):
        src = STATIC_SRC / asset
        shutil.copy2(src, DOCS_DIR / asset)
        asset_hashes[asset] = hashlib.md5(src.read_bytes()).hexdigest()[:8]

    index_html = (STATIC_SRC / "index.html").read_text(encoding="utf-8")
    index_html = index_html.replace('href="/static/', 'href="./').replace('src="/static/', 'src="./')
    index_html = index_html.replace(
        'href="./styles.css"', f'href="./styles.css?v={asset_hashes["styles.css"]}"'
    )
    index_html = index_html.replace(
        'src="./app.js"', f'src="./app.js?v={asset_hashes["app.js"]}"'
    )
    (DOCS_DIR / "index.html").write_text(index_html, encoding="utf-8")
    (DOCS_DIR / ".nojekyll").write_text("", encoding="utf-8")

    # Clean up temp db (ignore WinError 32 if handle is still finalizing)
    for suffix in ("", "-wal", "-shm"):
        p = Path(f"{db_path}{suffix}")
        if p.exists():
            try:
                p.unlink()
            except OSError:
                pass

    size_kb = SNAPSHOT_PATH.stat().st_size / 1024
    print(f"Exported {len(compact_items)} items ({total_promos} promos) to {SNAPSHOT_PATH} ({size_kb:.1f} KB)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Export static snapshot for GitHub Pages")
    parser.add_argument("--pages", type=int, default=30, help="Max promo pages per store/section")
    parser.add_argument("--staples", action="store_true", help="Also fetch regular-price staples")
    parser.add_argument("--reclassify-only", action="store_true", help="Reclassify existing snapshot items without network scraping")
    args = parser.parse_args()
    asyncio.run(
        build_snapshot(
            pages=args.pages,
            include_staples=args.staples,
            reclassify_only=args.reclassify_only,
        )
    )


if __name__ == "__main__":
    main()

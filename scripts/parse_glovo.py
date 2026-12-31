from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.parsers.glovo import DEFAULT_CATEGORY_URL, GlovoParser


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Standalone Glovo parser for Kyiv Right Bank food delivery & promos."
    )
    parser.add_argument("--url", default=DEFAULT_CATEGORY_URL, help="Glovo category URL")
    parser.add_argument("--out", default="data/glovo_yizha.json", help="Output JSON path")
    parser.add_argument(
        "--max-stores",
        type=int,
        default=250,
        help="Max store menus to fetch (0 = restaurants only)",
    )
    parser.add_argument(
        "--all-stores",
        action="store_true",
        help="Fetch menus from all stores, not only stores with promo badges",
    )
    parser.add_argument(
        "--all-items",
        action="store_true",
        help="Include non-discounted dishes in output",
    )
    parser.add_argument(
        "--subtypes",
        action="store_true",
        default=True,
        help="Crawl cuisine ?type=... filter pages (enabled by default)",
    )
    parser.add_argument(
        "--no-subtypes",
        action="store_true",
        help="Disable crawling cuisine ?type=... filter pages",
    )
    parser.add_argument(
        "--max-subtypes",
        type=int,
        default=30,
        help="Max cuisine subtype pages to scan",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=3,
        help="Concurrent store menu requests",
    )
    args = parser.parse_args()

    glovo = GlovoParser()
    data = asyncio.run(
        glovo.parse_all(
            category_url=args.url,
            max_stores=args.max_stores,
            only_promo_stores=not args.all_stores,
            promos_only=not args.all_items,
            include_subtypes=args.subtypes and not args.no_subtypes,
            max_subtypes=args.max_subtypes,
            concurrency=args.concurrency,
        )
    )

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(out_path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(out_path)

    print(
        f"Glovo saved to {out_path} | "
        f"restaurants={data['total_restaurants']} "
        f"(promo={data['promo_restaurants']}) | "
        f"menus={data['menus_fetched']} | "
        f"items={data['total_items']} (promo={data['promo_items']}) | "
        f"errors={len(data['errors'])}"
    )

    for it in data["items"][:5]:
        store = it.get("store_name") or it.get("store_slug") or "?"
        old_p = it.get("old_price")
        pct = it.get("discount_pct")
        prime_pct = it.get("prime_discount_pct")
        if old_p and pct:
            price_str = f"{old_p:.2f} -> {it['price']:.2f} UAH (-{pct}%)"
        elif prime_pct and it.get("prime_price") is not None:
            price_str = f"{it['price']:.2f} UAH (Prime: {it['prime_price']:.2f} UAH, -{prime_pct}%)"
        else:
            price_str = f"{it['price']:.2f} UAH ({it.get('promo_label') or 'promo'})"
        print(f"  - [{store}] {it['name']}: {price_str}")


if __name__ == "__main__":
    main()

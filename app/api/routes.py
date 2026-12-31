from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, File, Query, Request, UploadFile
from fastapi.responses import JSONResponse

from app.models import (
    CompareResponse,
    DiscountsResponse,
    StatsResponse,
    StoreId,
    SyncResult,
)
from app.parsers.glovo import GlovoParser
from app.parsers.puzata_hata import PuzataHataParser
from app.services.diet_matcher import build_budget_cooking
from app.services.matcher import build_comparison_view, build_query_plan

router = APIRouter(prefix="/api", tags=["supermarket"])


@router.get("/stats", response_model=StatsResponse)
def get_stats(request: Request) -> StatsResponse:
    db = request.app.state.db
    stores, categories, total_items, total_promos = db.get_stats()
    return StatsResponse(
        stores=stores,
        categories=categories,
        total_items=total_items,
        total_promos=total_promos,
    )


@router.get("/discounts", response_model=DiscountsResponse)
def get_discounts(
    request: Request,
    stores: Optional[str] = Query(default=None, description="Comma-separated store ids"),
    category: Optional[str] = Query(default=None),
    subcategory: Optional[str] = Query(default=None),
    brand: Optional[str] = Query(default=None),
    food_only: bool = Query(default=False),
    exclude_categories: Optional[str] = Query(default=None, description="Pipe-separated excluded categories"),
    base_unit: Optional[str] = Query(default=None),
    min_discount: int = Query(default=0, ge=0, le=99),
    max_price: Optional[float] = Query(default=None, gt=0),
    q: Optional[str] = Query(default=None),
    promo_only: bool = Query(default=True),
    sort: str = Query(default="discount_desc"),
    limit: int = Query(default=48, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> DiscountsResponse:
    db = request.app.state.db
    store_list = [s.strip() for s in stores.split(",") if s.strip()] if stores else None
    excluded_list = (
        [c.strip() for c in exclude_categories.split("|") if c.strip()]
        if exclude_categories
        else None
    )
    term_groups: list[list[str]] = []
    exclude_terms: list[str] = []
    if q and q.strip():
        term_groups, exclude_terms, _ = build_query_plan(q)

    items, total = db.query_discounts(
        stores=store_list,
        category=category or None,
        subcategory=subcategory or None,
        brand=brand or None,
        food_only=food_only,
        exclude_categories=excluded_list,
        base_unit=base_unit or None,
        min_discount=min_discount,
        max_price=max_price,
        term_groups=term_groups,
        exclude_terms=exclude_terms,
        promo_only=promo_only,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    top_brands = db.query_top_brands(
        stores=store_list,
        category=category or None,
        subcategory=subcategory or None,
        food_only=food_only,
        exclude_categories=excluded_list,
        base_unit=base_unit or None,
        min_discount=min_discount,
        max_price=max_price,
        term_groups=term_groups,
        exclude_terms=exclude_terms,
        promo_only=promo_only,
        limit=18,
    )
    return DiscountsResponse(
        total=total, limit=limit, offset=offset, items=items, top_brands=top_brands
    )


def _format_item_for_llm_json(item) -> dict:
    entry: dict = {
        "store": item.store_label or item.store,
        "title": item.title,
        "category": item.category_unified,
    }
    if item.subcategory:
        entry["subcategory"] = item.subcategory
    if item.brand:
        entry["brand"] = item.brand
    entry["price"] = item.price
    if item.old_price is not None:
        entry["old_price"] = item.old_price
    if item.discount_pct:
        entry["discount_pct"] = item.discount_pct
    if item.quantity_display:
        entry["qty"] = item.quantity_display
    entry["unit_price"] = item.unit_price
    entry["base_unit"] = item.base_unit
    if item.promo_until:
        entry["valid_until"] = item.promo_until
    if item.product_url:
        entry["url"] = item.product_url
    return entry


@router.get("/discounts/export")
def export_discounts_json(
    request: Request,
    stores: Optional[str] = Query(default=None, description="Comma-separated store ids"),
    category: Optional[str] = Query(default=None),
    subcategory: Optional[str] = Query(default=None),
    brand: Optional[str] = Query(default=None),
    food_only: bool = Query(default=False),
    exclude_categories: Optional[str] = Query(default=None, description="Pipe-separated excluded categories"),
    base_unit: Optional[str] = Query(default=None),
    min_discount: int = Query(default=0, ge=0, le=99),
    max_price: Optional[float] = Query(default=None, gt=0),
    q: Optional[str] = Query(default=None),
    promo_only: bool = Query(default=True),
    sort: str = Query(default="discount_desc"),
) -> JSONResponse:
    db = request.app.state.db
    store_list = [s.strip() for s in stores.split(",") if s.strip()] if stores else None
    excluded_list = (
        [c.strip() for c in exclude_categories.split("|") if c.strip()]
        if exclude_categories
        else None
    )
    term_groups: list[list[str]] = []
    exclude_terms: list[str] = []
    if q and q.strip():
        term_groups, exclude_terms, _ = build_query_plan(q)

    items, _ = db.query_discounts(
        stores=store_list,
        category=category or None,
        subcategory=subcategory or None,
        brand=brand or None,
        food_only=food_only,
        exclude_categories=excluded_list,
        base_unit=base_unit or None,
        min_discount=min_discount,
        max_price=max_price,
        term_groups=term_groups,
        exclude_terms=exclude_terms,
        promo_only=promo_only,
        sort=sort,
        limit=50000,
        offset=0,
    )

    now = datetime.now(timezone.utc)
    filters: dict = {}
    if store_list:
        filters["stores"] = store_list
    if category:
        filters["category"] = category
    if subcategory:
        filters["subcategory"] = subcategory
    if brand:
        filters["brand"] = brand
    if food_only:
        filters["food_only"] = True
    if excluded_list:
        filters["exclude_categories"] = excluded_list
    if base_unit:
        filters["base_unit"] = base_unit
    if min_discount > 0:
        filters["min_discount"] = min_discount
    if max_price is not None:
        filters["max_price"] = max_price
    if q and q.strip():
        filters["q"] = q.strip()
    if not promo_only:
        filters["promo_only"] = False
    if sort:
        filters["sort"] = sort

    payload = {
        "exported_at": now.isoformat(),
        "source": "MonitorCEN",
        "filters": filters,
        "total": len(items),
        "items": [_format_item_for_llm_json(it) for it in items],
    }
    filename = f"monitorcen_promos_{now.strftime('%Y-%m-%d')}.json"
    return JSONResponse(
        content=payload,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/compare", response_model=CompareResponse)
async def compare_products(
    request: Request,
    q: str = Query(..., min_length=2),
    stores: Optional[str] = Query(default=None),
    brand: Optional[str] = Query(default=None),
    base_unit: Optional[str] = Query(default=None),
    promo_only: bool = Query(default=False),
    live: bool = Query(default=True),
) -> CompareResponse:
    db = request.app.state.db
    sync_service = request.app.state.sync_service

    store_list: Optional[list[StoreId]] = None
    if stores:
        valid = {"silpo", "atb", "ekomarket"}
        parsed = [s.strip() for s in stores.split(",") if s.strip() in valid]
        if parsed:
            store_list = parsed  # type: ignore[assignment]

    term_groups, exclude_terms, uk_queries = build_query_plan(q)
    live_errors: dict[str, str] = {}

    if live and uk_queries:
        _, live_errors = await sync_service.live_search_all(
            uk_queries[0], stores=store_list, limit=80
        )

    raw_items = db.search_for_comparison(
        term_groups=term_groups,
        exclude_terms=exclude_terms,
        stores=store_list,
        promo_only=promo_only,
        limit=400,
    )
    if base_unit:
        raw_items = [it for it in raw_items if it.base_unit == base_unit]
    active_items, store_leaders, brand_facets, groups = build_comparison_view(
        raw_items, query=q, selected_brand=brand
    )
    return CompareResponse(
        query=q,
        uk_queries=uk_queries,
        selected_brand=brand,
        total_items=len(active_items),
        store_leaders=store_leaders,
        brands=brand_facets,
        groups=groups,
        items=active_items,
        live_errors=live_errors,
    )


@router.post("/sync", response_model=list[SyncResult])
async def trigger_sync(
    request: Request,
    store: str = Query(default="all"),
    max_pages: Optional[int] = Query(default=None, ge=1, le=20),
) -> list[SyncResult]:
    sync_service = request.app.state.sync_service
    if store == "all":
        return await sync_service.sync_all(max_pages=max_pages)
    if store in ("silpo", "atb", "ekomarket"):
        res = await sync_service.sync_store(store, max_pages=max_pages)  # type: ignore[arg-type]
        return [res]
    return []


@router.get("/budget-cooking")
def get_budget_cooking(request: Request) -> dict:
    db = request.app.state.db
    items, _ = db.query_discounts(
        promo_only=False, sort="unit_price_asc", limit=15000, offset=0
    )
    return build_budget_cooking(items)


_GLOVO_LOCAL_PATH = Path("data/glovo_yizha.json")
_GLOVO_DOCS_PATH = Path("docs/data/glovo.json")


def _load_glovo_cache() -> dict:
    for p in (_GLOVO_LOCAL_PATH, _GLOVO_DOCS_PATH):
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
    return {
        "scraped_at": None,
        "source": "glovo",
        "total_restaurants": 0,
        "promo_restaurants": 0,
        "menus_fetched": 0,
        "total_items": 0,
        "promo_items": 0,
        "restaurants": [],
        "items": [],
    }


@router.get("/glovo")
def get_glovo_data() -> dict:
    return _load_glovo_cache()


@router.post("/glovo/sync")
async def sync_glovo_data(
    max_stores: int = Query(default=250, ge=0, le=500),
    subtypes: bool = Query(default=True),
    all_stores: bool = Query(default=False),
    all_items: bool = Query(default=False),
) -> dict:
    data = await GlovoParser().parse_all(
        max_stores=max_stores,
        only_promo_stores=not all_stores,
        promos_only=not all_items,
        include_subtypes=subtypes,
    )
    _GLOVO_LOCAL_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = _GLOVO_LOCAL_PATH.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(_GLOVO_LOCAL_PATH)
    return data


_PUZATA_LOCAL_PATH = Path("data/puzata_hata.json")
_PUZATA_DOCS_PATH = Path("docs/data/puzata_hata.json")


def _load_puzata_cache() -> dict:
    for p in (_PUZATA_LOCAL_PATH, _PUZATA_DOCS_PATH):
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
    return {
        "scraped_at": None,
        "source": "puzata_hata",
        "place_name": "Пузата Хата",
        "source_url": "",
        "total_items": 0,
        "categories": [],
        "items": [],
    }


@router.get("/puzata-hata")
def get_puzata_hata_data() -> dict:
    return _load_puzata_cache()


@router.post("/puzata-hata/sync")
async def sync_puzata_hata_data() -> dict:
    data = await PuzataHataParser().fetch_menu()
    _PUZATA_LOCAL_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = _PUZATA_LOCAL_PATH.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(_PUZATA_LOCAL_PATH)
    return data


@router.post("/import-html", response_model=SyncResult)
async def import_html_snapshot(
    request: Request,
    file: UploadFile = File(...),
) -> SyncResult:
    sync_service = request.app.state.sync_service
    raw_bytes = await file.read()
    try:
        html_text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        html_text = raw_bytes.decode("cp1251", errors="ignore")
    return sync_service.import_atb_html(html_text)

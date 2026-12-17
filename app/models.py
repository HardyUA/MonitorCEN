from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field

StoreId = Literal["silpo", "atb", "ekomarket"]
BaseUnit = Literal["1 кг", "1 л", "1 шт"]

STORE_LABELS: dict[str, str] = {
    "silpo": "Сільпо",
    "atb": "АТБ",
    "ekomarket": "ЕКО-маркет",
}


class RawProduct(BaseModel):
    store: StoreId
    external_id: str
    title: str
    brand: Optional[str] = None
    category_raw: Optional[str] = None
    price: float
    old_price: Optional[float] = None
    discount_pct: Optional[int] = None
    ratio_hint: Optional[str] = None
    promo_until: Optional[str] = None
    image_url: Optional[str] = None
    product_url: Optional[str] = None
    in_stock: bool = True
    is_promo: bool = True


class NormalizedProduct(RawProduct):
    store_label: str = ""
    category_unified: str = "Інше"
    subcategory: str = "Інше"
    quantity_value: float = 1.0
    quantity_unit: str = "pcs"
    quantity_display: str = "1 шт"
    base_unit: BaseUnit = "1 шт"
    unit_price: float = 0.0
    old_unit_price: Optional[float] = None
    savings_uah: float = 0.0
    updated_at: str = ""


class BrandFacet(BaseModel):
    brand: str
    stores: list[StoreId] = Field(default_factory=list)
    stores_count: int = 1
    items_count: int = 0
    best_unit_price: float = 0.0
    base_unit: str = "1 кг"
    is_private_label: bool = False


class ComparisonGroup(BaseModel):
    group_title: str
    brand: Optional[str] = None
    subtype_label: str = ""
    match_kind: Literal["brand", "product_type"] = "brand"
    base_unit: str
    best_store: StoreId
    best_store_label: str
    best_unit_price: float
    worst_unit_price: float = 0.0
    savings_per_unit: float = 0.0
    max_spread_pct: int = 0
    stores_count: int = 2
    per_store_best: dict[str, NormalizedProduct] = Field(default_factory=dict)
    extra_counts: dict[str, int] = Field(default_factory=dict)
    offers: list[NormalizedProduct] = Field(default_factory=list)


class CompareResponse(BaseModel):
    query: str
    uk_queries: list[str]
    selected_brand: Optional[str] = None
    total_items: int
    store_leaders: dict[str, NormalizedProduct] = Field(default_factory=dict)
    brands: list[BrandFacet] = Field(default_factory=list)
    groups: list[ComparisonGroup] = Field(default_factory=list)
    items: list[NormalizedProduct] = Field(default_factory=list)
    live_errors: dict[str, str] = Field(default_factory=dict)


class SubcategoryCount(BaseModel):
    name: str
    count: int


class DiscountsResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[NormalizedProduct]
    top_brands: list[SubcategoryCount] = Field(default_factory=list)


class SyncResult(BaseModel):
    store: StoreId
    store_label: str
    status: Literal["ok", "blocked", "error"]
    items_count: int = 0
    promo_count: int = 0
    message: str = ""
    finished_at: str = ""


class StoreStats(BaseModel):
    store: StoreId
    store_label: str
    total_items: int = 0
    promo_items: int = 0
    max_discount_pct: int = 0
    last_status: str = "idle"
    last_sync_at: Optional[str] = None
    last_message: str = ""


class CategoryCount(BaseModel):
    name: str
    count: int
    subcategories: list[SubcategoryCount] = Field(default_factory=list)


class StatsResponse(BaseModel):
    stores: list[StoreStats]
    categories: list[CategoryCount]
    total_items: int
    total_promos: int

from fastapi.testclient import TestClient

from app.main import create_app
from app.parsers.atb import ATBParser
from app.parsers.ekomarket import EkoMarketParser
from app.parsers.silpo import SilpoParser
from app.services.normalizer import normalize_product


def test_silpo_item_parsing():
    sample = {
        "id": "uuid-1",
        "externalProductId": 997773,
        "title": "Томат Azura Чері сливка",
        "icon": "86bb84bc-d4df-49e8-8f5e-4ab6efdc1f29.png",
        "price": 164.34,
        "oldPrice": 249.0,
        "displayPrice": 164.34,
        "displayOldPrice": 249.0,
        "displayRatio": "400г",
        "sectionSlug": "pomidory-4825",
        "slug": "tomat-azura-cheri-slyvka-997773",
        "stock": 50,
    }
    raw = SilpoParser.parse_item(sample, force_promo=True)
    assert raw is not None
    norm = normalize_product(raw)
    assert norm.price == 164.34
    assert norm.old_price == 249.0
    assert norm.discount_pct == 34
    assert norm.unit_price == 410.85
    assert norm.base_unit == "1 кг"
    assert norm.product_url == "https://silpo.ua/product/tomat-azura-cheri-slyvka-997773"


def test_ekomarket_item_parsing():
    sample = {
        "ean": "ekomarket00000000530545",
        "title": "Філе куряче охолоджене",
        "price": 18400,
        "discount": {"status": True, "value": 20, "old_price": 22900, "due_date": "2026-12-16"},
        "weight": None,
        "volume": None,
        "unit": "kg",
        "producer": {"trademark": "без тм"},
        "web_url": "https://eko.zakaz.ua/uk/products/file--ekomarket00000000530545/",
        "img": {"s350x350": "https://img3.zakaz.ua/test.jpg"},
        "parent_category_id": "meat-fish-poultry-ekomarket",
        "in_stock": True,
    }
    raw = EkoMarketParser.parse_item(sample, force_promo=True)
    assert raw is not None
    norm = normalize_product(raw)
    assert norm.price == 184.0
    assert norm.old_price == 229.0
    assert norm.discount_pct == 20
    assert norm.unit_price == 184.0
    assert norm.base_unit == "1 кг"
    assert norm.brand is None


def test_atb_html_snapshot_and_api_endpoints(tmp_path):
    html = """
    <html><body>
      <article class="catalog-item js-product-container">
        <div class="catalog-item__title">
          <a href="/product/moloko-25-900-ml">Молоко Селянське 2,5% 900 мл</a>
        </div>
        <data class="product-price__top" value="39.90">39.90</data>
        <data class="product-price__bottom" value="54.50">54.50</data>
        <div class="custom-product-label">-27% до 22.12</div>
        <img class="catalog-item__img" src="https://src.zakaz.atbmarket.com/test.jpg" />
      </article>
    </body></html>
    """
    parsed = ATBParser.parse_html_snapshot(html)
    assert len(parsed) == 1
    assert parsed[0].price == 39.9
    assert parsed[0].old_price == 54.5
    assert parsed[0].discount_pct == 27
    assert parsed[0].promo_until == "22.12"

    app = create_app(db_path=tmp_path / "test.db")
    client = TestClient(app)

    # Import ATB HTML via API
    r_imp = client.post(
        "/api/import-html",
        files={"file": ("atb.html", html.encode("utf-8"), "text/html")},
    )
    assert r_imp.status_code == 200
    assert r_imp.json()["items_count"] == 1

    # Add a Silpo milk item to test cross-store comparison & Cyrillic search
    silpo_milk = normalize_product(
        SilpoParser.parse_item(
            {
                "externalProductId": 555,
                "title": "Молоко Селянське 2,5%",
                "price": 42.0,
                "oldPrice": 60.0,
                "displayRatio": "950 мл",
                "slug": "moloko-selyanske-555",
            },
            force_promo=True,
        )
    )
    app.state.db.upsert_products([silpo_milk])

    r_stats = client.get("/api/stats")
    assert r_stats.status_code == 200
    assert r_stats.json()["total_promos"] == 2

    # Cyrillic case-insensitive search in discounts
    r_disc = client.get("/api/discounts", params={"q": "МОЛОКО"})
    assert r_disc.status_code == 200
    assert r_disc.json()["total"] == 2

    # Cross-store comparison: 42/0.95 = 44.21/л (Silpo) vs 39.90/0.90 = 44.33/л (ATB)
    r_cmp = client.get("/api/compare", params={"q": "молоко", "live": "false"})
    assert r_cmp.status_code == 200
    body = r_cmp.json()
    assert body["total_items"] == 2
    assert set(body["store_leaders"].keys()) == {"silpo", "atb"}
    assert len(body["brands"]) == 1
    assert body["brands"][0]["brand"] == "Селянське"
    assert len(body["groups"]) == 1
    assert body["groups"][0]["stores_count"] == 2
    assert body["groups"][0]["best_store"] == "silpo"
    assert body["groups"][0]["best_unit_price"] == 44.21
    assert set(body["groups"][0]["per_store_best"].keys()) == {"silpo", "atb"}


def test_all_discount_sort_modes_and_base_unit_filter(tmp_path):
    app = create_app(db_path=tmp_path / "sort_test.db")
    p1 = normalize_product(
        SilpoParser.parse_item(
            {"externalProductId": 1, "title": "Молоко Яготинське 2,5%", "price": 40.0, "oldPrice": 50.0, "displayRatio": "900 мл"},
            force_promo=True,
        )
    )
    p2 = normalize_product(
        SilpoParser.parse_item(
            {"externalProductId": 2, "title": "Кава Jacobs Monarch", "price": 200.0, "oldPrice": 350.0, "displayRatio": "250 г"},
            force_promo=True,
        )
    )
    app.state.db.upsert_products([p1, p2])
    client = TestClient(app)

    for sort_key in (
        "discount_desc", "discount_asc", "unit_price_asc", "unit_price_desc",
        "price_asc", "price_desc", "savings_desc", "savings_unit_desc",
        "title_asc", "brand_asc", "updated_desc",
    ):
        r = client.get("/api/discounts", params={"sort": sort_key})
        assert r.status_code == 200, f"sort={sort_key} failed"
        assert r.json()["total"] == 2

    r_l = client.get("/api/discounts", params={"base_unit": "1 л"})
    assert r_l.status_code == 200
    assert r_l.json()["total"] == 1
    assert r_l.json()["items"][0]["base_unit"] == "1 л"


def test_subcategory_brand_and_food_only_filters(tmp_path):
    app = create_app(db_path=tmp_path / "subcat_test.db")
    p_milk = normalize_product(
        SilpoParser.parse_item(
            {"externalProductId": 10, "title": "Молоко Яготинське 2,5%", "price": 45.0, "oldPrice": 60.0, "displayRatio": "900 мл"},
            force_promo=True,
        )
    )
    p_finish = normalize_product(
        SilpoParser.parse_item(
            {"externalProductId": 11, "title": "Капсули для посудомийних машин Finish Ultimate Plus", "price": 500.0, "oldPrice": 900.0, "displayRatio": "60 шт"},
            force_promo=True,
        )
    )
    app.state.db.upsert_products([p_milk, p_finish])
    client = TestClient(app)

    # Stats include subcategories tree
    st = client.get("/api/stats").json()
    dairy = next(c for c in st["categories"] if c["name"] == "Молочні продукти та яйця")
    assert any(sc["name"] == "Молоко" and sc["count"] == 1 for sc in dairy["subcategories"])

    # food_only excludes household chemicals
    r_food = client.get("/api/discounts", params={"food_only": "true"}).json()
    assert r_food["total"] == 1
    assert r_food["items"][0]["subcategory"] == "Молоко"
    assert r_food["top_brands"][0]["name"] == "Яготинське"

    # Subcategory + brand filtering
    r_sub = client.get("/api/discounts", params={"category": "Молочні продукти та яйця", "subcategory": "Молоко", "brand": "Яготинське"}).json()
    assert r_sub["total"] == 1


def test_exclude_categories_pipe_filter(tmp_path):
    app = create_app(db_path=tmp_path / "exclude_test.db")
    p_milk = normalize_product(
        SilpoParser.parse_item(
            {"externalProductId": 20, "title": "Молоко Яготинське 2,5%", "price": 45.0, "oldPrice": 60.0, "displayRatio": "900 мл"},
            force_promo=True,
        )
    )
    p_ring = normalize_product(
        SilpoParser.parse_item(
            {"externalProductId": 21, "title": "Коло надувне Зед Фрукти 70см", "price": 59.0, "oldPrice": 199.0, "displayRatio": "1 шт"},
            force_promo=True,
        )
    )
    app.state.db.upsert_products([p_milk, p_ring])
    client = TestClient(app)

    r = client.get(
        "/api/discounts",
        params={"exclude_categories": "Дім, іграшки та інше|Побутова хімія та гігієна"},
    ).json()
    assert r["total"] == 1
    assert r["items"][0]["external_id"] == "20"
    assert all(b["name"] != "Зед" for b in r["top_brands"])

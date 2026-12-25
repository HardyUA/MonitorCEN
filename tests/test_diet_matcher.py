from fastapi.testclient import TestClient

from app.main import app
from app.services.diet_matcher import (
    build_budget_cooking,
    compute_gross_price_kg,
    compute_offer_metrics,
    load_diet_catalog,
)


def test_compute_gross_price_kg_units():
    # Direct 1 kg
    assert compute_gross_price_kg(150.0, "1 кг", "1 кг") == 150.0
    # 1 l with density (sunflower oil = 0.92)
    assert round(compute_gross_price_kg(92.0, "1 л", "1 л", density=0.92), 2) == 100.0
    # 1 pcs with grams_per_pcs (eggs = 60 g)
    assert round(compute_gross_price_kg(6.0, "1 шт", "1 шт", grams_per_pcs=60), 2) == 100.0
    # 1 pcs without grams_per_pcs must be rejected
    assert compute_gross_price_kg(50.0, "1 шт", "1 кг", grams_per_pcs=None) is None


def test_compute_offer_metrics_and_sanity_filter():
    catalog = {s["id"]: s for s in load_diet_catalog()}
    thigh = catalog["chicken_thigh_bone"]

    # Gross 105 UAH/kg with yield_factor 0.70 -> net 150 UAH/kg
    item = {
        "id": "atb:1",
        "store": "atb",
        "title": "Четвертина задня курчат-бройлерів охолоджена",
        "category_unified": "М'ясо та птиця",
        "price": 105.0,
        "old_price": None,
        "discount_pct": None,
        "quantity_display": "1 кг",
        "base_unit": "1 кг",
        "unit_price": 105.0,
        "product_url": "https://example.com/1",
    }
    metrics = compute_offer_metrics(item, thigh)
    assert metrics is not None
    assert metrics["gross_price_kg"] == 105.0
    assert metrics["net_price_kg"] == 150.0
    assert metrics["price_per_100g_protein"] == round((150.0 * 10.0) / thigh["protein_100g"], 2)
    assert metrics["price_per_1000_kcal"] == round((150.0 * 100.0) / thigh["kcal_100g"], 2)

    # Sanity filter rejects parsing bugs (too cheap / too expensive)
    bad_cheap = dict(item, unit_price=12.0)
    bad_expensive = dict(item, unit_price=950.0)
    assert compute_offer_metrics(bad_cheap, thigh) is None
    assert compute_offer_metrics(bad_expensive, thigh) is None


def test_build_budget_cooking_filters_junk_and_maps_stores():
    items = [
        # Valid chicken fillet in Silpo
        {
            "external_id": "silpo:1",
            "store": "silpo",
            "title": "Філе куряче охолоджене 1кг",
            "category_unified": "М'ясо та птиця",
            "price": 219.0,
            "base_unit": "1 кг",
            "unit_price": 219.0,
        },
        # Junk marinated chicken fillet -> must be excluded
        {
            "external_id": "silpo:2",
            "store": "silpo",
            "title": "Філе куряче мариноване для грилю 1кг",
            "category_unified": "М'ясо та птиця",
            "price": 180.0,
            "base_unit": "1 кг",
            "unit_price": 180.0,
        },
        # Valid cottage cheese 5% in Ekomarket (must map to "eko" bucket)
        {
            "external_id": "eko:1",
            "store": "ekomarket",
            "title": "Сир кисломолочний 5% 350г",
            "category_unified": "Молочні продукти та яйця",
            "price": 63.0,
            "base_unit": "1 кг",
            "unit_price": 180.0,
        },
        # Junk sweet glazed curd -> must be excluded
        {
            "external_id": "eko:2",
            "store": "ekomarket",
            "title": "Сир кисломолочний глазурований з родзинками 5% 100г",
            "category_unified": "Молочні продукти та яйця",
            "price": 15.0,
            "base_unit": "1 кг",
            "unit_price": 150.0,
        },
        # Valid eggs in ATB (unit 1 шт -> converted via 60g/pcs and yield 0.88)
        {
            "external_id": "atb:eggs",
            "store": "atb",
            "title": "Яйця курячі С1 10шт",
            "category_unified": "Молочні продукти та яйця",
            "price": 54.0,
            "base_unit": "1 шт",
            "unit_price": 5.4,
        },
    ]

    result = build_budget_cooking(items)
    assert len(result["catalog"]) >= 20
    assert len(result["recipes"]) >= 6

    fillet_offers = result["best_offers"]["chicken_fillet"]
    assert len(fillet_offers["silpo"]) == 1
    assert fillet_offers["silpo"][0]["external_id"] == "silpo:1"

    curd_offers = result["best_offers"]["cottage_cheese_5"]
    assert len(curd_offers["eko"]) == 1
    assert curd_offers["eko"][0]["external_id"] == "eko:1"
    assert curd_offers["eko"][0]["store"] == "ekomarket"

    egg_offers = result["best_offers"]["eggs_chicken"]
    assert len(egg_offers["atb"]) == 1
    assert egg_offers["atb"][0]["gross_price_kg"] == 90.0
    assert egg_offers["atb"][0]["net_price_kg"] == round(90.0 / 0.88, 2)


def test_api_budget_cooking_endpoint():
    client = TestClient(app)
    resp = client.get("/api/budget-cooking")
    assert resp.status_code == 200
    payload = resp.json()
    assert "catalog" in payload
    assert "recipes" in payload
    assert "best_offers" in payload


def test_api_discounts_export_endpoint():
    client = TestClient(app)
    resp = client.get(
        "/api/discounts/export",
        params={"min_discount": 20, "exclude_categories": "Алкоголь|Товари для тварин"},
    )
    assert resp.status_code == 200
    disposition = resp.headers.get("content-disposition", "")
    assert "attachment;" in disposition
    assert ".json" in disposition
    payload = resp.json()
    assert "exported_at" in payload
    assert payload["source"] == "MonitorCEN"
    assert payload["total"] == len(payload["items"])
    assert payload["filters"]["min_discount"] == 20
    assert payload["filters"]["exclude_categories"] == ["Алкоголь", "Товари для тварин"]
    for it in payload["items"]:
        assert it["discount_pct"] >= 20
        assert it["category"] not in ("Алкоголь", "Товари для тварин")
        assert "store" in it and "title" in it and "price" in it
        assert "unit_price" in it and "base_unit" in it

import json

from app.parsers.glovo import (
    DEFAULT_CATEGORY_URL,
    extract_next_flight_text,
    extract_subtype_urls,
    parse_menu_from_html,
    parse_restaurants_from_html,
)


def _wrap_flight(payload_str: str) -> str:
    encoded = json.dumps(payload_str, ensure_ascii=False)
    return f"<script>self.__next_f.push([1,{encoded}])</script>"


def test_extract_next_flight_text():
    raw = '{"hello":"привіт"}'
    html = f"<html><body>{_wrap_flight(raw)}</body></html>"
    assert extract_next_flight_text(html) == raw


def test_parse_restaurants_from_html():
    store_obj = {
        "id": "498970",
        "title": "Три шаурми",
        "slug": "try-shaurmy-kie",
        "tag": "Арабська",
        "ratings": {"score": "97%", "votes": "(500+)"},
        "eta": "30-40 хв",
        "deliveryFee": {
            "baseFee": "24,00 ₴",
            "effectiveFee": "Безкоштовно",
            "isFreeDeliveryFee": True,
        },
        "inStorePrices": True,
        "promotions": [
            {
                "type": "PERCENTAGE_DISCOUNT",
                "benefit": "-25%",
                "description": "на деякі продукти",
                "isPrime": False,
            },
            {
                "type": "PERCENTAGE_DISCOUNT",
                "benefit": "-30%",
                "description": "з Prime",
                "isPrime": True,
            },
        ],
    }
    # Duplicate entry should be deduplicated by slug (compact JSON as in Next.js flight)
    flight = json.dumps([store_obj, store_obj], ensure_ascii=False, separators=(",", ":"))
    html = _wrap_flight(flight)

    restaurants = parse_restaurants_from_html(html, category_url=DEFAULT_CATEGORY_URL)
    assert len(restaurants) == 1
    r = restaurants[0]
    assert r["slug"] == "try-shaurmy-kie"
    assert r["name"] == "Три шаурми"
    assert r["url"] == "https://glovoapp.com/uk/ua/kyiv-right-bank/stores/try-shaurmy-kie"
    assert r["cuisine"] == "Арабська"
    assert r["rating"] == "97%"
    assert r["free_delivery"] is True
    assert r["has_promo"] is True
    assert len(r["promotions"]) == 2
    assert r["promotions"][1]["is_prime"] is True


def test_parse_menu_from_html_regular_and_prime_promos():
    promo_dish = {
        "id": "42268482681",
        "storeProductId": "sp-1",
        "name": "З фалафелем (420g)",
        "description": "Лаваш, фалафель, соус",
        "price": 357,
        "promotions": [
            {
                "type": "PERCENTAGE_DISCOUNT",
                "title": "-25%",
                "percentage": 25,
                "price": 267.75,
                "isPrime": False,
            },
            {
                "type": "PERCENTAGE_DISCOUNT",
                "title": "-30%",
                "percentage": 30,
                "price": 249.9,
                "isPrime": True,
            },
        ],
    }
    regular_dish = {
        "id": "999",
        "storeProductId": "sp-2",
        "name": "Том Ям",
        "price": 335,
        "promotions": [],
    }
    html = _wrap_flight(json.dumps([promo_dish, regular_dish], ensure_ascii=False, separators=(",", ":")))
    meta = {
        "slug": "try-shaurmy-kie",
        "name": "Три шаурми",
        "url": "https://glovoapp.com/uk/ua/kyiv-right-bank/stores/try-shaurmy-kie",
        "cuisine": "Арабська",
    }

    all_items = parse_menu_from_html(html, store_meta=meta, promos_only=False)
    assert len(all_items) == 2

    only_promos = parse_menu_from_html(html, store_meta=meta, promos_only=True)
    assert len(only_promos) == 1
    it = only_promos[0]
    assert it["name"] == "З фалафелем (420g)"
    assert it["price"] == 267.75
    assert it["old_price"] == 357.0
    assert it["discount_pct"] == 25
    assert it["prime_price"] == 249.9
    assert it["prime_discount_pct"] == 30
    assert it["store_name"] == "Три шаурми"
    assert it["is_promo"] is True


def test_extract_subtype_urls():
    html = (
        '<a href="/uk/ua/kyiv-right-bank/categories/yizha_1?type=burgeri_34789">Burgers</a>'
        '<a href="/uk/ua/kyiv-right-bank/categories/yizha_1?type=burgeri_34789">Burgers dup</a>'
        '<a href="/uk/ua/kyiv-right-bank/categories/yizha_1?type=pitsa_34701">Pizza</a>'
        '<a href="/uk/ua/kyiv-right-bank/categories/other_2?type=ignore_1">Other</a>'
    )
    urls = extract_subtype_urls(html, DEFAULT_CATEGORY_URL)
    assert urls == [
        "https://glovoapp.com/uk/ua/kyiv-right-bank/categories/yizha_1?type=burgeri_34789",
        "https://glovoapp.com/uk/ua/kyiv-right-bank/categories/yizha_1?type=pitsa_34701",
    ]


def test_api_glovo_endpoint():
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    resp = client.get("/api/glovo")
    assert resp.status_code == 200
    payload = resp.json()
    assert "restaurants" in payload
    assert "items" in payload

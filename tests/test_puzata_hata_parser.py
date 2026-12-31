import json

from fastapi.testclient import TestClient

from app.main import app
from app.parsers.puzata_hata import parse_choiceqr_html, parse_weight_amount


def test_parse_weight_amount():
    assert parse_weight_amount("200", "g") == (200.0, "100 г", "200 г")
    assert parse_weight_amount("50/10", "g") == (60.0, "100 г", "50/10 г")
    assert parse_weight_amount("115/4/2", "g") == (121.0, "100 г", "115/4/2 г")
    assert parse_weight_amount("500", "ml") == (500.0, "100 мл", "500 мл")
    assert parse_weight_amount("0.5", "l") == (500.0, "100 мл", "0.5 л")
    assert parse_weight_amount("2", "pcs") == (None, "", "2 шт")
    assert parse_weight_amount("", "g") == (None, "", "")


def test_parse_choiceqr_html():
    payload = {
        "props": {
            "app": {
                "place": {"name": "Пузата Хата Мінська"},
                "categories": [
                    {"_id": "c1", "name": "Перші страви"},
                    {"_id": "c2", "name": "Випічка"},
                    {"_id": "c3", "name": "Порожня"},
                ],
                "menu": [
                    {
                        "_id": "m1",
                        "name": "Борщ український",
                        "category": "c1",
                        "price": 7500,
                        "weight": "300",
                        "weightType": "g",
                        "kcal": 65.5,
                        "available": True,
                        "description": "Зі сметаною",
                        "media": [{"medium": "https://cdn.example.com/borsch.jpg"}],
                    },
                    {
                        "_id": "m2",
                        "name": "Пампушки",
                        "category": "c2",
                        "price": 1800,
                        "weight": "50/10",
                        "weightType": "g",
                        "kcal": 377,
                        "available": True,
                    },
                    {
                        "_id": "m3",
                        "name": "Недоступно",
                        "category": "c1",
                        "price": 5000,
                        "available": False,
                    },
                ],
            }
        }
    }
    html = f'<html><head><script id="__NEXT_DATA__" type="application/json">{json.dumps(payload, ensure_ascii=False)}</script></head></html>'
    res = parse_choiceqr_html(html)
    assert res["source"] == "puzata_hata"
    assert res["place_name"] == "Пузата Хата Мінська"
    assert res["total_items"] == 2
    assert res["categories"] == [
        {"name": "Перші страви", "count": 1},
        {"name": "Випічка", "count": 1},
    ]
    borsch = res["items"][0]
    assert borsch["name"] == "Борщ український"
    assert borsch["price"] == 75.0
    assert borsch["price_per_100"] == 25.0
    assert borsch["unit_100_label"] == "100 г"
    assert borsch["kcal_100g"] == 65.5
    assert borsch["image_url"] == "https://cdn.example.com/borsch.jpg"
    pamp = res["items"][1]
    assert pamp["weight_grams"] == 60.0
    assert pamp["weight_display"] == "50/10 г"
    assert pamp["price_per_100"] == 30.0


def test_api_puzata_hata_endpoint():
    client = TestClient(app)
    resp = client.get("/api/puzata-hata")
    assert resp.status_code == 200
    data = resp.json()
    assert "categories" in data
    assert "items" in data

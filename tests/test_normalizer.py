from app.models import RawProduct
from app.services.brands import extract_canonical_brand
from app.services.normalizer import (
    compute_unit_price,
    fix_mixed_cyrillic,
    normalize_product,
    parse_quantity,
    unify_category,
)


def test_parse_quantity_mass_and_shrinkflation():
    val, unit, disp, base = parse_quantity("Масло вершкове Селянське 73% 180 г")
    assert (val, unit, disp, base) == (180.0, "g", "180 г", "1 кг")
    assert compute_unit_price(72.0, val, unit) == 400.0

    val2, unit2, disp2, base2 = parse_quantity("Молоко 2,5% 0,87 кг")
    assert (val2, unit2, disp2, base2) == (0.87, "kg", "0.87 кг", "1 кг")
    assert compute_unit_price(43.5, val2, unit2) == 50.0


def test_parse_quantity_volume_and_multipack():
    val, unit, disp, base = parse_quantity("Молоко Яготинське 2.6% 900 мл")
    assert (val, unit, disp, base) == (900.0, "ml", "900 мл", "1 л")
    assert compute_unit_price(45.0, val, unit) == 50.0

    val_m, unit_m, disp_m, base_m = parse_quantity("Йогурт 4х100 г")
    assert (val_m, unit_m, disp_m, base_m) == (400.0, "g", "400 г", "1 кг")
    assert compute_unit_price(60.0, val_m, unit_m) == 150.0


def test_parse_quantity_pieces_and_ratio_hint_fallback():
    val, unit, disp, base = parse_quantity("Яйця курячі С1 10 шт")
    assert (val, unit, disp, base) == (10.0, "pcs", "10 шт", "1 шт")
    assert compute_unit_price(65.0, val, unit) == 6.5

    val_h, unit_h, disp_h, base_h = parse_quantity("Філе куряче охолоджене", ratio_hint="1 кг")
    assert (val_h, unit_h, disp_h, base_h) == (1.0, "kg", "1 кг", "1 кг")

    val_s, unit_s, disp_s, base_s = parse_quantity("Томат Чері сливка", ratio_hint="400г")
    assert (val_s, unit_s, disp_s, base_s) == (400.0, "g", "400 г", "1 кг")


def test_normalize_product_discount_and_category():
    raw = RawProduct(
        store="silpo",
        external_id="123",
        title="Кава мелена Jacobs Monarch 250 г",
        price=150.0,
        old_price=200.0,
    )
    norm = normalize_product(raw)
    assert norm.discount_pct == 25
    assert norm.savings_uah == 50.0
    assert norm.unit_price == 600.0
    assert norm.old_unit_price == 800.0
    assert norm.base_unit == "1 кг"
    assert norm.category_unified == "Кава та чай"
    assert unify_category("meat-fish-poultry-ekomarket", "Філе куряче") == "М'ясо та птиця"


def test_fix_mixed_cyrillic_and_brand_extraction():
    # ATB Latin homoglyphs inside Cyrillic words
    assert fix_mixed_cyrillic("Пивo 0,9 л GARAGE зі смaкoм") == "Пиво 0,9 л GARAGE зі смаком"
    assert fix_mixed_cyrillic("Молоко 370 г Iчня згущене") == "Молоко 370 г Ічня згущене"
    assert fix_mixed_cyrillic("Кава Jacobs Monarch 250 г") == "Кава Jacobs Monarch 250 г"

    assert extract_canonical_brand("Молоко 0,9 кг Молокія 2,5%", None) == "Молокія"
    assert extract_canonical_brand("Масло 180 г Ферма селянське 72,6%", None) == "Ферма"
    assert extract_canonical_brand("Кава мелена Jacobs Monarch 250 г", None) == "Jacobs"
    assert extract_canonical_brand("Конструктор LEGO Minecraft Куряча ферма", "LEGO") == "LEGO"


def test_fallback_product_url_generated_when_missing():
    p = normalize_product(
        RawProduct(store="silpo", external_id="no-url", title="Молоко 2.5%", price=40.0, product_url=None)
    )
    assert p.product_url is not None
    assert p.product_url.startswith("https://silpo.ua/search?find=")


def test_subcategory_classification():
    from app.services.normalizer import classify_category

    assert classify_category(None, "Молоко Яготинське 2,5% 900 мл") == ("Молочні продукти та яйця", "Молоко")
    assert classify_category(None, "Масло вершкове Ферма Екстра 82% 180 г") == ("Молочні продукти та яйця", "Масло та маргарин")
    assert classify_category(None, "Капсули для посудомийних машин Finish Ultimate Plus") == ("Побутова хімія та гігієна", "Для посуду та прибирання")
    assert classify_category(None, "Корм для котів Whiskas з куркою 85 г") == ("Товари для тварин", "Для котів")


def test_non_food_items_never_leak_into_food_categories():
    from app.services.normalizer import classify_category

    non_food_samples = [
        "Коло надувне Зед Фрукти 70см в асортименті",
        "Блокнот Зед Морозиво 15х21см",
        "Іграшка Зед Машинка інерційна",
        "Шкарпетки чоловічі з середнім пагомілком махровий слід",
        "Насадка до швабри ЗЕД мікрофібра 43х14см",
        "Сковорода алюмінієва для млинців 22 см",
        "Органайзер для яєць Зед з кришкою",
        "Декорація Зед Пасхальні яйця 6шт",
        "Шпажки для шашлика Зед бамбукові",
        "Чинка Kum 100-KS пластикова клиноподібна",
        "Нарукавники Зед для плавання 16х18см",
    ]
    for title in non_food_samples:
        cat, _ = classify_category(None, title)
        assert cat == "Дім, іграшки та інше", f"Leaked into {cat}: {title}"

    assert classify_category(None, "Борщ Ніжин По-українськи")[0] == "Бакалія"
    assert classify_category(None, "Набір цукерок Новорічний Roshen")[0] == "Солодощі та снеки"

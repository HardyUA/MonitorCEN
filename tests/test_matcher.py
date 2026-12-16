from app.models import RawProduct
from app.services.matcher import (
    build_comparison_view,
    build_query_plan,
    filter_relevant_items,
    group_for_comparison,
)
from app.services.normalizer import normalize_product


def test_ru_ua_query_plan_and_brand_translation():
    groups, excludes, uk = build_query_plan("кофе")
    assert any("кава" in g for g in groups)
    assert "кава" in uk[0]

    groups_j, _, uk_j = build_query_plan("якобс")
    assert any("jacobs" in g for g in groups_j)
    assert uk_j[0] == "Jacobs"

    groups_b, excludes_b, uk_b = build_query_plan("масло сливочное 82")
    assert "олія" in excludes_b
    assert any("вершков" in g for g in groups_b)
    assert "масло" in uk_b[0]

    groups_o, excludes_o, _ = build_query_plan("подсолнечное масло")
    assert "вершков" in excludes_o
    assert any("олія" in g for g in groups_o)


def test_relevance_filter_removes_peripheral_ingredients():
    milk = normalize_product(
        RawProduct(store="atb", external_id="m1", title="Молоко 0,9 кг Молокія 2,5%", price=61.9)
    )
    cheese = normalize_product(
        RawProduct(
            store="silpo",
            external_id="c1",
            title="Сир Gran Moravia тертий 32% з коров'ячого молока 100 г",
            price=214.0,
        )
    )
    croissant = normalize_product(
        RawProduct(
            store="silpo",
            external_id="cr1",
            title="Круасан «Рудь» на вершковому маслі 420 г",
            price=139.0,
        )
    )
    lego = normalize_product(
        RawProduct(
            store="silpo",
            external_id="l1",
            title="Конструктор LEGO Minecraft Куряча ферма",
            brand="LEGO",
            price=659.0,
        )
    )

    rel_milk = filter_relevant_items([milk, cheese], "молоко")
    assert [x.external_id for x in rel_milk] == ["m1"]

    rel_butter = filter_relevant_items([croissant, lego], "Ферма масло")
    assert rel_butter == []


def test_strict_cross_store_grouping_and_liquid_unit_matching():
    # Single-store offers MUST NEVER form a cross-store comparison group
    s1 = normalize_product(
        RawProduct(store="silpo", external_id="s1", title="Масло вершкове Ферма Селянське 72,6% 180 г", price=125.0)
    )
    s2 = normalize_product(
        RawProduct(store="silpo", external_id="s2", title="Масло вершкове Ферма Селянське 72,6% 400 г", price=270.0)
    )
    assert group_for_comparison([s1, s2], query="Ферма масло") == []

    # Different stores: 900 ml (1 л) in Silpo vs 0.9 kg (1 кг) in ATB of same brand & fat -> MUST match!
    m_silpo = normalize_product(
        RawProduct(store="silpo", external_id="ms1", title="Молоко Молокія ультрапастеризоване 2,5% 900 мл", price=66.0, is_promo=False)
    )
    m_atb = normalize_product(
        RawProduct(store="atb", external_id="ma1", title="Молоко 0,9 кг Молокія 2,5%", price=61.9, is_promo=False)
    )
    active, leaders, brands, groups = build_comparison_view([m_silpo, m_atb], query="молоко")
    assert len(active) == 2
    assert set(leaders.keys()) == {"silpo", "atb"}
    assert brands[0].brand == "Молокія"
    assert brands[0].stores_count == 2
    assert len(groups) == 1
    grp = groups[0]
    assert grp.stores_count == 2
    assert grp.best_store == "atb"
    assert set(grp.per_store_best.keys()) == {"silpo", "atb"}

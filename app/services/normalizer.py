from __future__ import annotations

import re
from typing import Optional
from urllib.parse import quote_plus

from app.models import STORE_LABELS, BaseUnit, NormalizedProduct, RawProduct
from app.services.brands import extract_canonical_brand

_CYRILLIC_RE = re.compile(r"[А-Яа-яІіЇїЄєҐґ]")
_LATIN_HOMOGLYPHS = str.maketrans(
    "aceiopxyABCEHIKMOPTX",
    "асеіорхуАВСЕНІКМОРТХ",
)
_WORD_RE = re.compile(r"[A-Za-zА-Яа-яІіЇїЄєҐґ]+")


def fix_mixed_cyrillic(text: str) -> str:
    """Fix Latin homoglyphs embedded inside Cyrillic words (e.g. ATB 'Пивo' -> 'Пиво', 'Iчня' -> 'Ічня')."""
    if not text:
        return text

    def _replace(match: re.Match[str]) -> str:
        word = match.group(0)
        if _CYRILLIC_RE.search(word):
            return word.translate(_LATIN_HOMOGLYPHS)
        return word

    return _WORD_RE.sub(_replace, text)

_UNIT_MAP: dict[str, str] = {
    "кг": "kg",
    "kg": "kg",
    "г": "g",
    "гр": "g",
    "грн": "",
    "g": "g",
    "л": "l",
    "l": "l",
    "мл": "ml",
    "ml": "ml",
    "шт": "pcs",
    "pcs": "pcs",
    "капс": "pcs",
    "капсул": "pcs",
    "капсули": "pcs",
    "капсула": "pcs",
    "пак": "pcs",
    "пакет": "pcs",
    "пакетик": "pcs",
    "пакетиків": "pcs",
    "рул": "pcs",
    "рулонів": "pcs",
}

_UNIT_PATTERN = r"(?:кг|kg|гр(?!н)|г(?!рн)|g|мл|ml|л|l|шт|pcs|капсул[иа]?|капс|пакетиків|пакетик|рулонів|рул)"

_MULTIPACK_RE = re.compile(
    rf"(?<!\d)(\d{{1,3}})\s*[xх*×]\s*(\d+(?:[.,]\d+)?)\s*({_UNIT_PATTERN})(?![а-яіїєґa-z])",
    re.IGNORECASE,
)

_SINGLE_QTY_RE = re.compile(
    rf"(?<!\d)(\d+(?:[.,]\d+)?)\s*({_UNIT_PATTERN})(?![а-яіїєґa-z])",
    re.IGNORECASE,
)

_BARE_UNIT_RE = re.compile(
    rf"^\s*({_UNIT_PATTERN})\s*$",
    re.IGNORECASE,
)


def _canonical_unit(raw_unit: str) -> str:
    key = raw_unit.lower().strip().rstrip(".")
    return _UNIT_MAP.get(key, "")


def _parse_float(value: str) -> float:
    return float(value.replace(",", "."))


def _extract_from_text(text: str) -> Optional[tuple[float, str]]:
    if not text:
        return None
    m_multi = _MULTIPACK_RE.search(text)
    if m_multi:
        count = int(m_multi.group(1))
        val = _parse_float(m_multi.group(2))
        unit = _canonical_unit(m_multi.group(3))
        if unit and count > 0 and val > 0:
            return count * val, unit

    matches = list(_SINGLE_QTY_RE.finditer(text))
    if matches:
        # Prefer mass/volume over pcs when both appear (e.g. "Сирок 4 шт 180 г")
        parsed: list[tuple[float, str]] = []
        for m in matches:
            val = _parse_float(m.group(1))
            unit = _canonical_unit(m.group(2))
            if unit and val > 0:
                parsed.append((val, unit))
        for val, unit in parsed:
            if unit in ("kg", "g", "l", "ml"):
                return val, unit
        if parsed:
            return parsed[0]

    m_bare = _BARE_UNIT_RE.match(text)
    if m_bare:
        unit = _canonical_unit(m_bare.group(1))
        if unit:
            return 1.0, unit

    return None


def _format_quantity_display(val: float, unit: str) -> str:
    unit_labels = {"kg": "кг", "g": "г", "l": "л", "ml": "мл", "pcs": "шт"}
    label = unit_labels.get(unit, unit)
    if abs(val - round(val)) < 1e-6:
        return f"{int(round(val))} {label}"
    return f"{val:g} {label}"


def parse_quantity(
    title: str, ratio_hint: Optional[str] = None
) -> tuple[float, str, str, BaseUnit]:
    """
    Returns (quantity_value, quantity_unit, quantity_display, base_unit).
    Checks title first, then ratio_hint (which in Silpo/Eko often carries exact weight like '400г' or 'kg').
    """
    found = _extract_from_text(title)
    if found is None and ratio_hint:
        found = _extract_from_text(ratio_hint)
    elif found is not None and found[1] == "pcs" and ratio_hint:
        # If title only had '10 шт' or similar, check if ratio_hint gives explicit weight/volume
        hint_found = _extract_from_text(ratio_hint)
        if hint_found and hint_found[1] in ("kg", "g", "l", "ml"):
            found = hint_found

    if found is None:
        return 1.0, "pcs", "1 шт", "1 шт"

    val, unit = found
    if unit == "g" and val >= 1000:
        val = round(val / 1000.0, 4)
        unit = "kg"
    elif unit == "ml" and val >= 1000:
        val = round(val / 1000.0, 4)
        unit = "l"

    if unit in ("kg", "g"):
        base_unit: BaseUnit = "1 кг"
    elif unit in ("l", "ml"):
        base_unit = "1 л"
    else:
        base_unit = "1 шт"

    return val, unit, _format_quantity_display(val, unit), base_unit


def compute_unit_price(price: float, qty_val: float, qty_unit: str) -> float:
    if qty_val <= 0:
        return round(price, 2)
    if qty_unit == "g":
        return round(price / qty_val * 1000.0, 2)
    if qty_unit == "kg":
        return round(price / qty_val, 2)
    if qty_unit == "ml":
        return round(price / qty_val * 1000.0, 2)
    if qty_unit == "l":
        return round(price / qty_val, 2)
    return round(price / qty_val, 2)


NON_FOOD_CATEGORIES: set[str] = {
    "Алкоголь",
    "Побутова хімія та гігієна",
    "Товари для тварин",
    "Дім, іграшки та інше",
}

# Hierarchical rules: (category_unified, [(subcategory, keywords), ...])
# Order matters: non-food (home/toys/stationery/household/pets) MUST be checked BEFORE food
# so items like "Коло надувне Зед Фрукти", "Блокнот Морозиво", "Сковорода для млинців"
# never leak into food categories!
_HIERARCHY_RULES: list[tuple[str, list[tuple[str, tuple[str, ...]]]]] = [
    (
        "Товари для тварин",
        [
            ("Для котів", ("для котів", "для кішок", "котяч", "whiskas", "felix", "sheba", "friskies для кот", "наповнювач для котів")),
            ("Для собак та інших", ("для собак", "собач", "pedigree", "chappi", "royal canin", "club 4 paws", "purina", "корм для", "ласощі для собак", "ласощі для котів")),
        ],
    ),
    (
        "Дім, іграшки та інше",
        [
            (
                "Іграшки та відпочинок",
                (
                    "іграшк", "іграшков", "ігровий набір", "набір ігровий",
                    "надувн", "нарукавник", "жилет для плав", "басейн",
                    "машинк", "ляльк", "конструктор", "lego", "пазл",
                    "ліплен", "пластилін", "слайм", "мозаїк", "бульбашк",
                    "пістолет водян", "повітряний змій", " м'яч", " мяч ",
                    "набір для піску", "творчост", "розмальовк", "розфарбовк",
                    "tigres", "meritoys", "kiddieplay",
                ),
            ),
            (
                "Канцтовари та книги",
                (
                    "фломастер", "олівц", "олівец", "ластик", "чинка",
                    "стругачк", "точилк", "зошит", "блокнот", "щоденник",
                    "альбом ", "папір кольор", "дошка маркер", "маркер ",
                    "клей ", "ножиц", "степлер", "скріпк", "лінійк",
                    "пенал", "книга ", "прописи", "наклейк", "стікер",
                ),
            ),
            (
                "Посуд та кухня",
                (
                    "сковород", "сковорідк", "каструл", "сотейник", "тарілк",
                    "миск", "салатник", "чашк", "кухоль", "кружк", "набір стаканів",
                    "стакани однораз", "стакани папер", "стакан склян", "келих", "бокал", "термос", "термокруж",
                    "ємність для зберіг", "контейнер харч", "ланч-бокс",
                    "органайзер", "шпажк", "зубочистк", "прищіпк", "фольга",
                    "пергамент", "рукав для запік", "плівка харч", "формочк",
                    "форма для випік", "прихватк", "рукавичка кух",
                    "кухонне начин", "кухонний набір", "набір кухонн",
                    "дошка обробн", "тертка", "штопор", "ножі однораз",
                    "ножі дерев", "одноразов", "виделк", "ложк",
                ),
            ),
            (
                "Одяг, дім та електротовари",
                (
                    "шкарпетк", "колгот", "труси ", "капці", "тапочк",
                    "рушник махр", "рушник кух", "плед ", "ковдр", "подушк",
                    "постіль", "резинка для волос", "резинки для волос",
                    "набір резинок", "заколк", "обруч для волос", "гребінец",
                    "парасоль", "батарейк", "energizer", "duracell",
                    "лампочк", "ліхтар", "подовжувач", "вентилятор",
                    "швабр", "мікрофібр", "віник", "совок", "відро",
                    "валик для чищ", "щітка ", "вішалк", "euroelectric",
                ),
            ),
            (
                "Декор та свята",
                (
                    "прикрас", "декораці", "декоративн", "ялинков", "гірлянд",
                    "свічк", "підсвічник", "карнавальн", "панчоха",
                    "хлопавк", "бенгальськ", "фоторамк", " зед ", " зeд ",
                ),
            ),
        ],
    ),
    (
        "Побутова хімія та гігієна",
        [
            ("Для прання", ("пральн", "порошок для пран", "гель для пран", "капсули для пран", "кондиціонер для білизн", "ополіскувач для білизн", "persil", "ariel", "tide", "perwoll", "silan", "lenor", "losk", "wash&free")),
            ("Для посуду та прибирання", ("посудомийн", "таблетки для посуд", "капсули для посуд", "засіб для мит", "миюч", "очищувач", "frosch", "finish", "fairy", "domestos", "cif", "bref", "аромадифузор", "освіжувач", "відбілювач", "губк", "пакети для сміт")),
            ("Папір та серветки", ("туалетн", "папір туалет", "паперові рушник", "серветк", "zewa", "сніжна панда", "обухів", "рушники папер", "ватні диск", "диски ватні", "ватні паличк")),
            ("Гігієна та догляд", ("шампун", "бальзам для волос", "гель для душ", "мило ", "зубн", "дезодорант", "антиперспірант", "підгузк", "huggies", "pampers", "прокладк", "крем для рук", "крем для облич", "бритв", "блиск для губ", "бомбочк", "міцелярн", "антисептик", "loreal", "l'oreal", "nivea", "dove", "colgate", "sensodyne", "pantene", "head & shoulders")),
        ],
    ),
    (
        "Алкоголь",
        [
            ("Пиво та сидр", ("пиво", "сидр", "бирмікс", "бірмікс", "garage", "оболонь", "львівське", "чернігівське", "carlsberg", "tuborg", "stella artois", "beer")),
            ("Ігристе та шампанське", ("ігрист", "шампан", "просекко", "prosecco", "фраголіно", "fragolino", "brut", "брют")),
            ("Вино", (" вино ", " вино,", "каберне", "мерло", "шардоне", "совіньйон", "рислінг", "wine", "вермут", "martini")),
            ("Міцний алкоголь", ("горілк", "віскі", "коньяк", "бренді", " ром ", " джин ", "лікер", "текіл", "настоянк", "бальзам алк", "vodka", "whisky", "alcohol", "alco")),
        ],
    ),
    (
        "Молочні продукти та яйця",
        [
            ("Яйця", (" яйц", " яєц", "перепелин", "eggs")),
            ("Масло та маргарин", ("масло вершков", "масло солодковерш", "масло селянськ", "масло екстра", "масло бутерброд", "масло топлене", "масло 7", "масло 8", "масло 6", "масло 5", "маргарин", "спред")),
            ("Молоко", ("молоко", "milk")),
            ("Сметана та вершки", ("сметан", "вершк")),
            ("Кефір та ряжанка", ("кефір", "ряжанк", "закваск", "айран", " тан ")),
            ("Сир кисломолочний та сирки", ("кисломолоч", "сирок", "сиркова маса", "творог")),
            ("Йогурти та десерти", ("йогурт", "десерт молоч", "напій молоч", "пудинг", "actimel", "activia", "растішка", " чудо ", "чудо-")),
        ],
    ),
    (
        "Сири та ковбаси",
        [
            ("Ковбаси", ("ковбас", "салямі", "сервелат", "брауншвейг", "сальчичон", "фует", "чорізо", "sausage", "kovbasy")),
            ("Сосиски та сардельки", ("сосиск", "сардельк", "шпикачк")),
            ("Шинка, бекон та делікатеси", (" шинк", "бекон", "балик", "буженин", "грудинк", "хамон", "прошуто", "паштет", "карбонад", "вирізка копч", " сало")),
            ("Моцарела та розсільні сири", ("моцарел", "сулугун", "фета", "бринз", "адигейськ", "рікота", "бурата", "халумі")),
            ("Крем-сир та плавлений", ("крем-сир", "крем сир", "сир-крем", "сир плавлен", "сир вершков", "філадельфі", "philadelphia", "маскарпоне", "сирний продукт")),
            ("Сир твердий", (" сир ", " сир,", "пармезан", "гауда", "чеддер", "маасдам", "радомер", "емменталь", " брі ", "камамбер", "дорблю", "cheese", "syry")),
        ],
    ),
    (
        "М'ясо та птиця",
        [
            ("Курятина та індичка", ("куряч", "курк", "курчат", "бройлер", "четвертин", "індич", "качин", "качк", "філе кур", "крильц", " гомілк", "стегн", "наша ряба", "епікур", "poultry")),
            ("Свинина", ("свинин", "свиняч", "ошийок", "лопатка свин", "ребра свин", "корейк", "биток свин")),
            ("Яловичина", ("ялович", "телятин", "стейк ялов")),
            ("Фарш та напівфабрикати", ("фарш", "котлет", "шашлик", "купат", "ковбаски для грил", "м'яс", "мяс", "meat")),
        ],
    ),
    (
        "Риба та морепродукти",
        [
            ("Червона риба та ікра", ("лосос", "сьомг", "форел", " ікр", "горбуш", "кета")),
            ("Креветки та морепродукти", ("кревет", "кальмар", "міді", "восьминіг", "морський коктейль", "равлик", "устриц", "seafood")),
            ("Крабові палички та пресерви", ("крабов", "пресерв", "тунец", "шпрот", "сардин", "кільк")),
            ("Риба охолоджена та солена", (" риб", "оселед", "скумбр", " хек", "минтай", "дорадо", "сібас", "тріск", "камбал", " сом ", "короп", "fish", "ryba")),
        ],
    ),
    (
        "Овочі та фрукти",
        [
            ("Гриби", ("гриб", "печериц", "глив", "шампіньйон")),
            ("Зелень та салати", ("зелен", "салат ", "рукол", "шпинат", "кріп", "петрушк", "базилік", "кінз", "мікрогрін")),
            ("Фрукти та ягоди", ("яблук", "банан", "апельсин", "мандарин", "лимон", "грейпфрут", "помело", "лайм", "виноград", "груш", "ківі", "авокадо", "гранат", "хурма", "манго", "ананас", "ягод", "лохин", "полуниц", "малин", "фрукт", "fruits")),
            ("Овочі", ("томат", "помідор", "огір", "картопл", "цибул", "моркв", "капуст", "перець", "буряк", "часник", "баклажан", "кабачок", "гарбуз", "редис", "брокол", "овоч", "vegetables", "pomidory", "ovochi")),
        ],
    ),
    (
        "Кава та чай",
        [
            ("Кава в зернах", ("кава в зерн", "кава зерн", "зернова", "coffee beans")),
            ("Кава мелена", ("кава мелен", "мелена")),
            ("Кава розчинна та 3в1", ("кава розчин", "розчинна", "сублім", "3в1", "3 в 1", "кавовий напій", "капсули кав", "дріп", "кава", "кофе", "coffee")),
            ("Чай", ("чай", "tea", "chay")),
            ("Какао та цикорій", ("какао", "цикорій", "гарячий шоколад")),
        ],
    ),
    (
        "Солодощі та снеки",
        [
            ("Шоколад та батончики", ("шоколад", "батончик", "snickers", "twix", "bounty", "mars", "kinder", "milka", "nutella", "шоколадн", "nesquik")),
            ("Цукерки", ("цукерк", "цукерок", "драже", "льодяник", "карамель", "желейк", "мармелад", "зефір", "пастил", "халв", "рафаелло", "ferrero", "гумка жувальн", "жувальна гумка", "mentos", "orbit", "dirol", "кондитерськ")),
            ("Печиво, вафлі та випічка", ("печив", "вафл", "торт", "тістечк", "пряник", "бісквіт", "круасан", "рулет ", "кекс", "еклер", "макаронс", "тарт", "пірог", "пиріг", "булочк", "пончик", "донат", "штрудель")),
            ("Чіпси, сухарики, снеки", ("чіпс", "чипс", "сухарик", "попкорн", "снек", "крекер", "соломк", "гріссіні", "начос", "lay's", "flint")),
            ("Горіхи та сухофрукти", ("горіх", "мигдаль", "кеш'ю", "фісташк", "арахіс", "фундук", "насінн", "курага", "чорнослив", "родзинк", "фінік", "сухофрукт")),
        ],
    ),
    (
        "Заморожені продукти",
        [
            ("Морозиво", ("морозив", "пломбір", "ескімо", "ріжок", "ice-cream")),
            ("Пельмені, вареники, тісто", ("пельмен", "вареник", "хінкалі", "млинц", "сирник", "нагетс", "піца заморож", "тісто заморож", "чебурек")),
            ("Заморожені овочі та суміші", ("заморож", "frozen")),
        ],
    ),
    (
        "Напої",
        [
            ("Вода мінеральна та питна", ("вода ", "вода,", "мінеральн", "моршинськ", "боржомі", "миргородськ", "карпатська джерельна", "water")),
            ("Соки та нектари", ("сік ", "нектар", "морс", "компот", "смузі", "sandora", "садочок", "jaffa", "juice")),
            ("Газовані напої", ("кола", "coca-cola", "пепсі", "pepsi", "фанта", "fanta", "спрайт", "sprite", "schweppes", "лимонад", "живчик", "квас", "напій безалк")),
            ("Енергетики та холодний чай", ("енергетик", "енергетичн", "холодний чай", "ice tea", "напій", "drinks", "beverages")),
        ],
    ),
    (
        "Бакалія",
        [
            ("Олія та оцет", ("олія", "оцет", "бальзаміч", "oil")),
            ("Макарони та локшина", ("макарон", "спагет", "локшин", "вермішел", "паста ", "мівіна", "рамен", "pasta")),
            ("Крупи та пластівці", ("круп", "греч", " рис ", "вівсян", "булгур", "кус-кус", "кіноа", "пшоно", "манн", "пластівц", "мюсл", "гранол", "каша ")),
            ("Борошно, цукор, сіль", ("борошн", "цукор", "сіль", "сода", "розпушувач", "дріждж", "крохмал", "стевія", "підсолоджувач")),
            ("Соуси, майонез, кетчуп", ("соус", "кетчуп", "майонез", "гірчиц", "хрін", "аджик", "песто", "томатна паста", "хумус")),
            ("Консервація", ("консерв", "борщ", " суп ", "тушонк", "горошок", "кукурудз", "квасол", "оливк", "маслин", "каперс", "ікра кабачк", "лечо", "огірки марин", "томати марин", "варення", "джем", " мед ")),
            ("Хліб та хлібці", ("хліб", "батон", "лаваш", "багет", "піта", "сухар", "хлібц", "bakery")),
            ("Спеції та додатки", ("спеці", "приправ", "перець чорн", "куркум", "паприк", "кориц", "ваніл", "желатин", "grocery", "bakaliya")),
        ],
    ),
]


def classify_category(category_raw: Optional[str], title: str) -> tuple[str, str]:
    haystack = f" {title} {category_raw or ''} ".lower()
    for category, subrules in _HIERARCHY_RULES:
        for subcat, keywords in subrules:
            for kw in keywords:
                if kw in haystack:
                    return category, subcat
    return "Дім, іграшки та інше", "Інше"


def unify_category(category_raw: Optional[str], title: str) -> str:
    return classify_category(category_raw, title)[0]


def _fallback_store_url(store: str, title: str) -> str:
    q = quote_plus(title.strip())
    if store == "silpo":
        return f"https://silpo.ua/search?find={q}"
    if store == "atb":
        return f"https://www.atbmarket.com/sch?query={q}"
    if store == "ekomarket":
        return f"https://eko.zakaz.ua/uk/search/?q={q}"
    return f"https://www.google.com/search?q={q}"


def normalize_product(raw: RawProduct, updated_at: str = "") -> NormalizedProduct:
    clean_title = fix_mixed_cyrillic(raw.title.strip())
    clean_raw_brand = fix_mixed_cyrillic(raw.brand.strip()) if raw.brand else None
    canonical_brand = extract_canonical_brand(clean_title, clean_raw_brand)

    qty_val, qty_unit, qty_display, base_unit = parse_quantity(
        clean_title, raw.ratio_hint
    )
    price = round(float(raw.price), 2)
    old_price = (
        round(float(raw.old_price), 2)
        if raw.old_price is not None and raw.old_price > price
        else None
    )

    discount_pct = raw.discount_pct
    if discount_pct is None or discount_pct <= 0:
        if old_price and old_price > price:
            discount_pct = int(round((old_price - price) / old_price * 100))
        else:
            discount_pct = 0

    savings_uah = round(old_price - price, 2) if old_price and old_price > price else 0.0
    unit_price = compute_unit_price(price, qty_val, qty_unit)
    old_unit_price = (
        compute_unit_price(old_price, qty_val, qty_unit)
        if old_price is not None
        else None
    )

    is_promo = bool(raw.is_promo or discount_pct > 0 or (old_price is not None and old_price > price))

    category_unified, subcategory = classify_category(raw.category_raw, clean_title)

    return NormalizedProduct(
        store=raw.store,
        store_label=STORE_LABELS.get(raw.store, raw.store),
        external_id=raw.external_id,
        title=clean_title,
        brand=canonical_brand,
        category_raw=raw.category_raw,
        category_unified=category_unified,
        subcategory=subcategory,
        price=price,
        old_price=old_price,
        discount_pct=discount_pct,
        savings_uah=savings_uah,
        ratio_hint=raw.ratio_hint,
        quantity_value=qty_val,
        quantity_unit=qty_unit,
        quantity_display=qty_display,
        base_unit=base_unit,
        unit_price=unit_price,
        old_unit_price=old_unit_price,
        promo_until=raw.promo_until,
        image_url=raw.image_url,
        product_url=raw.product_url or _fallback_store_url(raw.store, clean_title),
        in_stock=raw.in_stock,
        is_promo=is_promo,
        updated_at=updated_at,
    )

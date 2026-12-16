from __future__ import annotations

import re
from typing import Optional

from app.models import StoreId

# Canonical display brand -> list of lowercase aliases (Latin, Ukrainian, Russian)
CANONICAL_BRANDS: dict[str, list[str]] = {
    # Coffee & Tea
    "Jacobs": ["jacobs", "якобс"],
    "Lavazza": ["lavazza", "лавацца", "лаваца"],
    "Nescafe": ["nescafe", "nescafé", "нескафе"],
    "Carte Noire": ["carte noire", "карт нуар"],
    "Ambassador": ["ambassador", "амбасадор", "амбассадор"],
    "L'OR": ["l'or", "l`or", "lor"],
    "Dallmayr": ["dallmayr", "далмаєр", "далмайер"],
    "Tchibo": ["tchibo", "чібо", "чибо"],
    "Чорна Карта": ["чорна карта", "черная карта"],
    "Кава зі Львова": ["кава зі львова", "кофе со львова"],
    "Paulig": ["paulig", "пауліг", "паулиг"],
    "Kimbo": ["kimbo", "кімбо", "кимбо"],
    "Illy": ["illy", "іллі"],
    "Lovare": ["lovare", "ловаре"],
    "Greenfield": ["greenfield", "грінфілд", "гринфилд"],
    "Lipton": ["lipton", "ліптон", "липтон"],
    "Ahmad": ["ahmad", "ахмад"],
    "Мономах": ["мономах"],
    "Grace": ["grace", "грейс"],
    "Curtis": ["curtis", "кертіс", "кертис"],
    "Tess": ["tess", "тесс"],
    # Dairy, Butter & Cheese
    "Ферма": ["ферма"],
    "Яготинське": ["яготинське", "яготинское", "яготинськ"],
    "Молокія": ["молокія", "молокия"],
    "Галичина": ["галичина"],
    "Селянське": ["селянське", "селянское"],
    "Простонаше": ["простонаше", "просто наше"],
    "Волошкове поле": ["волошкове поле", "волошковое поле"],
    "Білоцерківське": ["білоцерківське", "белоцерковское"],
    "Злагода": ["злагода"],
    "Радимо": ["радимо"],
    "Славія": ["славія", "славия"],
    "Пирятин": ["пирятин"],
    "Комо": ["комо"],
    "Клуб Сиру": ["клуб сиру", "клуб сыра"],
    "Звенигора": ["звенигора"],
    "President": ["president", "президент"],
    "Danone": ["danone", "данон"],
    "Activia": ["activia", "актівіа", "активиа"],
    "Растішка": ["растішка", "растишка"],
    "Чудо": ["чудо"],
    "Ічня": ["ічня", "ичня"],
    "Первомайський МКК": ["первомайський мкк", "первомайський", "первомайский"],
    "Alpro": ["alpro", "альпро"],
    "Білозгар": ["білозгар", "белозгар"],
    "Добряна": ["добряна"],
    "Шостка": ["шостка"],
    "Фанні": ["фанні", "фанни"],
    "Яготинське для дітей": ["яготинське для дітей"],
    # Oils, Grocery & Sauces
    "Олейна": ["олейна"],
    "Щедрий Дар": ["щедрий дар", "щедрый дар"],
    "Стожар": ["стожар"],
    "Майола": ["майола"],
    "Чумак": ["чумак"],
    "Торчин": ["торчин"],
    "Королівський смак": ["королівський смак", "королевский смак"],
    "Верес": ["верес"],
    "Хуторок": ["хуторок"],
    "Жменька": ["жменька"],
    "Barilla": ["barilla", "барілла", "барилла"],
    "Макфа": ["макфа"],
    "Саркара": ["саркара"],
    "Ласочка": ["ласочка"],
    "Олком": ["олком"],
    "Heinz": ["heinz", "хайнц"],
    "Knorr": ["knorr", "кнорр"],
    "Мівіна": ["мівіна", "мивина"],
    "Bonduelle": ["bonduelle", "бондюель"],
    # Meat, Sausages, Fish & Frozen
    "Наша Ряба": ["наша ряба"],
    "Епікур": ["епікур", "эпикур"],
    "Глобино": ["глобино"],
    "Бащинський": ["бащинський", "бащинский"],
    "Алан": ["алан"],
    "Ятрань": ["ятрань"],
    "М'ясна Гільдія": ["м'ясна гільдія", "мясна гільдія"],
    "Водний Світ": ["водний світ", "водный мир"],
    "Veladis": ["veladis", "веладіс", "веладис"],
    "Norven": ["norven", "норвен"],
    "Vici": ["vici", "вічі", "вичи"],
    "Рудь": ["рудь"],
    "Три Ведмеді": ["три ведмеді", "три медведя"],
    "Ласунка": ["ласунка"],
    "Геркулес": ["геркулес"],
    "Левада": ["левада"],
    # Sweets & Snacks
    "Roshen": ["roshen", "рошен"],
    "Milka": ["milka", "мілка", "милка"],
    "Millennium": ["millennium", "мілленіум", "миллениум"],
    "Світоч": ["світоч", "свиточ"],
    "Корона": ["корона"],
    "АВК": ["авк"],
    "Lay's": ["lay's", "lays", "лейс"],
    "Люкс": ["люкс"],
    "Flint": ["flint", "флінт", "флинт"],
    "Сан Санич": ["сан санич", "сан саныч"],
    "Oreo": ["oreo", "орео"],
    "Kinder": ["kinder", "кіндер", "киндер"],
    "Nutella": ["nutella", "нутелла"],
    "Snickers": ["snickers", "снікерс", "сникерс"],
    "Twix": ["twix", "твікс", "твикс"],
    "Bounty": ["bounty", "баунті", "баунти"],
    "Mars": ["mars", "марс"],
    "Ferrero": ["ferrero", "ферреро"],
    "Raffaello": ["raffaello", "рафаелло"],
    "Ritter Sport": ["ritter sport", "ріттер спорт"],
    # Drinks & Beer
    "Моршинська": ["моршинська", "моршинская"],
    "Миргородська": ["миргородська", "миргородская"],
    "Borjomi": ["borjomi", "боржомі", "боржоми"],
    "Карпатська Джерельна": ["карпатська джерельна", "карпатская родниковая"],
    "Живчик": ["живчик"],
    "Coca-Cola": ["coca-cola", "кока-кола"],
    "Pepsi": ["pepsi", "пепсі", "пепси"],
    "Sprite": ["sprite", "спрайт"],
    "Fanta": ["fanta", "фанта"],
    "Schweppes": ["schweppes", "швепс"],
    "Sandora": ["sandora", "сандора"],
    "Садочок": ["садочок"],
    "Наш Сік": ["наш сік", "наш сок"],
    "Jaffa": ["jaffa", "джаффа"],
    "Оболонь": ["оболонь"],
    "Чернігівське": ["чернігівське", "черниговское"],
    "Львівське": ["львівське", "львовское"],
    "Garage": ["garage", "гараж"],
    "Stella Artois": ["stella artois", "стелла артуа"],
    "Carlsberg": ["carlsberg", "карлсберг"],
    "Tuborg": ["tuborg", "туборг"],
    # Household, Hygiene & Pets
    "Persil": ["persil", "персіл", "персил"],
    "Ariel": ["ariel", "аріель", "ариэль"],
    "Tide": ["tide", "тайд"],
    "Gala": ["gala", "гала"],
    "Losk": ["losk", "лоск"],
    "Perwoll": ["perwoll", "перволь"],
    "Silan": ["silan", "сілан", "силан"],
    "Lenor": ["lenor", "ленор"],
    "Fairy": ["fairy", "фейрі", "фейри"],
    "Finish": ["finish", "фініш", "финиш"],
    "Domestos": ["domestos", "доместос"],
    "Cif": ["cif", "сіф", "сиф"],
    "Bref": ["bref", "бреф"],
    "Zewa": ["zewa", "зева"],
    "Сніжна Панда": ["сніжна панда", "снежная панда"],
    "Обухів": ["обухів", "обухов"],
    "Colgate": ["colgate", "колгейт"],
    "Sensodyne": ["sensodyne", "сенсодин"],
    "Nivea": ["nivea", "нівея", "нивея"],
    "Dove": ["dove", "дав"],
    "Head & Shoulders": ["head & shoulders", "хед енд шолдерс"],
    "Pantene": ["pantene", "пантін", "пантин"],
    "Whiskas": ["whiskas", "віскас", "вискас"],
    "Felix": ["felix", "фелікс", "феликс"],
    "Purina": ["purina", "пуріна", "пурина"],
    "Club 4 Paws": ["клуб 4 лапи", "club 4 paws"],
    # Store private labels
    "Своя Лінія": ["своя лінія", "своя линия"],
    "Розумний Вибір": ["розумний вибір", "умный выбор"],
    "De Luxe": ["de luxe", "де люкс"],
    "Премія": ["премія", "премия"],
    "Повна Чаша": ["повна чаша", "полная чаша"],
    "Перший Ряд": ["перший ряд", "первый ряд"],
}

PRIVATE_LABEL_STORES: dict[str, StoreId] = {
    "Своя Лінія": "atb",
    "Розумний Вибір": "atb",
    "De Luxe": "atb",
    "Премія": "silpo",
    "Повна Чаша": "silpo",
    "Перший Ряд": "ekomarket",
}

_PLACEHOLDER_BRANDS = {
    "без тм",
    "without-brand",
    "власне виробництво",
    "без бренду",
    "ваговий",
    "без марки",
    "no brand",
    "-",
}

_GENERIC_ATB_WORDS = {
    "ультрапастеризоване", "пастеризоване", "вершкове", "солодковершкове",
    "екстра", "класичне", "класичний", "натуральне", "охолоджене", "охолоджений",
    "заморожене", "вагове", "ваговий", "філе", "мелена", "зернова", "розчинна",
    "рафінована", "нерафінована", "незбиране", "згущене", "питна", "мінеральна",
    "негазована", "газована", "сильногазована", "слабогазована", "твердий",
    "кисломолочний", "плавлений", "свіже", "домашнє", "відбірне", "вищого",
    "першого", "білий", "чорний", "зелений", "молочний", "гіркий",
}

# Build sorted alias lookup (longest aliases first for accurate multi-word matching)
_ALIAS_ITEMS: list[tuple[str, str, re.Pattern[str]]] = []
BRAND_ALIAS_LOOKUP: dict[str, tuple[str, list[str]]] = {}

for _canonical, _aliases in CANONICAL_BRANDS.items():
    all_aliases = list(dict.fromkeys([_canonical.lower(), *_aliases]))
    for _alias in all_aliases:
        BRAND_ALIAS_LOOKUP[_alias] = (_canonical, all_aliases)
        _ALIAS_ITEMS.append(
            (
                _alias,
                _canonical,
                re.compile(rf"(?<![а-яіїєґa-z0-9]){re.escape(_alias)}(?![а-яіїєґa-z0-9])", re.IGNORECASE),
            )
        )

_ALIAS_ITEMS.sort(key=lambda x: -len(x[0]))

_QUOTED_BRAND_RE = re.compile(r"[«\"]([^«»\"]{2,26})[»\"]")
_TM_BRAND_RE = re.compile(r"\bТМ\s+([А-ЯІЇЄҐA-Z][А-Яа-яІіЇїЄєҐґA-Za-z0-9'’-]{1,22})")
_ATB_AFTER_QTY_RE = re.compile(
    r"^\S+(?:\s+\S+)?\s+\d+(?:[.,]\d+)?\s*(?:кг|г|гр|л|мл|шт)\s+([А-ЯІЇЄҐA-Z][А-Яа-яІіЇїЄєҐґA-Za-z'’-]{2,22})"
)
_LATIN_BRAND_RE = re.compile(
    r"\b([A-Z][A-Za-z0-9'’&-]{2,}(?:\s+[A-Z][A-Za-z0-9'’&-]{1,}){0,2})\b"
)
_LATIN_STOP = {"XXL", "NEW", "ECO", "BIO", "PRO", "MAX", "TOP", "MIX", "PET", "UHT", "MINI", "SUPER", "ULTRA", "GOLD", "CLASSIC"}


def is_private_label(brand: Optional[str]) -> bool:
    return bool(brand and brand in PRIVATE_LABEL_STORES)


def _match_registry(text: str) -> Optional[str]:
    if not text:
        return None
    low = text.lower()
    for alias, canonical, pat in _ALIAS_ITEMS:
        if alias in low and pat.search(low):
            return canonical
    return None


def extract_canonical_brand(title: str, raw_brand: Optional[str] = None) -> Optional[str]:
    cleaned_raw = (raw_brand or "").strip()
    if cleaned_raw.lower() in _PLACEHOLDER_BRANDS:
        cleaned_raw = ""

    # 1. Check explicit API brand against known registry first (prevents e.g. LEGO "Куряча ферма" -> Ферма)
    if cleaned_raw:
        matched = _match_registry(cleaned_raw)
        if matched:
            return matched
        # Keep non-placeholder explicit brand if it looks valid (e.g. LEGO, Feel good, Ситий двір)
        return cleaned_raw

    # 2. Check title against known brand registry
    # Guard ambiguous terms: "селянське" is also a DSTU butter grade (72.5-73%),
    # so defer it until all other non-ambiguous brands have been checked.
    title_low = title.lower()
    deferred_brand: Optional[str] = None
    for alias, canonical, pat in _ALIAS_ITEMS:
        if alias not in title_low:
            continue
        if alias == "ферма" and ("куряча ферма" in title_low or "міні-ферма" in title_low):
            continue
        if alias == "корона" and "коронавірус" in title_low:
            continue
        if pat.search(title_low):
            if canonical == "Селянське" and "масл" in title_low and "«селянськ" not in title_low:
                deferred_brand = canonical
                continue
            return canonical
    if deferred_brand:
        return deferred_brand

    # 3. Quoted brand «...» or ТМ ...
    m_tm = _TM_BRAND_RE.search(title)
    if m_tm:
        cand = m_tm.group(1).strip()
        if cand.lower() not in _GENERIC_ATB_WORDS:
            return _match_registry(cand) or cand

    m_q = _QUOTED_BRAND_RE.search(title)
    if m_q:
        cand = m_q.group(1).strip()
        if cand.lower() not in _GENERIC_ATB_WORDS and not cand.isdigit():
            return _match_registry(cand) or cand

    # 4. Latin brand name inside Cyrillic title (e.g. "Сир Gran Moravia", "Пиво Seth & Riley's")
    for m_lat in _LATIN_BRAND_RE.finditer(title):
        cand = m_lat.group(1).strip(" &-")
        if cand.upper() not in _LATIN_STOP and len(cand) >= 3:
            return _match_registry(cand) or cand

    # 5. ATB positional heuristic: "<Product> <Qty> <CapitalizedBrand>"
    m_atb = _ATB_AFTER_QTY_RE.search(title)
    if m_atb:
        cand = m_atb.group(1).strip()
        if cand.lower() not in _GENERIC_ATB_WORDS and len(cand) >= 3:
            return _match_registry(cand) or cand

    return None

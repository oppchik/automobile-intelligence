import re
import unicodedata

from .data import BRANDS, REGIONS

_PREFIX = re.compile(r"^(?:г|город)[\s.]+")
_SUFFIX = re.compile(r"[\s.,]+(?:г|город)\.?$")
_NON_ALNUM = re.compile(r"[^a-zа-я0-9]+")


def key(text):
    value = unicodedata.normalize("NFKC", str(text)).casefold().replace("ё", "е").strip()
    value = _SUFFIX.sub("", _PREFIX.sub("", value))
    return _NON_ALNUM.sub("", value)


REGION_VARIANTS = {
    "Москва и МО": ["москва", "москва и мо", "москва и московская область", "мск", "московская область", "москва мо", "мо", "moscow", "moskva", "moscow region"],
    "Санкт-Петербург": ["санкт петербург", "спб", "с пб", "питер", "петербург", "saint petersburg", "st petersburg", "spb", "санкт-петербург и ло"],
    "Екатеринбург": ["екб", "ekaterinburg", "yekaterinburg", "ekat"],
    "Новосибирск": ["новосиб", "nsk", "novosibirsk"],
    "Казань": ["kazan"],
    "Краснодар": ["krasnodar"],
}

BRAND_VARIANTS = {
    "Hyundai": ["хендай", "хендэ", "хундай", "хьюндай", "хёндэ", "хундэ"],
    "Kia": ["киа"],
    "Lada": ["лада", "ваз", "vaz", "лада ваз", "lada vaz"],
    "Volkswagen": ["фольксваген", "vw", "фольцваген", "фольксвагенн"],
    "Toyota": ["тойота"],
    "Skoda": ["шкода", "škoda"],
    "Renault": ["рено"],
    "BMW": ["бмв", "бэмвэ", "бэха"],
    "Haval": ["хавейл", "хавал"],
}

MODEL_VARIANTS = {
    ("Hyundai", "Solaris"): ["солярис"],
    ("Hyundai", "Creta"): ["крета"],
    ("Kia", "Rio"): ["рио"],
    ("Kia", "Sportage"): ["спортейдж", "спортаж"],
    ("Lada", "Vesta"): ["веста"],
    ("Lada", "Granta"): ["гранта"],
    ("Volkswagen", "Polo"): ["поло"],
    ("Volkswagen", "Tiguan"): ["тигуан"],
    ("Toyota", "Camry"): ["камри"],
    ("Toyota", "Corolla"): ["королла", "корола"],
    ("Toyota", "RAV4"): ["рав4", "рав 4", "рав-4"],
    ("Skoda", "Octavia"): ["октавия"],
    ("Skoda", "Rapid"): ["рапид"],
    ("Renault", "Logan"): ["логан"],
    ("Renault", "Duster"): ["дастер"],
    ("BMW", "3 Series"): ["3 серия", "3er", "3 серии", "тройка"],
    ("Haval", "Jolion"): ["джолион"],
}

REGION_BY_KEY = {key(name): name for name in REGIONS}
for _name, _variants in REGION_VARIANTS.items():
    for _variant in _variants:
        REGION_BY_KEY[key(_variant)] = _name

BRAND_BY_KEY = {key(name): name for name in BRANDS}
for _name, _variants in BRAND_VARIANTS.items():
    for _variant in _variants:
        BRAND_BY_KEY[key(_variant)] = _name

MODELS_BY_BRAND = {}
for _brand, _models in BRANDS.items():
    table = {key(m): m for m in _models}
    for (b, m), variants in MODEL_VARIANTS.items():
        if b == _brand:
            for _variant in variants:
                table[key(_variant)] = m
    MODELS_BY_BRAND[_brand] = table
_BRANDLESS_PREFIXES = {b: sorted(t, key=len, reverse=True) for b, t in MODELS_BY_BRAND.items()}


def canonical_region(text):
    k = key(text)
    name = REGION_BY_KEY.get(k)
    return name, key(name) if name else k


def canonical_vehicle(brand, model):
    brand_name = BRAND_BY_KEY.get(key(brand))
    model_key = key(model)
    model_name = None
    if brand_name:
        table = MODELS_BY_BRAND[brand_name]
        model_name = table.get(model_key)
        if model_name is None:
            for prefix in _BRANDLESS_PREFIXES[brand_name]:
                if model_key.startswith(prefix):
                    model_name = table[prefix]
                    break
    return brand_name, model_name, key(brand_name or brand), key(model_name or model)

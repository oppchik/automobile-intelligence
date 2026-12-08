"""Нормализация объявлений и оценка по сопоставимым предложениям."""
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from math import isfinite
from statistics import median

from .aliases import canonical_region, canonical_vehicle, key
from .data import BRANDS, REGIONS
from .engine import CURRENT_YEAR, depreciation_factor, estimate_market_value

MIN_YEAR = 2005
MAX_PRICE = 1_000_000_000
MAX_MILEAGE = 2_000_000
PLAUSIBLE_RATIO = (0.3, 3.0)
ADJUSTMENT_STRENGTH = 1.0
ADJUSTMENT_BOUNDS = (0.5, 2.0)
NO_ADJUSTMENT_MILEAGE = 10000
SMALL_SAMPLE_DEVIATION = 0.4

_SPACES = re.compile(r"\s+")
_RANGE = re.compile(r"(?:^|\s)(?:от|до)(?:\s|\d)|\d\s*[-–—]\s*\d|[$€£]|usd|eur|доллар|евро")
_NOISE_WORDS = re.compile(r"(?<![a-zа-я])(?:цена|стоимость|торг|договорная|договорная цена|обмен|пробег)(?![a-zа-я])\s*:?")
_PARENS = re.compile(r"\([^)]*\)")
_CURRENCY = re.compile(r"(?<![a-zа-я])(?:₽|руб(?:\.|лей|ля|ль)?|р\.?|rub|rur)(?![a-zа-я])")
_UNITS = re.compile(r"(?<![a-zа-я])(?:км|km)(?![a-zа-я])\.?")
_SCALE = re.compile(r"(\d[\d \.,]*?)\s*(млн|миллион[а-я]*|тыс[а-я]*|т\.?\s?р|т\.?\s?км|тр|к|k)(?![a-zа-я])\.?")
_GROUPED = re.compile(r"(\d{1,3}(?:[ .,]\d{3})+|\d+)(?:[.,](\d{1,2}))?")
_YEAR = re.compile(r"((?:19|20)\d{2})(?:\.0+)?(?:\s*(?:г\.?|год|года))?")
_SCALES = {"млн": 1_000_000, "миллион": 1_000_000}


def _text(value):
    if not isinstance(value, str):
        raise ValueError('Expected text')
    result = ' '.join(unicodedata.normalize('NFKC', value).casefold().split())
    if not result:
        raise ValueError('Empty text')
    return result


def _prepare(value):
    return _SPACES.sub(" ", unicodedata.normalize("NFKC", value).casefold().replace("ё", "е")).strip()


def _decimal(text, scale_context=False):
    text = text.strip()
    if not text:
        raise ValueError("No number")
    if scale_context:
        if not re.fullmatch(r"\d+(?:[.,]\d+)?", text.replace(" ", "")):
            raise ValueError("Invalid scaled number")
        return Decimal(text.replace(" ", "").replace(",", "."))
    match = _GROUPED.fullmatch(text)
    if not match:
        raise ValueError("Invalid number")
    whole, fraction = match.group(1), match.group(2)
    value = Decimal(re.sub(r"[ .,]", "", whole))
    return value + Decimal("0." + fraction) if fraction else value


def _amount(value, *, units, lo, hi, zero_ok):
    if isinstance(value, bool):
        raise ValueError("Invalid number")
    if isinstance(value, str):
        text = _prepare(value)
        if _RANGE.search(text):
            raise ValueError("Range or foreign currency")
        text = _PARENS.sub(" ", text)
        text = _NOISE_WORDS.sub(" ", text)
        scaled = _SCALE.search(text)
        if scaled and scaled.group(2) not in ("к", "k") or (scaled and re.fullmatch(r"\s*[\d \.,]+", scaled.group(1))):
            number = _decimal(scaled.group(1), scale_context=True)
            unit = scaled.group(2)
            amount = number * (_SCALES.get(re.sub(r"[а-я]+$", "", unit) if unit.startswith("милли") else unit, 1_000_000 if unit.startswith(("млн", "милли")) else 1000))
            rest = text[:scaled.start()] + " " + text[scaled.end():]
            rest = _CURRENCY.sub(" ", _UNITS.sub(" ", rest))
            if re.search(r"\d", rest):
                raise ValueError("Extra numbers")
        else:
            rest = _CURRENCY.sub(" ", _UNITS.sub(" ", text))
            rest = _SPACES.sub(" ", rest).strip()
            amount = _decimal(rest)
    else:
        try:
            amount = Decimal(str(value))
        except (InvalidOperation, TypeError) as exc:
            raise ValueError("Invalid number") from exc
    if not amount.is_finite() or amount != amount.to_integral_value():
        raise ValueError("Expected a whole number")
    amount = int(amount)
    if amount < lo or amount > hi or (amount == 0 and not zero_ok):
        raise ValueError("Out of range")
    return amount


def parse_price(value):
    """Цена в рублях: число или строка (850 000 ₽, 850к, 0,85 млн, 850.000 р.); валюты и диапазоны отвергаются."""
    return _amount(value, units="price", lo=1, hi=MAX_PRICE, zero_ok=False)


def parse_mileage(value):
    """Пробег в километрах: 85000, «85 000 км», «85 тыс. км», «85,000»."""
    return _amount(value, units="mileage", lo=0, hi=MAX_MILEAGE, zero_ok=True)


def parse_year(value):
    if isinstance(value, bool):
        raise ValueError('Invalid year')
    if isinstance(value, str):
        match = _YEAR.fullmatch(_prepare(value))
        if not match:
            raise ValueError('Invalid year')
        return int(match.group(1))
    number = float(value)
    if not isfinite(number) or not number.is_integer():
        raise ValueError('Invalid year')
    return int(number)


def _integer(value):
    if isinstance(value, bool):
        raise ValueError('Invalid integer')
    number = float(value)
    if not isfinite(number) or not number.is_integer():
        raise ValueError('Invalid integer')
    return int(number)


def _is_plausible(brand_name, model_name, region_name, year, mileage, price):
    if brand_name is None or model_name is None:
        return True
    expected = estimate_market_value(BRANDS[brand_name][model_name], year, mileage, region_name or 'Екатеринбург', 'good')
    ratio = price / expected
    return PLAUSIBLE_RATIO[0] <= ratio <= PLAUSIBLE_RATIO[1]


def normalize_listing(record):
    """Некорректные записи возвращаются как None; неизвестные поля сохраняются."""
    if isinstance(record, dict) and record.get('_n'):
        return record
    try:
        result = dict(record)
        for field in ('brand', 'model', 'region', 'source'):
            result[field] = _text(record[field])
        source_id = record['source_id']
        if source_id is None or isinstance(source_id, bool):
            return None
        result['source_id'] = str(source_id).strip()
        if not result['source_id']:
            return None
        result['year'], result['mileage'] = parse_year(record['year']), parse_mileage(record['mileage'])
        if not MIN_YEAR <= result['year'] <= CURRENT_YEAR:
            return None
        result['price'] = parse_price(record['price'])
        if 'condition' in record:
            result['condition'] = _text(record['condition'])
        brand_name, model_name, brand_key, model_key = canonical_vehicle(record['brand'], record['model'])
        region_name, region_key = canonical_region(record['region'])
        result.update(brand_key=brand_key, model_key=model_key, region_key=region_key, region_name=region_name,
                      suspicious=not _is_plausible(brand_name, model_name, region_name, result['year'], result['mileage'], result['price']),
                      _n=True)
        return result
    except (KeyError, TypeError, ValueError, OverflowError, InvalidOperation):
        return None


def select_comparables(records, *, brand, model, year, mileage, region=None,
                       year_tolerance=2, mileage_tolerance=60000, include_suspicious=False):
    if not isinstance(brand, str) or not isinstance(model, str) or not brand.strip() or not model.strip():
        raise ValueError('Expected text')
    _, _, brand_key, model_key = canonical_vehicle(brand, model)
    year, mileage = _integer(year), _integer(mileage)
    year_tolerance, mileage_tolerance = _integer(year_tolerance), _integer(mileage_tolerance)
    if not MIN_YEAR <= year <= CURRENT_YEAR or min(mileage, year_tolerance, mileage_tolerance) < 0:
        raise ValueError('Invalid comparison parameters')
    region_key = None
    if region is not None:
        if not isinstance(region, str) or not region.strip():
            raise ValueError('Expected text')
        region_key = canonical_region(region)[1]
    found, seen = [], set()
    for record in records:
        item = normalize_listing(record)
        if item is None:
            continue
        if item['brand_key'] != brand_key or item['model_key'] != model_key:
            continue
        if abs(item['year'] - year) > year_tolerance or abs(item['mileage'] - mileage) > mileage_tolerance:
            continue
        if region_key is not None and item['region_key'] != region_key:
            continue
        if item['suspicious'] and not include_suspicious:
            continue
        identity = (item['source'], item['source_id'])
        if identity not in seen:
            seen.add(identity)
            found.append(item)
    return found


TIERS = (
    dict(name='exact', year_tolerance=2, mileage_tolerance=60000, same_region=True),
    dict(name='widened', year_tolerance=3, mileage_tolerance=100000, same_region=True),
    dict(name='cross_region', year_tolerance=3, mileage_tolerance=100000, same_region=False),
)


def _adjust(items, year, mileage, region_name, same_region):
    target = depreciation_factor(year, mileage)
    adjusted = []
    for item in items:
        if item['year'] == year and abs(item['mileage'] - mileage) <= NO_ADJUSTMENT_MILEAGE:
            ratio = 1.0
        else:
            ratio = (target / depreciation_factor(item['year'], item['mileage'])) ** ADJUSTMENT_STRENGTH
        if not same_region:
            if item.get('region_name') is None or region_name is None:
                continue
            ratio *= REGIONS[region_name][1] / REGIONS[item['region_name']][1]
        ratio = min(ADJUSTMENT_BOUNDS[1], max(ADJUSTMENT_BOUNDS[0], ratio))
        adjusted.append(dict(item, price_listed=item['price'], price=item['price'] * ratio))
    return adjusted


def _filter_outliers(items):
    count = len(items)
    prices = [item['price'] for item in items]
    mad = None
    if count >= 7:
        center = median(prices)
        mad = median(abs(p - center) for p in prices)
        if mad > 0:
            items = [item for item in items if 0.67448975 * abs(item['price'] - center) / mad <= 3.5]
    elif count >= 4:
        center = median(prices)
        kept = [item for item in items if abs(item['price'] - center) / center <= SMALL_SAMPLE_DEVIATION]
        if len(kept) >= 3:
            items = kept
    return items, mad


def estimate_from_listings(records, **vehicle):
    """Оценка по медиане сопоставимых объявлений, приведённых к году и пробегу автомобиля.

    Если аналогов мало, окно поиска расширяется (год ±3, пробег ±100 000 км), затем
    допускаются другие регионы с пересчётом по региональному коэффициенту.
    MAD фильтр выбросов применяется от семи аналогов, от четырёх удаляются цены,
    отклоняющиеся от медианы более чем на 40%.
    """
    year, mileage = _integer(vehicle['year']), _integer(vehicle['mileage'])
    region_name = canonical_region(vehicle['region'])[0] if vehicle.get('region') else None
    normalized = [item for item in (normalize_listing(r) for r in records) if item is not None]
    suspicious = sum(1 for item in normalized if item['suspicious'])
    result = dict(status='insufficient_data', count=0, candidate_count=0, mad=None, method='median_mad_adjusted',
                  tier=None, suspicious_excluded=suspicious, estimate=None, minimum=None, maximum=None, comparables=[])
    for tier in TIERS:
        params = dict(vehicle)
        params.update(year_tolerance=tier['year_tolerance'], mileage_tolerance=tier['mileage_tolerance'])
        if not tier['same_region']:
            params['region'] = None
        matches = select_comparables(normalized, **params)
        candidate_count = len(matches)
        adjusted = _adjust(matches, year, mileage, region_name, tier['same_region'])
        items, mad = _filter_outliers(adjusted)
        if candidate_count > result['candidate_count']:
            result.update(candidate_count=candidate_count, count=len(items), mad=mad, tier=tier['name'])
        if len(items) >= 3:
            prices = [item['price'] for item in items]
            if tier['name'] == 'exact':
                status = 'ok' if len(items) >= 7 else ('preliminary' if candidate_count >= 5 else 'indicative')
            else:
                status = 'indicative'
            result.update(status=status, count=len(items), candidate_count=candidate_count, mad=mad, tier=tier['name'],
                          estimate=median(prices), minimum=min(prices), maximum=max(prices), comparables=items)
            return result
    return result

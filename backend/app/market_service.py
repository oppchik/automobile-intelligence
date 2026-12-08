"""Объяснимая предварительная оценка на основе локального пула объявлений.

Объявления отражают запрашиваемые цены, не цены сделок. Расчёт «как есть»
использует стоимость ремонта и оценку тяжести повреждений, не обученную ML-модель.
"""
import json
import logging
import os
import threading
import time
from collections import defaultdict
from pathlib import Path

from .aliases import canonical_vehicle
from .engine import AS_IS_REPAIR_MULTIPLIER, AS_IS_RISK_RATE, as_is_price
from .market_algorithms import estimate_from_listings, normalize_listing

logger = logging.getLogger("avto.market")

DATASET = Path(os.getenv('AUINT_LISTINGS') or Path(__file__).resolve().parents[1] / 'datasets' / 'example_clean.json')
RECHECK_SECONDS = 2.0


def load_listings(path=DATASET):
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(data, list):
        raise ValueError('Dataset must be a JSON list')
    return data


class ListingStore:
    def __init__(self, path=DATASET, recheck_seconds=RECHECK_SECONDS, clock=time.monotonic):
        self.path = Path(path)
        self._recheck = recheck_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._signature = None
        self._checked = None
        self._index = {}
        self.total = 0
        self.invalid = 0
        self.status = 'empty'
        self.error = None

    def refresh(self):
        now = self._clock()
        if self._checked is not None and now - self._checked < self._recheck:
            return
        with self._lock:
            if self._checked is not None and now - self._checked < self._recheck:
                return
            self._checked = now
            try:
                stat = self.path.stat()
                signature = (stat.st_mtime_ns, stat.st_size)
                if signature == self._signature and self.status == 'ready':
                    return
                data = load_listings(self.path)
                items = [normalize_listing(r) for r in data]
                index = defaultdict(list)
                for item in items:
                    if item is not None:
                        index[(item['brand_key'], item['model_key'])].append(item)
                self._index = dict(index)
                self.total, self.invalid = len(data), sum(1 for i in items if i is None)
                self._signature, self.status, self.error = signature, 'ready', None
            except Exception as exc:
                self.error = f'{type(exc).__name__}: {exc}'
                self.status = 'stale' if self._index else 'unavailable'
                logger.warning('listing dataset could not be loaded, using %s data: %s', 'previous' if self._index else 'no', self.error)

    def bucket(self, brand, model):
        self.refresh()
        _, _, brand_key, model_key = canonical_vehicle(brand, model)
        return self._index.get((brand_key, model_key), [])


store = ListingStore()


def _band(base, repair_cost, severity):
    return {key: round(as_is_price(base[key], repair_cost, severity)) for key in ('estimate', 'minimum', 'maximum')}


def estimate_market(records, *, brand, model, year, mileage, region, repair_cost, severity):
    if not 0 <= severity <= 1:
        raise ValueError('Severity must be between 0 and 1')
    if repair_cost < 0:
        raise ValueError('Repair cost must be non-negative')
    pool = records.bucket(brand, model) if isinstance(records, ListingStore) else records
    dataset_status = records.status if isinstance(records, ListingStore) else 'ready'
    base = estimate_from_listings(pool, brand=brand, model=model, year=year, mileage=mileage, region=region)
    if base['estimate'] is None:
        return {
            'status': 'insufficient_data', 'count': base['count'],
            'candidate_count': base['candidate_count'], 'after_repair': None,
            'as_is': None, 'explanation': 'Недостаточно аналогов: требуется минимум 3 объявления одной марки и модели с близким годом и пробегом.',
            'method': 'median_mad_adjusted', 'data_source': 'local_demo_listings', 'dataset_status': dataset_status,
            'suspicious_excluded': base['suspicious_excluded'],
        }
    after = {'estimate': round(base['estimate']), 'minimum': round(base['minimum']), 'maximum': round(base['maximum'])}
    as_is = _band(after, repair_cost, severity)
    repair_discount = round(repair_cost * AS_IS_REPAIR_MULTIPLIER)
    risk_discount = round(after['estimate'] * severity * AS_IS_RISK_RATE)
    confidence = {'ok': 'достаточная', 'preliminary': 'предварительная', 'indicative': 'ориентировочная'}[base['status']]
    scope = {'exact': '', 'widened': ' Окно поиска расширено: год ±3, пробег ±100 000 км.',
             'cross_region': ' Аналоги из других регионов пересчитаны по региональному коэффициенту.'}[base['tier']]
    excluded = f' Исключено объявлений с неправдоподобной ценой: {base["suspicious_excluded"]}.' if base['suspicious_excluded'] else ''
    explanation = (
        f'Количество сопоставимых объявлений: {base["count"]}. Цены приведены к году и пробегу автомобиля, оценка '
        f'после ремонта — медиана; диапазон — минимум и максимум выборки.{scope}{excluded} Оценка «как есть» '
        f'уменьшена на ремонт с резервом 18% ({repair_discount:,} ₽) и риск повреждений '
        f'({risk_discount:,} ₽). Надёжность: {confidence}. Это учебные объявления, не сделки.'
    )
    return {
        'status': base['status'], 'count': base['count'],
        'candidate_count': base['candidate_count'], 'after_repair': after,
        'as_is': as_is, 'repair_discount': repair_discount,
        'risk_discount': risk_discount, 'explanation': explanation,
        'method': 'median_mad_adjusted', 'data_source': 'local_demo_listings', 'tier': base['tier'],
        'dataset_status': dataset_status, 'suspicious_excluded': base['suspicious_excluded'],
    }

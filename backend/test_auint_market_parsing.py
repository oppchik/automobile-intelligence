import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from analysis import reference as ref
from app import main as app_main
from app import market_service
from app.engine import as_is_price, build_sellers
from app.market_algorithms import (estimate_from_listings, normalize_listing, parse_mileage, parse_price, parse_year,
                                   select_comparables)
from app.market_service import ListingStore, estimate_market

TEST_DATA = json.loads((Path(__file__).parent / "test_data.json").read_text(encoding="utf-8"))
VEHICLE = dict(ref.VEHICLE)


def listing(**kw):
    return dict(ref.BASE_LISTING, **kw)


def parsed(fn, value):
    try:
        return fn(value)
    except ValueError:
        return None


class ParserTests(unittest.TestCase):
    def test_price_formats(self):
        for value, expected, tag in ref.PRICE_CASES + ref.HOLDOUT_PRICE_CASES:
            with self.subTest(value=value):
                self.assertEqual(parsed(parse_price, value), expected)

    def test_mileage_formats(self):
        for value, expected, tag in ref.MILEAGE_CASES:
            with self.subTest(value=value):
                self.assertEqual(parsed(parse_mileage, value), expected)

    def test_year_formats_and_range(self):
        for value, expected, tag in ref.YEAR_CASES:
            with self.subTest(value=value):
                record = normalize_listing(listing(source_id="y", year=value))
                self.assertEqual(record["year"] if record else None, expected)

    def test_absurd_values_are_rejected(self):
        for value in (10 ** 12, "99999999999", float("inf")):
            with self.assertRaises(ValueError):
                parse_price(value)
        with self.assertRaises(ValueError):
            parse_mileage(5_000_000)


class AliasTests(unittest.TestCase):
    def matched(self, vehicle, **changes):
        return len(select_comparables([listing(source_id="a", **changes)], **vehicle)) == 1

    def test_region_aliases(self):
        for region, alt in ref.REGION_ALIASES + ref.REGION_ALIASES_HOLDOUT:
            with self.subTest(alt=alt):
                self.assertTrue(self.matched(dict(VEHICLE, region=region), region=alt))

    def test_brand_aliases(self):
        for brand, alt in ref.BRAND_ALIASES:
            model = next(iter(__import__("app.data", fromlist=["BRANDS"]).BRANDS[brand]))
            with self.subTest(alt=alt):
                self.assertTrue(self.matched(dict(VEHICLE, brand=brand, model=model), brand=alt, model=model))

    def test_model_aliases(self):
        for brand, model, alt in ref.MODEL_ALIASES + ref.MODEL_ALIASES_HOLDOUT:
            with self.subTest(alt=alt):
                self.assertTrue(self.matched(dict(VEHICLE, brand=brand, model=model), brand=brand, model=alt))

    def test_other_model_is_not_matched(self):
        self.assertFalse(self.matched(VEHICLE, model="Sportage", brand="Kia"))


class ListingNormalizationTests(unittest.TestCase):
    def test_dirty_formats_are_accepted(self):
        item = normalize_listing(listing(source_id="d", price="850 000 р.", mileage="85 тыс. км", year="2018 г.", region="г. Екатеринбург"))
        self.assertEqual((item["price"], item["mileage"], item["year"], item["region_key"]), (850000, 85000, 2018, "екатеринбург"))

    def test_implausible_price_is_marked_and_excluded(self):
        item = normalize_listing(listing(source_id="s", price=85000))
        self.assertTrue(item["suspicious"])
        self.assertEqual(select_comparables([item], **VEHICLE), [])
        self.assertEqual(len(select_comparables([item], include_suspicious=True, **VEHICLE)), 1)

    def test_invalid_records_are_dropped_without_errors(self):
        for bad in (None, [], "text", {}, listing(source_id=None), listing(source_id="b", price="договорная"), listing(source_id="c", year=2001)):
            self.assertIsNone(normalize_listing(bad))


class EstimateTests(unittest.TestCase):
    def pool(self, n, **kw):
        return [listing(source_id=str(i), **kw) for i in range(n)]

    def test_higher_mileage_analogs_are_adjusted_up(self):
        records = [listing(source_id=str(i), mileage=85000 + 45000, price=800000 + i) for i in range(3)]
        result = estimate_from_listings(records, **VEHICLE)
        self.assertGreater(result["estimate"], 805000)
        self.assertEqual(result["tier"], "exact")

    def test_analogs_inside_dead_zone_are_not_adjusted(self):
        result = estimate_from_listings(self.pool(3, price=850000), **VEHICLE)
        self.assertEqual(result["estimate"], 850000)

    def test_window_is_widened_when_exact_has_too_few(self):
        records = [listing(source_id=str(i), year=2022, price=1100000 + i) for i in range(3)]
        vehicle = dict(VEHICLE, year=2018)
        far = estimate_from_listings(records, **vehicle)
        self.assertEqual(far["status"], "insufficient_data")
        near = [listing(source_id=str(i), year=2015, price=600000 + i) for i in range(3)]
        widened = estimate_from_listings(near, **vehicle)
        self.assertEqual((widened["status"], widened["tier"]), ("indicative", "widened"))

    def test_other_regions_are_used_with_region_correction(self):
        records = [listing(source_id=str(i), region="Москва", price=900000 + i) for i in range(3)]
        result = estimate_from_listings(records, **VEHICLE)
        self.assertEqual((result["status"], result["tier"]), ("indicative", "cross_region"))
        self.assertLess(result["estimate"], 900000)

    def test_small_sample_outlier_is_removed(self):
        prices = [820000, 840000, 850000, 860000, 1200000]
        records = [listing(source_id=str(i), price=p) for i, p in enumerate(prices)]
        result = estimate_from_listings(records, **VEHICLE)
        self.assertEqual(result["count"], 4)
        self.assertLess(result["maximum"], 900000)

    def test_mad_filter_still_works_for_plausible_outliers(self):
        prices = [810000, 820000, 830000, 840000, 850000, 860000, 1900000]
        records = [listing(source_id=str(i), price=p) for i, p in enumerate(prices)]
        result = estimate_from_listings(records, **VEHICLE)
        self.assertEqual((result["count"], result["candidate_count"]), (6, 7))

    def test_as_is_uses_the_engine_formula(self):
        result = estimate_market(self.pool(3, price=850000), repair_cost=100000, severity=0.2, **VEHICLE)
        self.assertEqual(result["as_is"]["estimate"], round(as_is_price(850000, 100000, 0.2)))
        self.assertEqual(result["repair_discount"], 118000)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "listings.json"
        self.addCleanup(self.dir.cleanup)

    def write(self, data):
        self.path.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def store(self):
        return ListingStore(self.path, recheck_seconds=0)

    def test_loads_normalizes_and_indexes(self):
        self.write([listing(source_id="1"), listing(source_id="2", price="договорная"), "junk"])
        s = self.store()
        self.assertEqual(len(s.bucket("Киа", "Рио")), 1)
        self.assertEqual((s.status, s.total, s.invalid), ("ready", 3, 2))

    def test_reloads_when_file_changes(self):
        self.write([listing(source_id="1")])
        s = self.store()
        self.assertEqual(len(s.bucket("Kia", "Rio")), 1)
        self.write([listing(source_id="1"), listing(source_id="2", price=860000)])
        self.assertEqual(len(s.bucket("Kia", "Rio")), 2)

    def test_corrupted_file_keeps_previous_data(self):
        self.write([listing(source_id="1")])
        s = self.store()
        s.bucket("Kia", "Rio")
        self.write("{not json")
        self.assertEqual(len(s.bucket("Kia", "Rio")), 1)
        self.assertEqual(s.status, "stale")

    def test_missing_file_is_unavailable_not_an_error(self):
        s = ListingStore(self.path.with_name("absent.json"), recheck_seconds=0)
        self.assertEqual(s.bucket("Kia", "Rio"), [])
        self.assertEqual(s.status, "unavailable")

    def test_api_answers_when_dataset_is_broken(self):
        self.write("[[[")
        broken = self.store()
        payload = dict(brand="Kia", model="Rio", year=2018, mileage=85000, region="Екатеринбург", repair_cost=100000, severity=0.2)
        with mock.patch("app.market_api.store", broken):
            response = TestClient(app_main.app).post("/api/market-value", json=payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual((response.json()["status"], response.json()["dataset_status"]), ("insufficient_data", "unavailable"))

    def test_shipped_dataset_gives_an_estimate_through_the_api(self):
        payload = dict(brand="Kia", model="Rio", year=2018, mileage=85000, region="Екатеринбург", repair_cost=100000, severity=0.2)
        response = TestClient(app_main.app).post("/api/market-value", json=payload)
        self.assertEqual(response.status_code, 200)
        self.assertIn(response.json()["status"], ("indicative", "preliminary", "ok"))


class CacheTests(unittest.TestCase):
    def test_sellers_cache_returns_independent_copies(self):
        first = build_sellers("Екатеринбург")
        first[0]["seller"] = "mutated"
        self.assertNotEqual(build_sellers("Екатеринбург")[0]["seller"], "mutated")


if __name__ == "__main__":
    unittest.main()

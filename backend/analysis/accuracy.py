import json
import random
import statistics
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.data import BRANDS, CONDITIONS, DAMAGE_CATEGORIES, REGIONS
from app.engine import compute_scenarios, detect_categories, estimate_market_value, run_calculation
from app.market_algorithms import estimate_from_listings, normalize_listing, parse_price, select_comparables
from app.market_service import estimate_market, load_listings
from app.repair_estimator import calculate_detailed_repair

from analysis import reference as ref

RESULTS = Path(__file__).resolve().parent / "results"
CATS = list(DAMAGE_CATEGORIES)
TEST_DATA = json.loads((ROOT / "test_data.json").read_text(encoding="utf-8"))
CAR = dict(brand="Hyundai", model="Solaris", year=2018, mileage=85000, region="Москва и МО", condition="good")


def keyword_hits(text):
    low = text.lower()
    return sorted(k for k, c in DAMAGE_CATEGORIES.items() if any(w in low for w in c.get("keywords", [])))


def estimate_for(categories, description=""):
    result = run_calculation(description=description, damage_categories=categories, photo_count=0, **CAR)
    scenario = compute_scenarios(result, 1, 2)
    return dict(cost=result.variants[1].cost, severity=result.severity,
                as_is=result.as_is_value, decision=scenario.decision)


def estimate_expected(expected):
    visible = [c for c in expected if not DAMAGE_CATEGORIES[c].get("hidden")]
    hidden_text = " ".join(DAMAGE_CATEGORIES[c]["keywords"][0] for c in expected if DAMAGE_CATEGORIES[c].get("hidden"))
    return estimate_for(visible, hidden_text)


def error_class(kind, tag, from_fallback, case_id=None):
    override = ref.CAUSE_OVERRIDES.get(case_id, {}).get(kind)
    if override:
        return f"{kind}_{override}" if override != "yo" else "fn_yo_letter"
    if kind == "fp":
        if from_fallback:
            return "fp_default_body"
        return {"location": "fp_location", "negation": "fp_negation", "substring": "fp_substring",
                "out_of_scope": "fp_out_of_catalog", "fallback": "fp_default_body"}.get(tag, "fp_other")
    return {"inflection": "fn_inflection", "synonym": "fn_synonym", "typo": "fn_typo"}.get(tag, "fn_other")


def spurious(rows, pick):
    chosen = [r for r in rows if pick(r)]
    costs = [r["cost_error"] for r in chosen]
    return dict(n=len(chosen), nonzero=sum(c > 0 for c in costs), mean=statistics.mean(costs), max=max(costs))


def text_recognition(log):
    rows, counts = [], Counter()
    per_cat = {c: Counter() for c in CATS}
    per_tag = defaultdict(lambda: Counter())
    errors = Counter()
    primary_counts = Counter()
    money = []
    for cid, text, expected, tag in ref.TEXT_CASES:
        predicted = detect_categories(text, [])
        hits = keyword_hits(text)
        from_fallback = not hits
        exp, pred = set(expected), set(predicted)
        fp, fn, tp = sorted(pred - exp), sorted(exp - pred), sorted(pred & exp)
        union = exp | pred
        jaccard = len(exp & pred) / len(union) if union else 1.0
        exact = exp == pred
        accidental = exact and from_fallback and bool(exp)
        for c in CATS:
            per_cat[c]["tp"] += c in tp
            per_cat[c]["fp"] += c in fp
            per_cat[c]["fn"] += c in fn
        classes = [error_class("fn", tag, False, cid) for _ in fn]
        classes += [error_class("fp", tag, from_fallback and c == "body", cid) for c in fp]
        errors.update(classes)
        primary = None if exact else classes[0]
        primary_counts[primary or "none"] += 1
        per_tag[tag]["n"] += 1
        per_tag[tag]["exact"] += exact
        per_tag[tag]["jaccard_sum"] += jaccard
        row = dict(id=cid, tag=tag, text=text, expected=sorted(exp), predicted=predicted,
                   keyword_hits=hits, from_fallback=from_fallback, exact=exact, primary_class=primary,
                   accidental_match=accidental, fp=fp, fn=fn, error_classes=classes, jaccard=round(jaccard, 3))
        got = estimate_for([], text)
        row["predicted_cost"] = round(got["cost"])
        if exp:
            want = estimate_expected(sorted(exp))
            row["expected_cost"] = round(want["cost"])
            row["cost_error"] = round(got["cost"] - want["cost"])
            row["cost_error_pct"] = round((got["cost"] - want["cost"]) / want["cost"] * 100, 1)
            row["decision_expected"], row["decision_predicted"] = want["decision"], got["decision"]
            row["decision_flip"] = want["decision"] != got["decision"]
            money.append(row)
        else:
            row["expected_cost"] = 0
            row["cost_error"] = round(got["cost"])
        rows.append(row)
        log.write(json.dumps(dict(stage="text_recognition", **row), ensure_ascii=False) + "\n")
    n = len(rows)
    cats = {}
    for c, v in per_cat.items():
        p = v["tp"] / (v["tp"] + v["fp"]) if v["tp"] + v["fp"] else None
        r = v["tp"] / (v["tp"] + v["fn"]) if v["tp"] + v["fn"] else None
        f1 = 2 * p * r / (p + r) if p and r else None
        cats[c] = dict(tp=v["tp"], fp=v["fp"], fn=v["fn"], precision=p, recall=r, f1=f1)
    tp, fp, fn = (sum(v[k] for v in per_cat.values()) for k in ("tp", "fp", "fn"))
    pmicro, rmicro = tp / (tp + fp), tp / (tp + fn)
    in_scope = [r for r in rows if r["tag"] != "out_of_scope"]
    pct = sorted(abs(r["cost_error_pct"]) for r in money)
    return dict(
        cases=n, exact=sum(r["exact"] for r in rows), exact_rate=sum(r["exact"] for r in rows) / n,
        accidental_matches=sum(r["accidental_match"] for r in rows),
        exact_in_scope=sum(r["exact"] for r in in_scope), cases_in_scope=len(in_scope),
        micro=dict(tp=tp, fp=fp, fn=fn, precision=pmicro, recall=rmicro, f1=2 * pmicro * rmicro / (pmicro + rmicro)),
        by_category=cats,
        by_tag={t: dict(n=v["n"], exact=v["exact"], mean_jaccard=v["jaccard_sum"] / v["n"]) for t, v in per_tag.items()},
        error_classes=dict(errors.most_common()),
        primary_classes={k: v for k, v in primary_counts.most_common() if k != "none"},
        fallback_cases=sum(r["from_fallback"] for r in rows),
        money=dict(n=len(money), median_abs_pct=statistics.median(pct), max_abs_pct=pct[-1],
                   over_10pct=sum(p > 10 for p in pct), decision_flips=sum(r["decision_flip"] for r in money),
                   mean_error=statistics.mean(r["cost_error"] for r in money),
                   car=CAR),
        spurious_cost_on_clean=spurious(rows, lambda r: not r["expected"] and r["tag"] != "out_of_scope"),
        spurious_cost_out_of_scope=spurious(rows, lambda r: r["tag"] == "out_of_scope"),
        rows=rows,
    )


def reference_scenarios(log):
    out = []
    for case in TEST_DATA["scenarios"]:
        d = calculate_detailed_repair(**case["input"])
        for v in d["variants"]:
            want = case["expected"][v["key"]]
            row = dict(stage="reference_estimate", model=case["input"]["model"], variant=v["key"],
                       expected=want, actual=round(v["cost"], 2), abs_diff=round(abs(v["cost"] - want), 4))
            out.append(row)
            log.write(json.dumps(row, ensure_ascii=False) + "\n")
    return dict(n=len(out), max_abs_diff=max(r["abs_diff"] for r in out), rows=out)


def estimate_grid():
    stats = Counter()
    anomalies = defaultdict(list)
    ratios = []
    decisions = Counter()
    subsets = [[c for i, c in enumerate(CATS) if mask >> i & 1] for mask in range(1, 1 << len(CATS))]
    n = 0
    for brand, models in BRANDS.items():
        for model in models:
            for region in REGIONS:
                for condition in CONDITIONS:
                    for subset in subsets:
                        visible = [c for c in subset if not DAMAGE_CATEGORIES[c].get("hidden")]
                        text = " ".join(DAMAGE_CATEGORIES[c]["keywords"][0] for c in subset if DAMAGE_CATEGORIES[c].get("hidden"))
                        req = dict(brand=brand, model=model, year=2018, mileage=85000, region=region, condition=condition,
                                   description=text, damage_categories=visible, photo_count=0)
                        d = calculate_detailed_repair(**req)
                        r = run_calculation(**req)
                        n += 1
                        v = d["variants"]
                        stats["variant_sum_ok"] += all(abs(x["cost"] - sum(x[k] for k in ("parts_cost", "labor_cost", "diagnostic", "contingency"))) < 0.01 for x in v)
                        stats["amounts_sum_ok"] += all(x["amounts"]["total"] == sum(x["amounts"][k] for k in ("parts", "labor", "diagnostic", "contingency")) for x in v)
                        stats["order_ok"] += v[2]["cost"] <= v[1]["cost"] <= v[0]["cost"]
                        stats["used_equals_independent"] += abs(v[2]["cost"] - v[1]["cost"]) < 0.01
                        stats["as_is_floor_hit"] += abs(r.as_is_value - r.good_value * 0.35) < 1e-6
                        stats["as_is_gt_after"] += r.as_is_value > r.after_value
                        ratio = v[1]["cost"] / r.after_value
                        ratios.append(ratio)
                        stats["repair_gt_after_value"] += ratio > 1
                        stats["repair_gt_half_after_value"] += ratio > 0.5
                        stats["severity_capped"] += r.severity >= 0.75 - 1e-9
                        s = compute_scenarios(r, 1, 2)
                        decisions[s.decision] += 1
                        stats["scenario3_negative"] += s.scenario3 < 0
                        stats["scenario2_negative"] += s.scenario2 < 0
    ratios.sort()
    return dict(n=n, stats=dict(stats), decisions=dict(decisions),
                repair_ratio=dict(median=statistics.median(ratios), p90=ratios[int(len(ratios) * .9)], max=ratios[-1]))


def js_parity():
    rng = random.Random(7)
    descs = [t for _, t, _, _ in ref.TEXT_CASES]
    brands = [(b, m) for b, ms in BRANDS.items() for m in ms]
    cases = []
    for _ in range(400):
        b, m = rng.choice(brands)
        cases.append(dict(brand=b, model=m, year=rng.randint(2008, 2025), mileage=rng.randint(0, 300000),
                          region=rng.choice(list(REGIONS)), condition=rng.choice(list(CONDITIONS)),
                          description=rng.choice(descs), damage_categories=rng.sample(["body", "optics", "paint"], rng.randint(0, 2)),
                          photo_count=rng.randint(0, 6), photo_severity=rng.choice([None, "minor", "moderate", "severe"])))
    proc = subprocess.run(["node", str(Path(__file__).with_name("js_parity.mjs"))], input=json.dumps(cases),
                          capture_output=True, text=True, check=True)
    js = json.loads(proc.stdout)
    worst = 0.0
    mismatched = 0
    cat_mismatch = 0
    for case, got in zip(cases, js):
        py = run_calculation(**case)
        det = calculate_detailed_repair(**case)
        cat_mismatch += py.categories != got["categories"]
        pairs = [(py.good_value, got["good_value"]), (py.as_is_value, got["as_is_value"]), (py.severity, got["severity"])]
        pairs += [(v.cost, c) for v, c in zip(py.variants, got["costs"])]
        pairs += [(v["amounts"]["total"], c) for v, c in zip(det["variants"], got["totals"])]
        diff = max(abs(a - b) for a, b in pairs)
        worst = max(worst, diff)
        mismatched += diff > 0.01
    return dict(cases=len(cases), mismatched=mismatched, category_mismatches=cat_mismatch, max_abs_diff=worst)


def price_parsing(log):
    rows, counts, errors = [], Counter(), Counter()
    for value, expected, tag in ref.PRICE_CASES:
        try:
            got = parse_price(value)
        except Exception:
            got = None
        if expected is None:
            verdict = "ok" if got is None else "false_accept"
        else:
            verdict = "ok" if got == expected else ("false_reject" if got is None else "wrong_value")
        counts[verdict] += 1
        if verdict != "ok":
            errors[f"{verdict}:{tag}"] += 1
        row = dict(stage="price_parsing", input=repr(value), expected=expected, actual=got, tag=tag, verdict=verdict)
        rows.append(row)
        log.write(json.dumps(row, ensure_ascii=False) + "\n")
    valid = [r for r in rows if r["expected"] is not None]
    return dict(n=len(rows), verdicts=dict(counts), errors=dict(errors),
                valid_cases=len(valid), valid_accepted=sum(r["verdict"] == "ok" for r in valid), rows=rows)


def listing_parsing(log):
    rows = []
    for lid, changes, should_pass, tag in ref.LISTING_CASES:
        rec = {**ref.BASE_LISTING, "source_id": lid, **changes}
        got = normalize_listing(rec) is not None
        if should_pass and got:
            verdict = "ok"
        elif should_pass:
            verdict = "false_reject"
        elif got:
            verdict = "false_accept"
        else:
            verdict = "ok"
        matched = None
        if got:
            matched = len(select_comparables([rec], **ref.VEHICLE)) == 1
        row = dict(stage="listing_parsing", id=lid, tag=tag, changes={k: repr(v) for k, v in changes.items()},
                   should_pass=should_pass, normalized=got, matches_vehicle=matched, verdict=verdict)
        rows.append(row)
        log.write(json.dumps(row, ensure_ascii=False) + "\n")
    alias = []
    for region, alt in ref.REGION_ALIASES:
        rec = dict(ref.BASE_LISTING, source_id="a", region=alt, brand="Kia", model="Rio")
        found = len(select_comparables([rec], **dict(ref.VEHICLE, region=region))) == 1
        alias.append(dict(kind="region", canonical=region, variant=alt, matched=found))
    for brand, model, alt in ref.MODEL_ALIASES:
        rec = dict(ref.BASE_LISTING, source_id="b", brand=brand, model=alt)
        found = len(select_comparables([rec], **dict(ref.VEHICLE, brand=brand, model=model))) == 1
        alias.append(dict(kind="model", canonical=f"{brand} {model}", variant=alt, matched=found))
    for row in alias:
        log.write(json.dumps(dict(stage="alias_matching", **row), ensure_ascii=False) + "\n")
    return dict(n=len(rows), verdicts=dict(Counter(r["verdict"] for r in rows)),
                normalized_but_unmatched=sum(1 for r in rows if r["normalized"] and not r["matches_vehicle"]),
                alias=alias, alias_matched=sum(a["matched"] for a in alias), alias_total=len(alias), rows=rows)


def plain_median(values):
    s = sorted(values)
    mid = len(s) // 2
    return s[mid] if len(s) % 2 else (s[mid - 1] + s[mid]) / 2


def market_reference(log):
    out = []
    groups = defaultdict(list)
    for r in TEST_DATA["listings"]:
        groups[(r["brand"], r["model"], r["region"])].append(r)
    cases = [
        (("Lada", "Granta", "Екатеринбург"), dict(year=2022, mileage=60000, condition="good")),
        (("Toyota", "Camry", "Москва и МО"), dict(year=2018, mileage=125000, condition="average")),
        (("Hyundai", "Solaris", "Санкт-Петербург"), dict(year=2020, mileage=85000, condition="good")),
    ]
    for (brand, model, region), car in cases:
        rows = groups[(brand, model, region)]
        prices = [r["price"] for r in rows]
        got = estimate_from_listings(rows, brand=brand, model=model, year=car["year"], mileage=car["mileage"], region=region)
        engine_value = estimate_market_value(BRANDS[brand][model], car["year"], car["mileage"], region, car["condition"])
        row = dict(stage="market_reference", car=f"{brand} {model}", n=len(prices),
                   expected_median=plain_median(prices), expected_min=min(prices), expected_max=max(prices),
                   actual_median=got["estimate"], actual_min=got["minimum"], actual_max=got["maximum"],
                   status=got["status"], engine_formula_value=round(engine_value),
                   engine_vs_listings_pct=round((engine_value / plain_median(prices) - 1) * 100, 1))
        out.append(row)
        log.write(json.dumps(row, ensure_ascii=False) + "\n")
    return out


def market_monte_carlo(log):
    rng = random.Random(2026)
    true_price = 1_000_000
    table = []
    for n in (3, 4, 5, 6, 7, 8, 10, 15, 30):
        med_err, mean_err, insufficient = [], [], 0
        for trial in range(2000):
            prices = []
            for i in range(n):
                price = true_price * (1 + rng.gauss(0, 0.06))
                if rng.random() < 0.10:
                    price *= rng.choice((0.4, 2.5))
                prices.append(round(price))
            records = [dict(ref.BASE_LISTING, source_id=str(i), price=p) for i, p in enumerate(prices)]
            got = estimate_from_listings(records, **ref.VEHICLE)
            if got["estimate"] is None:
                insufficient += 1
                continue
            med_err.append(abs(got["estimate"] / true_price - 1) * 100)
            mean_err.append(abs(statistics.mean(prices) / true_price - 1) * 100)
        med_err.sort()
        mean_err.sort()
        row = dict(n=n, trials=2000, insufficient=insufficient,
                   median_abs_err_pct=round(statistics.median(med_err), 2) if med_err else None,
                   p90_abs_err_pct=round(med_err[int(len(med_err) * .9)], 2) if med_err else None,
                   share_over_10pct=round(sum(e > 10 for e in med_err) / len(med_err) * 100, 1) if med_err else None,
                   naive_mean_median_err_pct=round(statistics.median(mean_err), 2) if mean_err else None,
                   naive_mean_p90_err_pct=round(mean_err[int(len(mean_err) * .9)], 2) if mean_err else None)
        table.append(row)
        log.write(json.dumps(dict(stage="market_monte_carlo", **row), ensure_ascii=False) + "\n")
    return table


def market_coverage(log):
    pools = {"shipped_demo": load_listings(), "test_fixture": TEST_DATA["listings"]}
    out = {}
    total = sum(len(ms) for ms in BRANDS.values()) * len(REGIONS)
    for name, pool in pools.items():
        ok = 0
        for brand, models in BRANDS.items():
            for model in models:
                for region in REGIONS:
                    year, mileage = 2018, 85000
                    res = estimate_market(pool, brand=brand, model=model, year=year, mileage=mileage,
                                          region=region.lower(), repair_cost=100000, severity=0.3)
                    ok += res["status"] != "insufficient_data"
        out[name] = dict(listings=len(pool), combinations=total, with_estimate=ok, share=ok / total)
    log.write(json.dumps(dict(stage="market_coverage", **out), ensure_ascii=False) + "\n")
    shipped = load_listings()
    res = estimate_market(shipped, repair_cost=180458, severity=0.4, **{**ref.VEHICLE, "region": "Екатеринбург"})
    engine_case = run_calculation(description="", damage_categories=["body", "optics"], photo_count=0, condition="good", **ref.VEHICLE)
    out["demo_vs_engine"] = dict(listings_after=res["after_repair"]["estimate"], engine_after=round(engine_case.after_value),
                                 listings_as_is=res["as_is"]["estimate"], engine_as_is=round(engine_case.as_is_value))
    return out


def main():
    RESULTS.mkdir(exist_ok=True)
    with open(RESULTS / "accuracy_log.jsonl", "w", encoding="utf-8") as log:
        out = dict(
            text=text_recognition(log),
            estimate_reference=reference_scenarios(log),
            estimate_grid=estimate_grid(),
            js_parity=js_parity(),
            price_parsing=price_parsing(log),
            listing_parsing=listing_parsing(log),
            market_reference=market_reference(log),
            market_monte_carlo=market_monte_carlo(log),
            market_coverage=market_coverage(log),
        )
    (RESULTS / "accuracy.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    t = out["text"]
    print("text exact", t["exact"], "/", t["cases"], "micro", {k: round(v, 3) for k, v in t["micro"].items() if isinstance(v, float)})
    print("errors", t["error_classes"])
    print("money", t["money"])
    print("reference estimate max diff", out["estimate_reference"]["max_abs_diff"])
    print("grid", out["estimate_grid"])
    print("js parity", out["js_parity"])
    print("price", out["price_parsing"]["verdicts"], out["price_parsing"]["errors"])
    print("listing", out["listing_parsing"]["verdicts"], out["listing_parsing"]["alias_matched"], "/", out["listing_parsing"]["alias_total"])
    print("market ref", json.dumps(out["market_reference"], ensure_ascii=False))
    print("coverage", out["market_coverage"])


if __name__ == "__main__":
    main()

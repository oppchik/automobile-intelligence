import csv
import json
import random
import statistics
import sys
import time
from collections import Counter
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance

from app.engine import PHOTO_SEVERITY_BONUS, compute_scenarios, run_calculation
from app.severity import CLASSES, SeverityService, load_real_model

PROJECT = ROOT.parent
SOURCE = PROJECT / "ml" / "data" / "raw" / "source"
MANIFEST = PROJECT / "ml" / "dataset" / "manifest.csv"
RESULTS = Path(__file__).resolve().parent / "results"
CAR = dict(brand="Hyundai", model="Solaris", year=2018, mileage=85000, region="Москва и МО", condition="good")
RANK = {c: i for i, c in enumerate(CLASSES)}


def read_test():
    with open(MANIFEST, encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["split"] == "test"]
    return [(r["relpath"], r["label"], (SOURCE / r["relpath"]).read_bytes()) for r in rows]


def classify_one(service, name, data):
    began = time.perf_counter()
    out = service.classify([(name, data)])
    return out, (time.perf_counter() - began) * 1000


def money(pred, true):
    kwargs = dict(description="", damage_categories=["body", "optics"], photo_count=1, **CAR)
    a = run_calculation(photo_severity=pred, **kwargs)
    b = run_calculation(photo_severity=true, **kwargs)
    da = compute_scenarios(a, 1, 2).decision
    db = compute_scenarios(b, 1, 2).decision
    return a.as_is_value - b.as_is_value, da != db


def to_jpeg(im, quality=92):
    buf = BytesIO()
    im.convert("RGB").save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def synthetic_images(rng):
    out = []
    for i in range(10):
        arr = rng.integers(0, 256, (240, 320, 3), dtype=np.uint8)
        out.append((f"noise_{i}", Image.fromarray(arr)))
    for name, color in [("black", (0, 0, 0)), ("white", (255, 255, 255)), ("gray", (128, 128, 128)),
                        ("red", (200, 30, 30)), ("green", (30, 160, 60)), ("blue", (30, 60, 200))]:
        out.append((f"solid_{name}", Image.new("RGB", (320, 240), color)))
    for i in range(6):
        x = np.linspace(0, 255, 320, dtype=np.uint8)
        arr = np.tile(x, (240, 1))
        stack = np.stack([arr, np.roll(arr, i * 40, axis=1), 255 - arr], axis=-1)
        out.append((f"gradient_{i}", Image.fromarray(stack)))
    for i in range(4):
        arr = ((np.indices((240, 320)).sum(axis=0) // (8 + 8 * i)) % 2 * 255).astype(np.uint8)
        out.append((f"checker_{i}", Image.fromarray(np.stack([arr] * 3, axis=-1))))
    for i in range(4):
        im = Image.new("RGB", (320, 240), (245, 245, 245))
        d = ImageDraw.Draw(im)
        for row in range(8):
            d.text((10, 8 + row * 28), "Account statement page %d line %d" % (i, row), fill=(20, 20, 20))
        out.append((f"text_{i}", im))
    return out


def perturb(im, kind):
    if kind == "jpeg_q25":
        return Image.open(BytesIO(to_jpeg(im, 25)))
    if kind == "downscale_50":
        return im.resize((max(64, im.width // 2), max(64, im.height // 2)), Image.BILINEAR)
    if kind == "dark":
        return ImageEnhance.Brightness(im).enhance(0.45)
    if kind == "rotate_90":
        return im.rotate(90, expand=True)
    if kind == "grayscale":
        return im.convert("L").convert("RGB")
    raise ValueError(kind)


def metrics(pairs):
    n = len(pairs)
    cm = [[0] * 3 for _ in range(3)]
    for t, p in pairs:
        cm[RANK[t]][RANK[p]] += 1
    per = {}
    f1s = []
    for c in CLASSES:
        i = RANK[c]
        tp = cm[i][i]
        fp = sum(cm[j][i] for j in range(3)) - tp
        fn = sum(cm[i]) - tp
        pr = tp / (tp + fp) if tp + fp else 0.0
        rc = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * pr * rc / (pr + rc) if pr + rc else 0.0
        per[c] = dict(precision=pr, recall=rc, f1=f1, support=sum(cm[i]))
        f1s.append(f1)
    return dict(n=n, accuracy=sum(cm[i][i] for i in range(3)) / n, macro_f1=sum(f1s) / 3, confusion=cm, per_class=per)


def pct(values, q):
    s = sorted(values)
    return s[min(len(s) - 1, int(len(s) * q))]


def main():
    RESULTS.mkdir(exist_ok=True)
    began = time.perf_counter()
    load_real_model()
    cold_load_s = time.perf_counter() - began
    began = time.perf_counter()
    load_real_model()
    warm_load_s = time.perf_counter() - began

    service = SeverityService()
    test = read_test()
    first, first_ms = classify_one(service, *[test[0][0], test[0][2]])
    log = open(RESULTS / "cv_log.jsonl", "w", encoding="utf-8")
    rows = []
    for relpath, label, data in test:
        out, wall = classify_one(service, relpath, data)
        item = out["photos"][0]
        row = dict(stage="cv_test", file=relpath, label=label, status=out["status"], severity=out["severity"],
                   confidence=out["confidence"], tau=out["tau"], needs_manual_review=out["needs_manual_review"],
                   elapsed_ms=out["elapsed_ms"], wall_ms=round(wall, 1), probabilities=out["probabilities"])
        if out["severity"]:
            delta, flip = money(out["severity"], label)
            row["as_is_delta_rub"] = round(delta)
            row["decision_flip"] = flip
        rows.append(row)
        log.write(json.dumps(row, ensure_ascii=False) + "\n")
    tau = rows[0]["tau"]
    pairs = [(r["label"], r["severity"]) for r in rows]
    base = metrics(pairs)
    reported = json.loads((PROJECT / "ml" / "reports" / "metrics.json").read_text(encoding="utf-8"))["results"]["test"]["model"]

    accepted = [r for r in rows if not r["needs_manual_review"]]
    errors = [r for r in rows if r["severity"] != r["label"]]
    over = [r for r in errors if RANK[r["severity"]] > RANK[r["label"]]]
    under = [r for r in errors if RANK[r["severity"]] < RANK[r["label"]]]
    err_classes = Counter()
    for r in errors:
        t, p = r["label"], r["severity"]
        err_classes[f"{t}->{p}"] += 1
    acc_errors = [r for r in accepted if r["severity"] != r["label"]]
    deltas = [abs(r["as_is_delta_rub"]) for r in errors]
    signed = [r["as_is_delta_rub"] for r in errors]

    bonus_effect = {c: PHOTO_SEVERITY_BONUS[c] for c in CLASSES}

    rng = np.random.default_rng(11)
    synth = []
    for name, im in synthetic_images(rng):
        out, _ = classify_one(service, name, to_jpeg(im))
        synth.append(dict(stage="cv_synthetic", name=name, severity=out["severity"], confidence=out["confidence"],
                          auto_accepted=not out["needs_manual_review"], status=out["status"]))
        log.write(json.dumps(synth[-1], ensure_ascii=False) + "\n")

    robustness = {}
    subset = []
    per_class = Counter()
    for relpath, label, data in test:
        if per_class[label] < 20:
            per_class[label] += 1
            subset.append((relpath, label, data))
    clean_pairs = []
    for relpath, label, data in subset:
        out, _ = classify_one(service, relpath, data)
        clean_pairs.append((label, out["severity"], out["confidence"]))
    robustness["clean"] = dict(n=len(clean_pairs), accuracy=sum(t == p for t, p, _ in clean_pairs) / len(clean_pairs))
    for kind in ("jpeg_q25", "downscale_50", "dark", "rotate_90", "grayscale"):
        hits, flips, auto_wrong = 0, 0, 0
        for (relpath, label, data), (_, clean_pred, _) in zip(subset, clean_pairs):
            im = perturb(Image.open(BytesIO(data)).convert("RGB"), kind)
            out, _ = classify_one(service, relpath, to_jpeg(im))
            hits += out["severity"] == label
            flips += out["severity"] != clean_pred
            auto_wrong += (not out["needs_manual_review"]) and out["severity"] != label
        robustness[kind] = dict(n=len(subset), accuracy=hits / len(subset), changed_vs_clean=flips, auto_accepted_wrong=auto_wrong)
        log.write(json.dumps(dict(stage="cv_robustness", kind=kind, **robustness[kind])) + "\n")

    by_label = {c: [(p, l, d) for p, l, d in test if l == c] for c in CLASSES}
    brng = random.Random(5)
    bundles = []
    for _ in range(120):
        worst = brng.choice(by_label["severe"])
        others = brng.sample(by_label["minor"], 2)
        files = [(worst[0], worst[2])] + [(o[0], o[2]) for o in others]
        out = service.classify(files)
        bundles.append(dict(result=out["severity"], needs_review=out["needs_manual_review"], confidence=out["confidence"]))
    log.write(json.dumps(dict(stage="cv_bundles", n=len(bundles))) + "\n")
    bundle_counts = Counter(b["result"] for b in bundles)

    latency = {}
    for count in (1, 3, 6):
        samples = []
        for i in range(15):
            files = [(t[0], t[2]) for t in brng.sample(test, count)]
            began = time.perf_counter()
            service.classify(files)
            samples.append((time.perf_counter() - began) * 1000)
        latency[str(count)] = dict(p50=statistics.median(samples), p95=pct(samples, .95), max=max(samples))
    big = Image.open(BytesIO(test[0][2])).convert("RGB").resize((4000, 3000), Image.BICUBIC)
    big_bytes = to_jpeg(big, 90)
    samples = []
    for i in range(8):
        began = time.perf_counter()
        service.classify([("big.jpg", big_bytes)])
        samples.append((time.perf_counter() - began) * 1000)
    latency["12mp_photo"] = dict(bytes=len(big_bytes), p50=statistics.median(samples), max=max(samples))
    latency["test_image_bytes_median"] = statistics.median(len(t[2]) for t in test)

    wall = [r["wall_ms"] for r in rows]
    out = dict(
        model=dict(cold_load_s=cold_load_s, warm_load_s=warm_load_s, first_request_ms=first_ms, tau=tau),
        test=dict(base, reported_accuracy=reported["accuracy"], reported_macro_f1=reported["macro_f1"]),
        coverage=dict(accepted=len(accepted), share=len(accepted) / len(rows),
                      accepted_accuracy=sum(r["severity"] == r["label"] for r in accepted) / len(accepted),
                      errors_total=len(errors), errors_auto_accepted=len(acc_errors),
                      manual_review=len(rows) - len(accepted)),
        error_taxonomy=dict(over_estimated=len(over), under_estimated=len(under), classes=dict(err_classes.most_common()),
                            minor_to_severe=err_classes["minor->severe"], severe_to_minor=err_classes["severe->minor"],
                            adjacent=sum(1 for r in errors if abs(RANK[r["severity"]] - RANK[r["label"]]) == 1)),
        money=dict(reference_car=CAR, categories=["body", "optics"], bonus=bonus_effect,
                   mean_abs_rub=statistics.mean(deltas), max_abs_rub=max(deltas), mean_signed_rub=statistics.mean(signed),
                   decision_flips=sum(1 for r in errors if r.get("decision_flip")), errors=len(errors)),
        synthetic=dict(n=len(synth), auto_accepted=sum(s["auto_accepted"] for s in synth),
                       classes=dict(Counter(s["severity"] for s in synth)),
                       by_kind={k: dict(n=sum(1 for s in synth if s["name"].startswith(k)),
                                        auto=sum(1 for s in synth if s["name"].startswith(k) and s["auto_accepted"]),
                                        classes=dict(Counter(s["severity"] for s in synth if s["name"].startswith(k))))
                                for k in ("noise", "solid", "gradient", "checker", "text")}),
        robustness=robustness,
        bundles=dict(n=len(bundles), result=dict(bundle_counts), auto=sum(1 for b in bundles if not b["needs_review"]),
                     severe_share=bundle_counts["severe"] / len(bundles)),
        latency=dict(per_photo_ms=dict(p50=statistics.median(wall), p95=pct(wall, .95), max=max(wall)), by_photo_count=latency),
    )
    (RESULTS / "cv.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("model", "coverage", "error_taxonomy", "money", "synthetic", "bundles", "latency")}, ensure_ascii=False, indent=1))
    print("test", {k: out["test"][k] for k in ("accuracy", "macro_f1", "reported_accuracy", "reported_macro_f1", "confusion")})
    print("robustness", json.dumps(robustness))


if __name__ == "__main__":
    main()

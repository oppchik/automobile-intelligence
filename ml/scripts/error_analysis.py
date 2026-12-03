import csv
import json
import sys
from collections import Counter, defaultdict

import numpy as np
from PIL import Image, ImageDraw
from scipy.stats import fisher_exact

from avtointellekt.ml.scripts.common import CLASSES, MANIFEST, REPORTS_DIR, SOURCE_DIR
from avtointellekt.ml.scripts.predict import load_head, predict
from avtointellekt.ml.scripts.quality import describe, tags, thresholds


def rows_for(split):
    with open(MANIFEST, encoding="utf-8") as f:
        return [r for r in csv.DictReader(f) if r["split"] == split]


def sheet(items, path, cols=6, size=170):
    rows = (len(items) + cols - 1) // cols
    canvas = Image.new("RGB", (cols * size, rows * (size + 28)), "white")
    d = ImageDraw.Draw(canvas)
    for i, it in enumerate(items):
        with Image.open(SOURCE_DIR / it["relpath"]) as im:
            im = im.convert("RGB")
            im.thumbnail((size, size))
        x, y = (i % cols) * size, (i // cols) * (size + 28)
        canvas.paste(im, (x, y))
        d.text((x + 3, y + size + 2), f"{it['label'][:4]}>{it['pred'][:4]} {it['confidence']:.2f}", fill=(180, 0, 0))
        d.text((x + 3, y + size + 14), ",".join(it["tags"])[:26], fill=(60, 60, 60))
    canvas.save(path, quality=85)


def main():
    train = [describe(SOURCE_DIR / r["relpath"]) for r in rows_for("train")]
    rules = thresholds(train)
    head = load_head()
    report = {"thresholds": {k: {"feature": v[0], "op": v[1], "value": v[2]} for k, v in rules.items()}, "splits": {}}
    pooled = []
    for split in ("val", "test"):
        rows = rows_for(split)
        preds = predict([SOURCE_DIR / r["relpath"] for r in rows], head=head)
        items = []
        for r, p in zip(rows, preds):
            st = describe(SOURCE_DIR / r["relpath"])
            items.append({"relpath": r["relpath"], "label": r["label"], "pred": p["severity"], "confidence": p["confidence"],
                          "auto": not p["needs_manual_review"], "wrong": p["severity"] != r["label"], "tags": tags(st, rules),
                          "stats": st, "split": split})
        pooled += items
        wrong = [i for i in items if i["wrong"]]
        report["splits"][split] = {
            "n": len(items), "errors": len(wrong), "accuracy": 1 - len(wrong) / len(items),
            "errors_auto_accepted": sum(i["auto"] for i in wrong),
            "pairs": dict(Counter(f"{i['label']}->{i['pred']}" for i in wrong)),
        }
    def table(subset):
        out = {}
        tot_wrong = sum(i["wrong"] for i in subset)
        for tag in rules:
            a = [i for i in subset if tag in i["tags"]]
            b = [i for i in subset if tag not in i["tags"]]
            if not a:
                continue
            wa, wb = sum(i["wrong"] for i in a), sum(i["wrong"] for i in b)
            odds, p = fisher_exact([[wa, len(a) - wa], [wb, len(b) - wb]])
            out[tag] = {"n": len(a), "errors": wa, "error_rate": wa / len(a), "error_rate_others": wb / len(b),
                        "fisher_p": float(p), "share_of_errors": wa / tot_wrong}
        return out
    report["tags_pooled"] = table(pooled)
    report["tags_test"] = table([i for i in pooled if i["split"] == "test"])
    by_class = defaultdict(lambda: [0, 0])
    for i in pooled:
        by_class[i["label"]][0] += 1
        by_class[i["label"]][1] += i["wrong"]
    report["error_rate_by_true_class"] = {k: {"n": v[0], "errors": v[1], "rate": v[1] / v[0]} for k, v in by_class.items()}
    wrong_test = sorted([i for i in pooled if i["split"] == "test" and i["wrong"]], key=lambda i: -i["confidence"])
    report["test_error_count_with_any_tag"] = sum(1 for i in wrong_test if i["tags"])
    report["test_errors"] = [{k: v for k, v in i.items() if k != "stats"} for i in wrong_test]
    REPORTS_DIR.mkdir(exist_ok=True)
    (REPORTS_DIR / "error_analysis.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    sheet(wrong_test[:30], REPORTS_DIR / "error_sheet_test_top30.jpg")
    sheet(wrong_test[30:], REPORTS_DIR / "error_sheet_test_rest.jpg")
    print(json.dumps({k: report[k] for k in ("thresholds", "splits", "error_rate_by_true_class")}, ensure_ascii=False, indent=1))
    for name in ("tags_pooled", "tags_test"):
        print(name)
        for t, v in report[name].items():
            print(f"  {t:13s} n={v['n']:3d} err={v['errors']:3d} rate={v['error_rate']:.2f} vs {v['error_rate_others']:.2f} p={v['fisher_p']:.3f}")
    print("test errors with any tag:", report["test_error_count_with_any_tag"], "of", len(wrong_test))


if __name__ == "__main__":
    sys.exit(main())

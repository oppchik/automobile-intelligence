import argparse
import csv
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as Fn
from PIL import Image
from scipy.stats import binomtest
from sklearn.metrics import accuracy_score, cohen_kappa_score, confusion_matrix, f1_score

from avtointellekt.ml.scripts.augment import PERTURBATIONS, perturb
from avtointellekt.ml.scripts.common import BACKBONE_SHA_PREFIX, CLASSES, MANIFEST, MODELS_DIR, REPORTS_DIR, SEED, SOURCE_DIR
from avtointellekt.ml.scripts.extract_features import load_model
from avtointellekt.ml.scripts.finetune import HARD_VAL_KINDS
from avtointellekt.ml.scripts.net import SeverityNet
from avtointellekt.ml.scripts.predict import load_head
from avtointellekt.ml.scripts.predict_v2 import probabilities
from avtointellekt.ml.scripts.preproc import views
from avtointellekt.ml.scripts.probes import synthetic_images

TAU_GRID = [round(t, 2) for t in np.arange(0.40, 0.951, 0.01)]
MARGIN_GRID = [0.0, 0.05, 0.10, 0.15, 0.20]
TARGET_CLEAN, TARGET_HARD, MIN_COVERAGE = 0.80, 0.75, 0.40
N_BOOT = 2000


def load_images(split):
    with open(MANIFEST, encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["split"] == split]
    ims = []
    for r in rows:
        with Image.open(SOURCE_DIR / r["relpath"]) as im:
            ims.append(im.convert("RGB").copy())
    return rows, ims, np.array([CLASSES.index(r["label"]) for r in rows])


@torch.no_grad()
def v1_probabilities(model, head, ims):
    out = []
    for im in ims:
        x = torch.from_numpy(np.stack(views(im, "center", orient=False)))
        emb = []
        for view in (x, torch.flip(x, dims=[3])):
            emb.append(model._avg_pooling(model.extract_features(view)).flatten(1).numpy())
        z = (np.concatenate(emb) - head["mean"]) / head["scale"]
        logits = z @ head["coef"].T + head["intercept"]
        e = np.exp(logits - logits.max(1, keepdims=True))
        out.append((e / e.sum(1, keepdims=True)).mean(0))
    return np.stack(out)


def metrics(y, p):
    pred = p.argmax(1)
    cm = confusion_matrix(y, pred, labels=range(3))
    per = {}
    for i, c in enumerate(CLASSES):
        tp = cm[i, i]
        pr = tp / max(1, cm[:, i].sum())
        rc = tp / max(1, cm[i].sum())
        per[c] = {"precision": float(pr), "recall": float(rc), "f1": float(2 * pr * rc / (pr + rc)) if pr + rc else 0.0, "support": int(cm[i].sum())}
    return {"n": int(len(y)), "accuracy": float(accuracy_score(y, pred)),
            "macro_f1": float(f1_score(y, pred, average="macro", labels=range(3), zero_division=0)),
            "qwk": float(cohen_kappa_score(y, pred, weights="quadratic")),
            "minor_severe_confusions": int(np.sum(np.abs(y - pred) == 2)), "per_class": per, "confusion_matrix": cm.tolist()}


def boot_ci(y, p, rng):
    pred = p.argmax(1)
    accs, f1s = [], []
    for _ in range(N_BOOT):
        i = rng.integers(0, len(y), len(y))
        accs.append(accuracy_score(y[i], pred[i]))
        f1s.append(f1_score(y[i], pred[i], average="macro", labels=range(3), zero_division=0))
    q = lambda a: [float(np.percentile(a, 2.5)), float(np.percentile(a, 97.5))]
    return {"accuracy_ci95": q(accs), "macro_f1_ci95": q(f1s)}


def fit_temperature(y, p_logit_free):
    best = None
    for T in np.arange(0.5, 3.01, 0.05):
        q = p_logit_free ** (1 / T)
        q = q / q.sum(1, keepdims=True)
        nll = -np.log(q[np.arange(len(y)), y] + 1e-9).mean()
        if best is None or nll < best[0]:
            best = (nll, float(T))
    return best[1]


def policy_table(p, y, tau, margin):
    conf = p.max(1)
    top2 = np.sort(p, axis=1)[:, -2]
    ok = (conf >= tau) & (conf - top2 >= margin)
    pred = p.argmax(1)
    return {"coverage": float(ok.mean()), "accuracy_on_auto": float((pred[ok] == y[ok]).mean()) if ok.any() else None,
            "errors_auto": int(((pred != y) & ok).sum()), "manual": int((~ok).sum())}


def choose_policy(p_clean, y, p_hard):
    feasible = []
    for margin in MARGIN_GRID:
        for tau in TAU_GRID:
            a = policy_table(p_clean, y, tau, margin)
            b = policy_table(p_hard, y, tau, margin)
            if a["accuracy_on_auto"] is None or b["accuracy_on_auto"] is None:
                continue
            if a["accuracy_on_auto"] >= TARGET_CLEAN and b["accuracy_on_auto"] >= TARGET_HARD and a["coverage"] >= MIN_COVERAGE:
                feasible.append((a["coverage"], -margin, -tau, tau, margin, a, b))
    if not feasible:
        return None
    best = max(feasible)
    return {"tau": best[3], "margin": best[4], "val_clean": best[5], "val_hard": best[6], "candidates": len(feasible)}


def load_candidate(path):
    ckpt = torch.load(path, map_location="cpu", weights_only=False)
    net = SeverityNet(blocks=ckpt["blocks"])
    net.load_state_dict(ckpt["state"], strict=False)
    return net.eval(), ckpt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["val", "final"], required=True)
    ap.add_argument("--candidate", default=str(MODELS_DIR / "severity_v2_candidate.pt"))
    args = ap.parse_args()
    torch.set_num_threads(1)
    rng = np.random.default_rng(SEED)
    v1_model, v1_head = load_model(), load_head()
    net, ckpt = load_candidate(args.candidate)
    mode = ckpt["mode"]
    out = {"candidate": args.candidate, "epoch": ckpt["epoch"], "mode": mode, "train_args": ckpt["args"]}

    rows_v, ims_v, y_v = load_images("val")
    hard_v = [perturb(im, HARD_VAL_KINDS[i % len(HARD_VAL_KINDS)]) for i, im in enumerate(ims_v)]
    raw_v = probabilities(net, ims_v, mode)
    T = fit_temperature(y_v, raw_v)
    p2_v = probabilities(net, ims_v, mode, T)
    p2_vh = probabilities(net, hard_v, mode, T)
    p1_v = v1_probabilities(v1_model, v1_head, ims_v)
    p1_vh = v1_probabilities(v1_model, v1_head, hard_v)
    policy = choose_policy(p2_v, y_v, p2_vh)
    if policy is None:
        policy = {"tau": 0.7, "margin": 0.0, "fallback": True}
    tau1 = float(v1_head["tau"])
    out["temperature"] = T
    out["policy"] = policy
    out["val"] = {
        "v1_clean": metrics(y_v, p1_v), "v1_hard": metrics(y_v, p1_vh),
        "v2_clean": metrics(y_v, p2_v), "v2_hard": metrics(y_v, p2_vh),
        "v1_policy_clean": policy_table(p1_v, y_v, tau1, 0.0), "v1_policy_hard": policy_table(p1_vh, y_v, tau1, 0.0),
        "v2_policy_clean": policy_table(p2_v, y_v, policy["tau"], policy["margin"]),
        "v2_policy_hard": policy_table(p2_vh, y_v, policy["tau"], policy["margin"]),
        "v2_tau_only_clean": policy_table(p2_v, y_v, policy["tau"], 0.0),
    }
    out["val"]["coverage_v1"] = [dict(tau=t, **policy_table(p1_v, y_v, t, 0.0)) for t in TAU_GRID[::5]]
    out["val"]["coverage_v2"] = [dict(tau=t, **policy_table(p2_v, y_v, t, policy["margin"])) for t in TAU_GRID[::5]]
    print(json.dumps({"epoch": ckpt["epoch"], "T": T, "policy": policy, "val_v1": out["val"]["v1_clean"]["accuracy"],
                      "val_v2": out["val"]["v2_clean"]["accuracy"], "val_v2_f1": out["val"]["v2_clean"]["macro_f1"],
                      "hard_v1": out["val"]["v1_hard"]["accuracy"], "hard_v2": out["val"]["v2_hard"]["accuracy"]}, indent=1), flush=True)
    if args.stage == "val":
        (REPORTS_DIR / "v2_selection.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        return

    rows_t, ims_t, y_t = load_images("test")
    p1 = v1_probabilities(v1_model, v1_head, ims_t)
    p2 = probabilities(net, ims_t, mode, T)
    out["test"] = {"v1": dict(metrics(y_t, p1), **boot_ci(y_t, p1, rng)), "v2": dict(metrics(y_t, p2), **boot_ci(y_t, p2, rng))}
    c1, c2 = p1.argmax(1) == y_t, p2.argmax(1) == y_t
    b, c = int((c1 & ~c2).sum()), int((~c1 & c2).sum())
    diffs = []
    for _ in range(N_BOOT):
        i = rng.integers(0, len(y_t), len(y_t))
        diffs.append(c2[i].mean() - c1[i].mean())
    out["test"]["paired"] = {"v1_only_correct": b, "v2_only_correct": c,
                             "mcnemar_p": float(binomtest(b, b + c, 0.5).pvalue) if b + c else 1.0,
                             "accuracy_gain": float(c2.mean() - c1.mean()),
                             "accuracy_gain_ci95": [float(np.percentile(diffs, 2.5)), float(np.percentile(diffs, 97.5))]}
    out["test"]["policy_v1"] = policy_table(p1, y_t, tau1, 0.0)
    out["test"]["policy_v2"] = policy_table(p2, y_t, policy["tau"], policy["margin"])
    out["test"]["policy_v2_with_old_rule_tau"] = policy_table(p2, y_t, policy["tau"], 0.0)
    out["test"]["coverage_v1"] = [dict(tau=t, **policy_table(p1, y_t, t, 0.0)) for t in TAU_GRID[::5]]
    out["test"]["coverage_v2"] = [dict(tau=t, **policy_table(p2, y_t, t, policy["margin"])) for t in TAU_GRID[::5]]
    print("test v1", out["test"]["v1"]["accuracy"], "v2", out["test"]["v2"]["accuracy"], out["test"]["paired"], flush=True)

    robust = {}
    for kind in PERTURBATIONS:
        pert = [perturb(im, kind) for im in ims_t]
        q1, q2 = v1_probabilities(v1_model, v1_head, pert), probabilities(net, pert, mode, T)
        robust[kind] = {"v1": float(accuracy_score(y_t, q1.argmax(1))), "v2": float(accuracy_score(y_t, q2.argmax(1))),
                        "v1_f1": float(f1_score(y_t, q1.argmax(1), average="macro")), "v2_f1": float(f1_score(y_t, q2.argmax(1), average="macro")),
                        "v1_auto_wrong": int(((q1.max(1) >= tau1) & (q1.argmax(1) != y_t)).sum()),
                        "v2_auto_wrong": int((((q2.max(1) >= policy["tau"]) & (q2.max(1) - np.sort(q2, 1)[:, -2] >= policy["margin"])) & (q2.argmax(1) != y_t)).sum())}
        print("robust", kind, robust[kind], flush=True)
    out["robustness"] = robust
    out["robustness_mean"] = {"v1": float(np.mean([r["v1"] for r in robust.values()])), "v2": float(np.mean([r["v2"] for r in robust.values()]))}

    synth = synthetic_images()
    sims = [im for _, im in synth]
    s1, s2 = v1_probabilities(v1_model, v1_head, sims), probabilities(net, sims, mode, T)
    top2 = np.sort(s2, 1)[:, -2]
    out["synthetic"] = {"n": len(sims), "v1_auto": int((s1.max(1) >= tau1).sum()),
                        "v2_auto": int(((s2.max(1) >= policy["tau"]) & (s2.max(1) - top2 >= policy["margin"])).sum()),
                        "v1_mean_conf": float(s1.max(1).mean()), "v2_mean_conf": float(s2.max(1).mean())}

    lat = {}
    sample = ims_t[:6]
    for count in (1, 3, 6):
        t1, t2 = [], []
        for _ in range(8):
            began = time.perf_counter(); v1_probabilities(v1_model, v1_head, sample[:count]); t1.append((time.perf_counter() - began) * 1000)
            began = time.perf_counter(); probabilities(net, sample[:count], mode, T); t2.append((time.perf_counter() - began) * 1000)
        lat[str(count)] = {"v1_ms": float(np.median(t1)), "v2_ms": float(np.median(t2))}
    out["latency_ms"] = lat

    pred1, pred2 = p1.argmax(1), p2.argmax(1)
    with open(REPORTS_DIR / "v2_predictions_test.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["relpath", "label", "v1_pred", "v1_conf", "v2_pred", "v2_conf"])
        for r, a, b2, q1, q2 in zip(rows_t, y_t, pred1, p1, p2):
            w.writerow([r["relpath"], CLASSES[a], CLASSES[b2], round(float(q1.max()), 4), CLASSES[int(q2.argmax())], round(float(q2.max()), 4)])
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
    from app.engine import run_calculation
    car = dict(brand="Hyundai", model="Solaris", year=2018, mileage=85000, region="Москва и МО", condition="good",
               description="", damage_categories=["body", "optics"], photo_count=1)
    def money(pred):
        d = [run_calculation(photo_severity=CLASSES[p], **car).as_is_value - run_calculation(photo_severity=CLASSES[t], **car).as_is_value
             for p, t in zip(pred, y_t) if p != t]
        return {"errors": len(d), "mean_abs_rub": float(np.mean(np.abs(d))) if d else 0.0, "mean_signed_rub": float(np.mean(d)) if d else 0.0}
    out["money"] = {"v1": money(pred1), "v2": money(pred2)}
    (REPORTS_DIR / "v2_evaluation.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    torch.save({"state": ckpt["state"], "blocks": ckpt["blocks"], "mode": mode, "epoch": ckpt["epoch"], "args": ckpt["args"],
                "meta": {"version": "v2", "classes": CLASSES, "mode": mode, "temperature": T, "tau": policy["tau"], "margin": policy["margin"],
                         "backbone_sha_prefix": BACKBONE_SHA_PREFIX, "blocks_trained": ckpt["blocks"]}}, MODELS_DIR / "severity_v2.pt")
    print("saved severity_v2.pt", flush=True)


if __name__ == "__main__":
    sys.exit(main())

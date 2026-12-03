import csv
import json
import sys
import time

import numpy as np
import torch
from PIL import Image
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.preprocessing import StandardScaler

from avtointellekt.ml.scripts.common import CACHE_DIR, CLASSES, MANIFEST, REPORTS_DIR, SEED, SOURCE_DIR
from avtointellekt.ml.scripts.extract_features import load_model
from avtointellekt.ml.scripts.preproc import MODES, views

C_GRID = [0.0003, 0.001, 0.003, 0.01, 0.03]


@torch.no_grad()
def embed_mode(model, rows, mode):
    out = []
    for i, r in enumerate(rows):
        with Image.open(SOURCE_DIR / r["relpath"]) as im:
            v = views(im, mode)
        x = torch.from_numpy(np.stack(v))
        feats = []
        for view in (x, torch.flip(x, dims=[3])):
            feats.append(model._avg_pooling(model.extract_features(view)).flatten(1).numpy())
        out.append(np.concatenate(feats, axis=0))
        if (i + 1) % 200 == 0:
            print(mode, i + 1, flush=True)
    return np.stack(out)


def evaluate(F, y, split, groups):
    tr, va = split == "train", split == "val"
    n, v, d = F.shape
    idx = np.where(tr)[0]
    y_rep = lambda ii: np.repeat(y[ii], v)
    cv = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=SEED)
    best = None
    for C in C_GRID:
        scores = []
        for a, b in cv.split(idx, y[idx], groups[idx]):
            ia, ib = idx[a], idx[b]
            sc = StandardScaler().fit(F[ia].reshape(-1, d))
            clf = LogisticRegression(C=C, max_iter=3000, class_weight="balanced").fit(sc.transform(F[ia].reshape(-1, d)), y_rep(ia))
            p = clf.predict_proba(sc.transform(F[ib].reshape(-1, d))).reshape(len(ib), v, -1).mean(1)
            scores.append(f1_score(y[ib], p.argmax(1), average="macro"))
        if best is None or np.mean(scores) > best[1]:
            best = (C, float(np.mean(scores)))
    C = best[0]
    sc = StandardScaler().fit(F[idx].reshape(-1, d))
    clf = LogisticRegression(C=C, max_iter=3000, class_weight="balanced").fit(sc.transform(F[idx].reshape(-1, d)), y_rep(idx))
    vi = np.where(va)[0]
    p = clf.predict_proba(sc.transform(F[vi].reshape(-1, d))).reshape(len(vi), v, -1).mean(1)
    return {"C": C, "cv_macro_f1": best[1], "val_accuracy": float(accuracy_score(y[vi], p.argmax(1))),
            "val_macro_f1": float(f1_score(y[vi], p.argmax(1), average="macro"))}


def main():
    torch.set_num_threads(1)
    with open(MANIFEST, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    y = np.array([CLASSES.index(r["label"]) for r in rows])
    split = np.array([r["split"] for r in rows])
    groups = np.array([int(r["group_id"]) for r in rows])
    model = load_model()
    result = {}
    for mode in MODES:
        path = CACHE_DIR / f"exp_{mode}.npy"
        if path.exists():
            F = np.load(path)
        else:
            began = time.time()
            F = embed_mode(model, rows, mode)
            np.save(path, F)
            print(mode, "features", F.shape, f"{time.time() - began:.0f}s", flush=True)
        result[mode] = evaluate(F, y, split, groups)
        print(mode, result[mode], flush=True)
    (REPORTS_DIR / "preproc_experiment.json").write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())

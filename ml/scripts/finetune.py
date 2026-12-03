import argparse
import csv
import json
import sys
import time

import numpy as np
import torch
import torch.nn.functional as Fn
from PIL import Image
from sklearn.metrics import accuracy_score, f1_score

from avtointellekt.ml.scripts.augment import PERTURBATIONS, hard_augment, perturb
from avtointellekt.ml.scripts.common import CLASSES, MANIFEST, MODELS_DIR, REPORTS_DIR, SEED, SOURCE_DIR
from avtointellekt.ml.scripts.net import SeverityNet
from avtointellekt.ml.scripts.preproc import views

HARD_VAL_KINDS = ("dark", "glare", "rotate_15", "offcenter_crop", "bright", "perspective")


def load_split(split, limit=None):
    with open(MANIFEST, encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["split"] == split]
    ims = []
    for r in rows:
        with Image.open(SOURCE_DIR / r["relpath"]) as im:
            ims.append(im.convert("RGB").copy())
    return ims, np.array([CLASSES.index(r["label"]) for r in rows])


def batch_tensor(pil_list, mode):
    return torch.from_numpy(np.stack([views(im, mode)[0] for im in pil_list]))


@torch.no_grad()
def predict_proba(model, ims, mode, bs=32):
    model.eval()
    out = []
    for i in range(0, len(ims), bs):
        vs = [views(im, mode) for im in ims[i:i + bs]]
        n_views = len(vs[0])
        x = torch.from_numpy(np.stack([v for vv in vs for v in vv]))
        p = Fn.softmax(model(x), 1) + Fn.softmax(model(torch.flip(x, dims=[3])), 1)
        out.append((p / 2).reshape(len(vs), n_views, -1).mean(1).numpy())
    return np.concatenate(out)


def score(y, p):
    pred = p.argmax(1)
    return {"accuracy": float(accuracy_score(y, pred)), "macro_f1": float(f1_score(y, pred, average="macro", labels=range(3), zero_division=0))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="center")
    ap.add_argument("--blocks", type=int, default=3)
    ap.add_argument("--epochs", type=int, default=8)
    ap.add_argument("--bs", type=int, default=16)
    ap.add_argument("--lr-backbone", type=float, default=2e-4)
    ap.add_argument("--lr-head", type=float, default=1e-3)
    ap.add_argument("--aug-prob", type=float, default=0.8)
    ap.add_argument("--smoothing", type=float, default=0.1)
    ap.add_argument("--tag", default="v2")
    ap.add_argument("--seed", type=int, default=SEED)
    args = ap.parse_args()
    torch.set_num_threads(1)
    torch.manual_seed(args.seed)
    rng = np.random.default_rng(args.seed)

    tr_ims, tr_y = load_split("train")
    va_ims, va_y = load_split("val")
    hard_rng = np.random.default_rng(99)
    va_hard = [perturb(im, HARD_VAL_KINDS[i % len(HARD_VAL_KINDS)]) for i, im in enumerate(va_ims)]

    model = SeverityNet(args.blocks)
    counts = np.bincount(tr_y, minlength=3)
    weights = torch.tensor(len(tr_y) / (3 * counts), dtype=torch.float32)
    head_params = list(model.fc.parameters())
    back_params = [p for n, p in model.named_parameters() if p.requires_grad and not n.startswith("fc.")]
    opt = torch.optim.AdamW([{"params": back_params, "lr": args.lr_backbone}, {"params": head_params, "lr": args.lr_head}], weight_decay=1e-2)
    steps = args.epochs * ((len(tr_ims) + args.bs - 1) // args.bs)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=[args.lr_backbone, args.lr_head], total_steps=steps, pct_start=0.15)
    n_train = sum(p.numel() for p in model.parameters() if p.requires_grad)
    print(f"trainable parameters: {n_train}", flush=True)

    history, best = [], None
    for epoch in range(1, args.epochs + 1):
        model.train()
        order = rng.permutation(len(tr_ims))
        began, total = time.time(), 0.0
        for s in range(0, len(order), args.bs):
            idx = order[s:s + args.bs]
            ims = [hard_augment(tr_ims[i], rng) if rng.random() < args.aug_prob else tr_ims[i] for i in idx]
            x = batch_tensor(ims, args.mode)
            if args.mode == "tri":
                x = x.reshape(-1, *x.shape[2:]) if x.dim() == 5 else x
            y = torch.from_numpy(tr_y[idx])
            loss = Fn.cross_entropy(model(x), y, weight=weights, label_smoothing=args.smoothing)
            opt.zero_grad()
            loss.backward()
            opt.step()
            sched.step()
            total += float(loss.detach()) * len(idx)
        clean = score(va_y, predict_proba(model, va_ims, args.mode))
        hard = score(va_y, predict_proba(model, va_hard, args.mode))
        sel = 0.5 * clean["macro_f1"] + 0.5 * hard["macro_f1"]
        rec = {"epoch": epoch, "train_loss": total / len(order), "val_clean": clean, "val_hard": hard, "select": sel,
               "seconds": time.time() - began}
        history.append(rec)
        print(json.dumps(rec), flush=True)
        if best is None or sel > best[0]:
            best = (sel, epoch)
            torch.save({"state": model.trainable_state(), "blocks": args.blocks, "mode": args.mode, "epoch": epoch, "args": vars(args)},
                       MODELS_DIR / f"severity_{args.tag}_candidate.pt")
    (REPORTS_DIR / f"finetune_{args.tag}.json").write_text(json.dumps({"args": vars(args), "best_epoch": best[1], "history": history}, indent=2), encoding="utf-8")
    print("best epoch", best[1], flush=True)


if __name__ == "__main__":
    sys.exit(main())

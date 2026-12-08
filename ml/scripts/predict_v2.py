import json
import sys

import numpy as np
import torch
import torch.nn.functional as Fn
from PIL import Image, ImageOps

from avtointellekt.ml.scripts.common import CLASSES, MODELS_DIR
from avtointellekt.ml.scripts.net import SeverityNet
from avtointellekt.ml.scripts.preproc import views

WEIGHTS = MODELS_DIR / "severity_v2.pt"


def load_v2(path=WEIGHTS):
    ckpt = torch.load(path, map_location="cpu", weights_only=False)
    net = SeverityNet(blocks=ckpt["blocks"])
    missing, unexpected = net.load_state_dict(ckpt["state"], strict=False)
    if unexpected:
        raise RuntimeError(f"unexpected tensors in checkpoint: {unexpected[:3]}")
    return net.eval(), ckpt["meta"]


@torch.no_grad()
def probabilities(net, ims, mode, temperature=1.0, bs=16):
    out = []
    for i in range(0, len(ims), bs):
        vs = [views(im, mode) for im in ims[i:i + bs]]
        n_views = len(vs[0])
        x = torch.from_numpy(np.stack([v for vv in vs for v in vv]))
        p = Fn.softmax(net(x) / temperature, 1) + Fn.softmax(net(torch.flip(x, dims=[3])) / temperature, 1)
        out.append((p / 2).reshape(len(vs), n_views, -1).mean(1).numpy())
    return np.concatenate(out)


def predict(paths, model=None, head=None):
    torch.set_num_threads(1)
    net, meta = (model, head) if model is not None and head is not None else load_v2()
    ims = []
    for p in paths:
        with Image.open(p) as im:
            if im.format == "JPEG":
                im.draft("RGB", (448, 448))
            ims.append(ImageOps.exif_transpose(im).convert("RGB").copy())
    proba = probabilities(net, ims, meta["mode"], meta["temperature"])
    tau, margin = float(meta["tau"]), float(meta.get("margin", 0.0))
    out = []
    for p, pr in zip(paths, proba):
        order = np.argsort(pr)[::-1]
        k = int(order[0])
        top2 = float(pr[order[1]])
        out.append({"file": str(p), "severity": CLASSES[k], "confidence": round(float(pr[k]), 4),
                    "probabilities": {c: round(float(x), 4) for c, x in zip(CLASSES, pr)},
                    "needs_manual_review": bool(pr[k] < tau or pr[k] - top2 < margin)})
    return out


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("python predict_v2.py photo.jpg [photo2.jpg ...]")
    print(json.dumps(predict(sys.argv[1:]), ensure_ascii=False, indent=2))

import numpy as np
from PIL import Image


def describe(path):
    with Image.open(path) as im:
        w, h = im.size
        rgb = im.convert("RGB")
        scale = 256 / max(w, h)
        if scale < 1:
            rgb = rgb.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.BILINEAR)
    a = np.asarray(rgb, dtype=np.float32)
    lum = a @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    mx, mn = a.max(axis=2), a.min(axis=2)
    low_sat = (mx - mn) < 25
    gy, gx = np.gradient(lum)
    lap = np.zeros_like(lum)
    lap[1:-1, 1:-1] = lum[:-2, 1:-1] + lum[2:, 1:-1] + lum[1:-1, :-2] + lum[1:-1, 2:] - 4 * lum[1:-1, 1:-1]
    return {
        "width": w, "height": h, "aspect": max(w, h) / min(w, h), "portrait": h > w, "min_side": min(w, h),
        "luminance": float(lum.mean()), "contrast": float(lum.std()),
        "glare": float(((lum >= 240) & low_sat).mean()), "dark_share": float((lum < 40).mean()),
        "sharpness": float(lap.var()), "edge": float(np.hypot(gx, gy).mean()),
    }


def thresholds(train_stats):
    q = lambda key, p: float(np.percentile([s[key] for s in train_stats], p))
    return {
        "dark": ("luminance", "<", q("luminance", 10)),
        "bright": ("luminance", ">", q("luminance", 90)),
        "glare": ("glare", ">", max(0.01, q("glare", 90))),
        "low_contrast": ("contrast", "<", q("contrast", 10)),
        "blurry": ("sharpness", "<", q("sharpness", 10)),
        "wide_aspect": ("aspect", ">", 1.6),
        "portrait": ("portrait", "==", True),
        "low_res": ("min_side", "<", 200),
    }


def tags(stats, rules):
    out = []
    for name, (key, op, value) in rules.items():
        v = stats[key]
        if (op == "<" and v < value) or (op == ">" and v > value) or (op == "==" and v == value):
            out.append(name)
    return out

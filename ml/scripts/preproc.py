import numpy as np
from PIL import Image, ImageOps

MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)
MODES = ("center", "squash", "pad", "tri")


def _norm(im):
    a = (np.asarray(im, dtype=np.float32) / 255.0 - MEAN) / STD
    return a.transpose(2, 0, 1)


def _short256(im):
    w, h = im.size
    scale = 256 / min(w, h)
    return im.resize((max(256, round(w * scale)), max(256, round(h * scale))), Image.BICUBIC)


def views(im, mode="center", orient=True):
    if orient:
        im = ImageOps.exif_transpose(im)
    im = im.convert("RGB")
    if mode == "squash":
        return [_norm(im.resize((224, 224), Image.BICUBIC))]
    if mode == "pad":
        w, h = im.size
        s = 224 / max(w, h)
        small = im.resize((max(1, round(w * s)), max(1, round(h * s))), Image.BICUBIC)
        fill = tuple(int(v * 255) for v in MEAN)
        canvas = Image.new("RGB", (224, 224), fill)
        canvas.paste(small, ((224 - small.width) // 2, (224 - small.height) // 2))
        return [_norm(canvas)]
    big = _short256(im)
    w, h = big.size
    if mode == "center":
        left, top = (w - 224) // 2, (h - 224) // 2
        return [_norm(big.crop((left, top, left + 224, top + 224)))]
    if mode == "tri":
        out = []
        for f in (0.0, 0.5, 1.0):
            left, top = round((w - 224) * f) if w >= h else (w - 224) // 2, round((h - 224) * f) if h > w else (h - 224) // 2
            out.append(_norm(big.crop((left, top, left + 224, top + 224))))
        return out
    raise ValueError(mode)

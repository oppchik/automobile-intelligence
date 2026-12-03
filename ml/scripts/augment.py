import io

import numpy as np
from PIL import Image, ImageFilter, ImageOps

PERTURBATIONS = ("dark", "bright", "low_contrast", "glare", "rotate_15", "rotate_90", "offcenter_crop", "perspective", "jpeg_25", "blur")


def _arr(im):
    return np.asarray(im, dtype=np.float32)


def _img(a):
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def _blob(h, w, cy, cx, ry, rx):
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    return np.exp(-(((y - cy) / ry) ** 2 + ((x - cx) / rx) ** 2))


def darken(im, rng, strength=None):
    a = _arr(im)
    k = strength if strength is not None else rng.uniform(0.25, 0.6)
    a = a * k + rng.normal(0, rng.uniform(2, 9), a.shape)
    a = a * np.array([1.0, 0.97, 1.05], dtype=np.float32)
    return _img(a)


def brighten(im, rng, strength=None):
    k = strength if strength is not None else rng.uniform(1.4, 1.9)
    return _img(_arr(im) * k + 12)


def low_contrast(im, rng, strength=None):
    t = strength if strength is not None else rng.uniform(0.4, 0.7)
    a = _arr(im)
    return _img(a * (1 - t) + a.mean() * t)


def shadow(im, rng):
    a = _arr(im)
    h, w = a.shape[:2]
    ramp = np.linspace(rng.uniform(0.3, 0.7), 1.0, w, dtype=np.float32)[None, :, None]
    if rng.random() < 0.5:
        ramp = ramp[:, ::-1]
    return _img(a * ramp)


def glare(im, rng, count=None):
    a = _arr(im)
    h, w = a.shape[:2]
    n = count if count is not None else int(rng.integers(1, 4))
    add = np.zeros((h, w), dtype=np.float32)
    for _ in range(n):
        r = min(h, w) * rng.uniform(0.06, 0.28)
        stretch = rng.uniform(1.0, 3.5) if rng.random() < 0.4 else 1.0
        add += rng.uniform(0.6, 1.0) * _blob(h, w, rng.uniform(0, h), rng.uniform(0, w), r, r * stretch)
    a = a + np.clip(add, 0, 1)[:, :, None] * 255.0 * 0.95
    return _img(a)


def rotate(im, rng, angle=None):
    ang = angle if angle is not None else rng.uniform(-25, 25)
    if ang % 90 == 0:
        return im.rotate(ang, expand=True)
    w, h = im.size
    out = im.rotate(ang, resample=Image.BILINEAR, expand=False, fillcolor=tuple(int(v) for v in _arr(im).mean(axis=(0, 1))))
    m = int(min(w, h) * 0.12)
    return out.crop((m, m, w - m, h - m)).resize((w, h), Image.BICUBIC)


def resized_crop(im, rng, area=None, center=None):
    w, h = im.size
    s = area if area is not None else rng.uniform(0.45, 1.0)
    ratio = np.exp(rng.uniform(np.log(3 / 4), np.log(4 / 3)))
    cw = int(min(w, max(32, round(w * np.sqrt(s) * np.sqrt(ratio)))))
    ch = int(min(h, max(32, round(h * np.sqrt(s) / np.sqrt(ratio)))))
    if center is None:
        x0, y0 = int(rng.integers(0, w - cw + 1)), int(rng.integers(0, h - ch + 1))
    else:
        x0 = int(np.clip(center[0] * w - cw / 2, 0, w - cw))
        y0 = int(np.clip(center[1] * h - ch / 2, 0, h - ch))
    return im.crop((x0, y0, x0 + cw, y0 + ch)).resize((w, h), Image.BICUBIC)


def perspective(im, rng, amount=None):
    w, h = im.size
    d = (amount if amount is not None else rng.uniform(0.04, 0.10)) * min(w, h)
    j = lambda: float(rng.uniform(-d, d))
    quad = (j(), j(), j(), h + j(), w + j(), h + j(), w + j(), j())
    return im.transform((w, h), Image.QUAD, quad, Image.BILINEAR)


def jpeg(im, rng, quality=None):
    q = quality if quality is not None else int(rng.integers(25, 70))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=q)
    buf.seek(0)
    return Image.open(buf).convert("RGB")


def blur(im, rng, radius=None):
    return im.filter(ImageFilter.GaussianBlur(radius if radius is not None else rng.uniform(0.6, 1.6)))


def hard_augment(im, rng):
    im = im.convert("RGB")
    if rng.random() < 0.5:
        im = ImageOps.mirror(im)
    if rng.random() < 0.10:
        im = im.rotate(float(rng.choice([90, 270])), expand=True)
    if rng.random() < 0.55:
        im = rotate(im, rng)
    if rng.random() < 0.6:
        im = resized_crop(im, rng)
    if rng.random() < 0.25:
        im = perspective(im, rng)
    if rng.random() < 0.65:
        choice = rng.choice(["dark", "bright", "low_contrast", "shadow"], p=[0.4, 0.25, 0.15, 0.2])
        im = {"dark": darken, "bright": brighten, "low_contrast": low_contrast, "shadow": shadow}[str(choice)](im, rng)
    if rng.random() < 0.4:
        im = glare(im, rng)
    if rng.random() < 0.3:
        im = jpeg(im, rng) if rng.random() < 0.5 else blur(im, rng)
    return im


def perturb(im, kind):
    rng = np.random.default_rng(7)
    im = im.convert("RGB")
    if kind == "dark":
        return darken(im, rng, 0.4)
    if kind == "bright":
        return brighten(im, rng, 1.7)
    if kind == "low_contrast":
        return low_contrast(im, rng, 0.6)
    if kind == "glare":
        return glare(im, rng, 2)
    if kind == "rotate_15":
        return rotate(im, rng, 15)
    if kind == "rotate_90":
        return im.rotate(90, expand=True)
    if kind == "offcenter_crop":
        return resized_crop(im, rng, area=0.55, center=(0.3, 0.5))
    if kind == "perspective":
        return perspective(im, rng, 0.08)
    if kind == "jpeg_25":
        return jpeg(im, rng, 25)
    if kind == "blur":
        return blur(im, rng, 1.4)
    raise ValueError(kind)

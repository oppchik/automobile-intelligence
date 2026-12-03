import numpy as np
from PIL import Image, ImageDraw


def synthetic_images(seed=11):
    rng = np.random.default_rng(seed)
    out = []
    for i in range(10):
        out.append((f"noise_{i}", Image.fromarray(rng.integers(0, 256, (240, 320, 3), dtype=np.uint8))))
    for name, color in [("black", (0, 0, 0)), ("white", (255, 255, 255)), ("gray", (128, 128, 128)),
                        ("red", (200, 30, 30)), ("green", (30, 160, 60)), ("blue", (30, 60, 200))]:
        out.append((f"solid_{name}", Image.new("RGB", (320, 240), color)))
    for i in range(6):
        x = np.linspace(0, 255, 320, dtype=np.uint8)
        arr = np.tile(x, (240, 1))
        out.append((f"gradient_{i}", Image.fromarray(np.stack([arr, np.roll(arr, i * 40, axis=1), 255 - arr], axis=-1))))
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

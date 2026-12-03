import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from avtointellekt.ml.scripts.common import CLASSES, REPORTS_DIR

BLUE, RED, GRAY = "#1F3864", "#C0392B", "#7F7F7F"
plt.rcParams.update({"font.size": 11, "axes.spines.top": False, "axes.spines.right": False})
KIND = {"dark": "темно", "bright": "пересвет", "low_contrast": "низкий контраст", "glare": "блик", "rotate_15": "поворот 15°",
        "rotate_90": "поворот 90°", "offcenter_crop": "кадр сбоку", "perspective": "перспектива", "jpeg_25": "JPEG 25", "blur": "размытие"}
TAGS = {"dark": "тёмные", "bright": "светлые", "glare": "блики", "low_contrast": "низкий контраст", "blurry": "размытые",
        "wide_aspect": "широкий кадр", "portrait": "вертикальные", "low_res": "малое разрешение"}


def confusion(ev):
    fig, axes = plt.subplots(1, 2, figsize=(8.6, 4))
    for ax, key, title in zip(axes, ("v1", "v2"), ("Текущая модель (v1)", "Обновлённая модель (v2)")):
        cm = np.array(ev["test"][key]["confusion_matrix"])
        ax.imshow(cm, cmap="Blues", vmin=0, vmax=50)
        for i in range(3):
            for j in range(3):
                ax.text(j, i, cm[i, j], ha="center", va="center", fontsize=12, color="white" if cm[i, j] > 28 else "black")
        ax.set_xticks(range(3), CLASSES)
        ax.set_yticks(range(3), CLASSES)
        ax.set_title(title, fontsize=11)
        ax.set_xlabel("Ответ модели")
        for s in ax.spines.values():
            s.set_visible(False)
    axes[0].set_ylabel("Эталон")
    fig.tight_layout()
    fig.savefig(REPORTS_DIR / "v2_confusion.png", dpi=170)
    plt.close(fig)


def coverage(ev):
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.9), sharey=True)
    for ax, split, title in zip(axes, ("val", "test"), ("val (139 фото)", "test (167 фото)")):
        for key, color, label in (("coverage_v1", GRAY, "v1"), ("coverage_v2", BLUE, "v2")):
            rows = [r for r in ev[split][key] if r["accuracy_on_auto"] is not None]
            ax.plot([r["coverage"] * 100 for r in rows], [r["accuracy_on_auto"] * 100 for r in rows], "o-", ms=3, color=color, label=label)
        pol = ev["policy"]
        ax.set_title(title, fontsize=11)
        ax.set_xlabel("Доля фото без ручной проверки, %")
        ax.grid(alpha=0.25)
    axes[0].set_ylabel("Точность среди принятых, %")
    axes[0].legend(frameon=False)
    fig.tight_layout()
    fig.savefig(REPORTS_DIR / "v2_coverage_accuracy.png", dpi=170)
    plt.close(fig)


def robustness(ev):
    kinds = list(ev["robustness"])
    x = np.arange(len(kinds) + 1)
    v1 = [ev["test"]["v1"]["accuracy"]] + [ev["robustness"][k]["v1"] for k in kinds]
    v2 = [ev["test"]["v2"]["accuracy"]] + [ev["robustness"][k]["v2"] for k in kinds]
    fig, ax = plt.subplots(figsize=(9, 4))
    ax.bar(x - 0.2, [v * 100 for v in v1], 0.4, color=GRAY, label="v1")
    ax.bar(x + 0.2, [v * 100 for v in v2], 0.4, color=BLUE, label="v2")
    ax.set_xticks(x, ["без искажений"] + [KIND[k] for k in kinds], rotation=30, ha="right")
    ax.set_ylabel("Точность на test, %")
    ax.set_ylim(40, 80)
    ax.legend(frameon=False, ncol=2)
    fig.tight_layout()
    fig.savefig(REPORTS_DIR / "v2_robustness.png", dpi=170)
    plt.close(fig)


def error_tags():
    ea = json.loads((REPORTS_DIR / "error_analysis.json").read_text(encoding="utf-8"))
    tags = [t for t in TAGS if t in ea["tags_pooled"] and ea["tags_pooled"][t]["n"] >= 10]
    fig, ax = plt.subplots(figsize=(8, 3.8))
    x = np.arange(len(tags))
    ax.bar(x - 0.2, [ea["tags_pooled"][t]["error_rate"] * 100 for t in tags], 0.4, color=RED, label="со свойством")
    ax.bar(x + 0.2, [ea["tags_pooled"][t]["error_rate_others"] * 100 for t in tags], 0.4, color=GRAY, label="остальные")
    for i, t in enumerate(tags):
        ax.text(i - 0.2, ea["tags_pooled"][t]["error_rate"] * 100 + 1, f"n={ea['tags_pooled'][t]['n']}", ha="center", fontsize=8)
    ax.set_xticks(x, [TAGS[t] for t in tags], rotation=25, ha="right")
    ax.set_ylabel("Доля ошибок, %")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(REPORTS_DIR / "v2_error_tags.png", dpi=170)
    plt.close(fig)


def main():
    ev = json.loads((REPORTS_DIR / "v2_evaluation.json").read_text(encoding="utf-8"))
    sel = json.loads((REPORTS_DIR / "v2_selection.json").read_text(encoding="utf-8"))
    ev["val"] = sel["val"]
    ev["policy"] = sel["policy"]
    confusion(ev)
    coverage(ev)
    robustness(ev)
    error_tags()


if __name__ == "__main__":
    main()

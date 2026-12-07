import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

R = Path(__file__).resolve().parent / "results"
OUT = R / "charts_alg"
GRAY, BLUE, RED, GREEN = "#7F7F7F", "#1F3864", "#C0392B", "#2E7D32"
plt.rcParams.update({"font.size": 11, "axes.spines.top": False, "axes.spines.right": False})


def J(p):
    return json.loads((R / p).read_text(encoding="utf-8"))


def pair_bars(ax, labels, before, after, ylabel, fmt="{:.0f}%"):
    x = np.arange(len(labels))
    ax.bar(x - 0.2, before, 0.4, color=GRAY, label="до")
    ax.bar(x + 0.2, after, 0.4, color=BLUE, label="после")
    for i, (b, a) in enumerate(zip(before, after)):
        ax.text(i - 0.2, b + 1, fmt.format(b), ha="center", fontsize=8)
        ax.text(i + 0.2, a + 1, fmt.format(a), ha="center", fontsize=8)
    ax.set_xticks(x, labels, rotation=20, ha="right")
    ax.set_ylabel(ylabel)
    ax.legend(frameon=False)


def accuracy_chart(b, a):
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    labels = ["описания (64)", "контрольные описания (42)"]
    pair_bars(axes[0], labels, [b["text"]["exact"] / b["text"]["cases"] * 100, b["text_holdout"]["exact"] / b["text_holdout"]["cases"] * 100],
              [a["text"]["exact"] / a["text"]["cases"] * 100, a["text_holdout"]["exact"] / a["text_holdout"]["cases"] * 100], "Набор категорий совпал с эталоном, %")
    axes[0].set_ylim(0, 115)
    def share(d, key):
        return d[key]["valid_accepted"] / d[key]["valid_cases"] * 100
    names = ["цена", "цена (контроль)", "пробег", "год"]
    bef = [share(b, "price_parsing"), share(b, "price_holdout"), b["field_parsing"]["mileage"]["valid_accepted"] / b["field_parsing"]["mileage"]["valid_cases"] * 100,
           b["field_parsing"]["year"]["valid_accepted"] / b["field_parsing"]["year"]["valid_cases"] * 100]
    aft = [share(a, "price_parsing"), share(a, "price_holdout"), a["field_parsing"]["mileage"]["valid_accepted"] / a["field_parsing"]["mileage"]["valid_cases"] * 100,
           a["field_parsing"]["year"]["valid_accepted"] / a["field_parsing"]["year"]["valid_cases"] * 100]
    pair_bars(axes[1], names, bef, aft, "Допустимых значений прочитано верно, %")
    axes[1].set_ylim(0, 115)
    fig.tight_layout()
    fig.savefig(OUT / "accuracy.png", dpi=170)
    plt.close(fig)


def market_chart(a):
    rows = a["market_spread_mc"]
    n = [r["n"] for r in rows]
    fig, ax = plt.subplots(figsize=(7, 3.8))
    ax.plot(n, [r["legacy_median"]["median"] for r in rows], "o-", color=GRAY, label="прежняя медиана")
    ax.plot(n, [r["strength_1"]["median"] for r in rows], "s-", color=BLUE, label="с приведением к году и пробегу")
    ax.plot(n, [r["legacy_median"]["p90"] for r in rows], "o--", color=GRAY, alpha=0.6, label="прежняя, 90-й перцентиль")
    ax.plot(n, [r["strength_1"]["p90"] for r in rows], "s--", color=BLUE, alpha=0.6, label="новая, 90-й перцентиль")
    ax.set_xlabel("Аналогов в выборке")
    ax.set_ylabel("Ошибка оценки, %")
    ax.set_xticks(n)
    ax.legend(frameon=False, fontsize=9)
    fig.tight_layout()
    fig.savefig(OUT / "market_error.png", dpi=170)
    plt.close(fig)


def perf_chart(lb, la, bb, ba, cb, ca):
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.9))
    users = [1, 5, 10, 20]
    axes[0].plot(users, [bb["burst"][str(u)]["scenario_s"]["max"] for u in users], "o-", color=GRAY, label="до")
    axes[0].plot(users, [ba["burst"][str(u)]["scenario_s"]["max"] for u in users], "s-", color=BLUE, label="после")
    axes[0].axhline(180, color=RED, linestyle=":", label="3 минуты")
    axes[0].set_yscale("log")
    axes[0].set_xticks(users)
    axes[0].set_xlabel("Пользователей одновременно")
    axes[0].set_ylabel("Самый долгий сценарий, с")
    axes[0].legend(frameon=False, fontsize=9)
    counts = ["1", "3", "6"]
    x = np.arange(3)
    axes[1].bar(x - 0.2, [cb[c]["median_ms"] for c in counts], 0.4, color=GRAY, label="до")
    axes[1].bar(x + 0.2, [ca[c]["median_ms"] for c in counts], 0.4, color=BLUE, label="после")
    axes[1].set_xticks(x, ["1 фото", "3 фото", "6 фото"])
    axes[1].set_ylabel("Распознавание снимков 12 Мп, мс")
    axes[1].legend(frameon=False, fontsize=9)
    ms = lb["micro"]["market_scaling"]
    ma = la["micro"]["market_scaling"]
    n = [r["listings"] for r in ms]
    axes[2].plot(n, [r["request_ms"] for r in ms], "o-", color=GRAY, label="до")
    axes[2].plot(n, [r["store_ms"] for r in ma], "s-", color=BLUE, label="после")
    axes[2].set_xscale("log")
    axes[2].set_yscale("log")
    axes[2].set_xticks(n, [f"{v:,}".replace(",", " ") for v in n], fontsize=8)
    axes[2].set_xlabel("Объявлений в пуле")
    axes[2].set_ylabel("Запрос оценки по объявлениям, мс")
    axes[2].legend(frameon=False, fontsize=9)
    fig.tight_layout()
    fig.savefig(OUT / "performance.png", dpi=170)
    plt.close(fig)


def main():
    OUT.mkdir(exist_ok=True)
    b, a = J("before_opt/accuracy.json"), J("after/accuracy.json")
    accuracy_chart(b, a)
    market_chart(a)
    perf_chart(J("load.json"), J("after/load.json"), J("before_alg/scenario_3min_burst.json"), J("after/scenario_3min.json"),
               J("before_alg/cv_bench.json"), J("after/cv_bench.json"))


if __name__ == "__main__":
    main()

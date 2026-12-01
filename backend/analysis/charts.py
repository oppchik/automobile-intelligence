import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

RESULTS = Path(__file__).resolve().parent / "results"
OUT = RESULTS / "charts"
GRAY, BLUE, RED, GREEN = "#7F7F7F", "#1F3864", "#C0392B", "#2E7D32"
plt.rcParams.update({"font.size": 11, "axes.spines.top": False, "axes.spines.right": False})

TAGS = {"direct": "прямые слова", "multi": "несколько зон", "location": "слово-место", "negation": "отрицание",
        "fallback": "нет повреждений", "substring": "подстрока", "inflection": "падежи", "synonym": "синонимы",
        "typo": "опечатки", "out_of_scope": "вне каталога"}
CLASSES = {"fp_substring": "подстрока в другом слове", "fn_synonym": "синоним не в списке", "fp_location": "слово-место (капот, парковка)",
           "fp_negation": "отрицание не учтено", "fp_default_body": "«кузов» по умолчанию", "fp_out_of_catalog": "вне каталога",
           "fn_inflection": "падеж слова", "fn_yo_letter": "буква «ё»", "fn_typo": "опечатка"}


def text_errors(acc):
    t = acc["text"]
    fig, (a, b) = plt.subplots(1, 2, figsize=(9, 4.4), gridspec_kw={"width_ratios": [1, 1]})
    tags = list(TAGS)
    rates = [t["by_tag"][k]["exact"] / t["by_tag"][k]["n"] * 100 for k in tags]
    a.barh([TAGS[k] for k in tags][::-1], rates[::-1], color=[BLUE if r >= 60 else RED for r in rates[::-1]])
    for i, (k, r) in enumerate(zip(tags[::-1], rates[::-1])):
        a.text(r + 1.5, i, f"{r:.0f}% ({t['by_tag'][k]['exact']}/{t['by_tag'][k]['n']})", va="center", fontsize=9)
    a.set_xlim(0, 135)
    a.set_xlabel("Совпадение с эталоном, %")
    pc = t["primary_classes"]
    keys = [k for k in CLASSES if k in pc]
    b.barh([CLASSES[k] for k in keys][::-1], [pc[k] for k in keys][::-1], color=[GRAY if k.startswith("fn") else RED for k in keys][::-1])
    for i, k in enumerate(keys[::-1]):
        b.text(pc[k] + 0.15, i, str(pc[k]), va="center", fontsize=9)
    b.set_xlabel("Описаний с ошибкой")
    fig.tight_layout()
    fig.savefig(OUT / "text_errors.png", dpi=170)
    plt.close(fig)


def confusion(cv):
    cm = cv["test"]["confusion"]
    names = ["minor", "moderate", "severe"]
    fig, ax = plt.subplots(figsize=(4.8, 4.2))
    ax.imshow(cm, cmap="Blues")
    for i in range(3):
        for j in range(3):
            ax.text(j, i, cm[i][j], ha="center", va="center", color="white" if cm[i][j] > 30 else "black", fontsize=12)
    ax.set_xticks(range(3), names)
    ax.set_yticks(range(3), names)
    ax.set_xlabel("Ответ модели")
    ax.set_ylabel("Эталон")
    for s in ax.spines.values():
        s.set_visible(False)
    fig.tight_layout()
    fig.savefig(OUT / "cv_confusion.png", dpi=170)
    plt.close(fig)


def closed_loop(load):
    sweep = load["report_sweep"]
    users = [int(k) for k in sweep]
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.plot(users, [sweep[str(u)]["flow_ms"]["p50"] for u in users], "o-", color=BLUE, label="медиана, мс")
    ax.plot(users, [sweep[str(u)]["flow_ms"]["p95"] for u in users], "s-", color=RED, label="95-й перцентиль, мс")
    ax.set_xscale("log")
    ax.set_xticks(users, [str(u) for u in users])
    ax.set_xlabel("Одновременных пользователей без пауз")
    ax.set_ylabel("Время полного набора запросов расчёта, мс")
    ax2 = ax.twinx()
    ax2.plot(users, [sweep[str(u)]["flows_per_s"] for u in users], "^--", color=GREEN, label="расчётов в секунду")
    ax2.set_ylim(0, 110)
    ax2.set_ylabel("Расчётов в секунду")
    ax2.spines["right"].set_visible(True)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper left", frameon=False)
    fig.tight_layout()
    fig.savefig(OUT / "load_closed_loop.png", dpi=170)
    plt.close(fig)


def endpoint_cpu(load):
    ep = load["endpoints"]
    names = sorted(ep, key=lambda k: ep[k]["server_cpu_ms_per_call"])
    fig, ax = plt.subplots(figsize=(8, 4.2))
    vals = [ep[k]["server_cpu_ms_per_call"] for k in names]
    ax.barh(names, vals, color=[RED if v > 1.5 else BLUE for v in vals])
    for i, v in enumerate(vals):
        ax.text(v + 0.04, i, f"{v:.2f}", va="center", fontsize=9)
    ax.set_xlabel("Процессорное время сервера на один запрос, мс")
    fig.tight_layout()
    fig.savefig(OUT / "endpoint_cpu.png", dpi=170)
    plt.close(fig)


def market_scaling(load):
    rows = load["micro"]["market_scaling"]
    n = [r["listings"] for r in rows]
    fig, ax = plt.subplots(figsize=(7, 3.8))
    ax.plot(n, [r["load_json_ms"] for r in rows], "o-", color=GRAY, label="чтение и разбор JSON")
    ax.plot(n, [r["estimate_ms"] for r in rows], "s-", color=BLUE, label="поиск аналогов и медиана")
    ax.plot(n, [r["request_ms"] for r in rows], "^-", color=RED, label="весь запрос")
    ax.axhline(5, color=GREEN, linestyle=":", label="ориентир в 5 мс")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xticks(n, [f"{x:,}".replace(",", " ") for x in n])
    ax.set_xlabel("Объявлений в пуле")
    ax.set_ylabel("мс на запрос")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(OUT / "market_scaling.png", dpi=170)
    plt.close(fig)


def main():
    OUT.mkdir(exist_ok=True)
    acc = json.loads((RESULTS / "accuracy.json").read_text(encoding="utf-8"))
    cv = json.loads((RESULTS / "cv.json").read_text(encoding="utf-8"))
    load = json.loads((RESULTS / "load.json").read_text(encoding="utf-8"))
    text_errors(acc)
    confusion(cv)
    closed_loop(load)
    endpoint_cpu(load)
    market_scaling(load)


if __name__ == "__main__":
    main()

# ML: классификация тяжести повреждений по фото

Экспериментальный модуль второй итерации. Определяет тяжесть повреждения (`minor` / `moderate` / `severe`)
по фотографии и сообщает уверенность. Если уверенность ниже порога `tau`, интерфейс должен предложить
пользователю выбрать тяжесть вручную (ручной выбор остаётся резервным вариантом).

**Не решает:** определение повреждённых деталей (нет размеченных данных), поиск повреждения на фото.

## Результаты (подробности — `reports/`)

| Выборка | Accuracy | Macro-F1 | 95% ДИ accuracy |
|---|---|---|---|
| val (139) | 0.640 | 0.620 | 0.56 – 0.72 |
| test (167) | 0.683 | 0.681 | 0.60 – 0.75 |

Бейзлайны на test: ручные признаки + Random Forest — accuracy 0.563; всегда «severe» — 0.395.
С порогом `tau = 0.55` (выбран по val) на test модель сама обрабатывает 64% случаев с точностью 0.79 (на val — 69% и 0.80), остальные идут на ручной выбор.

## Запуск

```bash
conda env create -f ml/environment.yml && conda activate avto-ml
cd ml/scripts
python fetch_dataset.py        # скачать исходные фото (не хранятся в git)
python prepare_split.py        # чистка и разделение -> dataset/manifest.csv
python extract_features.py     # эмбеддинги EfficientNet-B0 (кэшируются в ml/data/cache)
python baseline_features.py    # ручные признаки для бейзлайна
python train.py                # обучение, метрики, артефакты -> models/, reports/
python predict.py photo.jpg    # инференс
```

## Версия v2: дообучение на трудных случаях

Файл `models/severity_v2.pt` (последние три блока EfficientNet-B0 и классификатор, 9 МБ) подключается сервисом автоматически;
если файла нет или он не загрузился, сервис работает на прежней голове `severity_head.npz` (версия v1). Версия модели возвращается в поле `model_version` ответа `/api/vision/severity` и в `/api/health`.

| Показатель на test (167 фото) | v1 | v2 |
|---|---|---|
| Accuracy | 0,683 | 0,689 |
| Macro-F1 | 0,681 | 0,689 |
| Среднее по 10 искажениям (свет, блик, поворот, кадр) | 0,617 | 0,684 |
| Фото без ручной проверки / точность среди них | 64% / 0,79 | 71% / 0,77 |
| «Не авто» синтетические снимки приняты автоматически | 22 из 30 | 4 из 30 |

Прирост на чистом test статистически не значим (McNemar p = 1,0), выигрыш в устойчивости к искажениям. Подробности: `reports/v2_evaluation.json`, `reports/error_analysis.json`.

```bash
cd ml/scripts
python error_analysis.py                 # разбор ошибок текущей модели
python preproc_experiment.py             # сравнение вариантов препроцессинга
python finetune.py --mode squash --blocks 3 --epochs 8 --tag v2
python evaluate_v2.py --stage val        # выбор температуры и порога только по val
python evaluate_v2.py --stage final      # единственный прогон на test, сохраняет severity_v2.pt
python plot_v2.py                        # графики
```

## Структура

| Путь | Назначение |
|---|---|
| `dataset/manifest.csv` | разметка: файл, класс, выборка (train/val/test), sha256, группа |
| `dataset/split_summary.json` | статистика очистки и разделения |
| `dataset/SOURCE.md` | источник данных, лицензия, ограничения |
| `scripts/` | загрузка, подготовка, обучение, инференс |
| `models/severity_head.npz` | веса обученной «головы» (логистическая регрессия) и порог `tau` (v1) |
| `models/severity_v2.pt` | дообученные блоки, температура и порог `tau` (v2) |
| `models/model_card.json` | описание модели, препроцессинга и ограничений |
| `reports/` | метрики (`metrics.json`), матрицы ошибок, кривая покрытие/точность, лог обучения |

Веса EfficientNet-B0 (ImageNet) не хранятся в репозитории: `extract_features.py` скачивает их из GitHub Releases
и проверяет контрольную сумму.

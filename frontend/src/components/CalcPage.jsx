import { useEffect, useRef, useState } from "react";
import { fmt } from "../lib/engine.js";
import { suggestedSeverity } from "../lib/severity.js";
import { MAX_PHOTOS, preparePhoto } from "../lib/preparePhotos.js";
import * as api from "../lib/api.js";
import { Card, Field, Segmented } from "./ui.jsx";
import Stepper from "./Stepper.jsx";
import Report, { Advice } from "./Report.jsx";
import { load, save } from "../lib/storage.js";
import CarMap from "./CarMap.jsx";
import {
  IconPin, IconQr, IconInfo, IconBack, IconNext, IconCheck, IconUpload, IconClose, IconPlus, IconBulb, IconCalc,
} from "./icons.jsx";
import { VariantCompare, EstimateBreakdown } from "./EstimateDetails.jsx";
import PhotoSeverity from "./PhotoSeverity.jsx";
import AdvisorCard from "./AdvisorCard.jsx";
import { applySelectedParts } from "../lib/estimateParts.js";
import { integrateMvp } from "../lib/mvpIntegration.js";

const DECISION_ICON = { repair: "✓", sell: "○", inspect: "!" };
const DAMAGE_TYPES = ["Царапины", "Вмятины", "Разбито стекло", "Трещины", "Сколы", "Нарушение геометрии"];
const VIN_RE = /^[A-HJ-NPR-Z0-9]{17}$/;

export default function CalcPage({ active, onProfile, onMarket, catalog, onSaveHistory, offline, prefill, selectedParts = [], onRemovePart, onHome }) {
  const brands = catalog.brands;
  const regions = catalog.regions;
  const conditions = catalog.conditions;
  const damageCategories = catalog.damage_categories;

  const [draft] = useState(() => load("ai_calc_draft", {}));
  const [step, setStep] = useState(draft.result ? draft.step ?? 1 : Math.min(draft.step ?? 1, 2));
  const [brand, setBrand] = useState(draft.brand ?? "");
  const [model, setModel] = useState(draft.model ?? "");
  const [year, setYear] = useState(draft.year ?? "");
  const [mileage, setMileage] = useState(draft.mileage ?? "");
  const [region, setRegion] = useState(draft.region ?? "");
  const [vin, setVin] = useState(draft.vin ?? "");
  const [condition, setCondition] = useState(draft.condition ?? "good");
  const [errors, setErrors] = useState({});
  const [description, setDescription] = useState(draft.description ?? "");
  const [categories, setCategories] = useState(draft.categories ?? []);
  const [types, setTypes] = useState(draft.types ?? []);
  const [photos, setPhotos] = useState([]);
  const [photoFiles, setPhotoFiles] = useState([]);
  const [photoError, setPhotoError] = useState("");
  const [preparing, setPreparing] = useState(false);
  const preparation = useRef(null);
  const [dragOver, setDragOver] = useState(false);
  const fileInput = useRef(null);
  const [severityResult, setSeverityResult] = useState(null);
  const [severityLoading, setSeverityLoading] = useState(false);
  const [photoSeverity, setPhotoSeverity] = useState(null);
  const classifyRef = useRef(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(draft.result ?? null);
  const [variantIndex, setVariantIndex] = useState(draft.variantIndex ?? 1);
  const [years, setYears] = useState(draft.years ?? 2);
  const [scenarios, setScenarios] = useState(draft.scenarios ?? null);
  const [estimate, setEstimate] = useState(draft.estimate ?? null);
  const [market, setMarket] = useState(null);

  const integrated = applySelectedParts(estimate, selectedParts);
  const mvpResult = integrateMvp(result, integrated.estimate, market, variantIndex);
  useEffect(() => {
    if (!mvpResult) return;
    let cancelled = false;
    api.fetchScenarios(mvpResult, variantIndex, years).then((next) => {
      if (!cancelled) setScenarios(next);
    });
    return () => { cancelled = true; };
  }, [result, estimate, market, selectedParts, variantIndex, years]); // eslint-disable-line

  // Reprice market whenever a selected part or repair variant changes.
  useEffect(() => {
    if (!result) return;
    let cancelled = false;
    setMarket(null);
    onMarket?.(null);
    const cost = integrated.estimate?.variants?.[variantIndex]?.amounts?.total ?? result.variants[variantIndex].cost;
    api.fetchMarketValue({
      brand: result.brand, model: result.model, year: result.year,
      mileage: result.mileage, region: result.region,
      repair_cost: cost,
      severity: result.severity,
    }).then((next) => {
      if (cancelled) return;
      setMarket(next);
      onMarket?.({ market: next, cost, car: `${result.brand} ${result.model}, ${result.year} • ${result.mileage.toLocaleString("ru-RU")} км` });
    });
    return () => { cancelled = true; };
  }, [result, estimate, selectedParts, variantIndex]); // eslint-disable-line

  const pendingModel = useRef(draft.model || null);

  useEffect(() => {
    save("ai_calc_draft", { step, brand, model, year, mileage, region, vin, condition, description, categories, types, variantIndex, years, result, scenarios, estimate });
  }, [step, brand, model, year, mileage, region, vin, condition, description, categories, types, variantIndex, years, result, scenarios, estimate]);

  useEffect(() => {
    if (!active) return undefined;
    function onKey(e) {
      const tag = e.target.tagName;
      if (e.key === "Escape") {
        if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") e.target.blur();
        else if (step > 1) setStep(step - 1);
        else return;
        e.preventDefault();
      } else if (e.key === "Enter" && !e.repeat && (tag === "INPUT" || tag === "SELECT") && e.target.type !== "file") {
        e.preventDefault();
        if (step === 1) goNext();
        else if (step === 2) handleCalculate();
      }
    }
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  });
  const [autoRun, setAutoRun] = useState(0);

  useEffect(() => {
    const names = brand ? Object.keys(brands[brand]) : [];
    const wanted = pendingModel.current;
    pendingModel.current = null;
    setModel(wanted && names.includes(wanted) ? wanted : "");
  }, [brand]); // eslint-disable-line

  useEffect(() => {
    window.scrollTo({ top: 0 });
  }, [step]);

  useEffect(() => {
    if (!prefill) return;
    const x = prefill.entry;
    if (!brands[x.brand]) return;
    pendingModel.current = x.brand === brand ? null : x.model;
    setModel(x.model);
    setBrand(x.brand);
    setYear(String(x.year));
    setMileage(String(x.mileage));
    if (regions.includes(x.region)) setRegion(x.region);
    if (conditions.some((c) => c.value === x.condition)) setCondition(x.condition);
    setCategories(x.categories.filter((c) => damageCategories.some((d) => d.value === c)));
    setDescription("");
    setTypes([]);
    preparation.current = null;
    setPreparing(false);
    setPhotoError("");
    applyPhotoFiles([]);
    setErrors({});
    setStep(2);
    setSeverityResult(null);
    setPhotoSeverity(null);
    setYears(x.years);
    setVariantIndex(x.variant_index);
    setAutoRun((n) => n + 1);
  }, [prefill]); // eslint-disable-line

  useEffect(() => {
    if (autoRun > 0) handleCalculate();
  }, [autoRun]); // eslint-disable-line

  function toggleCategory(value, checked) {
    setCategories((prev) => (checked ? [...new Set([...prev, value])] : prev.filter((c) => c !== value)));
  }

  function toggleType(label) {
    setTypes((prev) => (prev.includes(label) ? prev.filter((t) => t !== label) : [...prev, label]));
  }

  useEffect(() => {
    const urls = photoFiles.map((file) => URL.createObjectURL(file));
    setPhotos(urls);
    return () => urls.forEach((url) => URL.revokeObjectURL(url));
  }, [photoFiles]);

  useEffect(() => () => {
    preparation.current = null;
    classifyRef.current?.abort();
  }, []);

  function applyPhotoFiles(files) {
    setPhotoFiles(files);
    runClassification(files);
  }

  async function addPhotos(list) {
    if (preparation.current || !list.length) return;
    const available = MAX_PHOTOS - photoFiles.length;
    const incoming = Array.from(list).slice(0, available);
    const messages = list.length > available ? [`Можно добавить до ${MAX_PHOTOS} фото.`] : [];
    const operation = {};
    preparation.current = operation;
    setPreparing(true);
    setPhotoError("");
    const next = [...photoFiles];
    for (const file of incoming) {
      try {
        next.push(await preparePhoto(file));
      } catch (error) {
        messages.push(`${file.name}: ${error.message}`);
      }
      if (preparation.current !== operation) return;
    }
    preparation.current = null;
    if (next.length > photoFiles.length) applyPhotoFiles(next);
    setPhotoError(messages.join(" "));
    setPreparing(false);
  }

  function handlePhotos(e) {
    addPhotos(e.target.files);
    e.target.value = "";
  }

  function removePhoto(i) {
    applyPhotoFiles(photoFiles.filter((_, idx) => idx !== i));
  }

  function validateCar() {
    const e = {};
    if (!brand) e.brand = "Выберите марку";
    if (!model) e.model = "Выберите модель";
    if (!(Number(year) >= 2005 && Number(year) <= 2026)) e.year = "Укажите год выпуска от 2005 до 2026";
    if (mileage === "" || !(Number(mileage) >= 0)) e.mileage = "Укажите пробег";
    if (!region) e.region = "Выберите город";
    if (vin && !VIN_RE.test(vin)) e.vin = "VIN-код состоит из 17 символов: латиница и цифры, без I, O и Q";
    return e;
  }

  function goNext() {
    const e = validateCar();
    setErrors(e);
    if (Object.keys(e).length === 0) setStep(2);
  }

  function clearError(key) {
    setErrors((prev) => (prev[key] ? { ...prev, [key]: undefined } : prev));
  }

  async function runClassification(files) {
    if (classifyRef.current) classifyRef.current.abort();
    setSeverityResult(null);
    setPhotoSeverity(null);
    if (files.length === 0) return setSeverityLoading(false);
    const controller = new AbortController();
    classifyRef.current = controller;
    setSeverityLoading(true);
    const res = await api.classifyPhotos(files, controller.signal);
    if (controller.signal.aborted) return;
    setSeverityLoading(false);
    if (!res) return;
    setSeverityResult(res);
    setPhotoSeverity(suggestedSeverity(res));
  }

  async function handleCalculate() {
    const carErrors = validateCar();
    if (Object.keys(carErrors).length > 0) {
      setErrors(carErrors);
      return setStep(1);
    }
    const fullDescription = [description.trim(), types.join(", ")].filter(Boolean).join(". ");
    if (!fullDescription && categories.length === 0 && photoFiles.length === 0) {
      return setError("Опишите проблему, отметьте зону на схеме или загрузите фото");
    }
    setError("");
    setStep(3);
    setLoading(true);
    setResult(null);
    setScenarios(null);
    setEstimate(null);
    setMarket(null);

    const payload = {
      brand, model, year: +year, mileage: +mileage, region, condition,
      description: fullDescription, damage_categories: categories, photo_count: photoFiles.length, photo_severity: photoSeverity,
    };
    const started = Date.now();
    const r = await api.calculate(payload);
    const [s, e] = await Promise.all([api.fetchScenarios(r, variantIndex, years), api.fetchEstimate(payload, r)]);
    const elapsed = Date.now() - started;
    if (elapsed < 500) await new Promise((res) => setTimeout(res, 500 - elapsed));

    setResult(r);
    setScenarios(s);
    setEstimate(e);
    setLoading(false);
    // The effect above refreshes scenarios after the market and detailed estimate arrive.
    onSaveHistory(r, s, variantIndex, years);
  }

  async function changeVariant(i) {
    setVariantIndex(i);
    if (!result) return;
    const s = await api.fetchScenarios(result, i, years);
    setScenarios(s);
    onSaveHistory(result, s, i, years);
  }

  async function changeYears(y) {
    setYears(y);
    if (!result) return;
    const s = await api.fetchScenarios(result, variantIndex, y);
    setScenarios(s);
  }

  const labels = Object.fromEntries(damageCategories.map((c) => [c.value, c.label]));
  const partsCard = selectedParts.length > 0 && (
    <Card title="Выбранные детали из агрегатора">
      {selectedParts.map((part) => (
        <div key={part.key} style={{ display: "flex", justifyContent: "space-between", gap: 12, alignItems: "center", marginBottom: 10 }}>
          <span>{part.name} ({part.oem}) · {part.seller}</span>
          <b>{fmt(part.price * part.quantity)}</b>
          <button type="button" className="link-btn danger" onClick={() => onRemovePart(part.key)}>Удалить</button>
        </div>
      ))}
      <p><b>Стоимость выбранных деталей: {fmt(selectedParts.reduce((sum, part) => sum + part.price * part.quantity, 0))}</b></p>
      <p className="note">Совпадающие по названию позиции заменяют расчётные цены в расшифровке сметы. Несовпадающие позиции не включаются автоматически.</p>
      {integrated.replacements.length > 0 && <p className="note">Учтено в смете: {integrated.replacements.map((p) => p.name).join(", ")}</p>}
      {integrated.unmatched.length > 0 && <p className="note">Не сопоставлено: {integrated.unmatched.map((p) => p.name).join(", ")}</p>}
    </Card>
  );

  return (
    <div className="page-wrap">
      <Stepper current={step} reachable={result && !loading ? 4 : brand && model && year && mileage && region ? 2 : 1} onStep={setStep} />

      {step === 1 && (
        <div className="page-narrow">
          <div className="card card--form">
            <div className="card-body">
              <div className="form-head">
                <h2>Информация об автомобиле</h2>
                <p>Введите базовые параметры вашего авто для начала интеллектуального анализа и оценки.</p>
              </div>
              <div className="form-grid">
                <Field label="Марка">
                  <select className={brand ? "" : "is-empty"} value={brand} onChange={(e) => { setBrand(e.target.value); clearError("brand"); }}>
                    <option value="" disabled>Выберите марку</option>
                    {Object.keys(brands).map((b) => <option key={b}>{b}</option>)}
                  </select>
                  {errors.brand && <div className="field-err">{errors.brand}</div>}
                </Field>
                <Field label="Модель">
                  <select className={model ? "" : "is-empty"} value={model} disabled={!brand} onChange={(e) => { setModel(e.target.value); clearError("model"); }}>
                    <option value="" disabled>Выберите модель</option>
                    {brand && Object.keys(brands[brand]).map((m) => <option key={m}>{m}</option>)}
                  </select>
                  {errors.model && <div className="field-err">{errors.model}</div>}
                </Field>
                <Field label="Год выпуска">
                  <input type="number" inputMode="numeric" min="2005" max="2026" placeholder="Напр. 2022" value={year} onChange={(e) => { setYear(e.target.value); clearError("year"); }} />
                  {errors.year && <div className="field-err">{errors.year}</div>}
                </Field>
                <Field label="Пробег (км)">
                  <input type="number" inputMode="numeric" min="0" step="1000" placeholder="Напр. 45 000" value={mileage} onChange={(e) => { setMileage(e.target.value); clearError("mileage"); }} />
                  {errors.mileage && <div className="field-err">{errors.mileage}</div>}
                </Field>
                <Field label="Регион">
                  <div className="field-icon">
                    <select className={region ? "" : "is-empty"} value={region} onChange={(e) => { setRegion(e.target.value); clearError("region"); }}>
                      <option value="" disabled>Выберите город</option>
                      {regions.map((r) => <option key={r}>{r}</option>)}
                    </select>
                    <IconPin />
                  </div>
                  {errors.region && <div className="field-err">{errors.region}</div>}
                </Field>
                <Field label="VIN-код (необязательно)">
                  <div className="field-icon is-brand">
                    <input className="upper" type="text" maxLength={17} autoCapitalize="characters" autoComplete="off" spellCheck={false} placeholder="17 символов" value={vin} onChange={(e) => { setVin(e.target.value.toUpperCase()); clearError("vin"); }} />
                    <IconQr />
                  </div>
                  {errors.vin && <div className="field-err">{errors.vin}</div>}
                </Field>
                <div className="span-2">
                  <Field label="Состояние до поломки">
                    <select value={condition} onChange={(e) => setCondition(e.target.value)}>
                      {conditions.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
                    </select>
                  </Field>
                </div>
              </div>
              <div className="banner">
                <span className="banner-ic"><IconInfo /></span>
                <p>Для расчёта достаточно марки, модели, года, пробега и города.</p>
              </div>
              <div className="form-actions">
                <button type="button" className="btn-text" onClick={() => onHome && onHome()}>
                  <IconBack />
                  Назад
                </button>
                <button type="button" className="btn" onClick={goNext}>
                  Далее
                  <IconNext />
                </button>
              </div>
            </div>
            <div className="card-bar" />
          </div>
        </div>
      )}

      {step === 2 && (
        <div className="page-wide">
          {partsCard && <div style={{ marginBottom: 32 }}>{partsCard}</div>}
          <div className="step2">
            <div className="step2-col">
              <Card>
                <CarMap categories={categories} labels={labels} onToggle={toggleCategory} />
                <h3 className="types-title">Тип повреждений</h3>
                <div className="types">
                  {DAMAGE_TYPES.map((t) => (
                    <label key={t} className={"type" + (types.includes(t) ? " on" : "")}>
                      <input type="checkbox" checked={types.includes(t)} onChange={() => toggleType(t)} />
                      <span className="type-box"><IconCheck /></span>
                      <span className="type-label">{t}</span>
                    </label>
                  ))}
                </div>
              </Card>
              <Card title="Описание повреждений" className="desc-card">
                <textarea
                  placeholder="Опишите обстоятельства или детали повреждений, которые не указаны выше..."
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                />
              </Card>
            </div>
            <div className="step2-col">
              <Card title="Загрузите фото" className="photo-card">
                <div
                  className={"dz" + (dragOver ? " over" : "")}
                  onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
                  onDragLeave={() => setDragOver(false)}
                  onDrop={(e) => { e.preventDefault(); setDragOver(false); addPhotos(e.dataTransfer.files); }}
                >
                  <div className="dz-ic"><IconUpload /></div>
                  <p className="dz-title">Добавьте фото повреждений</p>
                  <p className="dz-hint">До 6 фото по 30 МБ. JPG, PNG, WebP и HEIC, если браузер его открывает. Фото уменьшаются перед отправкой.</p>
                  <button type="button" className="dz-btn" disabled={preparing || photoFiles.length >= MAX_PHOTOS} onClick={() => fileInput.current && fileInput.current.click()}>Выбрать фото</button>
                  <input ref={fileInput} type="file" accept=".jpg,.jpeg,.png,.webp,.heic,.heif" multiple hidden onChange={handlePhotos} />
                </div>
                {preparing && <p className="note" role="status">Подготавливаем фото…</p>}
                {photoError && <p className="err-text photo-error" role="alert">{photoError}</p>}
                {photos.length > 0 && (
                  <div className="thumbs">
                    {photos.map((src, i) => (
                      <div className="thumb" key={src}>
                        <img src={src} alt={`Фото повреждения ${i + 1}`} />
                        <button type="button" className="thumb-x" disabled={preparing} aria-label={`Удалить фото ${i + 1}`} onClick={() => removePhoto(i)}><IconClose /></button>
                      </div>
                    ))}
                    {photos.length < MAX_PHOTOS && (
                      <button type="button" className="thumb-add" disabled={preparing} aria-label="Добавить фото" onClick={() => fileInput.current && fileInput.current.click()}>
                        <IconPlus />
                      </button>
                    )}
                  </div>
                )}
                <div className="tip">
                  <span className="tip-ic"><IconBulb /></span>
                  <p>Снимите повреждение при хорошем освещении. Общий план и крупный план помогают рассмотреть деталь.</p>
                </div>
                <PhotoSeverity result={severityResult} loading={severityLoading} value={photoSeverity} onChange={setPhotoSeverity} />
              </Card>
              <div className="calc-wrap">
                <button type="button" className="btn btn--xl" onClick={handleCalculate} disabled={loading || preparing || severityLoading}>
                  Рассчитать стоимость
                  <IconCalc />
                </button>
                <div className="err-text" style={{ textAlign: "center" }}>{error}</div>
                <button type="button" className="btn-text btn-text--light" onClick={() => setStep(1)}>Вернуться к шагу 1</button>
              </div>
            </div>
          </div>
        </div>
      )}

      {step === 4 && result && scenarios && (
        <div className="page-fin">
          <Report
            result={mvpResult} scenarios={scenarios} variant={mvpResult.variants[variantIndex]}
            amounts={integrated.estimate?.variants?.[variantIndex]?.amounts}
            vin={vin} onDetails={() => setStep(3)} onProfile={onProfile} onRestart={() => setStep(1)}
          />
        </div>
      )}

      {(step === 3 || (step === 4 && result && scenarios)) && (
        <div className={"page-mid" + (step === 4 ? " print-only" : "")}>
          <div className="results-top">
            <button type="button" className="btn-text btn-text--light" onClick={() => setStep(2)}>
              <IconBack />
              Изменить данные
            </button>
          </div>
          {partsCard}

          {loading && (
            <Card>
              <div className="loading-state">
                <div className="spinner" />
                <b>Анализируем повреждения и рынок…</b>
                <p className="note">Считаем смету, ищем запчасти, сравниваем объявления</p>
              </div>
            </Card>
          )}

          {!loading && result && scenarios && (
            <ResultView
              result={mvpResult} scenarios={scenarios} estimate={integrated.estimate} market={market} variantIndex={variantIndex}
              onVariantChange={changeVariant} years={years} onYearsChange={changeYears}
              offline={offline || !result.online}
              onSaveAdvisor={(advisor) => onSaveHistory(mvpResult, scenarios, variantIndex, years, advisor)}
            />
          )}
        </div>
      )}

      {step === 3 && !loading && result && scenarios && (
        <div className="calc-wrap">
          <button type="button" className="btn btn--xl" onClick={() => setStep(4)}>Итоговый отчет</button>
        </div>
      )}

    </div>
  );
}

function ResultView({ result, scenarios, estimate, market, variantIndex, onVariantChange, years, onYearsChange, offline, onSaveAdvisor }) {
  const s = scenarios;
  const variant = result.variants[variantIndex];
  const maxAbs = Math.max(Math.abs(s.scenario1), Math.abs(s.scenario2), Math.abs(s.scenario3), 1);
  const breakeven = result.as_is_value + s.cost;
  const margin = result.after_value ? ((result.after_value - breakeven) / breakeven) * 100 : 0;
  const best = Math.max(s.scenario1, s.scenario2);
  const severityLevel = result.severity < 0.2 ? 0 : result.severity < 0.4 ? 1 : 2;
  const severityName = ["лёгкие", "средние", "тяжёлые"][severityLevel];

  return (
    <div className="results dk">
      {offline && (
        <div className="offline-banner">● Офлайн-режим: сервер расчётов недоступен, показаны данные локального движка</div>
      )}

      <Advice scenarios={s} years={years} />

      <Card>
        <span className={`badge badge-${severityLevel}`}><i className="dot" />Повреждения: {severityName}</span>
        <h3 style={{ marginTop: 10 }}>{result.brand} {result.model}, {result.year} · {result.mileage.toLocaleString("ru-RU")} км</h3>
        <p className="note">Степень повреждений влияет на смету ремонта и оценку цены автомобиля с повреждениями. Ниже указаны зоны, учтённые в расчёте.</p>
        <div className="damage-scale" aria-label="Шкала повреждений">
          {["Лёгкие", "Средние", "Тяжёлые"].map((label, index) => (
            <span key={label} className={index === severityLevel ? "selected" : ""} aria-current={index === severityLevel ? "true" : undefined}>{label}</span>
          ))}
        </div>
        <div className="chips">
          {result.category_labels.map((p) => <span key={p} className="chip">{p}</span>)}
        </div>
      </Card>

      <p className="note">Советчик сравнивает цену продажи и затраты на ремонт. {result.mvp_source === "local_demo_listings" ? "Цены автомобиля взяты из учебных объявлений." : "Недостаточно рыночных аналогов: используются исходные демонстрационные цены."}</p>
      <div className={`recommend ${s.decision}`}>
        <div className="ic">{DECISION_ICON[s.decision]}</div>
        <div>
          <h3>{s.decision_label}</h3>
          <p>
            {s.decision === "repair" &&
              `Ремонт (${variant.name.toLowerCase()}) обойдётся в ${fmt(s.cost)}. После ремонта машину можно продать за ${fmt(result.after_value)}. Выгода относительно продажи сейчас — ${fmt(s.delta)}.`}
            {s.decision === "sell" &&
              `Ремонт стоит ${fmt(s.cost)}, а прирост цены после него — ${fmt(result.after_value - result.as_is_value)}. Продажа как есть выгоднее на ${fmt(Math.abs(s.delta))}.`}
            {s.decision === "inspect" &&
              `Разница между сценариями небольшая (${fmt(Math.abs(s.delta))}), а доля ремонта в цене авто — ${Math.round(s.repair_ratio * 100)}%. Стоит очно подтвердить смету в сервисе перед решением.`}
          </p>
        </div>
      </div>

      <Card title="Смета ремонта">
        {estimate && <p className="note">Итог с выбранными деталями: {fmt(estimate.variants[variantIndex].amounts.total)}. Предложения продавцов учитываются только при совпадении названий.</p>}
        <div className="variants">
          {result.variants.map((v, i) => (
            <label key={v.name} className={"variant" + (i === variantIndex ? " on" : "")}>
              <input type="radio" name="variant" checked={i === variantIndex} onChange={() => onVariantChange(i)} />
              <div className="v-label">{v.name}</div>
              <div className="v-sum">{fmt(v.cost)}</div>
              <div className="split-bar"><i style={{ width: `${(v.partsCost ?? v.parts_cost) / v.cost * 100}%` }} /></div>
              <small>Запчасти {fmt(v.partsCost ?? v.parts_cost)} · Работа {fmt(v.laborCost ?? v.labor_cost)}</small>
              <small>Срок: {v.eta}</small>
              {estimate && estimate.cheapest === v.key && <small className="v-best">Самый выгодный по цене</small>}
              {estimate && estimate.variants[i].savings_vs_dealer > 0 && (
                <small>Дешевле дилера на {fmt(estimate.variants[i].savings_vs_dealer)}</small>
              )}
              {estimate && !estimate.used_parts_applicable && v.key === "used" && (
                <small>Б/у деталей для этого ремонта нет — цена как у независимого сервиса</small>
              )}
            </label>
          ))}
        </div>
        {estimate && <VariantCompare estimate={estimate} variantIndex={variantIndex} />}
      </Card>

      {estimate && <EstimateBreakdown estimate={estimate} variantIndex={variantIndex} />}

      <Card title="Рыночная цена автомобиля">
        <div className="kv-grid">
          <div><span>В хорошем состоянии (с учётом состояния до поломки)</span><b>{fmt(result.good_value)}</b></div>
          <div><span>Как есть (с повреждениями)</span><b>{fmt(result.as_is_value)}</b></div>
          <div><span>После ремонта</span><b>{fmt(result.after_value)}</b></div>
        </div>
        <p className="note">{result.mvp_source === "local_demo_listings" ? "В итоговом финансовом сравнении используются учебные рыночные объявления." : "Для итогового сравнения используются исходные демонстрационные значения: подтверждённых рыночных аналогов недостаточно."}</p>
        {market?.after_repair && market?.as_is ? (
          <div style={{ marginTop: 14 }}>
            <h4>Оценка по тестовым объявлениям</h4>
            <div className="kv-grid">
              <div><span>Как есть</span><b>{fmt(market.as_is.estimate)}</b><small>Диапазон: {fmt(market.as_is.minimum)} — {fmt(market.as_is.maximum)}</small></div>
              <div><span>После ремонта</span><b>{fmt(market.after_repair.estimate)}</b><small>Диапазон: {fmt(market.after_repair.minimum)} — {fmt(market.after_repair.maximum)}</small></div>
            </div>
            <p className="note">{market.explanation}</p>
          </div>
        ) : (
          <p className="note">{market?.explanation || "Оценка по объявлениям пока не загружена."}</p>
        )}
      </Card>

      <Card>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap", marginBottom: 14 }}>
          <h3 style={{ margin: 0 }}>Три сценария</h3>
          <Segmented
            options={[1, 2, 3].map((n) => ({ value: n, label: `${n} ${n === 1 ? "год" : "года"}` }))}
            value={years}
            onChange={onYearsChange}
          />
        </div>

        <Scenario label="1. Продажа как есть" value={s.scenario1} max={maxAbs} color="var(--orange)" win={best === s.scenario1}
          note="Сумма, которую вы получите сразу, без вложений" />
        <Scenario label="2. Ремонт → продажа" value={s.scenario2} max={maxAbs} color="var(--green)" win={best === s.scenario2}
          note="Цена после ремонта минус затраты на ремонт" />
        <Scenario label={`3. Ремонт → эксплуатация, ${years} ${years === 1 ? "год" : "года"}`} value={s.scenario3} max={maxAbs} color="var(--blue)"
          note={`Остаточная стоимость минус ремонт и расходы на владение (${fmt(s.upkeep_per_year)} в год)`} />

        <p className="note">
          <b>Точка безубыточности:</b> ремонт окупится, если продать машину дороже {fmt(breakeven)}.
          {" "}Прогноз {fmt(result.after_value)} {margin >= 0 ? "выше" : "ниже"} этого порога на {Math.abs(margin).toFixed(1)}%.
        </p>
      </Card>

      <AdvisorCard result={result} scenarios={scenarios} onSave={onSaveAdvisor} />

      <p className="note">Расчёт носит справочный характер и служит вторым мнением. Используются демонстрационные данные по ценам и нормо-часам.</p>
    </div>
  );
}

function Scenario({ label, value, max, color, win, note }) {
  const isNeg = value < 0;
  return (
    <div className={"scenario" + (win ? " win" : "")}>
      <div className="s-head"><span>{label}</span><span>{fmt(value)}</span></div>
      <div className="s-bar"><i style={{ width: `${Math.max(2, Math.abs(value) / max * 100)}%`, background: isNeg ? "var(--red)" : color }} /></div>
      <small>{note}</small>
    </div>
  );
}

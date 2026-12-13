import { fmtRub } from "../lib/engine.js";

const LEVEL = { ok: ["Достаточная", 100], preliminary: ["Предварительная", 66], indicative: ["Ориентировочная", 33] };

export default function MarketAnalytics({ info, onNavigate }) {
  const { as_is: asIs, after_repair: after, status, count, explanation } = info?.market || {};
  if (!asIs || !after) {
    return (
      <section className="an">
        <h1>Рыночная аналитика</h1>
        <div className="an-card">
          <p>{explanation || "Сначала оцените автомобиль — здесь появится сравнение с рынком."}</p>
          <button type="button" className="btn" onClick={() => onNavigate("calc")}>Оценить автомобиль</button>
        </div>
      </section>
    );
  }
  const [level, width] = LEVEL[status] || LEVEL.indicative;
  const gain = after.estimate - asIs.estimate - info.cost;
  const low = Math.min(asIs.minimum, after.minimum);
  const span = Math.max(after.maximum - low, 1);
  const at = (v) => `${Math.min(100, Math.max(0, ((v - low) / span) * 100))}%`;
  return (
    <section className="an">
      <h1>Рыночная аналитика</h1>
      <p>{info.car}</p>
      <div className="an-grid">
        <div className="an-card">
          <small>Текущая стоимость (как есть)</small>
          <b>{fmtRub(asIs.estimate)}</b>
          <span className="an-down">−{Math.round((1 - asIs.estimate / after.estimate) * 100)}% от рынка</span>
        </div>
        <div className="an-card an-card--accent">
          <small>После ремонта</small>
          <b>{fmtRub(after.estimate)}</b>
        </div>
        <div className="an-card">
          <small>Точность оценки</small>
          <b>{level}</b>
          <div className="an-bar"><i style={{ width: `${width}%` }} /></div>
          <span>Аналогов: {count}</span>
        </div>
        <div className="an-card an-wide">
          <small>Сравнение с конкурентами</small>
          <div className="an-range">
            <i style={{ left: at(after.minimum), right: 0 }} />
            <em style={{ left: at(asIs.estimate) }}>Ваш лот</em>
            <em style={{ left: at(after.estimate) }}>Средняя цена</em>
          </div>
          <div className="an-scale"><span>{fmtRub(low)}</span><span>{fmtRub(after.maximum)}</span></div>
          <span>{explanation}</span>
        </div>
        <div className="an-card an-card--accent">
          <small>Чистая прибыль при ремонте</small>
          <b>{gain > 0 ? "+" : ""}{fmtRub(gain)}</b>
          <button type="button" className="an-btn" onClick={() => onNavigate("calc")}>Получить стратегию</button>
        </div>
      </div>
    </section>
  );
}

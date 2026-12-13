import { fmtRub } from "../lib/engine.js";

export default function Report({ result, scenarios: s, variant, amounts, years }) {
  const parts = amounts?.parts ?? variant.partsCost ?? variant.parts_cost;
  const labor = amounts?.labor ?? variant.laborCost ?? variant.labor_cost;
  const other = s.cost - parts - labor;
  const list = [
    ["sell", "Продать как есть", s.scenario1, "Мгновенная ликвидность без вложений"],
    ["repair", "Отремонтировать и продать", s.scenario2, "Цена после ремонта за вычетом затрат"],
    ["keep", "Отремонтировать и оставить", s.scenario3, `Стоимость актива за вычетом затрат, лет: ${years}`],
  ];
  const max = Math.max(...list.map((x) => Math.abs(x[2])), 1);
  return (
    <section className="rep">
      <h2>Итоговый отчет</h2>
      <div className="rep-grid">
        <div className="rep-card">
          <small>Сведения об авто</small>
          <b>{result.brand} {result.model}</b>
          <span>{result.year} • {result.mileage.toLocaleString("ru-RU")} км • {result.region}</span>
        </div>
        <div className="rep-card">
          <small>Смета ремонта</small>
          <b>{fmtRub(s.cost)}</b>
          <div className="rep-bar"><i style={{ width: `${(parts / (s.cost || 1)) * 100}%` }} /></div>
          <span>Запчасти {fmtRub(parts)} • Работы СТО {fmtRub(labor)}{other > 0 && ` • Диагностика и резерв ${fmtRub(other)}`}</span>
        </div>
        <div className="rep-card">
          <small>Прогнозная цена продажи</small>
          <b className="rep-green">{fmtRub(result.after_value)}</b>
          <span>Как есть: {fmtRub(result.as_is_value)}</span>
        </div>
      </div>
      <h2>Финансовый советник</h2>
      <div className="rep-grid">
        {list.map(([id, title, value, text]) => (
          <div key={id} className={`rep-card rep-card--${id}${s.decision === id ? " rep-card--best" : ""}`}>
            <b className="rep-title">{title}</b>
            <b>{fmtRub(value)}</b>
            <span>{text}</span>
            <div className="rep-bar"><i style={{ width: `${(Math.abs(value) / max) * 100}%` }} /></div>
          </div>
        ))}
      </div>
    </section>
  );
}

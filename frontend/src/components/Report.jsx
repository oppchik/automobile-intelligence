import { fmtRub } from "../lib/engine.js";

const nf = (n) => n.toLocaleString("ru-RU");

export function Advice({ scenarios: s, years }) {
  const list = [
    ["sell", "Продать как есть", s.scenario1, "Мгновенная ликвидность без вложений"],
    ["repair", "Отремонтировать и продать", s.scenario2, "Цена после ремонта за вычетом затрат"],
    ["keep", "Отремонтировать и оставить", s.scenario3, `Стоимость актива за вычетом затрат, лет: ${years}`],
  ];
  return (
    <section>
      <h2 className="rep-h">Финансовый советник</h2>
      <div className="rep-grid">
        {list.map(([id, title, value, text]) => (
          <div key={id} className={`rep-card rep-card--${id}${s.decision === id ? " rep-card--best" : ""}`}>
            <b className="rep-title">{title}</b>
            <b>{fmtRub(value)}</b>
            <span>{text}</span>
          </div>
        ))}
      </div>
    </section>
  );
}

export default function Report({ result: r, scenarios: s, variant, amounts, onHistory, onRestart }) {
  const total = s.cost;
  const parts = amounts?.parts ?? variant.partsCost ?? variant.parts_cost;
  const labor = amounts?.labor ?? variant.laborCost ?? variant.labor_cost;
  const share = Math.round((parts / (total || 1)) * 100);
  const bars = [["Как есть", r.as_is_value], ["После ремонта", r.after_value], ["Без повреждений", r.good_value]];
  const max = Math.max(...bars.map((b) => b[1]), 1);
  const gain = s.scenario2 - s.scenario1;
  const share_ = () => {
    const text = `${r.brand} ${r.model}, ${r.year}: ремонт ${fmtRub(total)}. ${s.decision_label}`;
    if (navigator.share) navigator.share({ text }).catch(() => {});
    else navigator.clipboard?.writeText(text);
  };
  return (
    <section className="fin">
      <h1>Итоговый отчет</h1>
      <p>Аналитика завершена</p>
      <div className="fin-grid">
        <div className="fin-main">
          <div className="fin-two">
            <div className="rep-card">
              <small>Сведения об авто</small>
              <b className="rep-title">{r.brand} {r.model}</b>
              <span>{r.year} • {nf(r.mileage)} км</span>
              <span>Регион: {r.region}</span>
            </div>
            <div className="rep-card">
              <small>Смета ремонта</small>
              <b>{fmtRub(total)}</b>
              <div className="rep-bar"><i style={{ width: `${share}%` }} /></div>
              <div className="fin-row"><span>Запчасти</span><b>{fmtRub(parts)}</b></div>
              <div className="fin-row"><span>Работы СТО</span><b>{fmtRub(labor)}</b></div>
              {total - parts - labor > 0 && <div className="fin-row"><span>Диагностика и резерв</span><b>{fmtRub(total - parts - labor)}</b></div>}
            </div>
          </div>
          <div className="rep-card">
            <small>Рыночная оценка</small>
            <b className="rep-title">Сравнение предложений</b>
            <div className="fin-chart">
              {bars.map(([label, v], i) => (
                <div key={label}>
                  <b>{fmtRub(v)}</b>
                  <i className={i === 1 ? "on" : ""} style={{ height: `${(v / max) * 150}px` }} />
                  <span>{label}</span>
                </div>
              ))}
            </div>
          </div>
          <div className="rep-card fin-advice">
            <small>Финансовый совет AuInt</small>
            <b>{s.decision_label}</b>
            <span>Ремонт с продажей против продажи как есть: {gain > 0 ? "+" : ""}{fmtRub(gain)}</span>
            <div className="fin-actions">
              <button type="button" className="fin-white" onClick={onHistory}>История расчетов</button>
              <button type="button" onClick={() => window.print()}>Скачать PDF</button>
              <button type="button" onClick={onRestart}>Начать новый расчет</button>
            </div>
          </div>
        </div>
        <aside className="fin-side">
          <div className="rep-card">
            <small>Превью отчета</small>
            <div className="fin-preview"><b>PDF</b><i /><i /><i /></div>
          </div>
          <div className="rep-card">
            <small>Источники данных</small>
            <span>Демонстрационный каталог запчастей</span>
            <span>Нормо-часы проекта</span>
            <span>Учебные объявления об автомобилях</span>
          </div>
          <div className="rep-card">
            <small>Быстрые действия</small>
            <div className="fin-actions">
              <button type="button" onClick={share_}>Поделиться</button>
              <button type="button" onClick={() => window.print()}>Печать</button>
            </div>
          </div>
        </aside>
      </div>
    </section>
  );
}

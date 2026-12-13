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

function Row({ icon, label, value }) {
  return <div className="fin-row"><span><i className="fin-ico">{icon}</i>{label}</span><b>{fmtRub(value)}</b></div>;
}

export default function Report({ result: r, scenarios: s, variant, amounts, vin, onDetails, onProfile, onRestart }) {
  const total = s.cost;
  const parts = amounts?.parts ?? variant.partsCost ?? variant.parts_cost;
  const labor = amounts?.labor ?? variant.laborCost ?? variant.labor_cost;
  const other = total - parts - labor;
  const share = Math.round((parts / (total || 1)) * 100);
  const bars = [["Как есть", r.as_is_value], ["После ремонта", r.after_value], ["Без повреждений", r.good_value]];
  const max = Math.max(...bars.map((b) => b[1]), 1);
  const gain = s.scenario2 - s.scenario1;
  const title = { repair: "Стратегия «Восстановление» является приоритетной", sell: "Стратегия «Продажа как есть» является приоритетной" }[s.decision] || s.decision_label;
  const share_ = () => {
    const text = `${r.brand} ${r.model}, ${r.year}: ремонт ${fmtRub(total)}. ${s.decision_label}`;
    if (navigator.share) navigator.share({ text }).catch(() => {});
    else navigator.clipboard?.writeText(text);
  };
  return (
    <section className="fin">
      <h1>Итоговый отчет</h1>
      <p>Аналитика завершена • {new Date().toLocaleDateString("ru-RU")}</p>
      <div className="fin-grid">
        <div className="fin-main">
          <div className="fin-two">
            <div className="rep-card">
              <small>Сведения об авто</small>
              <b className="rep-title">{r.brand} {r.model}</b>
              <span>{r.year} • {nf(r.mileage)} км</span>
              <div className="fin-meta">
                <div><small>VIN</small><b>{vin ? `${vin.slice(0, 11)}******` : "не указан"}</b></div>
                <div><small>Регион</small><b>{r.region}</b></div>
              </div>
            </div>
            <div className="rep-card">
              <div className="dash-head">
                <small>Смета ремонта</small>
                <button type="button" className="fin-link" onClick={onDetails}>Детали ›</button>
              </div>
              <b>{fmtRub(total)}</b>
              <div className="fin-progress"><div className="rep-bar"><i style={{ width: `${share}%` }} /></div><small>{share}%</small></div>
              <Row icon="⚙" label="Запчасти" value={parts} />
              <Row icon="🔧" label="Работы СТО" value={labor} />
              {other > 0 && <Row icon="＋" label="Диагностика и резерв" value={other} />}
            </div>
          </div>
          <div className="rep-card">
            <div className="dash-head">
              <div><small>Рыночная оценка</small><br /><b className="rep-title">Сравнение предложений</b></div>
              <div className="fin-price"><b>{fmtRub(r.after_value)}</b><small>Прогнозная цена продажи</small></div>
            </div>
            <div className="fin-chart">
              {bars.map(([label, v], i) => (
                <div key={label}>
                  <b>{fmtRub(v)}</b>
                  <i className={i === 1 ? "on" : ""} style={{ height: `${(v / max) * 160}px` }} />
                  <span>{label}</span>
                </div>
              ))}
            </div>
            <div className="fin-trend">
              <b>Прирост цены после ремонта</b>
              <span>{fmtRub(r.after_value - r.as_is_value)} при затратах {fmtRub(total)}.</span>
            </div>
          </div>
          <div className="rep-card fin-advice">
            <div className="fin-advice-main">
              <small>Финансовый совет AuInt</small>
              <b>{title}</b>
              <div className="fin-actions">
                <button type="button" className="fin-white" onClick={onProfile}>Сохранить в профиль</button>
                <button type="button" onClick={() => window.print()}>Скачать PDF</button>
              </div>
            </div>
            <div className="fin-gain">
              <small>Ожидаемая прибыль</small>
              <b>{gain > 0 ? "+" : ""}{fmtRub(gain)}</b>
              <span>к продаже как есть</span>
              <div className="fin-actions"><button type="button" onClick={onRestart}>Начать новый расчет ↻</button></div>
            </div>
          </div>
        </div>
        <aside className="fin-side">
          <div className="rep-card">
            <small>Превью отчета</small>
            <div className="fin-preview"><b>PDF</b><i /><i /><i /></div>
            <div className="fin-row"><span>Формат</span><b>A4</b></div>
          </div>
          <div className="rep-card">
            <small>Источники данных</small>
            {[["▤", "Каталог запчастей", "Демонстрационные цены деталей и материалов"], ["◎", "Расчётный движок AuInt", "Нормо-часы проекта и оценка степени повреждений"], ["↻", "Объявления", "Учебные объявления об автомобилях"]].map(([icon, name, text]) => (
              <div className="fin-source" key={name}><i className="fin-ico">{icon}</i><div><b>{name}</b><span>{text}</span></div></div>
            ))}
          </div>
          <div className="rep-card">
            <small>Быстрые действия</small>
            <div className="fin-actions fin-quick">
              <button type="button" onClick={share_}>⤴<br />Поделиться</button>
              <button type="button" onClick={() => window.print()}>⎙<br />Печать</button>
            </div>
          </div>
        </aside>
      </div>
    </section>
  );
}

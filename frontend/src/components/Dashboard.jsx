import { useState } from "react";
import { fmtRub } from "../lib/engine.js";

const STATUS = { repair: "Ремонт → продажа", sell: "Продажа как есть" };
const FILTERS = [["all", "Все"], ["repair", "Ремонт"], ["sell", "Продажа"]];

function Stat({ label, value, series }) {
  const max = Math.max(...series, 1);
  const points = (series.length > 1 ? series : [series[0] || 0, series[0] || 0])
    .map((v, i, a) => `${(i / (a.length - 1)) * 100},${36 - (v / max) * 30}`).join(" ");
  return (
    <div className="rep-card">
      <small>{label}</small>
      <b>{value}</b>
      <svg viewBox="0 0 100 40" preserveAspectRatio="none" aria-hidden="true">
        <polygon points={`0,40 ${points} 100,40`} />
        <polyline points={points} />
      </svg>
    </div>
  );
}

export default function Dashboard({ user, items, offline, onLogout, onOpenHistory, onNewCalc, onRecalc }) {
  const [filter, setFilter] = useState("all");
  const [count, setCount] = useState(3);
  const shown = items.filter((x) => filter === "all" || x.decision === filter);
  const old = [...items].reverse();
  const last = items[0];
  return (
    <section className="dash">
      <nav className="dash-nav" aria-label="Личный кабинет">
        <button type="button" className="on">Профиль</button>
        <button type="button" onClick={onOpenHistory}>История отчетов</button>
        <button type="button" onClick={onLogout}>Выйти</button>
        <div className="rep-card">
          <small>{user.email}</small>
          <span>{offline ? "Нет связи" : "История хранится в аккаунте"}</span>
        </div>
      </nav>
      <div className="dash-main">
        <header>
          <div>
            <h1>Личный кабинет</h1>
            <p>Добро пожаловать, {user.name || user.email}. Сегодня отличное время для оценки.</p>
          </div>
          <button type="button" className="btn" onClick={onNewCalc}>+ Новый расчет</button>
        </header>
        <div className="rep-grid">
          <Stat label="Всего расчетов" value={items.length} series={old.map((_, i) => i + 1)} />
          <Stat label="Последняя цена как есть" value={last ? fmtRub(last.scenario1) : "—"} series={old.map((x) => x.scenario1)} />
          <Stat label="Последний ремонт" value={last ? fmtRub(last.cost) : "—"} series={old.map((x) => x.cost)} />
        </div>
        <div className="rep-card">
          <div className="dash-head">
            <b className="rep-title">Мои расчеты</b>
            <div className="fin-actions">
              {FILTERS.map(([id, label]) => (
                <button type="button" key={id} aria-pressed={filter === id} onClick={() => setFilter(id)}>{label}</button>
              ))}
            </div>
          </div>
          {shown.length === 0 && <span>Сохранённых расчётов пока нет.</span>}
          {shown.slice(0, count).map((x) => (
            <div className="dash-row" key={x.id || x.ts}>
              <div><b>{x.brand} {x.model}</b><span>{x.year}</span></div>
              <span>{new Date(x.ts || x.created_at).toLocaleDateString("ru-RU")}</span>
              <span className={`dash-status ${x.decision}`}>{STATUS[x.decision] || "Нужна диагностика"}</span>
              <b>{fmtRub(x.cost)}</b>
              <button type="button" className="link-btn" onClick={() => onRecalc(x)}>Пересчитать</button>
            </div>
          ))}
          {shown.length > count && <button type="button" className="link-btn" onClick={() => setCount(count + 10)}>Показать еще {shown.length - count}</button>}
        </div>
      </div>
    </section>
  );
}

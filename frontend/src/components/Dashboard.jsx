import { fmtRub } from "../lib/engine.js";

const STATUS = { repair: "Ремонт → продажа", sell: "Продажа как есть" };

export default function Dashboard({ user, items, offline, onLogout, onOpenHistory, onNewCalc }) {
  return (
    <section className="dk dash">
      <header>
        <div>
          <h1>Личный кабинет</h1>
          <p>Добро пожаловать, {user.name || user.email}.</p>
        </div>
        <button type="button" className="btn" onClick={onNewCalc}>+ Новый расчет</button>
      </header>
      <div className="rep-grid">
        <div className="rep-card"><small>Сохранённых расчётов</small><b>{items.length}</b></div>
        <div className="rep-card"><small>Хранение истории</small><b>В аккаунте</b></div>
        <div className="rep-card"><small>Доступ</small><b>{offline ? "Нет связи" : "С любого устройства"}</b></div>
      </div>
      <div className="rep-card">
        <b className="rep-title">Мои расчеты</b>
        {items.length === 0 && <span>Сохранённых расчётов пока нет.</span>}
        {items.slice(0, 5).map((x) => (
          <div className="dash-row" key={x.id || x.ts}>
            <b>{x.brand} {x.model}</b>
            <span>{new Date(x.ts || x.created_at).toLocaleDateString("ru-RU")}</span>
            <span>{STATUS[x.decision] || "Нужна диагностика"}</span>
            <b>{fmtRub(x.cost)}</b>
          </div>
        ))}
        <button type="button" className="link-btn" onClick={onOpenHistory}>Открыть историю</button>
      </div>
      <button type="button" className="link-btn" onClick={onLogout}>Выйти</button>
    </section>
  );
}

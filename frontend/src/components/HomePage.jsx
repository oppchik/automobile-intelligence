import { IconDamage, IconParts, IconMarket, IconAdvisor, IconArrowRight } from "./icons.jsx";

const MODULES = [
  {
    id: "damage",
    icon: <IconDamage />,
    title: "Оценка повреждений",
    text: "Автоматическое распознавание дефектов по фото и расчет стоимости восстановления.",
    to: "calc",
  },
  {
    id: "parts",
    icon: <IconParts />,
    title: "Подбор запчастей",
    text: "Умный поиск оригинальных деталей и аналогов с актуальными ценами от поставщиков.",
    to: "parts",
  },
  {
    id: "market",
    icon: <IconMarket />,
    title: "Рыночная стоимость",
    text: "Анализ реальных цен на рынке с учетом состояния, пробега и истории обслуживания.",
    to: "calc",
  },
  {
    id: "advisor",
    icon: <IconAdvisor />,
    title: "Финансовый советник",
    text: "Прогноз расходов на содержание и рекомендации по оптимизации затрат на авто.",
    to: "calc",
  },
];

function HeroArt() {
  return (
    <div className="hero-sample">
      <small>Пример расчёта</small>
      <b>Чинить и продавать</b>
      <dl>
        <div><dt>Продать как есть</dt><dd>1 240 000 ₽</dd></div>
        <div><dt>Ремонт</dt><dd>− 96 000 ₽</dd></div>
        <div><dt>Продать после ремонта</dt><dd>1 450 000 ₽</dd></div>
      </dl>
      <p><span>Выгода от ремонта</span><strong>+ 114 000 ₽</strong></p>
    </div>
  );
}

export default function HomePage({ onNavigate }) {
  return (
    <div className="home">
      <div className="home-grid" aria-hidden="true" />
      <div className="home-glow" aria-hidden="true" />
      <section className="hero">
        <div className="hero-copy">
          <h1>Интеллектуальная оценка стоимости ремонта и владения авто</h1>
          <p className="hero-lead">
            Точный расчет сметы, поиск запчастей и финансовый советник в одном приложении. Экономьте время и деньги на каждом этапе.
          </p>
          <div className="hero-cta">
            <button type="button" className="btn btn--lg" onClick={() => onNavigate("calc")}>
              Оценить автомобиль
              <IconArrowRight />
            </button>
            <button type="button" className="btn btn--lg btn--glass" onClick={() => onNavigate("help")}>
              Как это работает
            </button>
          </div>
          <div className="hero-stats">
            <div className="stat">
              <b>10k+</b>
              <span>Проверенных автомобилей</span>
            </div>
            <div className="stat-sep" aria-hidden="true" />
            <div className="stat">
              <b>98%</b>
              <span>Точность расчетов</span>
            </div>
          </div>
        </div>
        <div className="hero-art" aria-hidden="false">
          <HeroArt />
        </div>
      </section>

      <section className="modules" aria-labelledby="modules-title">
        <div className="modules-head">
          <span className="modules-eyebrow" id="modules-title">Модули платформы</span>
          <h2>Комплексный подход к вашему авто</h2>
        </div>
        <div className="module-grid">
          {MODULES.map((m) => (
            <article key={m.id} className="module">
              <div className="module-ic">{m.icon}</div>
              <div className="module-text">
                <h3>{m.title}</h3>
                <p>{m.text}</p>
              </div>
              <button type="button" className="module-link" onClick={() => onNavigate(m.to)} aria-label={`Подробнее: ${m.title}`}>
                Подробнее
                <IconArrowRight />
              </button>
            </article>
          ))}
        </div>
      </section>
    </div>
  );
}

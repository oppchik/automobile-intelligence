import { useEffect, useMemo, useRef, useState } from "react";
import * as api from "../lib/api.js";
import { fmtRub } from "../lib/engine.js";
import { load, save } from "../lib/storage.js";
import {
  ageText, deliveryText, formatDate, freshness, geolocationMessage, groupSellers, hasCoordinates,
  pickupText, pinLabel, plural, resolveOrigin, sortGroups,
} from "../lib/sellers.js";
import { BLANK_STYLE, MAP_LOCALE, MAP_STYLES, findStyle, lineData, loadStyle } from "../lib/mapStyle.js";
import { createFlatLib } from "../lib/flatMap.js";
import { Card } from "./ui.jsx";
import { CirButton, CirCheck, CirSearch } from "./cirrus.jsx";

function FreshBadge({ age }) {
  const f = freshness(age);
  return <span className={`fresh fresh--${f.level}`}>{f.label}</span>;
}

function node(tag, text, className) {
  const el = document.createElement(tag);
  if (text) el.textContent = text;
  if (className) el.className = className;
  return el;
}

function addLine(map, data) {
  if (map.getSource("seller-line")) return;
  map.addSource("seller-line", { type: "geojson", data });
  map.addLayer({
    id: "seller-line",
    type: "line",
    source: "seller-line",
    layout: { "line-cap": "round" },
    paint: { "line-color": "#2e7def", "line-width": 3, "line-dasharray": [1, 2] },
  });
}

export default function SellerMap({ regions, region, scale, active, picked, onPick, onToast }) {
  const [city, setCity] = useState(region);
  const [data, setData] = useState(null);
  const [offers, setOffers] = useState([]);
  const [query, setQuery] = useState("");
  const [condition, setCondition] = useState("");
  const [deliveryOnly, setDeliveryOnly] = useState(false);
  const [maxAge, setMaxAge] = useState(0);
  const [sort, setSort] = useState("price");
  const [showSource, setShowSource] = useState(() => load("ai_map_show_source", true));
  const [selectedId, setSelectedId] = useState(null);
  const [position, setPosition] = useState(null);
  const [locating, setLocating] = useState(false);
  const [geoMessage, setGeoMessage] = useState("");
  const [mapState, setMapState] = useState("idle");
  const [tileFailed, setTileFailed] = useState(false);
  const [styleId, setStyleId] = useState(() => findStyle(load("ai_map_style", "liberty")).id);
  const [tilted, setTilted] = useState(false);
  const [hoverId, setHoverId] = useState(null);
  const [popupTick, setPopupTick] = useState(0);
  const [flat, setFlat] = useState(false);

  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const libRef = useRef(null);
  const meRef = useRef(null);
  const popupRef = useRef(null);
  const lineRef = useRef(lineData(null, null));
  const listRef = useRef(null);
  const markersRef = useRef(new Map());
  const fitKeyRef = useRef("");
  const centerRef = useRef(null);

  useEffect(() => setCity(region), [region]);
  useEffect(() => save("ai_map_show_source", showSource), [showSource]);
  useEffect(() => save("ai_map_style", styleId), [styleId]);

  useEffect(() => {
    let cancelled = false;
    setData(null);
    setSelectedId(null);
    Promise.all([api.fetchSellers(city), api.fetchParts(city, scale)]).then(([sellers, parts]) => {
      if (cancelled) return;
      setData(sellers);
      setOffers(parts);
    });
    return () => { cancelled = true; };
  }, [city, scale]);

  const center = data ? data.center : null;
  centerRef.current = center;
  const resolved = useMemo(
    () => (center ? resolveOrigin(center, position) : { origin: null, reason: null, distance: null }),
    [center, position],
  );
  const origin = resolved.origin;
  const hasQuery = query.trim().length > 0;

  const groups = useMemo(() => {
    if (!data) return [];
    return sortGroups(
      groupSellers({ sellers: data.sellers, offers, query, condition, deliveryOnly, maxAge, origin }),
      sort,
    );
  }, [data, offers, query, condition, deliveryOnly, maxAge, origin, sort]);

  const selected = groups.find((g) => g.seller.id === selectedId) || null;
  const pickedHere = picked && picked.id === selectedId;
  const pickedGroup = picked && data ? data.sellers.find((s) => s.id === picked.id) : null;

  useEffect(() => {
    if (!active || mapRef.current || mapState === "failed") return undefined;
    let cancelled = false;
    const attach = (lib, map) => {
      map.on("style.load", () => addLine(map, lineRef.current));
      map.on("pitchend", () => setTilted(map.getPitch() > 5));
      map.on("error", (event) => {
        if (event.sourceId && event.sourceId !== "seller-line") setTileFailed(true);
      });
      map.on("sourcedata", (event) => {
        if (event.tile && event.sourceId !== "seller-line") setTileFailed(false);
      });
      libRef.current = lib;
      mapRef.current = map;
      setMapState("ready");
    };
    const startPoint = () => (centerRef.current ? [centerRef.current.lon, centerRef.current.lat] : [60, 56]);
    const startVector = async () => {
      const [mod] = await Promise.all([import("maplibre-gl"), import("maplibre-gl/dist/maplibre-gl.css")]);
      if (cancelled || !containerRef.current) return;
      const lib = mod.default || mod;
      const map = new lib.Map({
        container: containerRef.current,
        center: startPoint(),
        zoom: 10,
        style: BLANK_STYLE,
        locale: MAP_LOCALE,
        attributionControl: { compact: true },
      });
      map.addControl(new lib.NavigationControl({ visualizePitch: true }), "top-right");
      map.addControl(new lib.FullscreenControl({ container: containerRef.current.parentElement }), "top-right");
      map.addControl(new lib.ScaleControl({ unit: "metric" }), "bottom-left");
      attach(lib, map);
    };
    const startFlat = async () => {
      const [mod] = await Promise.all([import("leaflet"), import("leaflet/dist/leaflet.css")]);
      if (cancelled || !containerRef.current) return;
      containerRef.current.replaceChildren();
      containerRef.current.className = "map-canvas";
      const lib = createFlatLib(mod.default || mod);
      setFlat(true);
      attach(lib, new lib.Map({ container: containerRef.current, center: startPoint(), zoom: 10 }));
    };
    startVector()
      .catch((error) => {
        console.warn("MapLibre:", error);
        return startFlat();
      })
      .catch(() => {
        if (!cancelled) setMapState("failed");
      });
    return () => { cancelled = true; };
  }, [active, mapState]);

  useEffect(() => () => {
    if (mapRef.current) mapRef.current.remove();
    mapRef.current = null;
  }, []);

  useEffect(() => {
    if (mapState !== "ready" || flat) return undefined;
    let cancelled = false;
    loadStyle(styleId).then(
      (style) => {
        if (cancelled || !mapRef.current) return;
        setTileFailed(false);
        mapRef.current.setStyle(style, { diff: false });
      },
      () => {
        if (cancelled || !mapRef.current) return;
        setTileFailed(true);
        mapRef.current.setStyle(BLANK_STYLE, { diff: false });
      },
    );
    return () => { cancelled = true; };
  }, [mapState, styleId, flat]);

  useEffect(() => {
    if (!active || mapState !== "ready") return undefined;
    const id = setTimeout(() => mapRef.current && mapRef.current.resize(), 60);
    return () => clearTimeout(id);
  }, [active, mapState]);

  function select(id) {
    setSelectedId(id);
    setPopupTick((n) => n + 1);
  }

  function fitAll(animate = true) {
    const map = mapRef.current;
    if (!map) return;
    const points = groups.map((g) => [g.seller.lon, g.seller.lat]);
    if (origin && points.length) points.push([origin.lon, origin.lat]);
    if (points.length > 1) {
      const bounds = points.reduce((b, p) => b.extend(p), new libRef.current.LngLatBounds(points[0], points[0]));
      map.fitBounds(bounds, { padding: 56, maxZoom: 13, animate });
    } else if (points.length === 1) map.easeTo({ center: points[0], zoom: 13, animate });
    else if (center) map.easeTo({ center: [center.lon, center.lat], zoom: 10, animate });
  }

  function toggleTilt() {
    const map = mapRef.current;
    if (!map) return;
    const next = !tilted;
    setTilted(next);
    map.easeTo(next
      ? { pitch: 55, bearing: -20, zoom: Math.max(map.getZoom(), selected ? 15.5 : 14) }
      : { pitch: 0, bearing: 0 });
  }

  useEffect(() => {
    if (mapState !== "ready") return;
    const lib = libRef.current;
    const map = mapRef.current;
    markersRef.current.forEach((m) => m.remove());
    markersRef.current.clear();
    for (const g of groups) {
      if (!hasCoordinates(g.seller)) continue;
      const on = g.seller.id === selectedId;
      const isPicked = picked && picked.id === g.seller.id;
      const el = node("button", "", `seller-pin seller-pin--${g.seller.condition}${on ? " seller-pin--on" : ""}`);
      el.type = "button";
      el.title = g.seller.seller;
      el.append(node("span", `${isPicked ? "★ " : ""}${pinLabel(g, hasQuery)}`));
      el.addEventListener("click", (event) => {
        event.stopPropagation();
        select(g.seller.id);
      });
      el.addEventListener("mouseenter", () => setHoverId(g.seller.id));
      el.addEventListener("mouseleave", () => setHoverId(null));
      const marker = new lib.Marker({ element: el, anchor: "bottom", offset: [0, -4] })
        .setLngLat([g.seller.lon, g.seller.lat])
        .addTo(map);
      el.setAttribute("aria-label", g.seller.seller);
      markersRef.current.set(g.seller.id, marker);
    }
    if (meRef.current) meRef.current.remove();
    meRef.current = null;
    const home = origin || center;
    if (home) {
      const el = node("div", "", origin ? "map-me" : "map-me map-me--center");
      el.title = origin ? "Вы здесь" : "Центр города";
      meRef.current = new lib.Marker({ element: el }).setLngLat([home.lon, home.lat]).addTo(map);
    }
    const key = `${city}|${groups.map((g) => g.seller.id).join(",")}`;
    if (fitKeyRef.current !== key) {
      fitKeyRef.current = key;
      fitAll(false);
    }
  }, [mapState, groups, selectedId, origin, hasQuery, city, center, picked]);

  useEffect(() => {
    markersRef.current.forEach((marker, id) => {
      marker.getElement().classList.toggle("seller-pin--hover", id === hoverId);
    });
  }, [hoverId, groups, selectedId, picked, mapState]);

  useEffect(() => {
    if (mapState !== "ready") return;
    const map = mapRef.current;
    lineRef.current = lineData(selected ? origin || center : null, selected ? selected.seller : null);
    const source = map.getSource("seller-line");
    if (source) source.setData(lineRef.current);
  }, [mapState, selected, origin, center]);

  useEffect(() => {
    if (mapState !== "ready" || !selected) return undefined;
    const map = mapRef.current;
    const s = selected.seller;
    const body = node("div", "", "map-popup");
    body.append(
      node("b", s.seller),
      node("span", `${s.kind} · ${selected.distance} км ${origin ? "от вас" : "от центра города"}`),
      node("span", pickupText(s)),
      node("span", deliveryText(s)),
      node("strong", `от ${fmtRub(selected.bestPrice)}`),
    );
    const button = node("button", pickedHere ? "Отменить выбор" : "Выбрать точку покупки");
    button.type = "button";
    button.addEventListener("click", () => togglePick(s));
    body.append(button);
    const popup = new libRef.current.Popup({ offset: 40, maxWidth: "260px", focusAfterOpen: false })
      .setLngLat([s.lon, s.lat])
      .setDOMContent(body)
      .addTo(map);
    popupRef.current = popup;
    return () => popup.remove();
  }, [mapState, popupTick, selected, pickedHere]);

  useEffect(() => {
    if (mapState !== "ready" || !selected) return;
    const map = mapRef.current;
    map.easeTo({
      center: [selected.seller.lon, selected.seller.lat],
      zoom: Math.max(map.getZoom(), 13),
      offset: [0, 90],
      duration: 700,
    });
    const list = listRef.current;
    const item = list && list.querySelector(".seller-item.on");
    if (item) {
      const top = item.getBoundingClientRect().top - list.getBoundingClientRect().top + list.scrollTop;
      list.scrollTo({ top: top - 8, behavior: "smooth" });
    }
  }, [mapState, selectedId, popupTick]);

  function locate() {
    if (!navigator.geolocation) {
      setGeoMessage(geolocationMessage("unsupported"));
      return;
    }
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setPosition({ lat: pos.coords.latitude, lon: pos.coords.longitude });
        setGeoMessage("");
        setLocating(false);
      },
      (error) => {
        setGeoMessage(geolocationMessage(error));
        setLocating(false);
      },
      { timeout: 10000, maximumAge: 300000 },
    );
  }

  function togglePick(seller) {
    if (picked && picked.id === seller.id) {
      onPick(null);
      onToast("Выбор точки покупки отменён");
      return;
    }
    onPick({ id: seller.id, seller: seller.seller, city: seller.city, kind: seller.kind });
    onToast("Точка покупки выбрана");
  }

  const distanceNote = origin ? "от вас" : "от центра города";

  return (
    <div className="seller-map">
      {picked && (
        <div className="picked">
          <div>
            <small>Выбранная точка покупки</small>
            <b>{picked.seller}</b>
            <span>{picked.kind}, {picked.city}</span>
            {pickedGroup && (
              <span>{pickupText(pickedGroup)} · {deliveryText(pickedGroup)}</span>
            )}
            {pickedGroup && showSource && (
              <span>{pickedGroup.source}, цены на {formatDate(pickedGroup.price_date)}</span>
            )}
          </div>
          <button type="button" className="link-btn" onClick={() => onPick(null)}>Сбросить</button>
        </div>
      )}
      <Card title="Карта продавцов запчастей">
        <div className="toolbar">
          <select value={city} onChange={(e) => setCity(e.target.value)} aria-label="Город">
            {regions.map((r) => <option key={r}>{r}</option>)}
          </select>
          <CirSearch placeholder="Деталь или OEM-код" value={query} onChange={setQuery} />
          <select value={condition} onChange={(e) => setCondition(e.target.value)} aria-label="Состояние">
            <option value="">Любое состояние</option>
            <option value="new">Новые</option>
            <option value="used">Б/у</option>
          </select>
          <select value={maxAge} onChange={(e) => setMaxAge(Number(e.target.value))} aria-label="Возраст цены">
            <option value={0}>Любая давность</option>
            <option value={3}>Не старше 3 дней</option>
            <option value={7}>Не старше 7 дней</option>
          </select>
          <select value={sort} onChange={(e) => setSort(e.target.value)} aria-label="Сортировка">
            <option value="price">Сначала дешевле</option>
            <option value="distance">Сначала ближе</option>
          </select>
        </div>
        <div className="map-opts">
          <CirCheck checked={deliveryOnly} onChange={setDeliveryOnly}>Только с доставкой</CirCheck>
          <CirCheck checked={showSource} onChange={setShowSource}>Показывать источник и дату цены</CirCheck>
          {position
            ? <button type="button" className="link-btn" onClick={() => { setPosition(null); setGeoMessage(""); }}>Не учитывать моё местоположение</button>
            : <button type="button" className="link-btn" onClick={locate} disabled={locating}>{locating ? "Определяем…" : "Рядом со мной"}</button>}
        </div>
        {geoMessage && <p className="map-msg">{geoMessage}</p>}
        {resolved.reason === "far" && (
          <p className="map-msg">Вы находитесь в {resolved.distance} км от выбранного города — расстояние считаем от центра города.</p>
        )}
        {data && data.online === false && (
          <p className="map-msg">Сервер недоступен — показаны локальные демонстрационные данные.</p>
        )}

        {flat && <p className="map-msg">Упрощённая карта: векторная не запустилась в этом браузере.</p>}

        <div className="map-grid">
          <div className="map-box">
            {mapState === "ready" && (
              <div className={"map-tools" + (flat ? " map-tools--flat" : "")}>
                {!flat && (
                  <div className="map-tools__group" role="group" aria-label="Вид карты">
                    {MAP_STYLES.map((m) => (
                      <button type="button" key={m.id} aria-pressed={styleId === m.id} onClick={() => setStyleId(m.id)}>{m.label}</button>
                    ))}
                  </div>
                )}
                <div className="map-tools__group">
                  {!flat && <button type="button" aria-pressed={tilted} onClick={toggleTilt}>3D</button>}
                  <button type="button" onClick={() => { popupRef.current?.remove(); fitAll(); }}>Все точки</button>
                </div>
              </div>
            )}
            <div ref={containerRef} className={"map-canvas" + (mapState === "failed" ? " off" : "")} />
            {mapState === "failed" && (
              <div className="map-fallback">Карту не удалось загрузить — список продавцов и условия доступны рядом.</div>
            )}
            {mapState === "ready" && tileFailed && (
              <div className="map-tilewarn">Подложка карты не загружается — точки продавцов показаны без неё.</div>
            )}
            {mapState === "idle" && <div className="map-fallback">Загружаем карту…</div>}
          </div>
          <div className="seller-list" role="list" ref={listRef}>
            {!data && <div className="empty-state">Загружаем продавцов…</div>}
            {data && groups.length === 0 && <div className="empty-state">Нет продавцов по выбранным условиям</div>}
            {groups.map((g) => {
              const s = g.seller;
              return (
                <button
                  type="button" role="listitem" key={s.id}
                  className={"seller-item" + (s.id === selectedId ? " on" : "") + (s.id === hoverId ? " hover" : "")}
                  onClick={() => select(s.id)}
                  onMouseEnter={() => setHoverId(s.id)}
                  onMouseLeave={() => setHoverId(null)}
                >
                  <span className="seller-item__top">
                    <b>{s.seller}</b>
                    <span className={"tag " + (s.condition === "new" ? "tag-new" : "tag-used")}>{s.condition === "new" ? "Новая" : "Б/у"}</span>
                    {picked && picked.id === s.id && <span className="tag">Выбрано</span>}
                  </span>
                  <small>{s.kind} · {g.distance} км {distanceNote}</small>
                  <small>{s.delivery ? "Самовывоз и доставка" : "Только самовывоз"}</small>
                  <span className="seller-item__price">
                    {hasQuery
                      ? `от ${fmtRub(g.bestPrice)}`
                      : `${g.offers.length} ${plural(g.offers.length, ["предложение", "предложения", "предложений"])}`}
                  </span>
                  {showSource && (
                    <small className="seller-item__src">
                      {s.source} · цены на {formatDate(s.price_date)} ({ageText(s.price_age_days)}) <FreshBadge age={s.price_age_days} />
                    </small>
                  )}
                </button>
              );
            })}
          </div>
        </div>
        <p className="note">Продавцы, условия, цены и даты — демонстрационные данные проекта; положение точек на карте условное.</p>
      </Card>

      {selected && (
        <Card title={selected.seller.seller} eyebrow={`${selected.seller.kind} · ${selected.seller.city}`}>
          <div className="seller-facts">
            <div>
              <span>Получение</span>
              <b>{pickupText(selected.seller)}</b>
              <b>{deliveryText(selected.seller)}</b>
            </div>
            <div>
              <span>Расстояние</span>
              <b>{selected.distance} км</b>
              <small>{distanceNote}</small>
            </div>
            {showSource && (
              <div>
                <span>Источник цены</span>
                <b>{selected.seller.source}</b>
                <small>Цены на {formatDate(selected.seller.price_date)}, {ageText(selected.seller.price_age_days)}</small>
                <FreshBadge age={selected.seller.price_age_days} />
              </div>
            )}
          </div>
          {showSource && freshness(selected.seller.price_age_days).level === "stale" && (
            <p className="map-msg">Цены могли устареть — уточните их у продавца перед покупкой.</p>
          )}
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Деталь</th><th>OEM</th><th className="num">Цена</th></tr>
              </thead>
              <tbody>
                {selected.offers.slice(0, 12).map((o) => (
                  <tr key={o.key}>
                    <td><b>{o.name}</b></td>
                    <td>{o.oem}</td>
                    <td className="num"><b>{fmtRub(o.price)}</b></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="seller-actions">
            <CirButton arrow={false} onClick={() => togglePick(selected.seller)}>
              {pickedHere ? "Отменить выбор" : "Выбрать точку покупки"}
            </CirButton>
          </div>
        </Card>
      )}
    </div>
  );
}

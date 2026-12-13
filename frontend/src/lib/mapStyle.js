export const MAP_STYLES = [
  { id: "liberty", label: "Схема", url: "https://tiles.openfreemap.org/styles/liberty" },
  { id: "positron", label: "Светлая", url: "https://tiles.openfreemap.org/styles/positron" },
  { id: "dark", label: "Тёмная", url: "https://tiles.openfreemap.org/styles/dark" },
];

export const BLANK_STYLE = {
  version: 8,
  sources: {},
  layers: [{ id: "background", type: "background", paint: { "background-color": "#eef0f3" } }],
};

export const MAP_LOCALE = {
  "NavigationControl.ZoomIn": "Приблизить",
  "NavigationControl.ZoomOut": "Отдалить",
  "NavigationControl.ResetBearing": "Повернуть на север",
  "FullscreenControl.Enter": "Во весь экран",
  "FullscreenControl.Exit": "Выйти из полноэкранного режима",
  "AttributionControl.ToggleAttribution": "Источники карты",
  "Popup.Close": "Закрыть",
  "Marker.Title": "Точка на карте",
  "ScaleControl.Meters": "м",
  "ScaleControl.Kilometers": "км",
};

export function findStyle(id) {
  return MAP_STYLES.find((s) => s.id === id) || MAP_STYLES[0];
}

export function russianLabels(style) {
  const layers = style.layers.map((layer) => {
    const field = layer.layout && layer.layout["text-field"];
    if (!field || !JSON.stringify(field).includes("name")) return layer;
    return {
      ...layer,
      layout: { ...layer.layout, "text-field": ["coalesce", ["get", "name:ru"], ["get", "name"]] },
    };
  });
  return { ...style, layers };
}

export async function loadStyle(id) {
  const response = await fetch(findStyle(id).url, { signal: AbortSignal.timeout(10000) });
  if (!response.ok) throw new Error(`style ${response.status}`);
  return russianLabels(await response.json());
}

export function lineData(from, to) {
  const features = from && to
    ? [{
      type: "Feature",
      properties: {},
      geometry: { type: "LineString", coordinates: [[from.lon, from.lat], [to.lon, to.lat]] },
    }]
    : [];
  return { type: "FeatureCollection", features };
}

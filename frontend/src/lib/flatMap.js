const TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const ATTRIBUTION = '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> contributors';

export function createFlatLib(L) {
  const toLatLng = ([lon, lat]) => [lat, lon];
  const toZoom = (zoom) => zoom + 1;

  class Map {
    constructor({ container, center, zoom }) {
      this.map = L.map(container).setView(toLatLng(center), toZoom(zoom));
      this.line = null;
      this.handlers = {};
      const tiles = L.tileLayer(TILE_URL, { maxZoom: 19, attribution: ATTRIBUTION });
      tiles.on("tileerror", () => this.handlers.error?.({ sourceId: "base" }));
      tiles.on("tileload", () => this.handlers.sourcedata?.({ sourceId: "base", tile: true }));
      tiles.addTo(this.map);
      L.control.scale({ imperial: false }).addTo(this.map);
    }

    addControl() {}

    on(name, handler) {
      this.handlers[name] = handler;
      if (name === "style.load") queueMicrotask(handler);
    }

    addSource(id, { data }) {
      this.line = L.polyline([], { color: "#2e7def", weight: 3, dashArray: "4 8" }).addTo(this.map);
      this.setData(data);
    }

    addLayer() {}

    getSource() {
      return this.line ? this : null;
    }

    setData(data) {
      const feature = data.features[0];
      this.line.setLatLngs(feature ? feature.geometry.coordinates.map(toLatLng) : []);
    }

    setStyle() {}

    getZoom() {
      return this.map.getZoom() - 1;
    }

    getPitch() {
      return 0;
    }

    easeTo({ center, zoom, offset = [0, 0], animate = true }) {
      const target = toZoom(zoom);
      const point = this.map.project(toLatLng(center), target).subtract(offset);
      this.map.setView(this.map.unproject(point, target), target, { animate });
    }

    fitBounds(bounds, { padding, maxZoom, animate }) {
      this.map.fitBounds(bounds.points.map(toLatLng), {
        padding: [padding, padding], maxZoom: toZoom(maxZoom), animate,
      });
    }

    resize() {
      this.map.invalidateSize();
    }

    remove() {
      this.map.remove();
    }
  }

  class Marker {
    constructor({ element }) {
      this.element = element;
    }

    setLngLat(point) {
      this.point = toLatLng(point);
      return this;
    }

    addTo(owner) {
      const icon = L.divIcon({ html: this.element, className: "flat-marker", iconSize: [0, 0] });
      this.layer = L.marker(this.point, { icon, keyboard: false }).addTo(owner.map);
      return this;
    }

    getElement() {
      return this.element;
    }

    remove() {
      this.layer?.remove();
    }
  }

  class Popup {
    constructor() {
      this.popup = L.popup({ offset: [0, -34], maxWidth: 260, autoPan: false });
    }

    setLngLat(point) {
      this.popup.setLatLng(toLatLng(point));
      return this;
    }

    setDOMContent(node) {
      this.popup.setContent(node);
      return this;
    }

    addTo(owner) {
      this.popup.openOn(owner.map);
      return this;
    }

    remove() {
      this.popup.remove();
    }
  }

  class LngLatBounds {
    constructor(point) {
      this.points = [point];
    }

    extend(point) {
      this.points.push(point);
      return this;
    }
  }

  return { Map, Marker, Popup, LngLatBounds };
}

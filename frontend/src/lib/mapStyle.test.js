import test from "node:test";
import assert from "node:assert/strict";
import { findStyle, lineData, russianLabels } from "./mapStyle.js";

test("unknown style id falls back to the default", () => {
  assert.equal(findStyle("nope").id, "liberty");
  assert.equal(findStyle("dark").id, "dark");
});

test("name labels become Russian and other labels stay", () => {
  const style = russianLabels({
    layers: [
      { id: "city", layout: { "text-field": ["get", "name:latin"] } },
      { id: "road", layout: { "text-field": ["to-string", ["get", "ref"]] } },
      { id: "water" },
    ],
  });
  assert.deepEqual(style.layers[0].layout["text-field"], ["coalesce", ["get", "name:ru"], ["get", "name"]]);
  assert.deepEqual(style.layers[1].layout["text-field"], ["to-string", ["get", "ref"]]);
  assert.equal(style.layers[2].layout, undefined);
});

test("line uses lon, lat order and is empty without both ends", () => {
  const line = lineData({ lat: 56, lon: 60 }, { lat: 57, lon: 61 });
  assert.deepEqual(line.features[0].geometry.coordinates, [[60, 56], [61, 57]]);
  assert.equal(lineData(null, { lat: 57, lon: 61 }).features.length, 0);
});

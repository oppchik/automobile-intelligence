import test from "node:test";
import assert from "node:assert/strict";
import { analyzeDescription, detectCategories, runCalculation } from "./engine.js";

const car = { brand: "Kia", model: "Rio", year: 2018, mileage: 85000, region: "Екатеринбург", condition: "good", damage_categories: [], photo_count: 0 };

test("words are matched as whole words and inflected forms", () => {
  assert.deepEqual(detectCategories("Разбил фару", []), ["optics"]);
  assert.deepEqual(detectCategories("Нужна регулировка геометрии колёс", []), ["suspension"]);
  assert.deepEqual(detectCategories("Установил рамку номера", []), []);
  assert.deepEqual(detectCategories("Панорамный люк заедает", []), []);
});

test("location words, negation and rear damage do not add categories", () => {
  assert.deepEqual(detectCategories("Течёт масло из-под капота", []), ["engine"]);
  assert.deepEqual(detectCategories("Поцарапал бампер на парковке", []), ["body", "paint"]);
  assert.deepEqual(analyzeDescription("Без царапин и вмятин, всё в порядке", []), { categories: [], warnings: ["no_damage_stated"] });
  assert.deepEqual(analyzeDescription("Смят задний бампер", []).categories, []);
});

test("unrecognized text gives a warning instead of an invented category", () => {
  assert.deepEqual(analyzeDescription("Заклинило коробку передач", []), { categories: [], warnings: ["unrecognized_description"] });
  assert.deepEqual(analyzeDescription("", []), { categories: ["body"], warnings: [] });
});

test("photo count alone does not change severity", () => {
  const plain = runCalculation({ ...car, damage_categories: ["body"] });
  const photos = runCalculation({ ...car, damage_categories: ["body"], photo_count: 5 });
  assert.equal(plain.severity, photos.severity);
  assert.ok(runCalculation({ ...car, damage_categories: ["body"], photo_count: 5, photo_severity: "severe" }).severity > plain.severity);
});

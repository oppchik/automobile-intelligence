import { readFileSync } from "node:fs";
import { runCalculation, buildEstimate } from "../../frontend/src/lib/engine.js";

const cases = JSON.parse(readFileSync(0, "utf8"));
const out = cases.map((c) => {
  const r = runCalculation(c);
  const e = buildEstimate(r);
  return {
    categories: r.categories,
    severity: r.severity,
    good_value: r.good_value ?? r.goodValue,
    after_value: r.after_value ?? r.afterValue,
    as_is_value: r.as_is_value ?? r.asIsValue,
    costs: r.variants.map((v) => v.cost),
    totals: e.variants.map((v) => v.amounts.total),
  };
});
process.stdout.write(JSON.stringify(out));

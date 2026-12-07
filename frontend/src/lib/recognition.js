import RULES from "./recognitionRules.js";

const compile = (pattern) => new RegExp(`(?<![a-zа-я0-9])(?:${pattern})(?![a-zа-я0-9])`);
const compileAll = (pattern) => new RegExp(`(?<![a-zа-я0-9])(?:${pattern})(?![a-zа-я0-9])`, "g");

const SPLIT = new RegExp(RULES.clause_split);
const NEGATION = RULES.negation.map(compile);
const MASKS = RULES.masks.map((m) => ({ test: compile(m.pattern), all: compileAll(m.pattern), replace: m.replace, adds: m.adds }));
const REAR = RULES.rear_markers.map(compile);
const TIRE = RULES.tire_markers.map(compile);
const CATEGORIES = Object.entries(RULES.categories).map(([key, spec]) => ({
  key,
  patterns: spec.patterns.map(compile),
  frontOnly: Boolean(spec.front_only),
  skipWithTire: Boolean(spec.skip_with_tire),
}));

const clean = (clause) => clause.replace(/[^a-zа-я0-9]+/g, " ").trim();
const any = (patterns, text) => patterns.some((p) => p.test(text));

export function analyzeText(description) {
  const text = (description || "").toLowerCase().replaceAll("ё", "е");
  const hits = new Set();
  let negated = false;
  for (const raw of text.split(SPLIT)) {
    let clause = clean(raw);
    if (!clause) continue;
    if (any(NEGATION, clause)) {
      negated = true;
      continue;
    }
    for (const mask of MASKS) {
      if (mask.test.test(clause)) {
        if (mask.adds) hits.add(mask.adds);
        clause = clean(clause.replace(mask.all, mask.replace));
      }
    }
    const rear = any(REAR, clause);
    const tire = any(TIRE, clause);
    for (const cat of CATEGORIES) {
      if ((cat.frontOnly && rear) || (cat.skipWithTire && tire)) continue;
      if (any(cat.patterns, clause)) hits.add(cat.key);
    }
  }
  return { hits, negated };
}

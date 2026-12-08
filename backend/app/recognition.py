import json
import re
from pathlib import Path

RULES = json.loads(Path(__file__).with_name("recognition_rules.json").read_text(encoding="utf-8"))
_EDGE_L, _EDGE_R = "(?<![a-zа-я0-9])(?:", ")(?![a-zа-я0-9])"


def _compile(pattern):
    return re.compile(_EDGE_L + pattern + _EDGE_R)


_SPLIT = re.compile(RULES["clause_split"])
_NEGATION = [_compile(p) for p in RULES["negation"]]
_MASKS = [(_compile(m["pattern"]), m["replace"], m.get("adds")) for m in RULES["masks"]]
_REAR = [_compile(p) for p in RULES["rear_markers"]]
_TIRE = [_compile(p) for p in RULES["tire_markers"]]
_CATEGORIES = {
    key: ([_compile(p) for p in spec["patterns"]], bool(spec.get("front_only")), bool(spec.get("skip_with_tire")))
    for key, spec in RULES["categories"].items()
}
_NON_TOKEN = re.compile(r"[^a-zа-я0-9]+")


def _clean(clause):
    return _NON_TOKEN.sub(" ", clause).strip()


def _any(patterns, text):
    return any(p.search(text) for p in patterns)


def analyze_text(description):
    text = (description or "").lower().replace("ё", "е")
    hits, negated = set(), False
    for raw in _SPLIT.split(text):
        clause = _clean(raw)
        if not clause:
            continue
        if _any(_NEGATION, clause):
            negated = True
            continue
        for pattern, replace, adds in _MASKS:
            if pattern.search(clause):
                if adds:
                    hits.add(adds)
                clause = _clean(pattern.sub(replace, clause))
        rear, tire = _any(_REAR, clause), _any(_TIRE, clause)
        for key, (patterns, front_only, skip_tire) in _CATEGORIES.items():
            if (front_only and rear) or (skip_tire and tire):
                continue
            if _any(patterns, clause):
                hits.add(key)
    return hits, negated

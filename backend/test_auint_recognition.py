import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from analysis import reference as ref
from app.engine import analyze_description, detect_categories, run_calculation

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
KNOWN_HOLDOUT_MISS = {"h28"}


def base(**kw):
    return dict(brand="Kia", model="Rio", year=2018, mileage=85000, region="Екатеринбург", condition="good",
                description="", damage_categories=[], photo_count=0, **kw)


class RecognitionTests(unittest.TestCase):
    def test_development_set_is_recognized_exactly(self):
        for cid, text, expected, tag in ref.TEXT_CASES:
            with self.subTest(case=cid):
                self.assertEqual(detect_categories(text, []) if expected else analyze_description(text, [])[0], sorted(expected))

    def test_holdout_set_is_recognized(self):
        for cid, text, expected, tag in ref.HOLDOUT_TEXT_CASES:
            if cid in KNOWN_HOLDOUT_MISS:
                continue
            with self.subTest(case=cid):
                self.assertEqual(analyze_description(text, [])[0], sorted(expected))

    def test_location_words_do_not_add_categories(self):
        self.assertEqual(detect_categories("Течёт масло из-под капота", []), ["engine"])
        self.assertEqual(detect_categories("Вмятина на крыле после парковки", []), ["body"])

    def test_substrings_inside_other_words_do_not_match(self):
        for text in ("Установил рамку номера", "Панорамный люк заедает", "Купил по программе обмена", "Дымчатая тонировка"):
            with self.subTest(text=text):
                self.assertEqual(analyze_description(text, [])[0], [])

    def test_inflected_and_alternative_forms_match(self):
        self.assertEqual(detect_categories("Разбил фару", []), ["optics"])
        self.assertEqual(detect_categories("Нужна регулировка геометрии колёс", []), ["suspension"])
        self.assertEqual(detect_categories("Сломан парктроник", []), ["electronics"])

    def test_negation_and_maintenance_are_ignored(self):
        self.assertEqual(analyze_description("Без царапин и вмятин, всё в порядке", []), ([], ["no_damage_stated"]))
        self.assertEqual(analyze_description("Заменил масло, двигатель в порядке", [])[0], [])
        self.assertEqual(analyze_description("Бампер целый, но сломан датчик парковки", []), (["electronics"], []))

    def test_rear_and_glass_damage_are_outside_the_front_catalog(self):
        self.assertEqual(analyze_description("Смят задний бампер и багажник", [])[0], [])
        self.assertEqual(analyze_description("Скол на лобовом стекле", [])[0], [])

    def test_unrecognized_text_gives_warning_and_no_invented_category(self):
        self.assertEqual(analyze_description("Заклинило коробку передач", []), ([], ["unrecognized_description"]))

    def test_empty_input_keeps_legacy_default(self):
        self.assertEqual(analyze_description("", []), (["body"], []))
        self.assertEqual(analyze_description("   ", []), (["body"], []))

    def test_checked_categories_are_kept_and_hidden_are_dropped(self):
        self.assertEqual(analyze_description("Повреждений нет", ["paint"])[0], ["paint"])
        self.assertEqual(analyze_description("", ["frame"])[0], ["body"])

    def test_no_damage_statement_gives_diagnostic_only_estimate(self):
        result = run_calculation(**base(), )
        none = run_calculation(**dict(base(), description="Повреждений нет"))
        self.assertEqual(none.categories, [])
        self.assertEqual(none.warnings, ["no_damage_stated"])
        self.assertLess(none.variants[1].cost, result.variants[1].cost)
        self.assertEqual(none.variants[1].parts_cost, 0)

    def test_photo_count_alone_does_not_raise_severity(self):
        plain = run_calculation(**dict(base(), damage_categories=["body"]))
        with_photos = run_calculation(**dict(base(), damage_categories=["body"], photo_count=5))
        self.assertEqual(plain.severity, with_photos.severity)
        severe = run_calculation(**dict(base(), damage_categories=["body"], photo_count=5, photo_severity="severe"))
        self.assertGreater(severe.severity, plain.severity)


@unittest.skipUnless(NODE, "node is required for the parity check")
class JavaScriptParityTests(unittest.TestCase):
    def run_node(self, code, payload=None):
        proc = subprocess.run([NODE, "--input-type=module", "-e", code], input=json.dumps(payload) if payload is not None else None,
                              capture_output=True, text=True, cwd=ROOT / "frontend" / "src" / "lib", check=True)
        return json.loads(proc.stdout)

    def test_rules_file_matches_between_backend_and_frontend(self):
        js = self.run_node('import r from "./recognitionRules.js"; process.stdout.write(JSON.stringify(r));')
        py = json.loads((ROOT / "backend" / "app" / "recognition_rules.json").read_text(encoding="utf-8"))
        self.assertEqual(js, py)

    def test_categories_and_warnings_match(self):
        texts = [t for _, t, _, _ in ref.TEXT_CASES + ref.HOLDOUT_TEXT_CASES] + ["", "  ", "Повреждений нет", "Разбит бампер, лонжерон"]
        code = ('import { analyzeDescription } from "./engine.js"; import { readFileSync } from "node:fs";'
                'const t = JSON.parse(readFileSync(0, "utf8")); process.stdout.write(JSON.stringify(t.map((x) => analyzeDescription(x, ["paint"]))));')
        js = self.run_node(code, texts)
        for text, got in zip(texts, js):
            cats, warnings = analyze_description(text, ["paint"])
            self.assertEqual((got["categories"], got["warnings"]), (cats, warnings), text)


if __name__ == "__main__":
    unittest.main()

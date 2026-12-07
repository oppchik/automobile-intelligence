import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent / "results" / os.getenv("AUINT_OUT", "")
DATASET = ROOT / "datasets" / "example_clean.json"
PAYLOAD = dict(brand="Kia", model="Rio", year=2018, mileage=85000, region="Екатеринбург", repair_cost=100000, severity=0.2)
HISTORY = dict(session_id="x", brand="Kia", model="Rio", year=2018, mileage=1, region="Екатеринбург", condition="good", categories=["body"],
               severity=0.1, variant_index=1, years=2, cost=1.0, scenario1=1.0, scenario2=1.0, decision="repair")
CALC = dict(brand="Kia", model="Rio", year=2018, mileage=85000, region="Екатеринбург", condition="good", damage_categories=[], photo_count=0)
DIRTY = [dict(source="s", source_id=str(i), brand="Киа", model="Rio X-Line", year=y, mileage=m, region=r, price=p)
         for i, (p, m, y, r) in enumerate([("850 000 р.", "85 тыс. км", "2018 г.", "ЕКБ"), ("0,86 млн", "85 000", 2018, "г. Екатеринбург"),
                                           ("870 000 ₽ торг", "90000км", "2018", "Ekaterinburg"), ("860к", "95,000", "2018 год", "Екатеринбург")])]


def child(case):
    sys.path.insert(0, str(ROOT))
    from fastapi.testclient import TestClient
    from app.main import app
    client = TestClient(app, raise_server_exceptions=False)
    out = {}
    if case in ("normal", "corrupted_dataset", "missing_dataset", "dirty_dataset"):
        r = client.post("/api/market-value", json=PAYLOAD)
        body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        out = dict(http=r.status_code, status=body.get("status"), count=body.get("count"), dataset_status=body.get("dataset_status"))
    elif case == "history_table_missing":
        from sqlalchemy import text
        from app.database import engine
        with engine.begin() as con:
            con.execute(text("DROP TABLE history_entries"))
        r = client.post("/api/history", json=HISTORY)
        out = dict(http=r.status_code, detail=r.json().get("detail") if r.headers.get("content-type", "").startswith("application/json") else r.text[:40])
    elif case == "no_damage_description":
        r = client.post("/api/calculate", json=dict(CALC, description="Повреждений нет"))
        out = dict(http=r.status_code, categories=r.json().get("categories"), warnings=r.json().get("warnings"))
    print(json.dumps(out, ensure_ascii=False))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    original = DATASET.read_text(encoding="utf-8")
    results = {}
    try:
        for case in ("normal", "corrupted_dataset", "missing_dataset", "dirty_dataset", "history_table_missing", "no_damage_description"):
            env = dict(os.environ, DATABASE_URL=f"sqlite:///{tempfile.mkdtemp()}/f.db")
            DATASET.write_text(original, encoding="utf-8")
            if case == "corrupted_dataset":
                content = "{broken"
            elif case == "dirty_dataset":
                content = json.dumps(DIRTY, ensure_ascii=False)
            else:
                content = None
            if content is not None:
                tmp = Path(tempfile.mkdtemp()) / "listings.json"
                tmp.write_text(content, encoding="utf-8")
                DATASET.write_text(content, encoding="utf-8")
                env["AUINT_LISTINGS"] = str(tmp)
            if case == "missing_dataset":
                DATASET.unlink()
                env["AUINT_LISTINGS"] = str(Path(tempfile.mkdtemp()) / "absent.json")
            proc = subprocess.run([sys.executable, __file__, "--case", case], capture_output=True, text=True, env=env, cwd=ROOT)
            line = [l for l in proc.stdout.splitlines() if l.startswith("{")]
            results[case] = json.loads(line[-1]) if line else dict(error=proc.stderr[-300:])
            print(case, results[case], flush=True)
    finally:
        DATASET.write_text(original, encoding="utf-8")
    (OUT / "fault_check.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    if "--case" in sys.argv:
        child(sys.argv[sys.argv.index("--case") + 1])
    else:
        main()

import asyncio
import csv
import json
import os
import random
import sqlite3
import sys
import tempfile
import time
import urllib.parse
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np
from PIL import Image

from analysis import load_test as LT
from analysis.load_test import CALC, Conn, Server, pct, summary

PROJECT = ROOT.parent
RESULTS = Path(__file__).resolve().parent / "results" / os.getenv("AUINT_OUT", "")
BUDGET_S = 180.0
REGION = LT.REGION


def big_photos(count=6, side=(4000, 3000), noise=7):
    with open(PROJECT / "ml" / "dataset" / "manifest.csv", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["split"] == "test"]
    rng = np.random.default_rng(5)
    out = []
    for r in rows[:count]:
        with Image.open(PROJECT / "ml" / "data" / "raw" / "source" / r["relpath"]) as im:
            big = im.convert("RGB").resize(side, Image.BICUBIC)
        arr = np.asarray(big, dtype=np.int16) + rng.normal(0, noise, (side[1], side[0], 3)).astype(np.int16)
        buf = BytesIO()
        Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).save(buf, "JPEG", quality=88)
        out.append((Path(r["relpath"]).name, buf.getvalue()))
    return out


def multipart(files):
    boundary = "----scenario"
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="photos"; filename="{n}"\r\nContent-Type: image/jpeg\r\n\r\n'.encode() + d + b"\r\n" for n, d in files]
    return b"".join(parts) + f"--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}"


class Run:
    def __init__(self):
        self.steps = {}
        self.errors = []
        self.totals = []
        self.cv_status = []

    def add(self, label, status, ms):
        self.steps.setdefault(label, []).append(ms)
        if status != 200:
            self.errors.append(f"{label}:{status}")


async def call(run, conn, label, method, path, body=None, **kw):
    status, payload, ms = await conn.request(method, path, body, **kw)
    run.add(label, status, ms)
    data = None
    if status == 200 and payload[:1] in (b"{", b"["):
        data = json.loads(payload)
    return status, data


async def user_scenario(run, photos_body, uid, with_photos=True):
    a, b = Conn(), Conn()
    began = time.perf_counter()
    await call(run, a, "catalog", "GET", "/api/catalog")
    if with_photos:
        body, ctype = photos_body
        status, data = await call(run, a, "photos_cv", "POST", "/api/vision/severity", body, content_type=ctype)
        run.cv_status.append(data["status"] if data else f"http_{status}")
    severity = data["severity"] if with_photos and data and data["severity"] else None
    payload = dict(CALC, photo_count=6 if with_photos else 0, photo_severity=severity)
    _, r = await call(run, a, "calculate", "POST", "/api/calculate", payload)
    if r is None:
        run.totals.append(time.perf_counter() - began)
        return
    (_, s), (_, e) = await asyncio.gather(
        call(run, a, "scenarios", "POST", "/api/scenarios", dict(calculation=r, variant_index=1, years=2)),
        call(run, b, "estimate", "POST", "/api/estimate", payload))
    cost = e["variants"][1]["amounts"]["total"] if e else r["variants"][1]["parts_cost"]
    await call(run, a, "market_value", "POST", "/api/market-value", dict(
        brand=CALC["brand"], model=CALC["model"], year=CALC["year"], mileage=CALC["mileage"], region=REGION,
        repair_cost=cost, severity=r["severity"]))
    await call(run, a, "scenarios_2", "POST", "/api/scenarios", dict(calculation=r, variant_index=1, years=2))
    await call(run, a, "advisor", "POST", "/api/financial-advice", dict(
        as_is_value=r["as_is_value"], after_repair_value=r["after_value"], repair_cost=cost, years=3, annual_costs={}, goal="cash_now", risk="normal"))
    await asyncio.gather(
        call(run, a, "parts", "GET", f"/api/parts?region={urllib.parse.quote(REGION)}&scale={r['scale']}"),
        call(run, b, "sellers", "GET", f"/api/sellers?region={urllib.parse.quote(REGION)}"))
    await call(run, a, "history_save", "POST", "/api/history", dict(
        session_id=f"s3-{uid}", brand=r["brand"], model=r["model"], year=r["year"], mileage=r["mileage"], region=r["region"],
        condition=r["condition"], categories=r["categories"], severity=r["severity"], variant_index=1, years=2, cost=cost,
        scenario1=s["scenario1"] if s else 0, scenario2=s["scenario2"] if s else 0, decision=s["decision"] if s else "inspect"))
    run.totals.append(time.perf_counter() - began)
    a.close()
    b.close()


async def wait_ready(conn):
    for _ in range(300):
        try:
            status, _, _ = await conn.request("GET", "/api/health")
            if status == 200:
                return
        except Exception:
            pass
        await asyncio.sleep(0.1)
    raise RuntimeError("server did not start")


def report(run, wall):
    return dict(users=len(run.totals), wall_s=wall, scenario_s=summary(run.totals), within_budget=all(t < BUDGET_S for t in run.totals),
                steps={k: summary(v) for k, v in run.steps.items()}, errors={e: run.errors.count(e) for e in set(run.errors)},
                cv_status={k: run.cv_status.count(k) for k in set(run.cv_status)})


async def one_run(label, users, photos_body, env=None, before=None, after_start=None, with_photos=True, cold=True):
    with tempfile.TemporaryDirectory() as workdir:
        server = Server(workdir)
        if env:
            os.environ.update(env)
        try:
            if before:
                before(Path(workdir))
            server.start()
            conn = Conn()
            await wait_ready(conn)
            if not cold:
                await asyncio.sleep(3)
            if after_start:
                after_start(Path(workdir))
            conn.close()
            run = Run()
            began = time.perf_counter()
            await asyncio.gather(*[user_scenario(run, photos_body, i, with_photos) for i in range(users)])
            out = report(run, time.perf_counter() - began)
            out.update(label=label, cold_start=cold, server_rss_mb=server.rss_mb(), server_cpu_s=server.cpu())
            print(label, users, "total p50/max", round(out["scenario_s"]["p50"], 2), round(out["scenario_s"]["max"], 2), "errors", out["errors"], out["cv_status"], flush=True)
            return out
        finally:
            server.stop()
            for k in (env or {}):
                os.environ.pop(k, None)


async def garbage_uploads():
    with tempfile.TemporaryDirectory() as workdir:
        server = Server(workdir)
        server.start()
        conn = Conn()
        await wait_ready(conn)
        cases = {}
        small = BytesIO()
        Image.new("RGB", (64, 64), (10, 10, 10)).save(small, "JPEG")
        good = small.getvalue()
        for name, files in {
            "empty_file": [("a.jpg", b"")],
            "text_as_jpeg": [("a.jpg", b"not an image at all" * 100)],
            "truncated_jpeg": [("a.jpg", good[:len(good) // 2])],
            "oversize_9mb": [("a.jpg", good + b"0" * (9 * 1024 * 1024))],
            "seven_photos": [("a.jpg", good)] * 7,
            "huge_dimensions": None,
        }.items():
            if files is None:
                buf = BytesIO()
                Image.new("L", (9000, 9000), 7).save(buf, "PNG")
                files = [("a.png", buf.getvalue())]
            body, ctype = multipart(files)
            began = time.perf_counter()
            status, payload, ms = await conn.request("POST", "/api/vision/severity", body, content_type=ctype)
            data = json.loads(payload) if payload[:1] == b"{" else {}
            cases[name] = dict(http=status, status=data.get("status"), ms=round(ms))
        conn.close()
        server.stop()
        return cases


def main():
    RESULTS.mkdir(parents=True, exist_ok=True)
    photos = big_photos()
    sizes = [len(d) for _, d in photos]
    body = multipart(photos)
    out = dict(budget_s=BUDGET_S, photo_bytes=sizes, photo_pixels="4000x3000", request_mb=len(body[0]) / 1e6)
    out["burst"] = {}
    for users in (1, 5, 10, 20):
        out["burst"][str(users)] = asyncio.run(one_run(f"burst_{users}", users, body, cold=(users == 1)))
    if "--burst-only" in sys.argv:
        (RESULTS / "scenario_3min_burst.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        return
    out["warm_single"] = asyncio.run(one_run("warm_single", 1, body, cold=False))
    out["no_photos_burst_40"] = asyncio.run(one_run("no_photos_40", 40, body, with_photos=False, cold=False))
    def corrupt(workdir):
        (workdir / "listings.json").write_text("{broken", encoding="utf-8")

    def missing(workdir):
        return None

    def dirty(workdir):
        rows = []
        for i, (price, mileage, year, region) in enumerate([("850 000 р.", "85 тыс. км", "2018 г.", "ЕКБ"), ("0,86 млн", "85 000", 2018, "г. Екатеринбург"),
                                                          ("870 000 ₽ торг", "90000км", "2018", "Ekaterinburg"), ("договорная", 1, 2018, "Екатеринбург"),
                                                          (85000, 85000, 2018, "Екатеринбург"), ("860к", "95,000", "2018 год", "Екатеринбург")]):
            rows.append(dict(source="s", source_id=str(i), brand="Киа", model="Rio X-Line", year=year, mileage=mileage, region=region, price=price))
        rows.append("garbage")
        rows.append(None)
        (workdir / "listings.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")

    for name, prep in (("corrupted_dataset", corrupt), ("missing_dataset", missing), ("dirty_dataset", dirty)):
        def before(workdir, prep=prep, name=name):
            prep(workdir)
            os.environ["AUINT_LISTINGS"] = str(workdir / ("absent.json" if name == "missing_dataset" else "listings.json"))
        out[name] = asyncio.run(one_run(name, 5, body, before=before, cold=False))

    def drop_history(workdir):
        con = sqlite3.connect(workdir / "load.db")
        con.execute("DROP TABLE history_entries")
        con.commit()
        con.close()

    out["history_table_missing"] = asyncio.run(one_run("history_table_missing", 5, body, after_start=drop_history, cold=False))
    out["garbage_uploads"] = asyncio.run(garbage_uploads())
    print("garbage", out["garbage_uploads"], flush=True)
    (RESULTS / "scenario_3min.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()

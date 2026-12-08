import asyncio
import csv
import random
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.parse
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT.parent
RESULTS = Path(__file__).resolve().parent / "results" / os.getenv("AUINT_OUT", "")
PORT = 8765
TICKS = os.sysconf("SC_CLK_TCK")
REGION = "Екатеринбург"

CALC = dict(brand="Kia", model="Rio", year=2018, mileage=85000, region=REGION, condition="good",
            description="ДТП, удар в переднюю часть, повреждены бампер, капот и фара",
            damage_categories=[], photo_count=3, photo_severity="moderate")


def pct(values, q):
    if not values:
        return None
    s = sorted(values)
    return s[min(len(s) - 1, int(len(s) * q))]


def summary(values):
    if not values:
        return dict(n=0)
    return dict(n=len(values), mean=statistics.mean(values), p50=pct(values, .5), p95=pct(values, .95),
                p99=pct(values, .99), max=max(values))


class Conn:
    def __init__(self):
        self.reader = self.writer = None

    async def open(self):
        self.reader, self.writer = await asyncio.open_connection("127.0.0.1", PORT)

    async def request(self, method, path, body=None, content_type="application/json"):
        if self.writer is None:
            await self.open()
        data = body if isinstance(body, bytes) else (json.dumps(body).encode() if body is not None else b"")
        head = f"{method} {path} HTTP/1.1\r\nHost: x\r\nContent-Length: {len(data)}\r\n"
        if data:
            head += f"Content-Type: {content_type}\r\n"
        began = time.perf_counter()
        try:
            self.writer.write(head.encode() + b"\r\n" + data)
            await self.writer.drain()
            status = int((await self.reader.readline()).split()[1])
            length, chunked = 0, False
            while True:
                line = await self.reader.readline()
                if line in (b"\r\n", b""):
                    break
                name, _, value = line.decode().partition(":")
                if name.lower() == "content-length":
                    length = int(value)
                elif name.lower() == "transfer-encoding" and "chunked" in value:
                    chunked = True
            if chunked:
                payload = b""
                while True:
                    size = int((await self.reader.readline()).strip(), 16)
                    if size == 0:
                        await self.reader.readline()
                        break
                    payload += await self.reader.readexactly(size)
                    await self.reader.readline()
            else:
                payload = await self.reader.readexactly(length)
        except Exception:
            self.writer = None
            return 0, b"", (time.perf_counter() - began) * 1000
        return status, payload, (time.perf_counter() - began) * 1000

    def close(self):
        if self.writer:
            self.writer.close()


class Server:
    def __init__(self, workdir):
        self.workdir = Path(workdir)
        self.log_path = self.workdir / "requests.jsonl"
        self.proc = None

    def start(self):
        env = dict(os.environ, DATABASE_URL=f"sqlite:///{self.workdir / 'load.db'}", AUINT_REQUEST_LOG=str(self.log_path),
                   PYTHONUNBUFFERED="1")
        self.started = time.time()
        self.out = open(self.workdir / "server.log", "w")
        self.proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
                                      "--port", str(PORT), "--log-level", "info"], cwd=ROOT, env=env,
                                     stdout=self.out, stderr=subprocess.STDOUT)

    def cpu(self):
        fields = Path(f"/proc/{self.proc.pid}/stat").read_text().rsplit(")", 1)[1].split()
        return (int(fields[11]) + int(fields[12])) / TICKS

    def rss_mb(self):
        for line in Path(f"/proc/{self.proc.pid}/status").read_text().splitlines():
            if line.startswith("VmRSS"):
                return int(line.split()[1]) / 1024
        return None

    def stop(self):
        self.proc.terminate()
        self.proc.wait(timeout=20)
        self.out.close()


def photo_bodies():
    with open(PROJECT / "ml" / "dataset" / "manifest.csv", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["split"] == "test"]
    by = defaultdict(list)
    for r in rows:
        by[r["label"]].append(r["relpath"])
    paths = [p for label in ("minor", "moderate", "severe") for p in by[label][:4]]
    files = [(Path(p).name, (PROJECT / "ml" / "data" / "raw" / "source" / p).read_bytes()) for p in paths]

    def build(count, offset=0):
        boundary = "----load"
        parts = []
        for i in range(count):
            name, data = files[(offset + i) % len(files)]
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="photos"; filename="{name}"\r\n'
                         f"Content-Type: image/jpeg\r\n\r\n".encode() + data + b"\r\n")
        return b"".join(parts) + f"--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}"
    return build


class Recorder:
    def __init__(self):
        self.steps = defaultdict(list)
        self.errors = Counter()
        self.flows = []
        self.statuses = Counter()

    def add(self, label, status, ms):
        self.steps[label].append(ms)
        if status != 200:
            self.errors[f"{label}:{status}"] += 1

    def report(self, wall):
        return dict(wall_s=wall, flows=len(self.flows), flows_per_s=len(self.flows) / wall if wall else 0,
                    flow_ms=summary(self.flows), steps={k: summary(v) for k, v in self.steps.items()},
                    errors=dict(self.errors), photo_status=dict(self.statuses))


async def step(rec, conn, label, method, path, body=None, **kw):
    status, payload, ms = await conn.request(method, path, body, **kw)
    rec.add(label, status, ms)
    return status, (json.loads(payload) if status == 200 and payload[:1] in (b"{", b"[") else None)


async def report_flow(rec, a, b, session):
    began = time.perf_counter()
    _, r = await step(rec, a, "calculate", "POST", "/api/calculate", CALC)
    if r is None:
        rec.flows.append((time.perf_counter() - began) * 1000)
        return
    (_, s), (_, e) = await asyncio.gather(
        step(rec, a, "scenarios", "POST", "/api/scenarios", dict(calculation=r, variant_index=1, years=2)),
        step(rec, b, "estimate", "POST", "/api/estimate", CALC))
    cost = e["variants"][1]["amounts"]["total"] if e else r["variants"][1]["parts_cost"]
    _, m = await step(rec, a, "market_value", "POST", "/api/market-value", dict(
        brand=CALC["brand"], model=CALC["model"], year=CALC["year"], mileage=CALC["mileage"], region=REGION,
        repair_cost=cost, severity=r["severity"]))
    await step(rec, a, "scenarios_2", "POST", "/api/scenarios", dict(calculation=r, variant_index=1, years=2))
    await step(rec, a, "advisor", "POST", "/api/financial-advice", dict(
        as_is_value=r["as_is_value"], after_repair_value=r["after_value"], repair_cost=cost, years=3,
        annual_costs={}, goal="cash_now", risk="normal"))
    (_, _), (_, _) = await asyncio.gather(
        step(rec, a, "parts", "GET", f"/api/parts?region={urllib.parse.quote(REGION)}&scale={r['scale']}"),
        step(rec, b, "sellers", "GET", f"/api/sellers?region={urllib.parse.quote(REGION)}"))
    await step(rec, a, "history_save", "POST", "/api/history", dict(
        session_id=session, brand=r["brand"], model=r["model"], year=r["year"], mileage=r["mileage"], region=r["region"],
        condition=r["condition"], categories=r["categories"], severity=r["severity"], variant_index=1, years=2,
        cost=cost, scenario1=s["scenario1"] if s else 0, scenario2=s["scenario2"] if s else 0,
        decision=s["decision"] if s else "inspect"))
    rec.flows.append((time.perf_counter() - began) * 1000)


async def report_user(rec, deadline, uid, think=0.0):
    a, b = Conn(), Conn()
    if think:
        await asyncio.sleep(random.random() * think)
    while time.perf_counter() < deadline:
        await report_flow(rec, a, b, f"load-{uid}")
        if think:
            await asyncio.sleep(think)
    a.close()
    b.close()


async def photo_user(rec, deadline, build, count, uid, think=3.0):
    conn = Conn()
    n = 0
    await asyncio.sleep(random.random() * think)
    while time.perf_counter() < deadline:
        body, ctype = build(count, uid * 3 + n)
        n += 1
        status, payload, ms = await conn.request("POST", "/api/vision/severity", body, content_type=ctype)
        rec.add("severity_upload", status, ms)
        key = json.loads(payload)["status"] if status == 200 else f"http_{status}"
        rec.statuses[key] += 1
        rec.flows.append(ms)
        await asyncio.sleep(think)
    conn.close()


async def login_user(rec, deadline, creds):
    conn = Conn()
    while time.perf_counter() < deadline:
        status, _, ms = await conn.request("POST", "/api/auth/login", creds)
        rec.add("login", status, ms)
        rec.flows.append(ms)
    conn.close()


async def run_phase(server, name, tasks_factory, duration, phases, extra=None):
    rec = Recorder()
    cpu0, c0, t0, w0 = server.cpu(), time.process_time(), time.time(), time.perf_counter()
    deadline = w0 + duration
    await asyncio.gather(*tasks_factory(rec, deadline))
    wall = time.perf_counter() - w0
    t1 = time.time()
    out = rec.report(wall)
    out.update(server_cpu_s=server.cpu() - cpu0, client_cpu_s=time.process_time() - c0, rss_mb=server.rss_mb(), **(extra or {}))
    out["server_cpu_ms_per_flow"] = out["server_cpu_s"] * 1000 / max(1, out["flows"])
    phases.append(dict(name=name, start=t0, end=t1))
    print(f"{name}: flows={out['flows']} p50={out['flow_ms'].get('p50')} p95={out['flow_ms'].get('p95')} err={out['errors']} {out['photo_status']}", flush=True)
    return out


async def sequential_endpoints(server, phases):
    conn = Conn()
    calc = (await conn.request("POST", "/api/calculate", CALC))[1]
    r = json.loads(calc)
    est = json.loads((await conn.request("POST", "/api/estimate", CALC))[1])
    cost = est["variants"][1]["amounts"]["total"]
    cases = {
        "calculate": ("POST", "/api/calculate", CALC),
        "estimate": ("POST", "/api/estimate", CALC),
        "scenarios": ("POST", "/api/scenarios", dict(calculation=r, variant_index=1, years=2)),
        "market_value": ("POST", "/api/market-value", dict(brand="Kia", model="Rio", year=2018, mileage=85000, region=REGION, repair_cost=cost, severity=r["severity"])),
        "market_value_no_data": ("POST", "/api/market-value", dict(brand="Toyota", model="Camry", year=2018, mileage=85000, region="Москва и МО", repair_cost=cost, severity=r["severity"])),
        "advisor": ("POST", "/api/financial-advice", dict(as_is_value=r["as_is_value"], after_repair_value=r["after_value"], repair_cost=cost, years=3, annual_costs={}, goal="cash_now", risk="normal")),
        "parts": ("GET", f"/api/parts?region={urllib.parse.quote(REGION)}&scale={r['scale']}", None),
        "sellers": ("GET", f"/api/sellers?region={urllib.parse.quote(REGION)}", None),
        "catalog": ("GET", "/api/catalog", None),
        "history_save": ("POST", "/api/history", dict(session_id="seq", brand="Kia", model="Rio", year=2018, mileage=85000, region=REGION, condition="good", categories=["body"], severity=0.3, variant_index=1, years=2, cost=cost, scenario1=1.0, scenario2=2.0, decision="repair")),
        "history_list": ("GET", "/api/history?session_id=seq&limit=30", None),
        "health": ("GET", "/api/health", None),
    }
    out = {}
    for name, (method, path, body) in cases.items():
        times = []
        cpu0 = server.cpu()
        t0 = time.time()
        for i in range(200):
            status, _, ms = await conn.request(method, path, body)
            times.append(ms)
        out[name] = dict(summary(times), status=status, server_cpu_ms_per_call=(server.cpu() - cpu0) * 1000 / 200)
        phases.append(dict(name=f"seq:{name}", start=t0, end=time.time()))
    conn.close()
    return out


async def register(creds):
    conn = Conn()
    await conn.request("POST", "/api/auth/register", dict(creds, name="Load"))
    conn.close()


def micro():
    sys.path.insert(0, str(ROOT))
    from app.engine import build_part_offers, build_sellers, run_calculation
    from app.financial_advisor import compare_scenarios
    from app.market_algorithms import estimate_from_listings
    from app.market_service import estimate_market, load_listings
    from app.repair_estimator import calculate_detailed_repair

    def timeit(fn, n=2000):
        began = time.perf_counter()
        for _ in range(n):
            fn()
        return (time.perf_counter() - began) / n * 1000

    kw = dict(brand="Kia", model="Rio", year=2018, mileage=85000, region=REGION, condition="good",
              description=CALC["description"], damage_categories=[], photo_count=3, photo_severity="moderate")
    calc = run_calculation(**kw)
    out = dict(
        run_calculation_ms=timeit(lambda: run_calculation(**kw)),
        calculate_detailed_repair_ms=timeit(lambda: calculate_detailed_repair(**kw)),
        build_part_offers_ms=timeit(lambda: build_part_offers(calc.scale, REGION)),
        build_sellers_ms=timeit(lambda: build_sellers(REGION)),
        compare_scenarios_ms=timeit(lambda: compare_scenarios(as_is_value=calc.as_is_value, after_repair_value=calc.after_value,
                                                              repair_cost=calc.variants[1].cost, years=3, annual_costs={},
                                                              goal="cash_now", risk="normal")),
        load_listings_shipped_ms=timeit(load_listings),
    )
    import random
    rng = random.Random(3)
    tmp = Path(tempfile.mkdtemp())
    scaling = []
    for n in (3, 1000, 10000, 50000):
        records = [dict(source="s", source_id=str(i), brand=rng.choice(["kia", "lada", "toyota", "hyundai"]),
                        model=rng.choice(["rio", "granta", "camry", "solaris"]), year=rng.randint(2012, 2024),
                        mileage=rng.randint(10000, 200000), region=rng.choice(["екатеринбург", "москва и мо", "казань"]),
                        price=rng.randint(400000, 3000000)) for i in range(n)]
        records[0].update(brand="kia", model="rio", region="екатеринбург", year=2018, mileage=85000)
        path = tmp / f"pool_{n}.json"
        path.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
        reps = max(3, 3000 // n)
        load_ms = timeit(lambda: load_listings(path), reps)
        loaded = load_listings(path)
        est_ms = timeit(lambda: estimate_market(loaded, brand="Kia", model="Rio", year=2018, mileage=85000, region=REGION,
                                                repair_cost=100000, severity=0.3), reps)
        from app.market_service import ListingStore, estimate_market as estimate_with_store
        fixed = ListingStore(path, recheck_seconds=3600)
        fixed.refresh()
        store_ms = timeit(lambda: estimate_with_store(fixed, brand="Kia", model="Rio", year=2018, mileage=85000, region=REGION,
                                                      repair_cost=100000, severity=0.3), 200)
        scaling.append(dict(listings=n, file_kb=path.stat().st_size / 1024, load_json_ms=load_ms, estimate_ms=est_ms,
                            request_ms=load_ms + est_ms, store_ms=store_ms))
    out["market_scaling"] = scaling
    return out


def analyze_log(path, phases):
    rows = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line]
    result = {}
    for phase in phases:
        sel = [r for r in rows if phase["start"] <= r["ts"] <= phase["end"] + 1]
        by = defaultdict(list)
        for r in sel:
            by[r["route"]].append(r)
        result[phase["name"]] = {
            route: dict(n=len(v), total_ms=summary([x["total_ms"] for x in v]), first_byte_ms=summary([x["first_byte_ms"] for x in v]),
                        statuses=dict(Counter(x["status"] for x in v)))
            for route, v in by.items()
        }
    return result, len(rows)


async def main_async(workdir, quick):
    server = Server(workdir)
    phases = []
    out = dict(environment=dict(cpus=os.cpu_count(), python=sys.version.split()[0], uvicorn_workers=1,
                                note="client and server share the same CPU cores"))
    out["micro"] = micro()
    build = photo_bodies()
    server.start()
    conn = Conn()
    began = time.perf_counter()
    while True:
        try:
            status, _, _ = await conn.request("GET", "/api/health")
            if status == 200:
                break
        except Exception:
            pass
        conn = Conn()
        await asyncio.sleep(0.05)
    health_s = time.time() - server.started
    body, ctype = build(1)
    s, payload, ms = await conn.request("POST", "/api/vision/severity", body, content_type=ctype)
    first_photo = json.loads(payload)
    ready_s = time.time() - server.started
    out["startup"] = dict(health_s=health_s, first_photo_latency_ms=ms, first_photo_status=first_photo["status"],
                          model_ready_s=ready_s, rss_mb_after_warm=server.rss_mb())
    conn.close()
    print("startup", out["startup"], flush=True)
    duration = 4 if quick else 12

    out["endpoints"] = await sequential_endpoints(server, phases)
    out["report_sweep"] = {}
    for users in (1, 5, 10, 20, 40, 80):
        out["report_sweep"][str(users)] = await run_phase(
            server, f"report_{users}", lambda rec, dl, n=users: [report_user(rec, dl, i) for i in range(n)], duration, phases,
            dict(users=users))
    out["report_think_sweep"] = {}
    for users in (50, 100, 200, 300):
        out["report_think_sweep"][str(users)] = await run_phase(
            server, f"report_think_{users}", lambda rec, dl, n=users: [report_user(rec, dl, i, 3.0) for i in range(n)],
            duration + 6, phases, dict(users=users, think_s=3.0))
    out["photo_sweep"] = {}
    for users in (1, 2, 3, 5, 8, 12):
        out["photo_sweep"][str(users)] = await run_phase(
            server, f"photos3_{users}", lambda rec, dl, n=users: [photo_user(rec, dl, build, 3, i) for i in range(n)], duration + 8, phases,
            dict(users=users, photos_per_upload=3, think_s=3.0))
    out["photo_size_sweep"] = {}
    for count in (1, 6):
        out["photo_size_sweep"][str(count)] = await run_phase(
            server, f"photos{count}_2", lambda rec, dl, c=count: [photo_user(rec, dl, build, c, i) for i in range(2)], duration + 8, phases,
            dict(users=2, photos_per_upload=count))
    out["mixed"] = await run_phase(
        server, "mixed_10_report_3_photo",
        lambda rec, dl: [report_user(rec, dl, i, 1.0) for i in range(10)] + [photo_user(Recorder(), dl, build, 3, 100 + i) for i in range(3)],
        duration + 8, phases, dict(report_users=10, photo_users=3, think_s=1.0))
    creds = dict(email="load@example.com", password="load-password-1")
    await register(creds)
    out["login_sweep"] = {}
    for users in (1, 5, 10):
        out["login_sweep"][str(users)] = await run_phase(
            server, f"login_{users}", lambda rec, dl, n=users: [login_user(rec, dl, creds) for _ in range(n)], duration, phases,
            dict(users=users))
    out["mixed_login"] = await run_phase(
        server, "mixed_10_report_5_login",
        lambda rec, dl: [report_user(rec, dl, i) for i in range(10)] + [login_user(Recorder(), dl, creds) for _ in range(5)],
        duration, phases, dict(report_users=10, login_users=5))
    out["rss_mb_end"] = server.rss_mb()
    server.stop()
    out["server_log"], out["log_lines"] = analyze_log(server.log_path, phases)
    out["phases"] = phases
    return out


def main():
    quick = "--quick" in sys.argv
    RESULTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as workdir:
        result = asyncio.run(main_async(workdir, quick))
        import gzip
        with open(Path(workdir) / "requests.jsonl", "rb") as src, gzip.open(RESULTS / "requests.jsonl.gz", "wb") as dst:
            dst.write(src.read())
        lines = (Path(workdir) / "server.log").read_text(encoding="utf-8").splitlines()
        (RESULTS / "server.log").write_text("\n".join(l for l in lines if '"POST /api' not in l and '"GET /api' not in l) + "\n", encoding="utf-8")
    (RESULTS / ("load_quick.json" if quick else "load.json")).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()

import asyncio
import csv
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analysis.load_test import Conn, Server, photo_bodies, pct, summary

PROJECT = ROOT.parent
RESULTS = Path(__file__).resolve().parent / "results"
V2 = PROJECT / "ml" / "models" / "severity_v2.pt"


def multipart(name, data):
    boundary = "----check"
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="photos"; filename="{name}"\r\nContent-Type: image/jpeg\r\n\r\n'.encode()
            + data + f"\r\n--{boundary}--\r\n".encode())
    return body, f"multipart/form-data; boundary={boundary}"


async def wait_ready(conn):
    for _ in range(200):
        try:
            status, payload, _ = await conn.request("GET", "/api/health")
            if status == 200:
                return json.loads(payload)
        except Exception:
            pass
        await asyncio.sleep(0.1)
    raise RuntimeError("server did not start")


async def run_server(label, photos, expected):
    with tempfile.TemporaryDirectory() as workdir:
        server = Server(workdir)
        server.start()
        conn = Conn()
        try:
            health_before = await wait_ready(conn)
            body, ctype = multipart(*photos[0][:2])
            began = time.perf_counter()
            status, payload, _ = await conn.request("POST", "/api/vision/severity", body, content_type=ctype)
            first_ms = (time.perf_counter() - began) * 1000
            health_after = json.loads((await conn.request("GET", "/api/health"))[1])
            rows, times = [], []
            for name, data, truth in photos:
                body, ctype = multipart(name, data)
                status, payload, ms = await conn.request("POST", "/api/vision/severity", body, content_type=ctype)
                r = json.loads(payload)
                times.append(ms)
                rows.append(dict(file=name, truth=truth, status=r["status"], severity=r["severity"], confidence=r["confidence"],
                                 model_version=r["model_version"], tau=r["tau"], elapsed_ms=r["elapsed_ms"]))
            agree = None
            if expected:
                agree = sum(1 for r in rows if expected.get((r["file"], r["truth"])) == r["severity"]) / len(rows)
            auto = [r for r in rows if r["status"] == "ok"]
            out = dict(label=label, health_before=health_before, health_after=health_after, first_request_ms=first_ms,
                       versions=sorted({r["model_version"] for r in rows if r["model_version"]}),
                       n=len(rows), accuracy=sum(r["severity"] == r["truth"] for r in rows) / len(rows),
                       auto_share=len(auto) / len(rows),
                       auto_accuracy=sum(r["severity"] == r["truth"] for r in auto) / len(auto) if auto else None,
                       agreement_with_offline_v2=agree, latency_ms=summary(times), tau=rows[0]["tau"],
                       statuses={s: sum(1 for r in rows if r["status"] == s) for s in {r["status"] for r in rows}})
            return out, rows
        finally:
            conn.close()
            server.stop()


def main():
    with open(PROJECT / "ml" / "dataset" / "manifest.csv", encoding="utf-8") as f:
        test = [r for r in csv.DictReader(f) if r["split"] == "test"]
    photos = [(Path(r["relpath"]).name, (PROJECT / "ml" / "data" / "raw" / "source" / r["relpath"]).read_bytes(), r["label"]) for r in test]
    expected = {}
    with open(PROJECT / "ml" / "reports" / "v2_predictions_test.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            expected[(Path(r["relpath"]).name, r["label"])] = r["v2_pred"]
    out = {}
    out["v2"], rows = asyncio.run(run_server("v2 deployed", photos, expected))
    print(json.dumps(out["v2"], ensure_ascii=False), flush=True)
    backup = V2.with_suffix(".pt.bak")
    V2.rename(backup)
    try:
        out["rollback_v1"], _ = asyncio.run(run_server("v2 file absent: rollback to v1", photos, None))
    finally:
        backup.rename(V2)
    print(json.dumps(out["rollback_v1"], ensure_ascii=False), flush=True)
    (RESULTS / "contour_check.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    with open(RESULTS / "contour_check_v2.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()

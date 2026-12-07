import json
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analysis.scenario_3min import big_photos
from app.severity import SeverityService

OUT = Path(__file__).resolve().parent / "results" / os.getenv("AUINT_OUT", "")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    photos = big_photos()
    service = SeverityService()
    service.classify([photos[0]])
    result = {}
    for count in (1, 3, 6):
        times = []
        for _ in range(5):
            began = time.perf_counter()
            out = service.classify(photos[:count])
            times.append((time.perf_counter() - began) * 1000)
        result[str(count)] = dict(median_ms=statistics.median(times), status=out["status"], severity=out["severity"], confidence=out["confidence"])
    (OUT / "cv_bench.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()

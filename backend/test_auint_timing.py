import json
import tempfile
import unittest
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.timing import TimingMiddleware
from app.main import app as main_app


def build(log_path):
    app = FastAPI()

    @app.get("/item/{item_id}")
    def item(item_id: int):
        return {"id": item_id}

    app.add_middleware(TimingMiddleware, log_path=log_path)
    return app


class TimingMiddlewareTests(unittest.TestCase):
    def test_server_timing_header_is_added(self):
        response = TestClient(build(None)).get("/item/1")
        self.assertEqual(response.status_code, 200)
        self.assertRegex(response.headers["server-timing"], r"^app;dur=\d+\.\d$")

    def test_log_line_has_route_template_and_status(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "requests.jsonl"
            client = TestClient(build(str(path)))
            client.get("/item/7")
            client.get("/item/abc")
            lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([line["status"] for line in lines], [200, 422])
        self.assertEqual(lines[0]["route"], "/item/{item_id}")
        self.assertEqual(lines[0]["path"], "/item/7")
        self.assertGreaterEqual(lines[0]["total_ms"], lines[0]["first_byte_ms"])

    def test_no_log_handle_without_path(self):
        self.assertIsNone(TimingMiddleware(None).log)

    def test_main_app_exposes_header(self):
        response = TestClient(main_app).get("/api/health")
        self.assertIn("server-timing", response.headers)


if __name__ == "__main__":
    unittest.main()

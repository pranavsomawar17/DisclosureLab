"""Test the request handler without opening a network port."""
from dataclasses import asdict
from http.client import HTTPResponse
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from lab import Handler
from model import Settings, run
from storage import Library


class MemoryRequest:
    def __init__(self, request):
        self.data = BytesIO(request)

    def makefile(self, *args):
        return self.data

    def sendall(self, data):
        self.data.write(data)


class ServiceTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "runs.sqlite3"
        self.server = SimpleNamespace(server_port=8000, library=Library(self.path))
        self.payload = dict(settings=asdict(Settings()), title="Test run", strategy=2)

    def request(self, path, method="GET", data=None, origin="http://127.0.0.1:8000", header=True):
        body = b"" if data is None else json.dumps(data).encode()
        headers = (f"{method} {path} HTTP/1.0\r\nHost: 127.0.0.1:8000\r\nOrigin: {origin}\r\n"
                   f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n")
        if header:
            headers += "X-DisclosureLab: local\r\n"
        raw = headers.encode() + b"\r\n" + body
        sock = MemoryRequest(raw)
        # Keep a separate buffer to mirror the socket's independent write side.
        output = BytesIO()
        sock.sendall = output.write
        Handler(sock, ("127.0.0.1", 0), self.server)
        response = HTTPResponse(MemoryRequest(output.getvalue()))
        response.begin()
        return response.status, response.read()

    def test_persistence_reopen_download_and_delete(self):
        status, body = self.request("/api/runs", "POST", self.payload)
        self.assertEqual(status, 201)
        self.assertEqual(json.loads(body)["id"], 1)
        self.server.library = Library(self.path)
        self.assertEqual(json.loads(self.request("/api/runs")[1])[0]["strategy"], 2)
        report = json.loads(self.request("/api/runs/1")[1])["report"]
        self.assertEqual(report, run(Settings()))
        self.assertEqual(json.loads(self.request("/api/export/json/2/1")[1]), report)
        self.assertEqual(self.request("/api/runs/1", "DELETE")[0], 200)
        self.assertEqual(self.request("/api/runs/1")[0], 404)
        self.assertEqual(json.loads(self.request("/api/runs")[1]), [])

    def test_batch_snapshot(self):
        self.payload["settings"]["trials"] = 3
        self.assertEqual(self.request("/api/runs", "POST", self.payload)[0], 201)
        report = json.loads(self.request("/api/runs/1")[1])["report"]
        self.assertEqual(report, json.loads(self.request("/api/experiment?trials=3")[1]))
        self.assertEqual(len(self.request("/api/export/metrics/1/1")[1].splitlines()), 13)
        self.assertEqual(self.request("/api/export/published/1/1")[0], 400)

    def test_settings_only(self):
        for bad in [dict(self.payload, title=" "), dict(self.payload, table=[[1]]),
                    dict(self.payload, strategy=True), dict(self.payload, settings={"seed": 1}),
                    dict(self.payload, settings=dict(self.payload["settings"], rows=False))]:
            self.assertEqual(self.request("/api/runs", "POST", bad)[0], 400)
        self.assertEqual(self.request("/api/experiment?records=1")[0], 400)
        self.assertEqual(self.request("/api/runs", "POST", self.payload, header=False)[0], 403)
        self.assertEqual(self.request("/api/runs", origin="https://example.invalid")[0], 403)
        self.assertEqual(self.server.library.list(), [])

    def test_assets(self):
        for path in ["/", "/app.js", "/style.css"]:
            self.assertEqual(self.request(path)[0], 200)
        self.assertEqual(self.request("/disclosurelab.sqlite3")[0], 404)

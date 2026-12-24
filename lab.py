"""DisclosureLab local server and command line runner."""
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import sqlite3
import sys

from exports import export
from model import (MAX_QUERY_LENGTH, MODES, SCENARIOS, STRATEGIES, Settings, batch, compare,
                   generate, run)
from storage import Library

ROOT = Path(__file__).resolve().parent
MAX_PATH_LENGTH = 64
ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css")}


def simulate(query):
    """Keep the original subtraction-only endpoint reproducible."""
    s = Settings.parse(query)
    if s.trials != 1:
        raise ValueError("Use the batch endpoint for multiple seeds.")
    table = generate(s.scenario, s.seed, s.rows, s.cols)
    return dict(table=table, results=compare(table, s.threshold, s.mode))


def experiment(settings):
    return batch(settings) if settings.trials > 1 else run(settings)


def validate_save(payload):
    if type(payload) is not dict or set(payload) != {"settings", "title", "strategy"}:
        raise ValueError("Expected a title, strategy and simulation settings.")
    params = payload["settings"]
    if type(params) is not dict or set(params) != set(Settings.__dataclass_fields__):
        raise ValueError("Only complete synthetic scenario settings are accepted.")
    title = payload["title"]
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 60 or not title.isprintable():
        raise ValueError("Use a short experiment title (1–60 characters).")
    strategy = payload["strategy"]
    if type(strategy) is not int or strategy not in range(len(STRATEGIES)):
        raise ValueError("Unknown strategy.")
    return title.strip(), strategy, Settings(**params)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self, data, mime="application/json", status=200, filename=None):
        if not isinstance(data, bytes):
            data = json.dumps(data, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; "
                         "object-src 'none'; base-uri 'none'; form-action 'self'")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(data)

    def handle_request(self):
        try:
            host = self.headers.get("Host")
            port = self.server.server_port
            if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
                return self.respond({"error": "Use the local address."}, status=403)
            if self.headers.get("Origin", "http://" + host) != "http://" + host:
                return self.respond({"error": "Local requests only."}, status=403)
            if self.command != "GET" and self.headers.get("X-DisclosureLab") != "local":
                return self.respond({"error": "Local app required."}, status=403)
            return self.route()
        except (ValueError, RecursionError) as exc:
            return self.respond({"error": str(exc)[:150]}, status=400)
        except KeyError:
            return self.respond({"error": "Saved run not found."}, status=404)
        except sqlite3.Error:
            return self.respond({"error": "Local storage unavailable. Check the database."}, status=503)

    do_GET = do_POST = do_DELETE = handle_request

    def route(self):
        # Reject oversized request targets before splitting or matching routes.
        if len(self.path) > MAX_PATH_LENGTH + 1 + MAX_QUERY_LENGTH:
            return self.respond({"error": "Request target too long."}, status=414)
        path, _, query = self.path.partition("?")
        if len(path) > MAX_PATH_LENGTH or len(query) > MAX_QUERY_LENGTH:
            return self.respond({"error": "Request target too long."}, status=414)
        library = self.server.library
        saved = re.fullmatch(r"/api/runs/([0-9]{1,18})", path)
        download = re.fullmatch(r"/api/export/(published|metrics|json)/([0-3])(?:/([0-9]{1,18}))?", path)
        accepts_settings = path in ("/simulate", "/api/experiment") or (download and not download[3])
        if query and (self.command != "GET" or not accepts_settings):
            raise ValueError("This route does not accept query parameters.")
        if self.command == "GET":
            if path in ASSETS:
                name, mime = ASSETS[path]
                return self.respond((ROOT / name).read_bytes(), mime)
            if path == "/simulate":
                return self.respond(simulate(query))
            if path == "/api/experiment":
                return self.respond(experiment(Settings.parse(query)))
            if path == "/api/runs":
                return self.respond(library.list())
            if saved:
                return self.respond(library.get(int(saved[1])))
            if download:
                fmt, index, record = download.groups()
                report = (library.get(int(record))["report"] if record
                          else experiment(Settings.parse(query)))
                suffix = "json" if fmt == "json" else "csv"
                mime = "application/json" if suffix == "json" else "text/csv"
                seed = report["settings"]["seed"]
                label = STRATEGIES[int(index)].lower().replace(" ", "-") if fmt == "published" else fmt
                return self.respond(export(report, fmt, int(index)).encode(), mime,
                                    filename=f"disclosurelab-{seed}-{label}.{suffix}")
        elif self.command == "POST" and path == "/api/runs":
            size = int(self.headers.get("Content-Length", "0"))
            if self.headers.get_content_type() != "application/json" or not 0 < size <= 2048:
                raise ValueError("Expected a small JSON settings object.")
            title, strategy, settings = validate_save(json.loads(self.rfile.read(size)))
            run_id = library.save(title, strategy, experiment(settings))
            return self.respond({"id": run_id}, status=201)
        elif self.command == "DELETE" and saved:
            library.delete(int(saved[1]))
            return self.respond({"deleted": int(saved[1])})
        return self.respond({"error": "Unknown route."}, status=404)


def server(port, database):
    library = Library(database)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    httpd.library = library
    return httpd


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command")
    serve = commands.add_parser("serve", help="Launch the loopback app")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--database", type=Path, default=ROOT / "disclosurelab.sqlite3")
    cli = argparse.ArgumentParser(add_help=False)
    cli.add_argument("--scenario", choices=SCENARIOS, default="Balanced")
    cli.add_argument("--mode", choices=MODES, default="Both")
    for key in ("seed", "threshold", "rows", "cols", "trials", "max_exposed", "min_detail", "min_totals"):
        cli.add_argument("--" + key.replace("_", "-"), type=int, default=getattr(Settings, key))
    runner = commands.add_parser("run", parents=[cli], help="Print an analysis to stdout")
    runner.add_argument("--format", choices=["json", "metrics", "published"], default="json")
    runner.add_argument("--strategy", choices=STRATEGIES, default="Primary", help="Published CSV only")
    check = commands.add_parser("check", parents=[cli], help="Test one strategy against per-table limits")
    check.add_argument("--strategy", choices=STRATEGIES, default="Complementary")
    args = parser.parse_args(sys.argv[1:] or ["serve"])
    try:
        if args.command in ("run", "check"):
            settings = Settings(**{k: getattr(args, k) for k in Settings.__dataclass_fields__})
            report = experiment(settings)
            index = STRATEGIES.index(args.strategy)
            if args.command == "check":
                result = report["checks"][index]
                print(json.dumps(dict(version=report["version"], settings=report["settings"], **result)))
                raise SystemExit({"met": 0, "missed": 1, "inconclusive": 3}[result["status"]])
            output = export(report, args.format, index)
            sys.stdout.buffer.write(output.encode())
            return
        if not 0 <= args.port <= 65535:
            raise ValueError("Invalid port.")
        with server(args.port, args.database) as httpd:
            print(f"Open http://127.0.0.1:{httpd.server_port}/", flush=True)
            httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

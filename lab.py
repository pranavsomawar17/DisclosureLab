"""Synthetic count tables and single-unknown margin checks."""
import random
from urllib.parse import parse_qs, urlsplit
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json

SCENARIOS = {"Balanced": 16, "Sparse": 7, "Dense": 50}
STRATEGIES = ["Unprotected", "Primary", "Complementary"]


def generate(scenario, seed):
    rng = random.Random(seed)
    return [[rng.randint(0, SCENARIOS[scenario]) for _ in range(6)] for _ in range(6)]


def margins(cells, mode):
    groups = []
    for kind, axis in [('Rows', 0), ('Columns', 1)]:
        if mode in ('Both', kind):
            for value in sorted({c[axis] for c in cells}):
                groups.append({c for c in cells if c[axis] == value})
    return groups


def infer(hidden, groups):
    """Propagate uniquely determined cells until no margin can resolve another."""
    remaining = hidden.copy()
    while True:
        previous = len(remaining)
        for group in groups:
            unknown = remaining & group
            if len(unknown) == 1:
                remaining -= unknown
        if len(remaining) == previous:
            return hidden - remaining


def compare(table, threshold, mode):
    counts = {(i, j): n for i, row in enumerate(table) for j, n in enumerate(row)}
    groups = margins(counts, mode)
    sensitive = {c for c, n in counts.items() if 0 < n < threshold}
    extra = sensitive.copy()
    # Revisit earlier margins when a later choice creates a new singleton.
    while True:
        for group in groups:
            if len(group & extra) == 1 and group - extra:
                extra.add(min(group - extra, key=lambda c: (counts[c], c)))
                break
        else:
            break

    results = []
    for name, hidden in zip(STRATEGIES, [set(), sensitive, extra]):
        resolved = infer(hidden, groups)
        exposed = (sensitive - hidden) | (resolved & sensitive)

        def status(c):
            if c in exposed:
                return 'inferred' if c in hidden else 'visible risk'
            if c in hidden:
                return 'primary' if c in sensitive else 'extra'
            return 'visible'

        results.append(dict(name=name, risk=len(exposed), total=len(sensitive),
                            hidden=len(hidden), inferred=len(resolved & sensitive),
                            utility=round(100 * (1 - len(hidden) / len(counts)), 1),
                            states=[[status((i, j)) for j in range(len(row))]
                                    for i, row in enumerate(table)]))
    return results


def simulate(query):
    params = parse_qs(query, strict_parsing=True, max_num_fields=4)
    if params.keys() - {'scenario', 'seed', 'threshold', 'mode'}:
        raise ValueError
    scenario = params.get('scenario', ['Balanced'])[0]
    seed = int(params.get('seed', ['42'])[0])
    threshold = int(params.get('threshold', ['5'])[0])
    mode = params.get('mode', ['Both'])[0]
    if (scenario not in SCENARIOS or mode not in ['Both', 'Rows', 'Columns', 'None']
            or not 0 <= seed <= 999999 or not 2 <= threshold <= 10):
        raise ValueError
    table = generate(scenario, seed)
    return dict(table=table, results=compare(table, threshold, mode))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == '/':
            data = Path(__file__).with_name('index.html').read_bytes()
            mime = 'text/html'
        elif url.path == '/simulate':
            try:
                data = json.dumps(simulate(url.query)).encode()
            except ValueError:
                return self.send_error(400)
            mime = 'application/json'
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header('Content-Type', mime + '; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == '__main__':
    print('Open http://127.0.0.1:8000/', flush=True)
    ThreadingHTTPServer(('127.0.0.1', 8000), Handler).serve_forever()

"""Deterministic experiments on synthetic aggregate counts only."""
from collections import deque
from dataclasses import asdict, dataclass
import random
import re
from urllib.parse import parse_qsl


VERSION = 2
# Enough for all ten settings even when each name and value is percent-encoded.
MAX_QUERY_LENGTH = 512
QUERY_CHARS = re.compile(r"(?:[A-Za-z0-9_=&]|%[0-9A-Fa-f]{2})*")
SCENARIOS = {"Balanced": 16, "Sparse": 7, "Dense": 50}
MODES = ("Both", "Rows", "Columns", "None")
STRATEGIES = ("Unprotected", "Primary", "Complementary", "Selective totals")
LIMITS = {"rows": (2, 12), "cols": (2, 12), "threshold": (2, 10),
          "seed": (0, 999999), "trials": (1, 100),
          "max_exposed": (0, 144), "min_detail": (0, 100), "min_totals": (0, 100)}


@dataclass(frozen=True)
class Settings:
    scenario: str = "Balanced"
    mode: str = "Both"
    threshold: int = 5
    seed: int = 42
    rows: int = 6
    cols: int = 6
    trials: int = 1
    max_exposed: int = 0
    min_detail: int = 60
    min_totals: int = 100

    def __post_init__(self):
        if self.scenario not in tuple(SCENARIOS) or self.mode not in MODES:
            raise ValueError("Choose a listed distribution and totals setting.")
        for name, (low, high) in LIMITS.items():
            n = getattr(self, name)
            if type(n) is not int or not low <= n <= high:
                raise ValueError(f"{name.replace('_', ' ').capitalize()} must be an integer from {low} to {high}.")
        if self.seed + self.trials > 1000000:
            raise ValueError("The last seed cannot exceed 999999.")

    @classmethod
    def parse(cls, query):
        # Bound the work before scanning, splitting or decoding user input.
        if not isinstance(query, str) or len(query) > MAX_QUERY_LENGTH:
            raise ValueError("Invalid query type or length.")
        if not QUERY_CHARS.fullmatch(query):
            raise ValueError("Invalid query characters or percent encoding.")
        pairs = parse_qsl(query, strict_parsing=True, keep_blank_values=True,
                          errors="strict", max_num_fields=len(cls.__dataclass_fields__))
        args = {}
        for key, value in pairs:
            if key not in cls.__dataclass_fields__ or key in args:
                raise ValueError("Unknown or repeated setting.")
            if key in LIMITS:
                width = len(str(LIMITS[key][1]))
                if len(value) > width or not value.isascii() or not value.isdigit():
                    raise ValueError(f"Enter a whole number for {key} using at most {width} digits.")
                args[key] = int(value)
            else:
                # __post_init__ restricts these strings to the exact scenario and mode names.
                args[key] = value
        return cls(**args)


def generate(scenario, seed, rows=6, cols=6):
    rng = random.Random(seed)
    return [[rng.randint(0, SCENARIOS[scenario]) for _ in range(cols)] for _ in range(rows)]


def margins(cells, mode):
    groups = {}
    for axis, kind in enumerate(("Rows", "Columns")):
        if mode in ("Both", kind):
            for cell in cells:
                groups.setdefault((axis, cell[axis]), set()).add(cell)
    return groups


def propagate(hidden, groups):
    """Record the order of single-unknown deductions for the inspection view."""
    steps = {}
    remaining = hidden.copy()
    while True:
        previous = len(remaining)
        for line, group in groups.items():
            unknown = remaining & group
            if len(unknown) == 1:
                cell = unknown.pop()
                remaining.remove(cell)
                steps[cell] = (len(steps) + 1, line)
        if len(remaining) == previous:
            return steps


def complement(sensitive, groups, counts):
    hidden = sensitive.copy()
    while True:
        for group in groups.values():
            if len(group & hidden) == 1 and group - hidden:
                hidden.add(min(group - hidden, key=lambda c: (counts[c], c)))
                break
        else:
            return hidden


def max_change(capacity, start, end, limit):
    """Integral max flow, capped at the largest relevant change."""
    residual = [row.copy() for row in capacity]
    flow = 0
    while flow < limit:
        prev = {start: None}
        queue = deque([start])
        while queue and end not in prev:
            u = queue.popleft()
            for v, room in enumerate(residual[u]):
                if room and v not in prev:
                    prev[v] = u
                    queue.append(v)
        if end not in prev:
            break
        change = limit - flow
        v = end
        while v != start:
            u = prev[v]
            change = min(change, residual[u][v])
            v = u
        v = end
        while v != start:
            u = prev[v]
            residual[u][v] -= change
            residual[v][u] += change
            v = u
        flow += change
    return flow


def intervals(counts, hidden, groups, targets):
    """Exact extrema given only nonnegative integer counts and released margins.

    The synthetic table is a feasible starting point. A hidden cell can increase
    on its row -> column arc or decrease (by at most its count) in reverse.
    Merge all unconstrained margins into a reservoir. A change on a target arc
    needs an equal return flow via other arcs, preserving every published total.
    """
    nodes = {line: i for i, line in enumerate(groups, 1)}
    cap = [[0] * (len(nodes) + 1) for _ in range(len(nodes) + 1)]
    # Every cell incident to a published margin is bounded by this sum.
    bound = sum(counts[c] for c in hidden)
    edges = {}
    for cell in hidden:
        i, j = cell
        u, v = nodes.get((0, i), 0), nodes.get((1, j), 0)
        edges[cell] = (u, v)
        cap[u][v] += bound
        cap[v][u] += counts[cell]
    ranges = {}
    for cell in targets:
        u, v = edges[cell]
        if u == v == 0:
            ranges[cell] = (0, None)
            continue
        n = counts[cell]
        # Other cells can share these endpoints after merging free margins.
        cap[u][v] -= bound
        cap[v][u] -= n
        low = n - max_change(cap, u, v, n)
        high = n + max_change(cap, v, u, bound - n)
        ranges[cell] = (low, high)
        cap[u][v] += bound
        cap[v][u] += n
    return ranges


def evaluate(counts, sensitive, hidden, groups):
    steps = propagate(hidden, groups)
    ranges = {c: (counts[c], counts[c]) for c in sensitive if c not in hidden or c in steps}
    ranges.update(intervals(counts, hidden, groups, sensitive - ranges.keys()))
    return steps, ranges


def release(name, table, counts, sensitive, hidden, groups, requested, audit, detailed):
    steps, ranges = audit
    fixed = {c for c, (lo, hi) in ranges.items() if lo == hi}
    tight = sum(hi is not None and 0 < hi - lo <= 2 for lo, hi in ranges.values())
    total = sum(counts.values())
    kept = total - sum(counts[c] for c in hidden)
    result = dict(name=name, risk=len(fixed), total=len(sensitive),
                  inferred=len(fixed & hidden), singletons=len(sensitive & steps.keys()),
                  narrow=tight, hidden=len(hidden), retained=len(counts) - len(hidden),
                  utility=round(100 * (len(counts) - len(hidden)) / len(counts), 1),
                  mass=round(100 * kept / total, 1) if total else None,
                  totals=len(groups), requested=len(requested))
    if not detailed:
        return result

    def status(c):
        if c in fixed:
            return "inferred" if c in hidden else "visible risk"
        if c in hidden:
            return "primary" if c in sensitive else "extra"
        return "visible"

    result["states"] = [[status((i, j)) for j in range(len(row))]
                        for i, row in enumerate(table)]
    result["published"] = [[None if (i, j) in hidden else n for j, n in enumerate(row)]
                           for i, row in enumerate(table)]
    for axis, key, length in [(0, "rowTotals", len(table)), (1, "colTotals", len(table[0]))]:
        result[key] = [sum(counts[c] for c in groups[axis, i]) if (axis, i) in groups else None
                       for i in range(length)]
    result["findings"] = []
    for c in sorted(sensitive):
        lo, hi = ranges[c]
        item = dict(row=c[0], col=c[1], low=lo, high=hi)
        if c in steps:
            order, (axis, index) = steps[c]
            item.update(step=order, axis=axis, index=index)
        result["findings"].append(item)
    return result


def analyze(table, threshold, mode, detailed=True):
    """Evaluate each strategy on the same synthetic table."""
    counts = {(i, j): n for i, row in enumerate(table) for j, n in enumerate(row)}
    groups = margins(counts, mode)
    sensitive = {c for c, n in counts.items() if 0 < n < threshold}
    extra = complement(sensitive, groups, counts)
    primary = evaluate(counts, sensitive, sensitive, groups)
    fixed = {c for c, (lo, hi) in primary[1].items() if lo == hi}

    # Removing constraints can only widen the other feasible ranges.
    withheld = {(axis, c[axis]) for c in fixed for axis in (0, 1)}
    reduced = {line: cells for line, cells in groups.items() if line not in withheld}
    masks = [(set(), groups), (sensitive, groups), (extra, groups), (sensitive, reduced)]
    results = []
    for name, (hidden, active) in zip(STRATEGIES, masks):
        audit = (primary if hidden == sensitive and active == groups
                 else evaluate(counts, sensitive, hidden, active))
        results.append(release(name, table, counts, sensitive, hidden, active, groups,
                               audit, detailed))
    return results


def compare(table, threshold, mode):
    """Original three-strategy subtraction-only baseline for /simulate."""
    results = analyze(table, threshold, mode)[:3]
    baseline = []
    for result in results:
        # Exclude the interval diagnostics from this legacy view.
        for f in result["findings"]:
            i, j = f["row"], f["col"]
            if result["states"][i][j] == "inferred" and "step" not in f:
                result["states"][i][j] = "primary"
        result["risk"] -= result["inferred"] - result["singletons"]
        result["inferred"] = result["singletons"]
        baseline.append({k: result[k] for k in
                         ("name", "risk", "total", "hidden", "inferred", "utility", "states")})
    return baseline


def assess(settings, trials):
    """Test per-table counts against limits before any percentage rounding."""
    checks = []
    cells = settings.rows * settings.cols
    for i, name in enumerate(STRATEGIES):
        failures = []
        for trial in trials:
            r = trial["results"][i]
            reasons = []
            if r["risk"] > settings.max_exposed:
                reasons.append("exposure")
            if r["retained"] * 100 < settings.min_detail * cells:
                reasons.append("detail")
            if r["totals"] * 100 < settings.min_totals * r["requested"]:
                reasons.append("totals")
            if reasons:
                failures.append(dict(seed=trial["seed"], reasons=reasons))
        status = "met" if any(t["results"][i]["total"] for t in trials) else "inconclusive"
        checks.append(dict(name=name, status="missed" if failures else status, failures=failures))
    return checks


def run(settings):
    table = generate(settings.scenario, settings.seed, settings.rows, settings.cols)
    results = analyze(table, settings.threshold, settings.mode)
    checks = assess(settings, [dict(seed=settings.seed, results=results)])
    return dict(version=VERSION, settings=asdict(settings), table=table, results=results, checks=checks)


def batch(settings):
    trials = []
    for seed in range(settings.seed, settings.seed + settings.trials):
        table = generate(settings.scenario, seed, settings.rows, settings.cols)
        results = analyze(table, settings.threshold, settings.mode, detailed=False)
        trials.append(dict(seed=seed, results=results))
    summary = []
    for series in zip(*(t["results"] for t in trials)):
        flagged = sum(r["total"] for r in series)
        exposed = sum(r["risk"] for r in series)
        retained = sum(r["retained"] for r in series)
        summary.append(dict(name=series[0]["name"], total=flagged, risk=exposed,
                            affected=sum(r["risk"] > 0 for r in series),
                            narrow=sum(r["narrow"] for r in series),
                            worst=max(r["risk"] for r in series),
                            exposure=round(100 * exposed / flagged, 1) if flagged else None,
                            utility=round(100 * retained / (settings.rows * settings.cols * len(series)), 1),
                            meanTotals=round(sum(r["totals"] for r in series) / len(series), 2)))
    return dict(version=VERSION, settings=asdict(settings), trials=trials, summary=summary,
                checks=assess(settings, trials))

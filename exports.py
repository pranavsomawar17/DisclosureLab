"""CSV for the simulated publication and machine-readable experiment results."""
import csv
import io
import json


def publication(report, strategy):
    """Export only the released view. Never fill a suppressed cell from the original."""
    result = report["results"][strategy]
    table = result["published"]
    rows = report["settings"]["mode"] in ("Rows", "Both")
    cols = report["settings"]["mode"] in ("Columns", "Both")
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["Region"] + [chr(65 + j) for j in range(len(table[0]))] +
                    (["Total"] if rows else []))
    for i, row in enumerate(table):
        writer.writerow([f"Zone {i+1}"] + row + ([result["rowTotals"][i]] if rows else []))
    if cols:
        writer.writerow(["Total"] + result["colTotals"] + ([None] if rows else []))
    return output.getvalue()


def metrics(report):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    settings = report["settings"]
    fields = ["name", "total", "risk", "inferred", "singletons", "narrow", "hidden",
              "retained", "utility", "mass", "totals", "requested"]
    writer.writerow(["version", "scenario", "mode", "threshold", "rows", "cols", "seed",
                     "strategy", "flagged", "exposed", "inferred", "singleton_inferred",
                     "narrow", "hidden", "retained", "detail_pct", "count_mass_pct",
                     "published_totals", "requested_totals"])
    trials = report.get("trials") or [dict(seed=settings["seed"], results=report["results"])]
    for trial in trials:
        for result in trial["results"]:
            writer.writerow([report["version"], settings["scenario"], settings["mode"],
                             settings["threshold"], settings["rows"], settings["cols"],
                             trial["seed"]] + [result[k] for k in fields])
    return output.getvalue()


def export(report, fmt, strategy=1):
    if fmt == "json":
        return json.dumps(report, indent=2, allow_nan=False) + "\n"
    if fmt == "metrics":
        return metrics(report)
    if fmt == "published" and "results" in report and strategy in range(len(report["results"])):
        return publication(report, strategy)
    raise ValueError("Published CSV requires one seed and a valid strategy.")

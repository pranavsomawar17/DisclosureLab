"""A local, versioned snapshot library. Open one SQLite connection per operation."""
from contextlib import closing
import json
import sqlite3


class Library:
    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(path)) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
                    title TEXT NOT NULL,
                    strategy INTEGER NOT NULL,
                    overview TEXT NOT NULL,
                    snapshot TEXT NOT NULL
                )
            """)

    def save(self, title, strategy, report):
        overview = dict(version=report["version"], settings=report["settings"])
        if "summary" in report:
            overview["summary"] = report["summary"]
        else:
            fields = ("name", "risk", "total", "narrow", "utility", "totals")
            overview["summary"] = [{k: r[k] for k in fields} for r in report["results"]]
        with closing(sqlite3.connect(self.path)) as db, db:
            cursor = db.execute(
                "INSERT INTO runs(title,strategy,overview,snapshot) VALUES(?,?,?,?)",
                (title, strategy, json.dumps(overview), json.dumps(report)))
            return cursor.lastrowid

    def list(self):
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT id,created,title,strategy,overview FROM runs ORDER BY id DESC")
            return [dict(id=i, created=created, title=title, strategy=strategy, **json.loads(overview))
                    for i, created, title, strategy, overview in rows]

    def get(self, run_id):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT title,strategy,snapshot FROM runs WHERE id=?", (run_id,)).fetchone()
        if row is None:
            raise KeyError(run_id)
        return dict(id=run_id, title=row[0], strategy=row[1], report=json.loads(row[2]))

    def delete(self, run_id):
        with closing(sqlite3.connect(self.path)) as db, db:
            if not db.execute("DELETE FROM runs WHERE id=?", (run_id,)).rowcount:
                raise KeyError(run_id)

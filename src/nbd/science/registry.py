"""Build a private, local research index from explicitly selected exports."""
import argparse
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from . import canonical_json, parse_json
from .experiments import verify


def register(db, file):
    packet = parse_json(file.read_bytes())
    checks = verify(packet)
    if not checks["input"] or not checks["output"]:
        raise ValueError("Run inputs or result differ from manifest")
    r = packet["record"]
    db.execute("CREATE TABLE IF NOT EXISTS experiments (id TEXT PRIMARY KEY, parent TEXT,"
               "model TEXT, created TEXT, input_digest TEXT, output_digest TEXT, revision TEXT,"
               "elapsed REAL, classification TEXT, same_source INTEGER)")
    db.execute("INSERT INTO experiments VALUES(?,?,?,?,?,?,?,?,?,?)",
               (r["id"], r.get("parent"), r["model"], r["created"], r["input_digest"],
                r["output_digest"], r["version"], r["elapsed_s"], r["classification"], checks["source"]))
    return r["id"]


def feedback(db, run_id, note):
    if not db.execute("SELECT 1 FROM experiments WHERE id=?", (run_id,)).fetchone():
        raise ValueError("Unknown experiment")
    db.execute("CREATE TABLE IF NOT EXISTS review (experiment TEXT, created TEXT, note TEXT)")
    db.execute("INSERT INTO review VALUES(?,?,?)", (run_id, datetime.now(timezone.utc).isoformat(), note))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("database", type=Path)
    parser.add_argument("exports", type=Path, nargs="*")
    parser.add_argument("--review", nargs=2, metavar=("ID", "NOTE"))
    args = parser.parse_args()
    with sqlite3.connect(args.database) as db:
        for file in args.exports:
            print("Registered", register(db, file))
        if args.review:
            feedback(db, *args.review)
        db.row_factory = sqlite3.Row
        for row in db.execute("SELECT * FROM experiments ORDER BY created DESC"):
            print(canonical_json(dict(row)))


if __name__ == "__main__":
    main()

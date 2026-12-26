"""Opt-in study jobs. Local SQLite queue with separate worker processes and leases."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hmac
import json
import os
from pathlib import Path
import sqlite3
import time
from uuid import uuid4


def identity(token):
    # 🔴 MANUAL: generate independent, high-entropy tokens outside git. Bind over TLS upstream.
    matches = []
    for user in json.loads(os.environ.get("NBD_STUDY_USERS", "[]")):
        secret = user["token"]
        if len(secret) >= 32 and hmac.compare_digest(secret.encode(), token.encode()):
            matches.append((user["tenant"], user["name"], user["role"]))
    if len(matches) != 1 or matches[0][2] not in {"reader","analyst","admin"}:
        raise PermissionError("Study access denied")
    return matches[0]


@contextmanager
def database(path):
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA secure_delete=ON")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS jobs(
          id TEXT PRIMARY KEY, tenant TEXT, owner TEXT, model TEXT, created REAL,
          state TEXT, request TEXT, result TEXT, error TEXT, lease REAL,
          attempts INTEGER DEFAULT 0, duration REAL, finished REAL);
        CREATE INDEX IF NOT EXISTS pending ON jobs(state,created);
        CREATE TABLE IF NOT EXISTS events(time REAL,tenant TEXT,actor TEXT,action TEXT,job TEXT);
        """)
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    finally:
        db.close()


def event(db, tenant, actor, action, job):
    db.execute("INSERT INTO events VALUES(?,?,?,?,?)", (time.time(),tenant,actor,action,job))


def request(path, actor, action, payload):
    tenant, owner, role = actor
    now = time.time()
    with database(path) as db:
        if action == "submit":
            if role == "reader":
                raise PermissionError("Analyst access required")
            model = payload.get("model")
            if model not in ("solar","safety","install","winter") or not isinstance(payload.get("params"),dict):
                raise ValueError("Expected study model and named params")
            count = db.execute("SELECT count(*) FROM jobs WHERE tenant=? AND (created>? OR state IN ('queued','running'))",
                               (tenant, now-60)).fetchone()[0]
            if count >= 20:
                raise ValueError("Tenant queue or submission limit reached")
            job = uuid4().hex
            body = json.dumps({k:payload.get(k) for k in ("model","params","parent")},allow_nan=False)
            db.execute("INSERT INTO jobs(id,tenant,owner,model,created,state,request) VALUES(?,?,?,?,?,'queued',?)",
                       (job,tenant,owner,model,now,body))
            event(db,tenant,owner,action,job)
            return {"id":job, "state":"queued"}
        if action == "metrics":
            rows = db.execute("SELECT model,state,count(*) AS jobs,avg(duration) AS mean_seconds FROM jobs "
                              "WHERE tenant=? GROUP BY model,state", (tenant,))
            return {"groups":[dict(r) for r in rows]}
        if action == "audit" and role == "admin":
            rows = db.execute("SELECT time,actor,action,job FROM events WHERE tenant=? ORDER BY time DESC LIMIT 200",(tenant,))
            return {"events":[dict(r) for r in rows]}
        job = str(payload.get("id",""))
        row = db.execute("SELECT * FROM jobs WHERE id=? AND tenant=?",(job,tenant)).fetchone()
        if not row or action not in ("cancel","status","download"):
            raise PermissionError("Job or action unavailable")
        if action == "cancel":
            if role == "reader" or (role != "admin" and owner != row["owner"]):
                raise PermissionError("Owner or admin required")
            if row["state"] != "queued":
                raise ValueError("Only queued work may be cancelled")
            db.execute("UPDATE jobs SET state='cancelled',request=NULL,finished=? WHERE id=?",(now,job))
            event(db,tenant,owner,action,job)
            return {"id":job,"state":"cancelled"}
        if action == "download":
            if row["state"] != "complete":
                raise ValueError("Result unavailable")
            event(db,tenant,owner,action,job)
            return {"packet":row["result"]}
        return {k:row[k] for k in ("id","state","created","model","attempts","error","duration")}


def work(path, execute, lease_seconds=1800):
    now = time.time()
    with database(path) as db:
        db.execute("UPDATE jobs SET state='failed',finished=?,request=NULL,error='Lease expired' "
                   "WHERE state='running' AND lease<? AND attempts>=2",(now,now))
        row = db.execute("SELECT * FROM jobs WHERE state='queued' OR (state='running' AND lease<?) "
                         "ORDER BY created LIMIT 1",(now,)).fetchone()
        if not row:
            return False
        job, attempt = row["id"], row["attempts"] + 1
        db.execute("UPDATE jobs SET state='running',attempts=?,lease=? WHERE id=?",(attempt,now+lease_seconds,job))
        event(db,row["tenant"],"worker","claim",job)
    started = time.monotonic()
    try:
        result = execute(json.loads(row["request"]))
        state, error = "complete", None
    except Exception as exc:
        state, result, error = "failed", None, type(exc).__name__
    with database(path) as db:
        changed = db.execute("UPDATE jobs SET state=?,request=NULL,result=?,error=?,duration=?,finished=? "
                             "WHERE id=? AND attempts=? AND state='running'",
                             (state,result,error,time.monotonic()-started,time.time(),job,attempt)).rowcount
        if changed:
            event(db,row["tenant"],"worker",state,job)
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--once",action="store_true")
    parser.add_argument("--expire-days",type=int)
    args = parser.parse_args()
    path = Path(os.environ["NBD_STUDY_DB"])
    os.umask(0o077)
    if args.expire_days is not None:
        if args.expire_days < 1:
            raise ValueError("Use a positive retention window")
        with database(path) as db:
            db.execute("UPDATE jobs SET result=NULL,state='expired' WHERE state='complete' AND finished<?",
                       (time.time()-86400*args.expire_days,))
        return
    from .science import canonical_json
    from .science.experiments import execute
    def run(payload):
        return canonical_json(execute(payload["model"],payload["params"],payload["parent"]))
    while True:
        active = work(path,run)
        if args.once:
            return
        if not active:
            time.sleep(1)


if __name__ == "__main__":
    main()

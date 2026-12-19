"""Append-only structured event log for the NORA control plane.

Each line is one canonical JSON event with a sequence number, UTC timestamp,
kind, actor and bounded payload. Events are diagnostic history, not evidence.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import re
import threading
from typing import Any

from ..science import canonical_json, parse_json

SCHEMA = "nbd.control.events.v1"
MAX_EVENT_BYTES = 16 * 1024
_KIND = re.compile(r"[a-z][a-z0-9_.-]{0,63}\Z")


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _actor(value: Any) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 80:
        raise ValueError("actor must be a non-empty string of at most 80 characters")
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError("actor may not contain control characters")
    return value.strip()


class EventLog:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._lock = threading.Lock()

    def _lines(self) -> list[str]:
        if not self.path.is_file():
            return []
        try:
            return [line for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]
        except OSError as exc:
            raise ValueError(f"cannot read event log: {exc}") from None

    def _last_sequence(self, lines: list[str]) -> int:
        if not lines:
            return 0
        try:
            last = parse_json(lines[-1])
            seq = last.get("seq") if isinstance(last, dict) else None
        except ValueError:
            seq = None
        if type(seq) is not int or seq < 0:
            raise ValueError("event log tail is malformed")
        return seq

    def append(self, kind: str, actor: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        if not isinstance(kind, str) or _KIND.fullmatch(kind) is None:
            raise ValueError("event kind must match [a-z][a-z0-9_.-]{0,63}")
        actor = _actor(actor)
        payload = {} if payload is None else payload
        if not isinstance(payload, dict):
            raise TypeError("event payload must be a JSON object")
        with self._lock:
            seq = self._last_sequence(self._lines()) + 1
            event = {"schema": SCHEMA, "seq": seq, "ts": _utcnow(),
                     "kind": kind, "actor": actor, "payload": payload}
            line = canonical_json(event)
            if len(line.encode("utf-8")) > MAX_EVENT_BYTES:
                raise ValueError("event exceeds the byte budget")
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("ab") as stream:
                stream.write(line.encode("utf-8") + b"\n")
        return event

    def read_all(self) -> list[dict[str, Any]]:
        with self._lock:
            lines = self._lines()
        events = []
        for line in lines:
            event = parse_json(line)
            if not isinstance(event, dict) or event.get("schema") != SCHEMA:
                raise ValueError("event log contains a malformed entry")
            events.append(event)
        return events

    def tail(self, limit: int = 50) -> list[dict[str, Any]]:
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError("limit must be an integer from 1 to 500")
        return self.read_all()[-limit:]

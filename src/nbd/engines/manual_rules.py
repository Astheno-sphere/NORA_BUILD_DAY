"""Manual to rules: turn a long operating manual into citation-bound, testable rules.

Pipeline: ingest (pages -> chunks with hash) -> extract (sentence patterns -> Rule with a
literal quote) -> gate (a rule without a verifiable page citation is refused) -> apply
(weather state -> action or explicit abstention) -> learn (measured outcomes update a
Beta posterior per rule). Company agnostic. Nothing here knows any real manual.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path

from ..config import settings

_NUM = r"(-?\d+(?:[.,]\d+)?)"
_TEMP_BETWEEN = re.compile(
    rf"(?:between|mellom)\s*{_NUM}\s*°?\s*C?\s*(?:and|og)\s*{_NUM}\s*°?\s*C", re.I)
_TEMP_BELOW = re.compile(rf"(?:below|under|colder than)\s*{_NUM}\s*°?\s*C", re.I)
_TEMP_ABOVE = re.compile(rf"(?:above|over|warmer than)\s*{_NUM}\s*°?\s*C", re.I)
_DOSE = re.compile(rf"{_NUM}\s*g\s*/\s*m(?:2|²)", re.I)
_MATERIALS = (("prewetted salt", "prewetted_salt"), ("fuktet salt", "prewetted_salt"),
              ("brine", "brine"), ("saltlake", "brine"), ("dry salt", "dry_salt"),
              ("tørrsalt", "dry_salt"), ("sand", "sand"))
_NEGATION = re.compile(r"\b(not|never|do not|ikke|aldri)\b", re.I)
_SURFACES = (("packed snow", "snow"), ("ice", "ice"), ("wet", "wet"), ("dry road", "dry"),
             ("snow", "snow"))


def _f(x: str) -> float:
    return float(x.replace(",", "."))


@dataclass
class Chunk:
    page: int
    index: int
    text: str
    sha: str


@dataclass
class Rule:
    id: str
    temp_min_c: float | None
    temp_max_c: float | None
    surface: str | None
    material: str
    dose_g_m2: float | None
    prohibit: bool
    doc: str
    page: int
    chunk_sha: str
    quote: str
    origin: str = "unverified"  # fixture label travels with every rule

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class Extraction:
    rules: list[Rule] = field(default_factory=list)
    refused: list[dict] = field(default_factory=list)
    origin: str = "unverified"
    doc: str = ""


def ingest(source: str | Path, *, doc: str | None = None) -> list[Chunk]:
    """Read a .txt (pages split by form feed) or .pdf into sentence-bearing chunks."""
    p = Path(source)
    if p.suffix.lower() == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:  # optional extra: pip install nbd[docs]
            raise RuntimeError("PDF ingest needs pypdf: pip install 'nbd[docs]'") from exc
        pages = [(pg.extract_text() or "") for pg in PdfReader(str(p)).pages]
    else:
        pages = p.read_text(encoding="utf-8").split("\f")
    out: list[Chunk] = []
    for pno, text in enumerate(pages, start=1):
        for i, para in enumerate(x.strip() for x in re.split(r"\n\s*\n", text) if x.strip()):
            out.append(Chunk(pno, i, para, hashlib.sha256(para.encode()).hexdigest()[:16]))
    return out


def _sentences(text: str) -> list[str]:
    out: list[str] = []
    for line in text.splitlines():  # headings sit on their own line; never fuse them to a sentence
        flat = re.sub(r"\s+", " ", line)
        out += [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-ZÆØÅ])", flat) if s.strip()]
    return out


def _bounds(sentence: str) -> tuple[float | None, float | None]:
    m = _TEMP_BETWEEN.search(sentence)
    if m:
        a, b = _f(m.group(1)), _f(m.group(2))
        return min(a, b), max(a, b)
    lo = hi = None
    if (b := _TEMP_BELOW.search(sentence)):
        hi = _f(b.group(1))
    if (a := _TEMP_ABOVE.search(sentence)):
        lo = _f(a.group(1))
    return lo, hi


def _facts(sent: str) -> dict:
    lo, hi = _bounds(sent)
    d = _DOSE.search(sent)
    return {"lo": lo, "hi": hi, "has_t": lo is not None or hi is not None,
            "mat": next((m for k, m in _MATERIALS if k in sent.lower()), None),
            "dose": _f(d.group(1)) if d else None,
            "surf": next((v for k, v in _SURFACES if re.search(rf"\b{k}\b", sent.lower())), None),
            "ban": bool(re.search(r"\b(?:not used|not effective|do not|never|ikke|aldri)\b", sent, re.I))}


def extract(chunks: list[Chunk], *, doc: str = "manual", origin: str = "unverified") -> Extraction:
    """Sentence patterns to rules. A temperature sentence plus its next sentence form one unit
    (condition in the first, action in the second); the quote is both sentences verbatim.
    A candidate is kept only if it passes the citation gate."""
    ex = Extraction(origin=origin, doc=doc)
    by_sha = {c.sha: c for c in chunks}
    for ch in chunks:
        sents = _sentences(ch.text)
        facts = [_facts(x) for x in sents]
        for n, (sent, f) in enumerate(zip(sents, facts)):
            if not f["has_t"]:
                continue
            nxt = facts[n + 1] if n + 1 < len(sents) and not facts[n + 1]["has_t"] else None
            units = []  # (quote, merged facts, prohibit)
            if f["mat"]:
                merged = dict(f)
                quote = sent
                if f["dose"] is None and nxt and nxt["dose"] is not None and nxt["mat"] in (None, f["mat"]) \
                        and not f["ban"]:
                    merged["dose"], merged["surf"] = nxt["dose"], nxt["surf"] or f["surf"]
                    quote = sent + " " + sents[n + 1]
                    nxt = None  # consumed
                units.append((quote, merged, f["ban"] and merged["dose"] is None))
            if nxt and nxt["mat"] and nxt["mat"] != f["mat"]:
                merged = {**nxt, "lo": f["lo"], "hi": f["hi"]}
                units.append((sent + " " + sents[n + 1], merged, False))
            for u, (quote, m, prohibit) in enumerate(units):
                rid = "R-" + hashlib.sha256(f"{doc}|{ch.page}|{ch.sha}|{n}|{u}".encode()).hexdigest()[:8]
                rule = Rule(rid, m["lo"], m["hi"], m["surf"], m["mat"], m["dose"], prohibit,
                            doc, ch.page, ch.sha, quote, origin)
                ok, why = verify(rule, by_sha)
                if ok:
                    ex.rules.append(rule)
                else:
                    ex.refused.append({"rule": rule.as_dict(), "reason": why})
    return ex


def verify(rule: Rule, by_sha: dict[str, Chunk]) -> tuple[bool, str]:
    """Citation gate. No page, no chunk hash match or a quote not found verbatim -> refused."""
    if not rule.doc or rule.page < 1 or not rule.quote:
        return False, "missing citation"
    ch = by_sha.get(rule.chunk_sha)
    if ch is None or ch.page != rule.page:
        return False, "chunk hash does not match cited page"
    if re.sub(r"\s+", " ", rule.quote) not in re.sub(r"\s+", " ", ch.text):
        return False, "quote not found verbatim on cited page"
    return True, "ok"


# ------------------------------------------------------------------ outcomes (recursive learning)
def _ledger() -> Path:
    p = settings().cache_dir / "manual" / "outcomes.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def record_outcome(rule_id: str, success: bool, note: str = "") -> None:
    """Append one measured field outcome for a rule. Success means the rule's action kept the road safe
    at no more material than needed; the caller defines that, this stores it."""
    with _ledger().open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"rule_id": rule_id, "success": bool(success), "note": note}) + "\n")


def posterior(rule_id: str) -> tuple[float, int]:
    """Beta(1,1) posterior mean and number of observations for a rule."""
    s = f = 0
    p = _ledger()
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if r["rule_id"] == rule_id:
                s += r["success"]
                f += not r["success"]
    return (1 + s) / (2 + s + f), s + f


# ------------------------------------------------------------------ apply
def _matches(r: Rule, temp_c: float, surface: str | None) -> bool:
    if r.temp_min_c is not None and temp_c <= r.temp_min_c and r.temp_max_c is None:
        return False
    if r.temp_max_c is not None and temp_c >= r.temp_max_c and r.temp_min_c is None:
        return False
    if r.temp_min_c is not None and r.temp_max_c is not None and not (r.temp_min_c <= temp_c <= r.temp_max_c):
        return False
    return r.surface is None or surface is None or r.surface == surface


def apply(rules: list[Rule], temp_c: float, surface: str | None = None) -> dict:
    """Return the cited action for a weather state, or abstain when nothing matches or rules conflict."""
    hits = [r for r in rules if _matches(r, temp_c, surface)]
    if not hits:
        return {"decision": "abstain", "reason": "no cited rule covers this state", "citations": []}
    bans = [r for r in hits if r.prohibit]
    acts = [r for r in hits if not r.prohibit]
    prohibited = {r.material for r in bans}
    acts = [r for r in acts if r.material not in prohibited]
    if not acts:
        return {"decision": "abstain", "reason": "only prohibitions matched; use the cited alternative",
                "citations": [_cite(r) for r in bans]}
    ranked = sorted(acts, key=lambda r: posterior(r.id)[0], reverse=True)
    best = ranked[0]
    clash = [r for r in ranked[1:] if (r.material, r.dose_g_m2) != (best.material, best.dose_g_m2)]
    out = {"decision": "act", "material": best.material, "dose_g_m2": best.dose_g_m2,
           "rule_id": best.id, "confidence": round(posterior(best.id)[0], 3),
           "observations": posterior(best.id)[1], "origin": best.origin,
           "citations": [_cite(best)]}
    if clash:
        out["conflicts"] = [_cite(r) | {"material": r.material, "dose_g_m2": r.dose_g_m2} for r in clash]
        out["note"] = "multiple cited rules differ; highest measured posterior chosen, review the conflicts"
    return out


def _cite(r: Rule) -> dict:
    return {"rule_id": r.id, "doc": r.doc, "page": r.page, "chunk_sha": r.chunk_sha, "quote": r.quote}


FIXTURE = Path(__file__).resolve().parent.parent / "data" / "manual_fixture_synthetic.txt"


def extract_path(path: str = "", origin: str = "unverified") -> dict:
    """Extract from a file; empty path uses the SYNTHETIC fixture, labelled as such."""
    src = Path(path) if path else FIXTURE
    ex = extract(ingest(src), doc=src.name, origin="synthetic fixture" if not path else origin)
    return {"origin": ex.origin, "doc": ex.doc, "rules": [r.as_dict() for r in ex.rules],
            "refused": ex.refused, "claim_scope": "extraction only; not operational guidance"}


def apply_path(temp_c: float, surface: str = "", path: str = "") -> dict:
    r = extract_path(path)
    return apply([Rule(**x) for x in r["rules"]], temp_c, surface or None) | {"origin": r["origin"]}

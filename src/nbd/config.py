"""Runtime settings, read from environment (and .env if present)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _load_dotenv(path: Path = Path(".env")) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


_load_dotenv()


@dataclass(frozen=True)
class Settings:
    offline: bool = os.getenv("NBD_OFFLINE", "0") == "1"
    cache_dir: Path = Path(os.getenv("NBD_CACHE_DIR", ".cache"))
    frost_client_id: str = os.getenv("FROST_CLIENT_ID", "").strip()
    frost_client_secret: str = os.getenv("FROST_CLIENT_SECRET", "").strip()
    price_area: str = os.getenv("NBD_PRICE_AREA", "NO1")
    http_timeout: float = float(os.getenv("NBD_HTTP_TIMEOUT", "10"))
    out_dir: Path = Path(os.getenv("NBD_OUT_DIR", "out"))


def settings() -> Settings:
    # Re-read each call so tests and CLI flags can flip NBD_OFFLINE at runtime.
    return Settings(
        offline=os.getenv("NBD_OFFLINE", "0") == "1",
        cache_dir=Path(os.getenv("NBD_CACHE_DIR", ".cache")),
        frost_client_id=os.getenv("FROST_CLIENT_ID", "").strip(),
        frost_client_secret=os.getenv("FROST_CLIENT_SECRET", "").strip(),
        price_area=os.getenv("NBD_PRICE_AREA", "NO1"),
        http_timeout=float(os.getenv("NBD_HTTP_TIMEOUT", "10")),
        out_dir=Path(os.getenv("NBD_OUT_DIR", "out")),
    )

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _load_dotenv(env_path: Path) -> None:
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


BASE_DIR = Path(__file__).resolve().parent.parent
_load_dotenv(BASE_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    host: str = os.getenv("HOST", "127.0.0.1")
    port: int = int(os.getenv("PORT", "8000"))
    db_path: Path = BASE_DIR / os.getenv("DB_PATH", "data/supermarket.db")
    city: str = os.getenv("CITY", "Київ")
    silpo_branch_id: str = os.getenv(
        "SILPO_BRANCH_ID", "00000000-0000-0000-0000-000000000000"
    )
    eko_store_id: str = os.getenv("EKO_STORE_ID", "")
    request_delay_sec: float = float(os.getenv("REQUEST_DELAY_SEC", "0.4"))
    max_pages_per_store: int = int(os.getenv("MAX_PAGES_PER_STORE", "8"))


settings = Settings()

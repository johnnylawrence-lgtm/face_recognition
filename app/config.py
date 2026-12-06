"""Application configuration loaded from environment variables."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from .matching_config import MATCH_THRESHOLD

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

logger = logging.getLogger(__name__)


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _env_int(name: str, default: int) -> int:
    raw = _env(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        logger.warning("Invalid integer for %s=%r, using %s", name, raw, default)
        return default


def _env_float(name: str, default: float) -> float:
    raw = _env(name)
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        logger.warning("Invalid number for %s=%r, using %s", name, raw, default)
        return default


@dataclass(frozen=True)
class Settings:
    base_dir: Path
    models_dir: Path
    static_dir: Path
    supabase_url: str
    supabase_service_role_key: str
    supabase_bucket: str
    supabase_reference_bucket: str
    signed_url_expires_seconds: int
    match_threshold: float
    detect_threshold: float
    max_upload_mb: int

    @property
    def supabase_configured(self) -> bool:
        return bool(
            self.supabase_url
            and self.supabase_service_role_key
            and self.supabase_bucket
        )

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


def get_settings() -> Settings:
    expires = max(60, min(_env_int("SUPABASE_SIGNED_URL_EXPIRES", 600), 3600))
    threshold = max(
        0.1,
        min(_env_float("FACE_MATCH_THRESHOLD", MATCH_THRESHOLD), 0.99),
    )
    detect_threshold = max(0.3, min(_env_float("FACE_DETECT_THRESHOLD", 0.80), 0.99))
    max_upload_mb = max(1, min(_env_int("MAX_UPLOAD_MB", 10), 50))

    return Settings(
        base_dir=BASE_DIR,
        models_dir=BASE_DIR / "models",
        static_dir=BASE_DIR / "static",
        supabase_url=_env("SUPABASE_URL").rstrip("/"),
        # SUPABASE_KEY is accepted as a convenient alias.
        supabase_service_role_key=(
            _env("SUPABASE_SERVICE_ROLE_KEY") or _env("SUPABASE_KEY")
        ),
        # Captured images are uploaded here for verification.
        supabase_bucket=_env("SUPABASE_BUCKET", "face-checks") or "face-checks",
        # Reference faces are read from this bucket at startup.
        supabase_reference_bucket=(
            _env("SUPABASE_REFERENCE_BUCKET", "face-images") or "face-images"
        ),
        signed_url_expires_seconds=expires,
        match_threshold=threshold,
        detect_threshold=detect_threshold,
        max_upload_mb=max_upload_mb,
    )

"""Centralized configuration and hard guardrails for SheetSnap."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    project_id: str = os.environ.get("GOOGLE_CLOUD_PROJECT", "selfprofit-563487")
    gemini_model: str = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
    max_file_bytes: int = 5 * 1024 * 1024  # 5 MB hard limit
    rate_limit_per_min: int = 12
    free_daily_limit: int = 5
    free_max_batch: int = 1
    pro_monthly_limit: int = 500
    pro_max_batch: int = 5
    gumroad_product_id: str = os.environ.get("GUMROAD_PRODUCT_ID", "")
    gumroad_pro_url: str = os.environ.get("GUMROAD_PRO_URL", "")
    gumroad_free_url: str = os.environ.get("GUMROAD_FREE_URL", "")
    horse_b_url: str = os.environ.get("HORSE_B_URL", "")
    pro_license_secret: str = os.environ.get("PRO_LICENSE_SECRET", "")
    public_base_url: str = os.environ.get("PUBLIC_BASE_URL", "auto")
    license_cache_ttl_sec: int = 900  # 15 minutes
    use_firestore: bool = os.environ.get("USE_FIRESTORE", "true").lower() == "true"


def load_settings() -> Settings:
    """Reload settings dynamically from environment variables."""
    return Settings(
        project_id=os.environ.get("GOOGLE_CLOUD_PROJECT", "selfprofit-563487"),
        gemini_model=os.environ.get("GEMINI_MODEL", "gemini-3.8-flash"),
        gumroad_product_id=os.environ.get("GUMROAD_PRODUCT_ID", ""),
        gumroad_pro_url=os.environ.get("GUMROAD_PRO_URL", ""),
        gumroad_free_url=os.environ.get("GUMROAD_FREE_URL", ""),
        horse_b_url=os.environ.get("HORSE_B_URL", ""),
        pro_license_secret=os.environ.get("PRO_LICENSE_SECRET", ""),
        public_base_url=os.environ.get("PUBLIC_BASE_URL", "auto"),
        use_firestore=os.environ.get("USE_FIRESTORE", "true").lower() == "true",
    )

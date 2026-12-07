"""Dual-channel Pro license verification (Gumroad API + HMAC-signed SSPRO keys)."""

import hashlib
import hmac
import json
import secrets
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from app.store import StateStore, hash_identifier


@dataclass(frozen=True)
class LicenseResult:
    valid: bool
    tier: str  # "free" or "pro"
    channel: str  # "none", "local_hmac", "gumroad"
    plan: str = "free"
    expires_at: Optional[str] = None
    reason: str = ""


def sign_local_license_key(
    secret: str,
    plan: str,
    expires_yyyymmdd: str,
    nonce: Optional[str] = None,
) -> str:
    """Issue an HMAC-SHA256 signed Pro key: SSPRO-<PLAN>-<EXP>-<NONCE>-<SIG16>."""
    if not secret:
        raise ValueError("PRO_LICENSE_SECRET must be set to issue keys.")
    clean_plan = plan.strip().upper()
    clean_exp = expires_yyyymmdd.strip()
    datetime.strptime(clean_exp, "%Y%m%d")
    clean_nonce = (nonce or secrets.token_hex(4)).upper()
    body = f"SSPRO-{clean_plan}-{clean_exp}-{clean_nonce}"
    sig = hmac.new(secret.encode("utf-8"), body.encode("utf-8"), hashlib.sha256).hexdigest()[:16].upper()
    return f"{body}-{sig}"


def verify_local_license_key(key: str, secret: str, today: Optional[datetime] = None) -> LicenseResult:
    """Verify HMAC-SHA256 signed SSPRO-... license key."""
    if not secret:
        return LicenseResult(valid=False, tier="free", channel="local_hmac", reason="Server license secret not configured.")
    parts = key.strip().upper().split("-")
    if len(parts) != 5 or parts[0] != "SSPRO":
        return LicenseResult(valid=False, tier="free", channel="local_hmac", reason="Malformed license key format.")

    _, plan, exp_str, nonce, given_sig = parts
    body = f"SSPRO-{plan}-{exp_str}-{nonce}"
    expected_sig = hmac.new(secret.encode("utf-8"), body.encode("utf-8"), hashlib.sha256).hexdigest()[:16].upper()

    if not hmac.compare_digest(given_sig, expected_sig):
        return LicenseResult(valid=False, tier="free", channel="local_hmac", reason="Invalid license signature.")

    try:
        exp_dt = datetime.strptime(exp_str, "%Y%m%d").replace(tzinfo=timezone.utc)
    except ValueError:
        return LicenseResult(valid=False, tier="free", channel="local_hmac", reason="Invalid expiration date in key.")

    now_utc = today or datetime.now(timezone.utc)
    if exp_dt.date() < now_utc.date():
        return LicenseResult(
            valid=False,
            tier="free",
            channel="local_hmac",
            plan=plan.lower(),
            expires_at=exp_dt.strftime("%Y-%m-%d"),
            reason="License key has expired.",
        )

    return LicenseResult(
        valid=True,
        tier="pro",
        channel="local_hmac",
        plan=plan.lower(),
        expires_at=exp_dt.strftime("%Y-%m-%d"),
        reason="Active Pro license.",
    )


def verify_gumroad_license(
    license_key: str,
    product_id: str,
    store: StateStore,
    ttl_sec: int = 900,
    http_post=None,
) -> LicenseResult:
    """Verify a Gumroad license key via Gumroad API v2 with short cache."""
    if not product_id:
        return LicenseResult(
            valid=False,
            tier="free",
            channel="gumroad",
            reason="Gumroad product verification is not configured yet.",
        )

    key_hash = hash_identifier(f"gumroad:{product_id}:{license_key.strip()}")
    cached = store.get_cached_license(key_hash)
    if cached is not None:
        return LicenseResult(**cached)

    if http_post is None:
        def _default_post(url: str, form: Dict[str, str]) -> Dict[str, Any]:
            encoded = urllib.parse.urlencode(form).encode("utf-8")
            req = urllib.request.Request(url, data=encoded, method="POST")
            with urllib.request.urlopen(req, timeout=10) as resp:
                return json.loads(resp.read().decode("utf-8"))
        http_post = _default_post

    try:
        resp_json = http_post(
            "https://api.gumroad.com/v2/licenses/verify",
            {
                "product_id": product_id,
                "license_key": license_key.strip(),
                "increment_uses_count": "false",
            },
        )
    except urllib.error.HTTPError as exc:
        return LicenseResult(valid=False, tier="free", channel="gumroad", reason=f"Gumroad HTTP {exc.code}")
    except Exception as exc:
        return LicenseResult(valid=False, tier="free", channel="gumroad", reason=f"Gumroad check failed: {exc}")

    purchase = resp_json.get("purchase") or {}
    is_ok = bool(resp_json.get("success")) and not bool(purchase.get("refunded")) and not bool(purchase.get("chargebacked"))
    if not is_ok:
        result = LicenseResult(valid=False, tier="free", channel="gumroad", reason="Invalid or refunded Gumroad license.")
    else:
        result = LicenseResult(valid=True, tier="pro", channel="gumroad", plan="gumroad_pro", reason="Active Gumroad Pro license.")

    store.set_cached_license(
        key_hash,
        {
            "valid": result.valid,
            "tier": result.tier,
            "channel": result.channel,
            "plan": result.plan,
            "expires_at": result.expires_at,
            "reason": result.reason,
        },
        ttl_sec=ttl_sec,
    )
    return result


def verify_license(
    license_key: Optional[str],
    secret: str,
    gumroad_product_id: str,
    store: StateStore,
    ttl_sec: int = 900,
) -> LicenseResult:
    """Route license key to local HMAC verifier or Gumroad API verifier."""
    if not license_key or not license_key.strip():
        return LicenseResult(valid=False, tier="free", channel="none", reason="No license key provided.")

    cleaned = license_key.strip()
    if cleaned.upper().startswith("SSPRO-"):
        return verify_local_license_key(cleaned, secret)
    return verify_gumroad_license(cleaned, gumroad_product_id, store, ttl_sec=ttl_sec)

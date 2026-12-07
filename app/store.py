"""Rate limit, quota tracking, and license caching via Firestore with in-memory fallback."""

import hashlib
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Protocol


class RateLimitExceeded(Exception):
    """Raised when per-minute request limit is exceeded."""


class QuotaExceeded(Exception):
    """Raised when daily free or monthly Pro extraction quota is exceeded."""

    def __init__(self, message: str, used: int, limit: int):
        super().__init__(message)
        self.used = used
        self.limit = limit


class StateStore(Protocol):
    def check_rate_limit(self, key: str, max_per_min: int) -> None: ...
    def get_usage(self, scope_key: str) -> int: ...
    def consume_quota(self, scope_key: str, units: int, limit: int) -> int: ...
    def get_cached_license(self, key_hash: str) -> Optional[Dict[str, Any]]: ...
    def set_cached_license(self, key_hash: str, data: Dict[str, Any], ttl_sec: int) -> None: ...


def hash_identifier(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def current_utc_day() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def current_utc_month() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


class InMemoryStore:
    """Thread-friendly in-memory store for unit tests or local fallback."""

    def __init__(self) -> None:
        self._rates: Dict[str, list] = {}
        self._quotas: Dict[str, int] = {}
        self._license_cache: Dict[str, Dict[str, Any]] = {}

    def check_rate_limit(self, key: str, max_per_min: int) -> None:
        now = time.time()
        recent = [ts for ts in self._rates.get(key, []) if now - ts < 60.0]
        if len(recent) >= max_per_min:
            self._rates[key] = recent
            raise RateLimitExceeded("Too many requests. Please wait a minute and retry.")
        recent.append(now)
        self._rates[key] = recent

    def get_usage(self, scope_key: str) -> int:
        return self._quotas.get(scope_key, 0)

    def consume_quota(self, scope_key: str, units: int, limit: int) -> int:
        used = self._quotas.get(scope_key, 0)
        if used + units > limit:
            raise QuotaExceeded(
                f"Quota exceeded ({used}/{limit} used).", used=used, limit=limit
            )
        new_used = used + units
        self._quotas[scope_key] = new_used
        return new_used

    def get_cached_license(self, key_hash: str) -> Optional[Dict[str, Any]]:
        entry = self._license_cache.get(key_hash)
        if not entry:
            return None
        if time.time() > entry.get("expires_at", 0):
            self._license_cache.pop(key_hash, None)
            return None
        return entry.get("data")

    def set_cached_license(self, key_hash: str, data: Dict[str, Any], ttl_sec: int) -> None:
        self._license_cache[key_hash] = {
            "data": data,
            "expires_at": time.time() + ttl_sec,
        }


class FirestoreStore:
    """Firestore Native backend for Cloud Run multi-instance consistency."""

    def __init__(self, project_id: str) -> None:
        from google.cloud import firestore  # lazy import so tests work without package

        self._firestore = firestore
        self._db = firestore.Client(project=project_id)

    def check_rate_limit(self, key: str, max_per_min: int) -> None:
        bucket = int(time.time() // 60)
        doc_id = f"{hash_identifier(key)}_{bucket}"
        ref = self._db.collection("rate_limits").document(doc_id)

        @self._firestore.transactional
        def _txn(transaction):
            snap = ref.get(transaction=transaction)
            count = int(snap.get("count")) if snap.exists else 0
            if count >= max_per_min:
                raise RateLimitExceeded("Too many requests. Please wait a minute and retry.")
            transaction.set(
                ref,
                {"count": count + 1, "updated_at": time.time()},
                merge=True,
            )

        _txn(self._db.transaction())

    def get_usage(self, scope_key: str) -> int:
        snap = self._db.collection("quotas").document(hash_identifier(scope_key)).get()
        return int(snap.get("used")) if snap.exists else 0

    def consume_quota(self, scope_key: str, units: int, limit: int) -> int:
        ref = self._db.collection("quotas").document(hash_identifier(scope_key))

        @self._firestore.transactional
        def _txn(transaction):
            snap = ref.get(transaction=transaction)
            used = int(snap.get("used")) if snap.exists else 0
            if used + units > limit:
                raise QuotaExceeded(
                    f"Quota exceeded ({used}/{limit} used).", used=used, limit=limit
                )
            new_used = used + units
            transaction.set(
                ref,
                {"used": new_used, "limit": limit, "updated_at": time.time()},
                merge=True,
            )
            return new_used

        return _txn(self._db.transaction())

    def get_cached_license(self, key_hash: str) -> Optional[Dict[str, Any]]:
        snap = self._db.collection("license_cache").document(key_hash).get()
        if not snap.exists:
            return None
        payload = snap.to_dict() or {}
        if time.time() > float(payload.get("expires_at", 0)):
            return None
        return payload.get("data")

    def set_cached_license(self, key_hash: str, data: Dict[str, Any], ttl_sec: int) -> None:
        ref = self._db.collection("license_cache").document(key_hash)
        ref.set({"data": data, "expires_at": time.time() + ttl_sec})


def create_store(project_id: str, use_firestore: bool) -> StateStore:
    if not use_firestore:
        return InMemoryStore()
    try:
        return FirestoreStore(project_id)
    except Exception:
        return InMemoryStore()

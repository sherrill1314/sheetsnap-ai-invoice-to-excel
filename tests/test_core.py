"""Unit tests for SheetSnap core guardrails, licensing, and export."""

import io
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import Settings  # noqa: E402
from app.exporter import build_csv, build_xlsx  # noqa: E402
from app.licensing import (  # noqa: E402
    sign_local_license_key,
    verify_gumroad_license,
    verify_local_license_key,
)
from app.main import create_app  # noqa: E402
from app.store import InMemoryStore  # noqa: E402
from app.validation import ValidationError, validate_upload  # noqa: E402

VALID_PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
VALID_JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
VALID_PDF = b"%PDF-1.7\n%test\n"


def _fake_extractor(project_id, model_id, file_bytes, mime_type, filename):
    return {
        "date": "2026-12-01",
        "vendor": "Nimbus Cloud Hosting Inc.",
        "currency": "USD",
        "subtotal": 120.0,
        "tax": 12.0,
        "total": 132.0,
        "category": "Software",
        "invoice_number": "INV-2026-101",
        "summary": "Cloud container hosting",
        "source_file": filename,
    }


def _test_client(rate_limit: int = 12, free_daily: int = 5):
    settings = Settings(
        project_id="selfprofit-test",
        gemini_model="gemini-3.8-flash",
        max_file_bytes=5 * 1024 * 1024,
        rate_limit_per_min=rate_limit,
        free_daily_limit=free_daily,
        pro_license_secret="test-secret-0123456789abcdef",
        gumroad_product_id="prod_123",
        use_firestore=False,
    )
    app = create_app(settings_override=settings, store_override=InMemoryStore(), extractor_fn=_fake_extractor)
    return TestClient(app)


def test_magic_byte_validation_accepts_valid_and_rejects_spoofed():
    assert validate_upload("a.png", "image/png", VALID_PNG, 1024).mime_type == "image/png"
    assert validate_upload("b.jpg", "image/jpeg", VALID_JPEG, 1024).mime_type == "image/jpeg"
    assert validate_upload("c.pdf", "application/pdf", VALID_PDF, 1024).mime_type == "application/pdf"

    try:
        validate_upload("fake.pdf", "application/pdf", b"plain text pretending to be pdf", 1024)
        assert False, "Expected ValidationError for spoofed PDF"
    except ValidationError as exc:
        assert exc.status_code == 415


def test_file_size_limit_returns_413():
    client = _test_client()
    oversized = b"\x89PNG\r\n\x1a\n" + b"0" * (5 * 1024 * 1024 + 10)
    resp = client.post("/api/extract", files={"files": ("big.png", oversized, "image/png")})
    assert resp.status_code == 413


def test_spoofed_upload_returns_415():
    client = _test_client()
    resp = client.post("/api/extract", files={"files": ("evil.pdf", b"not a pdf", "application/pdf")})
    assert resp.status_code == 415


def test_free_daily_quota_and_rate_limit():
    client = _test_client(rate_limit=12, free_daily=5)
    for idx in range(5):
        resp = client.post("/api/extract", files={"files": (f"r{idx}.png", VALID_PNG, "image/png")})
        assert resp.status_code == 200
        assert resp.json()["quota"]["used"] == idx + 1

    # 6th call hits daily limit -> 429
    resp6 = client.post("/api/extract", files={"files": ("r6.png", VALID_PNG, "image/png")})
    assert resp6.status_code == 429

    # Tight per-minute rate limit
    rl_client = _test_client(rate_limit=2, free_daily=100)
    assert rl_client.post("/api/extract", files={"files": ("a.png", VALID_PNG, "image/png")}).status_code == 200
    assert rl_client.post("/api/extract", files={"files": ("b.png", VALID_PNG, "image/png")}).status_code == 200
    assert rl_client.post("/api/extract", files={"files": ("c.png", VALID_PNG, "image/png")}).status_code == 429


def test_local_hmac_licensing():
    secret = "test-secret-0123456789abcdef"
    key = sign_local_license_key(secret, "MONTHLY", "20270115", nonce="ABCD1234")
    ok = verify_local_license_key(key, secret, today=datetime(2026, 12, 3, tzinfo=timezone.utc))
    assert ok.valid is True
    assert ok.tier == "pro"

    tampered = key[:-1] + ("0" if key[-1] != "0" else "1")
    bad = verify_local_license_key(tampered, secret, today=datetime(2026, 12, 3, tzinfo=timezone.utc))
    assert bad.valid is False

    expired = verify_local_license_key(key, secret, today=datetime(2027, 1, 16, tzinfo=timezone.utc))
    assert expired.valid is False


def test_gumroad_license_verification_and_cache():
    store = InMemoryStore()
    calls = {"n": 0}

    def mock_post(url, form):
        calls["n"] += 1
        if form["license_key"] == "GOOD-KEY":
            return {"success": True, "purchase": {"refunded": False, "chargebacked": False}}
        return {"success": False}

    res1 = verify_gumroad_license("GOOD-KEY", "prod_123", store, http_post=mock_post)
    res2 = verify_gumroad_license("GOOD-KEY", "prod_123", store, http_post=mock_post)
    assert res1.valid is True and res2.valid is True
    assert calls["n"] == 1  # second call served from cache

    bad = verify_gumroad_license("BAD-KEY", "prod_123", store, http_post=mock_post)
    assert bad.valid is False


def test_xlsx_and_csv_export():
    rows = [
        {
            "date": "2026-11-15",
            "vendor": "Nimbus Cloud",
            "currency": "USD",
            "subtotal": 100.0,
            "tax": 10.0,
            "total": 110.0,
            "category": "Software",
            "invoice_number": "INV-1",
            "summary": "Hosting",
            "source_file": "inv1.pdf",
        },
        {
            "date": "2026-11-20",
            "vendor": "星辰办公",
            "currency": "CNY",
            "subtotal": 200.0,
            "tax": 26.0,
            "total": 226.0,
            "category": "Office",
            "invoice_number": "FP-88",
            "summary": "办公耗材",
            "source_file": "fp.png",
        },
    ]

    xlsx_bytes = build_xlsx(rows)
    assert xlsx_bytes.startswith(b"PK\x03\x04")
    wb = load_workbook(io.BytesIO(xlsx_bytes))
    assert wb.sheetnames == ["Invoice_Ledger", "Monthly_Summary"]
    assert wb["Invoice_Ledger"].max_row == 3
    assert wb["Monthly_Summary"].max_row == 3

    csv_bytes = build_csv(rows)
    assert csv_bytes.startswith(b"\xef\xbb\xbf")
    assert "星辰办公" in csv_bytes.decode("utf-8")


def test_seo_routes_sitemap_and_agent_manifest():
    settings = Settings(
        project_id="selfprofit-test",
        gemini_model="gemini-3.8-flash",
        gumroad_pro_url="https://yangster321.gumroad.com/l/sheetsnap-pro",
        gumroad_free_url="https://yangster321.gumroad.com/l/free-ai-invoice-starter",
        horse_b_url="https://yangster321.gumroad.com/l/sheets-gemini-bundle",
        use_firestore=False,
    )
    app = create_app(settings_override=settings, store_override=InMemoryStore(), extractor_fn=_fake_extractor)
    client = TestClient(app)

    sitemap_resp = client.get("/sitemap.xml")
    assert sitemap_resp.status_code == 200
    assert sitemap_resp.text.count("<url>") == 18

    for path in ["/", "/amazon-invoice-to-excel", "/saas-subscription-invoice-tracker", "/pricing"]:
        r = client.get(path)
        assert r.status_code == 200
        assert '"@type": "FAQPage"' in r.text
        assert "/amazon-invoice-to-excel" in r.text
        assert "free-ai-invoice-starter" in r.text

    manifest = client.get("/.well-known/agent.json")
    assert manifest.status_code == 200
    assert manifest.headers.get("access-control-allow-origin") == "*"
    data = manifest.json()
    assert data["version"] == "1.1.0"
    assert "pricing" in data
    assert "input_schema" in data
    assert "output_schema" in data

    for mpath in ["/agent-manifest.json", "/agents/agent-manifest.json"]:
        mr = client.get(mpath)
        assert mr.status_code == 200
        assert mr.headers.get("access-control-allow-origin") == "*"
        mj = mr.json()
        assert mj["spec_version"] == "0.3"
        assert mj["networks"][0]["name"] == "sheetsnap_invoice_network"

    nr = client.get("/agents/sheetsnap-network.json")
    assert nr.status_code == 200
    assert nr.headers.get("access-control-allow-origin") == "*"
    nj = nr.json()
    assert nj["metadata"]["front_agent"] == "invoice_orchestrator"
    assert len(nj["tools"]) == 4

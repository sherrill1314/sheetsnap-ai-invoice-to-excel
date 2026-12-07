"""FastAPI application entry point for SheetSnap."""

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, Header, Request, UploadFile
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from app.config import Settings, load_settings
from app.exporter import build_csv, build_xlsx
from app.licensing import verify_license
from app.seo_pages import SEO_PAGES
from app.store import (
    QuotaExceeded,
    RateLimitExceeded,
    StateStore,
    create_store,
    current_utc_day,
    current_utc_month,
    hash_identifier,
)
from app.validation import ValidationError, validate_upload
from app.vertex_client import extract_document_fields

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


class ExportRequest(BaseModel):
    rows: List[Dict[str, Any]] = Field(default_factory=list, max_length=1000)


class LicenseVerifyRequest(BaseModel):
    license_key: str = Field(..., min_length=4, max_length=200)


def _client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for", "")
    if xff:
        return xff.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _resolve_base_url(request: Request, settings: Settings) -> str:
    if settings.public_base_url and settings.public_base_url != "auto":
        return settings.public_base_url.rstrip("/")
    return str(request.base_url).rstrip("/")


def create_app(
    settings_override: Optional[Settings] = None,
    store_override: Optional[StateStore] = None,
    extractor_fn=None,
) -> FastAPI:
    app = FastAPI(title="SheetSnap", docs_url=None, redoc_url=None)
    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

    def _get_settings() -> Settings:
        return settings_override or load_settings()

    lazy_store: Dict[str, StateStore] = {}

    def _get_store() -> StateStore:
        if store_override is not None:
            return store_override
        if "instance" not in lazy_store:
            s = _get_settings()
            lazy_store["instance"] = create_store(s.project_id, s.use_firestore)
        return lazy_store["instance"]

    extract_impl = extractor_fn or extract_document_fields

    def _cors_json(data: Any, status_code: int = 200) -> Response:
        return Response(
            content=json.dumps(data, indent=2, ensure_ascii=False),
            status_code=status_code,
            media_type="application/json",
            headers={
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
                "Access-Control-Allow-Headers": "Content-Type, x-license-key",
            },
        )

    @app.options("/{full_path:path}", include_in_schema=False)
    def cors_preflight(full_path: str) -> Response:
        return Response(
            status_code=204,
            headers={
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
                "Access-Control-Allow-Headers": "Content-Type, x-license-key",
            },
        )

    @app.get("/api/health")
    def health() -> Response:
        s = _get_settings()
        return _cors_json({
            "status": "ok",
            "service": "sheetsnap",
            "model": s.gemini_model,
            "max_file_mb": s.max_file_bytes // (1024 * 1024),
            "free_daily_limit": s.free_daily_limit,
            "pro_monthly_limit": s.pro_monthly_limit,
        })

    @app.get("/robots.txt", response_class=PlainTextResponse)
    def robots(request: Request) -> str:
        base = _resolve_base_url(request, _get_settings())
        return f"User-agent: *\nAllow: /\nSitemap: {base}/sitemap.xml\n"

    @app.get("/sitemap.xml")
    def sitemap(request: Request) -> Response:
        base = _resolve_base_url(request, _get_settings())
        urls = "\n".join(
            f"  <url><loc>{base}{path}</loc><changefreq>weekly</changefreq></url>"
            for path in SEO_PAGES.keys()
        )
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f"{urls}\n</urlset>\n"
        )
        return Response(content=xml, media_type="application/xml")

    @app.get("/.well-known/agent.json")
    def agent_manifest(request: Request) -> Response:
        s = _get_settings()
        base = _resolve_base_url(request, s)
        manifest = {
            "schema_version": "0.1",
            "version": "1.1.0",
            "name": "SheetSnap AI Invoice & Receipt Extractor",
            "description": "Multimodal Gemini agent converting PDF and image invoices/receipts into structured accounting JSON, Excel (.xlsx), and CSV.",
            "url": base,
            "sitemap": f"{base}/sitemap.xml",
            "capabilities": ["invoice-ocr", "receipt-extraction", "xlsx-export", "csv-export"],
            "pricing": {
                "free_tier": {
                    "price_usd": 0,
                    "daily_limit": s.free_daily_limit,
                    "max_batch": s.free_max_batch,
                },
                "pro_tier": {
                    "price_usd": 9.9,
                    "monthly_limit": s.pro_monthly_limit,
                    "max_batch": s.pro_max_batch,
                    "purchase_url": s.gumroad_pro_url or f"{base}/pricing",
                },
            },
            "input_schema": {
                "endpoint": f"{base}/api/extract",
                "method": "POST",
                "content_type": "multipart/form-data",
                "fields": {"files": "One or more PDF, PNG, JPG, or WEBP files (max 5 MB each)"},
                "headers": {"x-license-key": "Optional Pro license key"},
            },
            "output_schema": {
                "fields": [
                    "date",
                    "vendor",
                    "currency",
                    "subtotal",
                    "tax",
                    "total",
                    "category",
                    "invoice_number",
                    "summary",
                    "source_file",
                ]
            },
            "endpoints": {
                "health": f"{base}/api/health",
                "extract": {"method": "POST", "path": f"{base}/api/extract", "content_type": "multipart/form-data"},
                "export_xlsx": {"method": "POST", "path": f"{base}/api/export/xlsx", "content_type": "application/json"},
                "export_csv": {"method": "POST", "path": f"{base}/api/export/csv", "content_type": "application/json"},
            },
            "limits": {"max_file_bytes": s.max_file_bytes, "free_daily_limit": s.free_daily_limit},
        }
        return _cors_json(manifest)

    @app.get("/agent-manifest.json")
    @app.get("/agents/agent-manifest.json")
    def open_agentic_web_manifest(request: Request) -> Response:
        """Open Agentic Web MVP 0.3 portable site manifest."""
        s = _get_settings()
        base = _resolve_base_url(request, s)
        return _cors_json({
            "spec_version": "0.3",
            "site": {
                "name": "SheetSnap",
                "url": base,
                "description": "Portable multi-agent invoice, receipt, and Chinese fapiao extraction network.",
                "cors": True,
            },
            "networks": [
                {
                    "name": "sheetsnap_invoice_network",
                    "front_agent": "invoice_orchestrator",
                    "hocon": f"{base}/agents/sheetsnap-network.json",
                    "description": "Multimodal document extraction, currency normalization, and 2-tab Excel/CSV export.",
                    "capabilities": ["invoice-ocr", "receipt-extraction", "fapiao-parsing", "xlsx-export", "csv-export"],
                    "pricing": {"free_daily_limit": s.free_daily_limit, "pro_monthly_limit": s.pro_monthly_limit},
                }
            ],
            "peer_policy": {
                "allow_external_peers": False,
                "sly_data_default": "deny",
                "site_actions_base": base,
            },
        })

    @app.get("/agents/sheetsnap-network.json")
    def open_agentic_web_network(request: Request) -> Response:
        """Open Agentic Web MVP 0.3 resolved Neuro SAN portable JSON agent graph."""
        s = _get_settings()
        base = _resolve_base_url(request, s)
        return _cors_json({
            "metadata": {
                "name": "sheetsnap_invoice_network",
                "spec_version": "0.3",
                "description": "Converts PDF invoices, receipts, and Chinese fapiao images into structured ledger tables and 2-tab Excel workbooks.",
                "license": "MIT",
                "front_agent": "invoice_orchestrator",
            },
            "llm_config": {
                "model_hint": s.gemini_model,
                "provider_hint": "google-vertex-ai",
                "byok_supported": True,
            },
            "sly_data_policy": {
                "default": "deny",
                "allowed_inbound": [],
                "allowed_outbound": ["session_tier"],
            },
            "site_actions": [
                {
                    "name": "extract_document",
                    "purpose": "Upload PDF/image invoice or receipt in memory and return normalized accounting JSON rows.",
                    "method": "POST",
                    "url": f"{base}/api/extract",
                    "content_type": "multipart/form-data",
                    "effect": "read_only_in_memory",
                    "input_schema": {
                        "type": "object",
                        "properties": {
                            "files": {"type": "array", "description": "1-5 PDF/PNG/JPG/WEBP files, max 5 MB each"}
                        },
                        "required": ["files"],
                    },
                },
                {
                    "name": "export_xlsx_ledger",
                    "purpose": "Generate 2-tab Invoice_Ledger + Monthly_Summary Excel workbook from extracted rows.",
                    "method": "POST",
                    "url": f"{base}/api/export/xlsx",
                    "content_type": "application/json",
                    "effect": "deterministic_export",
                },
            ],
            "tools": [
                {
                    "name": "invoice_orchestrator",
                    "function": {
                        "description": "Coordinates multimodal document parsing, currency/tax normalization, and ledger validation."
                    },
                    "instructions": "Accept an uploaded invoice/receipt via site action extract_document, normalize fields via accounting_categorizer, verify math via ledger_auditor, and emit structured rows.",
                    "tools": ["document_extractor", "accounting_categorizer", "ledger_auditor"],
                },
                {
                    "name": "document_extractor",
                    "function": {
                        "description": "Extracts date, vendor, currency, subtotal, tax, total, category, invoice_number, and summary from PDF or image bytes.",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "filename": {"type": "string"},
                                "mime_type": {"type": "string"},
                            },
                            "required": ["filename", "mime_type"],
                        },
                    },
                    "instructions": "Parse raw document bytes strictly in memory with zero persistence and emit raw accounting fields.",
                },
                {
                    "name": "accounting_categorizer",
                    "function": {
                        "description": "Standardizes ISO dates (YYYY-MM-DD), ISO currency codes (USD/CNY/EUR/GBP/JPY), and expense categories."
                    },
                    "instructions": "Map regional currency symbols (such as ¥/人民币 -> CNY) and classify items into Software, Travel, Meals, Office, Logistics, Marketing, or Other.",
                },
                {
                    "name": "ledger_auditor",
                    "function": {
                        "description": "Checks numeric consistency between subtotal, tax, and total before export."
                    },
                    "instructions": "Ensure numeric fields are valid decimals and flag discrepancies for inline user editing before .xlsx or UTF-8 BOM CSV export.",
                },
            ],
        })

    @app.post("/api/license/verify")
    def verify_license_endpoint(body: LicenseVerifyRequest) -> Dict[str, Any]:
        s = _get_settings()
        store = _get_store()
        res = verify_license(
            body.license_key,
            secret=s.pro_license_secret,
            gumroad_product_id=s.gumroad_product_id,
            store=store,
            ttl_sec=s.license_cache_ttl_sec,
        )
        scope = (
            f"pro:{current_utc_month()}:{hash_identifier(body.license_key.strip())}"
            if res.valid
            else ""
        )
        used = store.get_usage(scope) if scope else 0
        return {
            "valid": res.valid,
            "tier": res.tier,
            "channel": res.channel,
            "plan": res.plan,
            "expires_at": res.expires_at,
            "reason": res.reason,
            "quota": {"used": used, "limit": s.pro_monthly_limit if res.valid else s.free_daily_limit},
        }

    @app.post("/api/extract")
    async def extract_endpoint(
        request: Request,
        files: List[UploadFile] = File(...),
        x_license_key: Optional[str] = Header(default=None),
    ) -> JSONResponse:
        s = _get_settings()
        store = _get_store()
        ip = _client_ip(request)

        try:
            store.check_rate_limit(f"rl:{ip}", s.rate_limit_per_min)
        except RateLimitExceeded as exc:
            return JSONResponse(status_code=429, content={"detail": str(exc)})

        lic = verify_license(
            x_license_key,
            secret=s.pro_license_secret,
            gumroad_product_id=s.gumroad_product_id,
            store=store,
            ttl_sec=s.license_cache_ttl_sec,
        )
        is_pro = lic.valid
        max_batch = s.pro_max_batch if is_pro else s.free_max_batch
        quota_limit = s.pro_monthly_limit if is_pro else s.free_daily_limit
        scope_key = (
            f"pro:{current_utc_month()}:{hash_identifier((x_license_key or '').strip())}"
            if is_pro
            else f"free:{current_utc_day()}:{hash_identifier(ip)}"
        )

        if not files:
            return JSONResponse(status_code=400, content={"detail": "Please upload at least 1 file."})
        if len(files) > max_batch:
            return JSONResponse(
                status_code=400,
                content={
                    "detail": f"Batch limit is {max_batch} file(s) for {lic.tier.upper()} tier. Upgrade to Pro for up to {s.pro_max_batch} files per batch."
                },
            )

        validated = []
        for upload in files:
            try:
                raw = await upload.read(s.max_file_bytes + 1)
                vf = validate_upload(
                    filename=upload.filename or "document",
                    declared_mime=upload.content_type,
                    data=raw,
                    max_bytes=s.max_file_bytes,
                )
                validated.append(vf)
            except ValidationError as exc:
                return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

        try:
            new_used = store.consume_quota(scope_key, len(validated), quota_limit)
        except QuotaExceeded as exc:
            return JSONResponse(
                status_code=429,
                content={
                    "detail": f"{exc} Activate a Pro key to unlock {s.pro_monthly_limit} extractions/month.",
                    "used": exc.used,
                    "limit": exc.limit,
                },
            )

        items: List[Dict[str, Any]] = []
        errors: List[Dict[str, str]] = []
        for vf in validated:
            try:
                rec = extract_impl(s.project_id, s.gemini_model, vf.content, vf.mime_type, vf.filename)
                items.append(rec)
            except Exception as exc:
                errors.append({"file": vf.filename, "error": str(exc)})

        if not items and errors:
            return JSONResponse(
                status_code=502,
                content={"detail": f"Extraction failed: {errors[0]['error']}", "errors": errors},
            )

        return JSONResponse(
            status_code=200,
            content={
                "tier": lic.tier,
                "quota": {
                    "used": new_used,
                    "limit": quota_limit,
                    "remaining": max(0, quota_limit - new_used),
                },
                "items": items,
                "errors": errors,
            },
        )

    @app.post("/api/export/xlsx")
    def export_xlsx_endpoint(body: ExportRequest) -> Response:
        data = build_xlsx(body.rows)
        return Response(
            content=data,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": 'attachment; filename="sheetsnap-ledger.xlsx"'},
        )

    @app.post("/api/export/csv")
    def export_csv_endpoint(body: ExportRequest) -> Response:
        data = build_csv(body.rows)
        return Response(
            content=data,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="sheetsnap-ledger.csv"'},
        )

    all_seo_pages = [
        (pm.path, pm.label_en or pm.title_en, pm.label_zh or pm.title_zh)
        for p, pm in SEO_PAGES.items()
        if p != "/pricing"
    ]

    for seo_path, page_meta in SEO_PAGES.items():
        def _make_handler(pm=page_meta):
            def _page(request: Request):
                s = _get_settings()
                base = _resolve_base_url(request, s)
                return templates.TemplateResponse(
                    request=request,
                    name="index.html",
                    context={
                        "page": pm,
                        "base_url": base,
                        "gumroad_pro_url": s.gumroad_pro_url,
                        "gumroad_free_url": s.gumroad_free_url,
                        "horse_b_url": s.horse_b_url,
                        "all_seo_pages": all_seo_pages,
                        "free_daily_limit": s.free_daily_limit,
                        "pro_monthly_limit": s.pro_monthly_limit,
                        "max_mb": s.max_file_bytes // (1024 * 1024),
                    },
                )
            return _page

        app.add_api_route(seo_path, _make_handler(), methods=["GET"], include_in_schema=False)

    return app


app = create_app()

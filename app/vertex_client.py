"""Vertex AI Gemini REST client using stdlib urllib (zero heavy SDK deps)."""

import base64
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from typing import Any, Dict, Optional

INVOICE_RESPONSE_SCHEMA: Dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "date": {"type": "STRING", "description": "Invoice date in YYYY-MM-DD format, or empty string"},
        "vendor": {"type": "STRING", "description": "Merchant or issuer name"},
        "currency": {"type": "STRING", "description": "3-letter ISO currency code (USD, CNY, EUR, etc.)"},
        "subtotal": {"type": "NUMBER", "description": "Subtotal before tax, 0 if not shown"},
        "tax": {"type": "NUMBER", "description": "Tax amount, 0 if not shown"},
        "total": {"type": "NUMBER", "description": "Total amount billed or paid"},
        "category": {
            "type": "STRING",
            "description": "One of: Software, Travel, Meals, Office, Utilities, Marketing, Logistics, Tax/Fees, Other",
        },
        "invoice_number": {"type": "STRING", "description": "Invoice or receipt reference number"},
        "summary": {"type": "STRING", "description": "Short 1-line summary of items or transaction"},
    },
    "required": [
        "date",
        "vendor",
        "currency",
        "subtotal",
        "tax",
        "total",
        "category",
        "invoice_number",
        "summary",
    ],
}

_TOKEN_CACHE: Dict[str, Any] = {"token": None, "expires_at": 0.0}


def get_access_token() -> str:
    """Fetch GCP access token from Cloud Run Metadata Server, falling back to gcloud CLI."""
    now = time.time()
    if _TOKEN_CACHE["token"] and now < _TOKEN_CACHE["expires_at"] - 60:
        return str(_TOKEN_CACHE["token"])

    metadata_url = (
        "http://metadata.google.internal/computeMetadata/v1/"
        "instance/service-accounts/default/token"
    )
    req = urllib.request.Request(metadata_url, headers={"Metadata-Flavor": "Google"})
    try:
        with urllib.request.urlopen(req, timeout=2) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            token = data["access_token"]
            expires_in = int(data.get("expires_in", 300))
            _TOKEN_CACHE["token"] = token
            _TOKEN_CACHE["expires_at"] = now + expires_in
            return token
    except Exception:
        pass

    env = os.environ.copy()
    gcloud_bin = os.path.expanduser("~/google-cloud-sdk/bin")
    if os.path.isdir(gcloud_bin):
        env["PATH"] = f"{gcloud_bin}:{env.get('PATH', '')}"
    token = subprocess.check_output(
        ["gcloud", "auth", "print-access-token"], env=env, text=True
    ).strip()
    _TOKEN_CACHE["token"] = token
    _TOKEN_CACHE["expires_at"] = now + 1800
    return token


def extract_document_fields(
    project_id: str,
    model_id: str,
    file_bytes: bytes,
    mime_type: str,
    filename: str,
    token_override: Optional[str] = None,
) -> Dict[str, Any]:
    """Call Vertex AI Gemini global endpoint and parse structured JSON invoice fields."""
    token = token_override or get_access_token()
    url = (
        f"https://aiplatform.googleapis.com/v1/projects/{project_id}"
        f"/locations/global/publishers/google/models/{model_id}:generateContent"
    )
    prompt = (
        "Extract structured accounting fields from this invoice, receipt, fapiao, or statement.\n"
        "Rules:\n"
        "1. Return date in YYYY-MM-DD format (if only month/year, use YYYY-MM-01; if unreadable, empty string).\n"
        "2. Return 3-letter ISO currency code (USD, CNY, EUR, GBP, JPY, HKD, etc.). "
        "Map ¥ with Chinese invoice labels (发票/人民币/元) to CNY, $ to USD unless CAD/AUD/SGD/HKD is explicit.\n"
        "3. subtotal, tax, and total must be plain numbers without currency symbols.\n"
        "4. Choose category from: Software, Travel, Meals, Office, Utilities, Marketing, Logistics, Tax/Fees, Other.\n"
        "5. Provide a concise 1-line summary of the purchased item/service.\n"
        f"6. Source filename hint: {filename}"
    )

    payload = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {"text": prompt},
                    {
                        "inlineData": {
                            "mimeType": mime_type,
                            "data": base64.b64encode(file_bytes).decode("ascii"),
                        }
                    },
                ],
            }
        ],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
            "responseSchema": INVOICE_RESPONSE_SCHEMA,
        },
    }

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "x-goog-user-project": project_id,
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=50) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")[:400]
        raise RuntimeError(f"Vertex AI HTTP {exc.code}: {err_body}") from exc

    text = raw["candidates"][0]["content"]["parts"][0]["text"]
    parsed = json.loads(text)
    return normalize_extracted_record(parsed, filename)


def normalize_extracted_record(parsed: Dict[str, Any], filename: str) -> Dict[str, Any]:
    """Ensure consistent types and safe defaults for frontend and exporter."""
    return {
        "date": str(parsed.get("date") or "").strip(),
        "vendor": str(parsed.get("vendor") or "").strip(),
        "currency": str(parsed.get("currency") or "USD").strip().upper()[:10],
        "subtotal": round(float(parsed.get("subtotal") or 0.0), 2),
        "tax": round(float(parsed.get("tax") or 0.0), 2),
        "total": round(float(parsed.get("total") or 0.0), 2),
        "category": str(parsed.get("category") or "Other").strip(),
        "invoice_number": str(parsed.get("invoice_number") or "").strip(),
        "summary": str(parsed.get("summary") or "").strip(),
        "source_file": filename,
    }

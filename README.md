# SheetSnap

Convert PDF invoices, crumpled receipt photos, and Chinese fapiao screenshots into clean, editable tables — and export directly to a 2-tab Excel workbook (`.xlsx`), UTF-8 BOM CSV, or Google Sheets TSV.

- **Live Demo (5 free extractions/day, no sign-up)**: https://sheetsnap-650127435643.us-central1.run.app
- **Agent Capability Manifest**: https://sheetsnap-650127435643.us-central1.run.app/.well-known/agent.json
- **Free Starter CSV + 5 Gemini Prompts ($0+)**: https://yangster321.gumroad.com/l/free-ai-invoice-starter
- **Google Sheets + Gemini 3-in-1 Automation Bundle ($39)**: https://yangster321.gumroad.com/l/sheets-gemini-bundle

---

## Why I Built This

Most receipt tools either lock you into a $30/month bookkeeping suite or choke as soon as an invoice mixes currencies or Chinese/English text. SheetSnap stays intentionally lightweight:

- **Zero file retention**: Uploaded files stay strictly in request memory for the multimodal Gemini extraction call and are discarded immediately afterward.
- **Editable ledger grid**: Click any extracted cell (`Date`, `Vendor`, `Currency`, `Subtotal`, `Tax`, `Total`, `Category`, `Invoice #`, `Summary`) to tweak values before exporting.
- **2-Tab Excel Workbook (`openpyxl`)**:
  - `Invoice_Ledger`: Clean styled rows with currency formatting.
  - `Monthly_Summary`: Auto-generated formula rollup grouped by Month and Currency.
- **Google Sheets & Excel safe**: Exports tab-separated clipboard rows (`Copy for Google Sheets`) and UTF-8 BOM CSV (`\xef\xbb\xbf`) so CJK merchant names never turn into mojibake in Excel.

## Architecture & Guardrails

- **Backend**: Python + FastAPI + Jinja2 + `openpyxl`
- **AI Extraction**: Google Cloud Vertex AI (`gemini-3.8-flash` on `locations/global`) via zero-dependency stdlib `urllib`
- **State & Quotas**: Cloud Firestore (with automatic `InMemoryStore` fallback for local dev/tests)
- **Safety Controls**:
  - Hard 5 MB per-file upload limit (`HTTP 413`)
  - Magic-byte MIME validation (`PDF`, `PNG`, `JPG`, `WEBP` -> `HTTP 415` on spoofed uploads)
  - Per-IP rate limiting (`12 req/min` -> `HTTP 429`) & daily/monthly quota enforcement
  - Serverless Cloud Run config with `min-instances=0` and explicit `max-instances` cap

## Quick Start (Local Development & Tests)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Run unit tests (runs offline using InMemoryStore & mock extractor)
pytest tests/test_core.py -v

# Start local dev server without Firestore
USE_FIRESTORE=false uvicorn app.main:app --reload --port 8080
```

## Deploy to Google Cloud Run

```bash
gcloud run deploy sheetsnap \
  --source=. \
  --region=us-central1 \
  --allow-unauthenticated \
  --min-instances=0 \
  --max-instances=3 \
  --memory=512Mi \
  --cpu=1
```

## Open Agentic Web Support

SheetSnap exposes a machine-readable capability manifest at `/.well-known/agent.json` (v1.1.0) describing its `extract`, `export_xlsx`, `export_csv`, pricing tiers, and file limits so external AI agents can discover and invoke invoice extraction cleanly.

## License

MIT

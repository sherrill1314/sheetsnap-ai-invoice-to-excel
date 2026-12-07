# SheetSnap

Convert PDF invoices, crumpled receipt photos, and Chinese fapiao screenshots into clean, editable tables — and export directly to a 2-tab Excel workbook (`.xlsx`), UTF-8 BOM CSV, or Google Sheets TSV.

![SheetSnap Live Demo](docs/sheetsnap-demo.png)

- **Live Demo (5 free extractions/day, no sign-up)**: https://sheetsnap-650127435643.us-central1.run.app
- **Open Agentic Web MVP 0.3 Manifest**: https://sheetsnap-650127435643.us-central1.run.app/agent-manifest.json
- **Portable Agent Network (Neuro SAN JSON)**: https://sheetsnap-650127435643.us-central1.run.app/agents/sheetsnap-network.json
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

## Open Agentic Web (MVP 0.3) Support

SheetSnap publishes CORS-enabled portable multi-agent definitions conforming to the Worldwide Agentic Web MVP 0.3 profile:

- `/agent-manifest.json` & `/agents/agent-manifest.json` — site manifest indexing `sheetsnap_invoice_network`
- `/agents/sheetsnap-network.json` — resolved Neuro SAN JSON network (`invoice_orchestrator` -> `document_extractor`, `accounting_categorizer`, `ledger_auditor`) with deny-by-default `sly_data` policy
- `/.well-known/agent.json` — lightweight agent capability descriptor (v1.1.0)

## Quick Start (Local Development & Tests)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Run unit tests (offline via InMemoryStore & mock extractor)
pytest tests/test_core.py -v

# Start local dev server without Firestore
USE_FIRESTORE=false uvicorn app.main:app --reload --port 8080
```

## License

MIT

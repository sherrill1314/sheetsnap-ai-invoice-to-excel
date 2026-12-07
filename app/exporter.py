"""Excel (.xlsx) and UTF-8 BOM CSV exporters for SheetSnap."""

import csv
import io
import re
from typing import Any, Dict, List, Tuple

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

LEDGER_HEADERS = [
    "Date",
    "Vendor",
    "Currency",
    "Subtotal",
    "Tax",
    "Total",
    "Category",
    "Invoice Number",
    "Summary",
    "Source File",
]

SUMMARY_HEADERS = [
    "Month (YYYY-MM)",
    "Currency",
    "Category",
    "Count",
    "Subtotal Sum",
    "Tax Sum",
    "Total Sum",
]


def _normalize_month(raw_date: Any) -> str:
    s = str(raw_date or "").strip()
    m = re.match(r"^(\d{4})-(\d{2})", s)
    return f"{m.group(1)}-{m.group(2)}" if m else "UNKNOWN"


def _row_values(row: Dict[str, Any]) -> List[Any]:
    return [
        str(row.get("date") or ""),
        str(row.get("vendor") or ""),
        str(row.get("currency") or "USD").upper(),
        round(float(row.get("subtotal") or 0.0), 2),
        round(float(row.get("tax") or 0.0), 2),
        round(float(row.get("total") or 0.0), 2),
        str(row.get("category") or "Other"),
        str(row.get("invoice_number") or ""),
        str(row.get("summary") or ""),
        str(row.get("source_file") or ""),
    ]


def build_monthly_summary(rows: List[Dict[str, Any]]) -> List[List[Any]]:
    groups: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    for row in rows:
        month = _normalize_month(row.get("date"))
        currency = str(row.get("currency") or "USD").upper()
        category = str(row.get("category") or "Other")
        key = (month, currency, category)
        if key not in groups:
            groups[key] = {"count": 0, "subtotal": 0.0, "tax": 0.0, "total": 0.0}
        g = groups[key]
        g["count"] += 1
        g["subtotal"] += float(row.get("subtotal") or 0.0)
        g["tax"] += float(row.get("tax") or 0.0)
        g["total"] += float(row.get("total") or 0.0)

    out: List[List[Any]] = []
    for (month, currency, category), g in sorted(groups.items()):
        out.append([
            month,
            currency,
            category,
            g["count"],
            round(g["subtotal"], 2),
            round(g["tax"], 2),
            round(g["total"], 2),
        ])
    return out


def build_xlsx(rows: List[Dict[str, Any]]) -> bytes:
    """Build a styled two-sheet Excel workbook (Invoice_Ledger + Monthly_Summary)."""
    wb = Workbook()
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid")

    ws_ledger = wb.active
    ws_ledger.title = "Invoice_Ledger"
    ws_ledger.append(LEDGER_HEADERS)
    for cell in ws_ledger[1]:
        cell.font = header_font
        cell.fill = header_fill
    ws_ledger.freeze_panes = "A2"

    for row in rows:
        ws_ledger.append(_row_values(row))

    for col_idx, width in enumerate([13, 24, 10, 12, 10, 12, 14, 16, 28, 22], start=1):
        col_letter = ws_ledger.cell(row=1, column=col_idx).column_letter
        ws_ledger.column_dimensions[col_letter].width = width

    ws_summary = wb.create_sheet(title="Monthly_Summary")
    ws_summary.append(SUMMARY_HEADERS)
    for cell in ws_summary[1]:
        cell.font = header_font
        cell.fill = header_fill
    ws_summary.freeze_panes = "A2"

    for s_row in build_monthly_summary(rows):
        ws_summary.append(s_row)

    for col_idx, width in enumerate([16, 12, 16, 10, 14, 12, 14], start=1):
        col_letter = ws_summary.cell(row=1, column=col_idx).column_letter
        ws_summary.column_dimensions[col_letter].width = width

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_csv(rows: List[Dict[str, Any]]) -> bytes:
    """Build UTF-8 with BOM CSV so Excel on Windows and macOS displays CJK cleanly."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(LEDGER_HEADERS)
    for row in rows:
        writer.writerow(_row_values(row))
    return ("\ufeff" + buf.getvalue()).encode("utf-8")

"""Stockbit transaction-history PDF import (DEVTEST, 29 Dec 2026).

Original implementation adopting only the *concept* of broker-PDF
import; no third-party code, assets, or text. Confirm-only:
parsing produces a draft and writes nothing. A separate explicit
confirm re-validates the rows server-side and upserts holding
snapshots (notes only -- ledger balances never move).

No sample Stockbit PDF was available when this was built, so the
row grammar is deliberately tolerant and every assumption is
surfaced in the draft warnings:
  date  TICKER  BUY|SELL|BELI|JUAL  qty [lot|lembar|shares]  price
Indonesian numbers (9.500 / 9.500,00) and plain numbers both parse.
Quantity without an explicit unit is treated as shares and flagged.
PDF text extraction is stdlib-only (FlateDecode streams, Tj/TJ
operators); PDFs with custom font encodings may extract no rows --
that yields an empty draft with a warning, never a guess.
"""
from __future__ import annotations

import hashlib
import re
import zlib
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.models.domain import StockHoldingSnapshot

MAX_PDF_BYTES = 5 * 1024 * 1024
MAX_ROWS = 2000
SHARES_PER_LOT = 100


class StockbitImportError(ValueError):
    pass


# --- PDF text extraction (stdlib only) ---------------------------

def _unescape_pdf_string(raw: bytes) -> str:
    out = bytearray()
    i = 0
    while i < len(raw):
        c = raw[i]
        if c == 0x5C and i + 1 < len(raw):  # backslash escape
            nxt = raw[i + 1:i + 2]
            mapping = {b"n": b"\n", b"r": b"\r", b"t": b"\t",
                       b"(": b"(", b")": b")", b"\\": b"\\"}
            if nxt in mapping:
                out += mapping[nxt]
                i += 2
                continue
            if nxt.isdigit():  # octal escape, up to 3 digits
                j = i + 1
                digits = b""
                while j < len(raw) and len(digits) < 3 \
                        and raw[j:j + 1].isdigit():
                    digits += raw[j:j + 1]
                    j += 1
                out.append(int(digits, 8) & 0xFF)
                i = j
                continue
            i += 1
            continue
        out.append(c)
        i += 1
    return out.decode("latin-1", errors="replace")


def _pdf_streams(data: bytes):
    """Yield stream bodies, honouring /Length when present
    (compressed bytes may themselves end in a newline, so a
    naive endstream scan can truncate them)."""
    pos = 0
    while True:
        m = re.search(rb"stream\r?\n", data[pos:])
        if not m:
            return
        start = pos + m.end()
        header = data[max(0, pos + m.start() - 512):pos + m.start()]
        length = re.search(rb"/Length\s+(\d+)\s*(?:>>|/)", header)
        if length:
            n = int(length.group(1))
            yield data[start:start + n]
            pos = start + n
        else:
            end = data.find(b"endstream", start)
            if end < 0:
                return
            yield data[start:end].rstrip(b"\r\n")
            pos = end + len(b"endstream")


def extract_pdf_text(data: bytes) -> str:
    if not data.startswith(b"%PDF"):
        raise StockbitImportError("File is not a PDF.")
    if len(data) > MAX_PDF_BYTES:
        raise StockbitImportError("PDF is larger than 5 MB.")
    pieces: list[str] = []
    for blob in _pdf_streams(data):
        try:
            content = zlib.decompress(blob)
        except zlib.error:
            content = blob  # uncompressed stream
        # (text) Tj / (text) ' / [(a) -10 (b)] TJ
        for tm in re.finditer(
                rb"\((?:\\.|[^()\\])*\)\s*(?:Tj|'|\")"
                rb"|\[(?:[^\]])*\]\s*TJ", content):
            chunk = tm.group(0)
            strings = re.findall(rb"\((?:\\.|[^()\\])*\)", chunk)
            text = "".join(_unescape_pdf_string(s[1:-1])
                           for s in strings)
            if text.strip():
                pieces.append(text)
        # Line moves become line breaks so rows stay separable.
        if b" Td" in content or b" TD" in content or b" T*" in content:
            pieces.append("\n")
    return "\n".join(pieces)


# --- Row parsing --------------------------------------------------

_MONTHS = {name: i + 1 for i, name in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun",
     "jul", "aug", "sep", "oct", "nov", "dec"])}
_MONTHS.update({"mei": 5, "agu": 8, "okt": 10, "des": 12})

_DATE = (r"(?:\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{4}"
         r"|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})")
_NUM = r"\d{1,3}(?:[.,]\d{3})*(?:[.,]\d+)?|\d+(?:[.,]\d+)?"
_ROW_RE = re.compile(
    rf"(?P<date>{_DATE})\s+"
    rf"(?P<ticker>[A-Za-z]{{4}})\b[^\nA-Za-z0-9]{{0,20}}?"
    rf"(?P<side>BUY|SELL|BELI|JUAL)\b\s+"
    rf"(?P<qty>{_NUM})\s*(?P<unit>lot|lembar|shares?|saham)?\b"
    rf"(?:\s*(?:@|x|at|harga)?\s*(?P<price>{_NUM}))?",
    re.IGNORECASE)


def _parse_number(raw: str) -> float:
    raw = raw.strip()
    if "," in raw and "." in raw:
        # 9.500,00 (id) or 9,500.00 (en): last separator is decimal.
        if raw.rfind(",") > raw.rfind("."):
            raw = raw.replace(".", "").replace(",", ".")
        else:
            raw = raw.replace(",", "")
    elif "," in raw:
        head, _, tail = raw.rpartition(",")
        raw = (head.replace(",", "") + "." + tail
               if len(tail) != 3 else raw.replace(",", ""))
    elif raw.count(".") >= 1 and all(
            len(p) == 3 for p in raw.split(".")[1:]):
        raw = raw.replace(".", "")  # 9.500 -> 9500
    return float(raw)


def _parse_date(raw: str) -> date | None:
    raw = raw.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            pass
    m = re.match(r"(\d{1,2})\s+([A-Za-z]{3,9})\s+(\d{4})", raw)
    if m:
        month = _MONTHS.get(m.group(2)[:3].lower())
        if month:
            try:
                return date(int(m.group(3)), month, int(m.group(1)))
            except ValueError:
                return None
    return None


def row_fingerprint(row: dict) -> str:
    key = "|".join([
        str(row["trade_date"]), row["ticker"], row["side"],
        f"{row['quantity_shares']:g}", f"{row['price']:g}"])
    return hashlib.sha256(key.encode()).hexdigest()


def parse_stockbit_text(text: str) -> dict:
    rows: list[dict] = []
    warnings: list[str] = []
    seen: dict[str, int] = {}
    for m in _ROW_RE.finditer(text or ""):
        trade_date = _parse_date(m.group("date"))
        if trade_date is None:
            warnings.append(
                f"Skipped row with unreadable date: {m.group(0)[:60]}")
            continue
        qty = _parse_number(m.group("qty"))
        unit = (m.group("unit") or "").lower()
        unit_assumed = not unit
        shares = qty * SHARES_PER_LOT if unit == "lot" else qty
        price = (_parse_number(m.group("price"))
                 if m.group("price") else None)
        if shares <= 0 or price is None or price <= 0:
            warnings.append(
                f"Skipped {m.group('ticker').upper()} row without a "
                "usable quantity/price.")
            continue
        row = {
            "trade_date": trade_date.isoformat(),
            "ticker": m.group("ticker").upper(),
            "side": ("BUY" if m.group("side").upper()
                     in {"BUY", "BELI"} else "SELL"),
            "quantity_shares": shares,
            "price": price,
            "unit_assumed_shares": unit_assumed,
        }
        row["fingerprint"] = row_fingerprint(row)
        if row["fingerprint"] in seen:
            row["duplicate_in_file"] = True
        else:
            row["duplicate_in_file"] = False
            seen[row["fingerprint"]] = 1
        rows.append(row)
        if len(rows) > MAX_ROWS:
            raise StockbitImportError(
                f"More than {MAX_ROWS} rows; split the file.")
    if any(r["unit_assumed_shares"] for r in rows):
        warnings.append(
            "Some quantities had no lot/share unit and were treated "
            "as shares. Check them before confirming.")
    if any(r["duplicate_in_file"] for r in rows):
        warnings.append(
            "Exact duplicate rows found in the file; duplicates are "
            "excluded from the position calculation.")
    if not rows:
        warnings.append(
            "No transaction rows could be read from this PDF. "
            "Nothing was imported. A real sample file is needed to "
            "verify this layout.")
    return {"rows": rows, "warnings": warnings}


# --- Draft positions + confirm ------------------------------------

def _positions(rows: list[dict]) -> tuple[list[dict], list[str]]:
    """Average-cost positions from non-duplicate rows, in date
    order. A sell larger than the buys in the file means the file
    is a partial history: that ticker is blocked, not guessed."""
    warnings: list[str] = []
    book: dict[str, dict] = {}
    ordered = sorted(
        (r for r in rows if not r.get("duplicate_in_file")),
        key=lambda r: (r["trade_date"], r["ticker"]))
    for r in ordered:
        pos = book.setdefault(r["ticker"], {
            "ticker": r["ticker"], "quantity_shares": 0.0,
            "cost_basis": 0.0, "blocked": False})
        if r["side"] == "BUY":
            pos["quantity_shares"] += r["quantity_shares"]
            pos["cost_basis"] += r["quantity_shares"] * r["price"]
        else:
            if r["quantity_shares"] > pos["quantity_shares"] + 1e-9:
                pos["blocked"] = True
                warnings.append(
                    f"{r['ticker']}: sell quantity exceeds buys in "
                    "this file (partial history?). Ticker blocked "
                    "from confirm.")
                continue
            avg = (pos["cost_basis"] / pos["quantity_shares"]
                   if pos["quantity_shares"] else 0.0)
            pos["quantity_shares"] -= r["quantity_shares"]
            pos["cost_basis"] -= avg * r["quantity_shares"]
    out = []
    for pos in book.values():
        qty = round(pos["quantity_shares"], 6)
        out.append({
            "ticker": pos["ticker"],
            "quantity_shares": qty,
            "avg_cost": (round(pos["cost_basis"] / qty, 4)
                         if qty > 0 else None),
            "cost_basis": round(pos["cost_basis"], 2),
            "blocked": pos["blocked"],
            "closed": qty <= 0 and not pos["blocked"],
        })
    return sorted(out, key=lambda p: p["ticker"]), warnings


def _batch_fingerprint(rows: list[dict]) -> str:
    keys = sorted(r["fingerprint"] for r in rows
                  if not r.get("duplicate_in_file"))
    return hashlib.sha256("|".join(keys).encode()).hexdigest()


def build_draft(*, data: bytes,
                session_factory: sessionmaker[Session]) -> dict:
    """Parse only. Writes nothing."""
    parsed = parse_stockbit_text(extract_pdf_text(data))
    rows = parsed["rows"]
    positions, pos_warnings = _positions(rows)
    batch = _batch_fingerprint(rows) if rows else None
    already = False
    if batch:
        with session_factory() as db:
            notes = db.scalars(select(
                StockHoldingSnapshot.source_note)).all()
        already = any(n and f"batch {batch[:12]}" in n for n in notes)
    return {
        "rows": rows,
        "positions": positions,
        "warnings": parsed["warnings"] + pos_warnings,
        "batch_fingerprint": batch,
        "already_imported": already,
        "writes_performed": False,
    }


def _validate_rows(rows: list[dict]) -> list[dict]:
    if not rows or len(rows) > MAX_ROWS:
        raise StockbitImportError("No rows to confirm.")
    clean = []
    for r in rows:
        try:
            trade_date = date.fromisoformat(str(r["trade_date"]))
            ticker = str(r["ticker"]).strip().upper()
            side = str(r["side"]).strip().upper()
            qty = float(r["quantity_shares"])
            price = float(r["price"])
        except (KeyError, TypeError, ValueError) as exc:
            raise StockbitImportError(
                "A draft row is malformed; re-upload the PDF."
            ) from exc
        if not re.fullmatch(r"[A-Z]{4}", ticker) \
                or side not in {"BUY", "SELL"} \
                or qty <= 0 or price <= 0:
            raise StockbitImportError(
                "A draft row failed validation; re-upload the PDF.")
        row = {"trade_date": trade_date.isoformat(),
               "ticker": ticker, "side": side,
               "quantity_shares": qty, "price": price,
               "unit_assumed_shares": bool(
                   r.get("unit_assumed_shares"))}
        row["fingerprint"] = row_fingerprint(row)
        clean.append(row)
    seen: set[str] = set()
    for row in clean:
        row["duplicate_in_file"] = row["fingerprint"] in seen
        seen.add(row["fingerprint"])
    return clean


def confirm_import(*, rows: list[dict], today: date,
                   session_factory: sessionmaker[Session]) -> dict:
    """Explicit-confirm write: upsert holding snapshots for open,
    unblocked positions. Existing last price / price date /
    recorded dividends are preserved; a brand-new ticker gets
    last_price=None (MISSING), never the trade price dressed up
    as a market price. Closed positions are reported, not
    deleted. Re-confirming the same batch is rejected (dedupe).
    Ledger balances never move."""
    clean = _validate_rows(rows)
    positions, warnings = _positions(clean)
    batch = _batch_fingerprint(clean)
    updated, skipped = [], []
    with session_factory.begin() as db:
        existing = {s.ticker: s for s in db.scalars(
            select(StockHoldingSnapshot).where(
                StockHoldingSnapshot.market == "IDX")).all()}
        if any(s.source_note and f"batch {batch[:12]}" in s.source_note
               for s in existing.values()):
            raise StockbitImportError(
                "This exact file was already imported (dedupe). "
                "Nothing was written.")
        for pos in positions:
            if pos["blocked"] or pos["closed"] \
                    or pos["avg_cost"] is None:
                skipped.append({
                    "ticker": pos["ticker"],
                    "reason": ("blocked: partial history"
                               if pos["blocked"] else
                               "closed in file; snapshot left "
                               "unchanged for manual review")})
                continue
            snap = existing.get(pos["ticker"])
            note = (f"Stockbit PDF import {today.isoformat()} "
                    f"batch {batch[:12]}; quantity/avg from file, "
                    "market price not in file")
            if snap is None:
                snap = StockHoldingSnapshot(
                    ticker=pos["ticker"], market="IDX",
                    currency="IDR",
                    quantity=pos["quantity_shares"],
                    avg_cost=pos["avg_cost"],
                    cost_basis=pos["cost_basis"],
                    last_price=None, price_date=None,
                    dividend_received=None, source_note=note)
                db.add(snap)
            else:
                snap.quantity = pos["quantity_shares"]
                snap.avg_cost = pos["avg_cost"]
                snap.cost_basis = pos["cost_basis"]
                snap.source_note = note
            updated.append(pos["ticker"])
    return {"updated_tickers": updated, "skipped": skipped,
            "warnings": warnings, "batch_fingerprint": batch}

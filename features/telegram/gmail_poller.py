"""Local Gmail poller on the Pi (Option C, Alex 27 Dec 2026).

True on-demand intake: the Telegram bot runs both existing pollers
(BCA incl. parser V2 + wide window, Jago/GoPay) locally against the
Gmail API with a gmail.readonly OAuth token stored owner-only on the
Pi. No cron, no agent. Parser functions below are a faithful port of
the VM pollers (hidden_files/gmail-bca-intake/poll.py +
poll_jago_gopay.py) -- do not fork behaviour; keep them in sync.

Draft-only/Confirm-only unchanged: this module only enqueues
normalized payloads via gmail_intake.enqueue_payload. Watermark and
processed hashes live in data/gmail-poller-<env>-state.json (0600),
seeded from the VM poller state at cutover so nothing re-queues.
Token file data/gmail-oauth-token.json (0600) holds client_id,
client_secret and refresh_token; values are never logged or printed.
Scope is gmail.readonly ONLY; a broader granted scope is refused.
"""
from __future__ import annotations

import base64
import hashlib
import html
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

from features.telegram.gmail_intake import _write_private, enqueue_payload
from features.telegram.write_api import bot_environment

JAKARTA = ZoneInfo("Asia/Jakarta")
READONLY_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
GMAIL_API = "https://gmail.googleapis.com/gmail/v1/users/me"
REDIRECT_URI = "http://127.0.0.1:8765/"

BCA_QUERY_TEMPLATES = (
    'from:bca@bca.co.id subject:"Internet Transaction Journal" newer_than:{days}d',
    'from:kartukreditbca@bca.co.id '
    'subject:"Credit Card Transaction Notification" newer_than:{days}d',
    'from:pasporbca@klikbca.com '
    'subject:"Informasi Transaksi Online - Debit BCA" newer_than:{days}d',
    'from:bca@bca.co.id subject:"Cash Withdrawal Successful" newer_than:{days}d',
)
JAGO_GOPAY_QUERY_TEMPLATES = (
    'from:noreply@jago.com newer_than:{days}d',
    'from:receipts@gotagihan.gojek.com newer_than:{days}d',
)


class GmailAuthError(RuntimeError):
    """Token missing/expired/revoked or scope wrong; user-actionable."""


def token_path() -> Path:
    raw = os.getenv("POCKET_LEDGER_GMAIL_TOKEN", "").strip()
    return Path(raw) if raw else Path("data/gmail-oauth-token.json")


def state_path(env: str | None = None) -> Path:
    raw = os.getenv("POCKET_LEDGER_GMAIL_POLLER_STATE", "").strip()
    if raw:
        return Path(raw)
    tag = "prod" if (env or bot_environment()) == "production" else "test"
    return Path(f"data/gmail-poller-{tag}-state.json")


def search_window(watermark: datetime, now: datetime) -> tuple[int, int, str | None]:
    """SEC-GMAIL-03 wide window, always on for the local poller
    (matches Production cron flags PL_GMAIL_WIDE_WINDOW=1 +
    PL_GMAIL_BCA_PARSER_V2=1)."""
    lag_days = max(0.0, (now - watermark).total_seconds() / 86400)
    days = min(30, max(2, int(lag_days) + 2))
    max_results = min(100, max(20, days * 20))
    warning = None
    if lag_days > 1:
        warning = (f"watermark lag {lag_days:.1f} hari; jendela pencarian "
                   f"dilebarkan ke {days}d/--max {max_results}")
    return days, max_results, warning

def sender_auth_verdict(headers, from_addr) -> str:
    """SEC-GMAIL-02 (27 Dec 2026): SPF/DKIM/DMARC verdict from
    Gmail's Authentication-Results. Keep in sync with VM poll.py.

    Only mx.google.com results are trusted (Gmail's own stamp;
    sender-supplied copies are ignored). Verified 27 Dec 2026
    against real mail: BCA, PasporBCA, kartukreditbca, Jago and
    GoPay receipts all dmarc=pass and/or aligned dkim=pass.
    - "fail": dmarc=fail, or dkim=fail and spf=fail -> no draft.
    - "pass": dmarc=pass, or dkim=pass aligned with From domain.
    - "unverified": anything else (missing/unparseable) -> draft
      is kept but visibly flagged; intake never breaks on this.
    """
    from_domain = (from_addr or "").rsplit("@", 1)[-1].strip().lower()
    results: dict[str, set] = {}
    dkim_aligned_pass = False
    for raw in headers or []:
        value = " ".join(str(raw).split())
        if not value.lower().startswith("mx.google.com"):
            continue
        for method in ("dkim", "spf", "dmarc"):
            for m in re.finditer(rf"\b{method}=([a-z]+)", value, re.I):
                results.setdefault(method, set()).add(m.group(1).lower())
        for m in re.finditer(
                r"dkim=pass[^;]*?header\.i=@([\w.-]+)", value, re.I):
            dom = m.group(1).lower()
            if from_domain == dom or from_domain.endswith("." + dom):
                dkim_aligned_pass = True

    def has(method, result):
        return result in results.get(method, set())

    if has("dmarc", "fail") or (has("dkim", "fail")
                                and has("spf", "fail")):
        return "fail"
    if has("dmarc", "pass") or dkim_aligned_pass:
        return "pass"
    return "unverified"


# SEC-GMAIL-05: mirror of gmail_intake.MAX_DRAFT_AMOUNT. Pollers
# pre-check so a rejected payload is skipped (watermark advances)
# instead of failing enqueue and wedging the watermark.
MAX_DRAFT_AMOUNT = 250_000_000


def payload_reject_reason(payload, now=None) -> str | None:
    amount = payload.get("amount")
    if amount is not None and amount > MAX_DRAFT_AMOUNT:
        return "amount_over_bound"
    tx_dt = datetime.fromisoformat(payload["tx_datetime"])
    if tx_dt > (now or datetime.now(JAKARTA)) + timedelta(days=1):
        return "future_datetime"
    return None


ALLOWED = {
    ("bca@bca.co.id", "Internet Transaction Journal"),
    ("kartukreditbca@bca.co.id", "Credit Card Transaction Notification"),
    ("pasporbca@klikbca.com",
     "Informasi Transaksi Online - Debit BCA [BERHASIL]"),
    ("bca@bca.co.id", "Cash Withdrawal Successful"),
}


def parse_amount(raw: str | None) -> int | None:
    if not raw:
        return None
    m = re.search(r"([0-9][0-9.,]*)", raw)
    if not m:
        return None
    value = m.group(1).rstrip(".,")
    if re.fullmatch(r"[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]{2})?", value):
        value = value.replace(",", "").split(".")[0]
    elif re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{3})+(?:,[0-9]{2})?", value):
        value = value.replace(".", "").split(",")[0]
    elif re.fullmatch(r"[0-9]+(?:[.,][0-9]{2})?", value):
        value = re.split(r"[.,]", value)[0]
    else:
        return None
    amount = int(value)
    return amount if amount > 0 else None


def table_fields(body: str) -> dict[str, str]:
    fields = {}
    for line in (body or "").splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 3 and cells[0]:
            fields[cells[0].lower()] = cells[-1]
    return fields


def label_value_fields(body: str) -> dict[str, str]:
    """Debit Online mail renders label and ': value' as separate
    single-cell table rows."""
    fields = {}
    label = None
    for line in (body or "").splitlines():
        line = line.strip()
        if not (line.startswith("|") and line.endswith("|")):
            continue
        cell = line.strip("|").strip()
        if not cell:
            continue
        if cell.startswith(":"):
            if label:
                fields[label] = cell[1:].strip()
            label = None
        else:
            label = cell.lower()
    return fields


def category_hint(text: str) -> str | None:
    low = text.lower()
    if any(w in low for w in ("restaurant", "food", "cafe", "coffee", "kopi", "makan")):
        return "Food"
    if any(w in low for w in ("indomaret", "alfamart", "supermarket", "grocer")):
        return "Groceries"
    if any(w in low for w in ("grab", "gojek", "bensin", "parkir", "tol")):
        return "Transport"
    return None


def parse_bca(source: str, subject: str, body: str, email_date: str,
              message_id: str) -> dict | None:
    """Return normalized payload, or None for failed/non-transaction mail."""
    source = (source or "").strip().lower()
    if (source, subject) not in ALLOWED:
        return None
    f = table_fields(body)
    message_hash = hashlib.sha256(message_id.encode()).hexdigest()
    destination_hint = None
    if subject == "Informasi Transaksi Online - Debit BCA [BERHASIL]":
        lf = label_value_fields(body)
        if (lf.get("transaksi") or "").strip().lower() != "debit online":
            return None
        merchant = lf.get("merchant")
        amount = parse_amount(lf.get("nilai transaksi"))
        raw_dt = (lf.get("waktu") or "").replace(" WIB", "").strip()
        try:
            tx_dt = datetime.strptime(raw_dt, "%d-%m-%Y %H:%M:%S").replace(tzinfo=JAKARTA)
        except ValueError:
            return None
        if not merchant or not amount:
            return None
        kind, hold = "expense", None
        account_hint, tx_label = "BCA", "Debit Online"
        description = f"Debit Online - {merchant}"
    elif subject == "Cash Withdrawal Successful":
        if (f.get("status") or "").lower() != "successful":
            return None
        if "cardless" not in (f.get("transfer type") or "").lower():
            return None
        raw_dt = (f.get("transaction date") or "").strip()
        try:
            tx_dt = datetime.strptime(raw_dt, "%d %b %Y %H:%M:%S").replace(tzinfo=JAKARTA)
        except ValueError:
            return None
        amount = parse_amount(f.get("amount"))
        if not amount:
            return None
        kind, hold = "transfer", None
        merchant = "Tarik Tunai Cardless"
        account_hint, tx_label = "BCA", "Cardless - Withdraw Cash"
        destination_hint = "KAS FISIK"
        description = "Tarik tunai cardless BCA"
    elif source == "kartukreditbca@bca.co.id":
        merchant = f.get("merchant / atm")
        amount = parse_amount(f.get("sejumlah"))
        raw_dt = (f.get("pada tanggal") or "").replace(" WIB", "").strip()
        try:
            tx_dt = datetime.strptime(raw_dt, "%d-%m-%Y %H:%M:%S").replace(tzinfo=JAKARTA)
        except ValueError:
            return None
        if not merchant or not amount:
            return None
        kind, hold = "expense", None
        account_hint, tx_label = "CC BCA", f.get("jenis transaksi") or "Credit Card"
        description = f"CC BCA - {merchant}"
    else:
        if (f.get("status") or "").lower() != "successful":
            return None
        raw_dt = (f.get("transaction date") or "").strip()
        try:
            tx_dt = datetime.strptime(raw_dt, "%d %b %Y %H:%M:%S").replace(tzinfo=JAKARTA)
        except ValueError:
            return None
        tx_label = f.get("transaction type") or f.get("transfer type") or "BCA"
        merchant = f.get("payment to")
        amount = parse_amount(
            f.get("total payment") or f.get("top up amount")
            or f.get("transfer amount") or f.get("amount"))
        account_hint = "BCA"
        if tx_label == "QRIS Payment" and merchant and amount:
            kind, hold = "expense", None
            description = f"QRIS Payment - {merchant}"
        elif "credit card" in tx_label.lower():
            kind = "repay"
            hold = None
            merchant = merchant or "Kartu Kredit BCA"
            description = f"{tx_label} - pembayaran tagihan CC"
        elif "flazz" in tx_label.lower():
            kind = "transfer"
            hold = None
            merchant = merchant or "Flazz"
            description = "Flazz Top Up"
        elif "transfer" in tx_label.lower():
            kind = "transfer"
            hold = None
            merchant = merchant or "Transfer BCA"
            description = tx_label
        else:
            kind = "hold"
            hold = f"Type '{tx_label}' is not mapped safely for an expense draft."
            merchant = merchant or tx_label
            description = tx_label
        if not amount:
            return None
    type_note = {
        "repay": "Credit-card payment = Repay, not Expense. Choose the liability.",
        "transfer": "Transfer: cek tujuan akun sendiri; kalau ke orang lain ganti Jenis ke Expense.",
    }.get(kind)
    if kind == "repay":
        destination_hint = "CC BCA"
    fingerprint_basis = "|".join([
        str(amount), tx_dt.date().isoformat(), (merchant or "").lower(),
        (account_hint or "").lower(),
    ])
    return {
        "source": source,
        "kind": kind,
        "message_hash": message_hash,
        "fingerprint": hashlib.sha256(fingerprint_basis.encode()).hexdigest()[:32],
        "amount": amount,
        "tx_datetime": tx_dt.isoformat(),
        "merchant": merchant,
        "description": description,
        "account_hint": account_hint,
        "destination_hint": destination_hint,
        "type_note": type_note,
        "category_hint": category_hint(f"{merchant} {description}") if kind == "expense" else None,
        "hold_reason": hold,
        "email_date": email_date,
        "tx_type_label": tx_label,
    }




MONTHS = {m: i + 1 for i, m in enumerate(
    ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli",
     "Agustus", "September", "Oktober", "November", "Desember"])}
# Jago also sends English month names (Alex sample 23 Dec 2026:
# "23 December 2026, 07:30 WIB" was skipped by Indonesian-only map).
MONTHS.update({m: i + 1 for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July",
     "August", "September", "October", "November", "December"])})


def _payload(source, kind, amount, tx_dt, merchant, description,
             account_hint, destination_hint, type_note, email_date,
             message_id, tx_label):
    basis = "|".join([str(amount), tx_dt.date().isoformat(),
                      (merchant or "").lower(), (account_hint or "").lower()])
    return {
        "source": source, "kind": kind,
        "message_hash": hashlib.sha256(message_id.encode()).hexdigest(),
        "fingerprint": hashlib.sha256(basis.encode()).hexdigest()[:32],
        "amount": amount, "tx_datetime": tx_dt.isoformat(),
        "merchant": merchant, "description": description,
        "account_hint": account_hint, "destination_hint": destination_hint,
        "type_note": type_note,
        "category_hint": category_hint(f"{merchant} {description}") if kind == "expense" else None,
        "hold_reason": None, "email_date": email_date,
        "tx_type_label": tx_label,
    }


def parse_jago_gopay(source, subject, body, email_date, message_id):
    body = body or ""
    if source == "noreply@jago.com":
        if subject == "Pemindahan dana antar Kantong":
            return None  # internal pocket move, never expense/income
        if subject.startswith("Kamu telah membayar ke "):
            merchant = html.unescape(subject[len("Kamu telah membayar ke "):]).strip(" 💸")
            m = re.search(r"Jumlah\s*\n\s*(Rp\s*[0-9][0-9.,]*)", body)
            d = re.search(r"Tanggal Transaksi\s*\n\s*(\d{1,2}) (\w+) (\d{4}), (\d{2}):(\d{2}) WIB", body)
            if not m or not d or "Status Transaksi" not in body or "Berhasil" not in body:
                return None
            amount = parse_amount(m.group(1))
            if not amount or d.group(2) not in MONTHS:
                return None
            tx_dt = datetime(int(d.group(3)), MONTHS[d.group(2)], int(d.group(1)),
                             int(d.group(4)), int(d.group(5)), tzinfo=JAKARTA)
            return _payload(source, "expense", amount, tx_dt, merchant,
                            f"Jago - {merchant}", "Jago - Monthly Tracker",
                            None, None, email_date, message_id, "Jago Payment")
        # Inline format (Alex sample 23 Dec 2026):
        # "Kamu telah membayar Rp 16.000 ke LONSAY DAN TEKWAN CI' YOT.
        #  Butuh bantuan? Silakan Tanya Jago di 1500 746."
        # May appear in subject or body; no Jumlah/Tanggal/Status block.
        inline = re.search(
            r"Kamu telah membayar\s+(Rp\s*[0-9][0-9.,]*)\s+ke\s+(.+?)"
            r"(?:\.\s+Butuh bantuan\?|\.\s*$|\n|$)",
            html.unescape(f"{subject}\n{body}"), re.IGNORECASE | re.MULTILINE)
        if inline:
            if "Status Transaksi" in body and "Berhasil" not in body:
                return None
            merchant = re.sub(r"\s+", " ", inline.group(2)).strip(" 💸.")
            amount = parse_amount(inline.group(1))
            if not amount or not merchant or len(merchant) > 120:
                return None
            d = re.search(r"Tanggal Transaksi\s*\n\s*(\d{1,2}) (\w+) (\d{4}), (\d{2}):(\d{2}) WIB", body)
            if d and d.group(2) in MONTHS:
                tx_dt = datetime(int(d.group(3)), MONTHS[d.group(2)],
                                 int(d.group(1)), int(d.group(4)),
                                 int(d.group(5)), tzinfo=JAKARTA)
            else:
                tx_dt = datetime.fromisoformat(email_date)
            return _payload(source, "expense", amount, tx_dt, merchant,
                            f"Jago - {merchant}", "Jago - Monthly Tracker",
                            None, None, email_date, message_id, "Jago Payment")
        if subject.startswith("Kamu telah menerima uang di Jago dari "):
            sender = subject[len("Kamu telah menerima uang di Jago dari "):].strip()
            m = re.search(r"menerima\s+(Rp[0-9][0-9.,]*)\s+dari", body)
            amount = parse_amount(m.group(1)) if m else None
            if not amount:
                return None
            tx_dt = datetime.fromisoformat(email_date)
            return _payload(source, "transfer", amount, tx_dt, sender,
                            f"Terima dari {sender} ke Jago", sender,
                            "Jago - Monthly Tracker",
                            "Transfer masuk: cek sumber akun sendiri; bukan Income kecuali gaji.",
                            email_date, message_id, "Jago Receive")
        return None
    if source == "receipts@gotagihan.gojek.com":
        if "receipt" not in subject.lower() or "SUCCESSFUL" not in body:
            return None
        d = re.search(r"SUCCESSFUL\s*\|\s*(\d{1,2} \w{3} \d{4}, \d{2}:\d{2})", body)
        t = re.search(r"\|\s*Total\s*\|\s*(Rp[0-9][0-9.,]*)\s*\|", body)
        p = re.search(r"\*\*(.+?) Payment Receipt\*\*", body)
        if not d or not t or not p:
            return None
        amount = parse_amount(t.group(1))
        if not amount:
            return None
        tx_dt = datetime.strptime(d.group(1), "%d %b %Y, %H:%M").replace(tzinfo=JAKARTA)
        product = p.group(1).strip()
        topup = any(w in product.lower() for w in ("flazz", "e-money", "emoney"))
        kind = "transfer" if topup else "expense"
        note = ("Top-up stored value = Transfer (termasuk admin fee di total); "
                "cek tujuan, jangan double-count saat dipakai.") if topup else None
        return _payload(source, kind, amount, tx_dt, product,
                        f"GoPay bills - {product}", "GoPay", None, note,
                        email_date, message_id, "GoPay Bills")
    return None




# -------------------------------------------------------------------
# Gmail API client (stdlib only) + HTML -> parser body conversion.
# The VM pollers consumed gws CLI body_text (markdown pipe tables).
# Raw Gmail bodies are HTML; html_to_body reproduces that shape:
# table rows become "| cell | cell |", blocks become lines, bold
# becomes **text** (GoPay receipt title).
class _BodyParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines: list[str] = []
        self._row: list[str] | None = None
        self._cell: list[str] | None = None
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self._skip += 1
        elif tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []
        elif tag == "br":
            self._emit("\n")
        elif tag in ("b", "strong"):
            self._emit("**")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head"):
            self._skip = max(0, self._skip - 1)
        elif tag in ("td", "th") and self._cell is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            cells = [c for c in self._row]
            if any(cells):
                self.lines.append("| " + " | ".join(cells) + " |")
            self._row = None
        elif tag in ("p", "div", "li", "h1", "h2", "h3", "h4"):
            self._emit("\n")
        elif tag in ("b", "strong"):
            self._emit("**")

    def _emit(self, text):
        if self._cell is not None:
            self._cell.append(text)
        elif self._row is None:
            self.lines.append(text)

    def handle_data(self, data):
        if self._skip:
            return
        if self._cell is not None:
            self._cell.append(data)
        elif self._row is None and data.strip():
            self.lines.append(data.strip())


def html_to_body(raw_html: str) -> str:
    parser = _BodyParser()
    parser.feed(raw_html or "")
    out = []
    for line in parser.lines:
        for piece in line.split("\n"):
            piece = piece.strip()
            if piece:
                out.append(piece)
    return "\n".join(out)


def _decode_part(data: str) -> str:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode(
        "utf-8", "replace")


def extract_body(payload: dict) -> str:
    """Prefer HTML (parsers expect table shape), fall back to plain."""
    plain = html_part = None
    stack = [payload or {}]
    while stack:
        part = stack.pop()
        mime = part.get("mimeType") or ""
        data = (part.get("body") or {}).get("data")
        if data and mime == "text/html" and html_part is None:
            html_part = _decode_part(data)
        elif data and mime == "text/plain" and plain is None:
            plain = _decode_part(data)
        stack.extend(part.get("parts") or [])
    if html_part:
        return html_to_body(html_part)
    return plain or ""


def _post_form(url: str, fields: dict) -> dict:
    req = urllib.request.Request(
        url, data=urllib.parse.urlencode(fields).encode(),
        headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise GmailAuthError(f"OAuth HTTP {exc.code}: {detail}") from exc
    except OSError as exc:
        raise GmailAuthError(f"OAuth network error: {exc}") from exc


def load_token_store(path: Path | None = None) -> dict:
    path = path or token_path()
    try:
        store = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise GmailAuthError(
            Gmail token is missing on the Pi. Run the OAuth setup first "
            "(scripts/gmail_oauth_setup.py).") from exc
    if not store.get("refresh_token"):
        raise GmailAuthError(
            Gmail refresh token is missing. Finish the OAuth consent "
            "first (the Check Gmail button will guide you).")
    return store


def access_token(store: dict | None = None) -> str:
    store = store or load_token_store()
    result = _post_form(TOKEN_URL, {
        "client_id": store.get("client_id", ""),
        "client_secret": store.get("client_secret", ""),
        "refresh_token": store.get("refresh_token", ""),
        "grant_type": "refresh_token",
    })
    scope = result.get("scope") or store.get("scope") or READONLY_SCOPE
    if set(scope.split()) != {READONLY_SCOPE}:
        raise GmailAuthError(
            "Scope token Gmail bukan gmail.readonly saja; ditolak. "
            "Revoke it, then consent again with the readonly scope.")
    token = result.get("access_token")
    if not token:
        raise GmailAuthError("Gmail refresh token failed; consent again "
                             "diperlukan.")
    return token


class GmailClient:
    def __init__(self, token: str | None = None):
        self._token = token or access_token()

    def _get(self, path: str, params: dict) -> dict:
        url = f"{GMAIL_API}{path}?{urllib.parse.urlencode(params)}"
        req = urllib.request.Request(
            url, headers={"Authorization": f"Bearer {self._token}"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise GmailAuthError(
                    "Token Gmail ditolak Google (expired/revoked). "
                    "Consent ulang diperlukan; watermark tidak maju."
                ) from exc
            raise RuntimeError(f"Gmail API HTTP {exc.code}") from exc
        except OSError as exc:
            raise RuntimeError(f"Gmail API network error: {exc}") from exc

    def list_ids(self, query: str, max_results: int) -> list[str]:
        data = self._get("/messages",
                         {"q": query, "maxResults": str(max_results)})
        return [m["id"] for m in data.get("messages") or []]

    def get_message(self, message_id: str) -> dict:
        data = self._get(f"/messages/{message_id}", {"format": "full"})
        raw_headers = (data.get("payload") or {}).get("headers") or []
        headers = {h.get("name", "").lower(): h.get("value", "")
                   for h in raw_headers}
        auth_results = [h.get("value", "") for h in raw_headers
                        if h.get("name", "").lower()
                        == "authentication-results"]
        from_raw = headers.get("from", "")
        m = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", from_raw)
        sent = datetime.fromtimestamp(
            int(data.get("internalDate", "0")) / 1000,
            tz=timezone.utc).astimezone(JAKARTA)
        return {
            "id": message_id,
            "from": (m.group(0) if m else from_raw).strip().lower(),
            "subject": headers.get("subject", "").strip(),
            "auth_results": auth_results,
            "sent": sent,
            "body": extract_body(data.get("payload") or {}),
        }


# -------------------------------------------------------------------
# State + run. State shape mirrors VM pollers per source so cutover
# seeding is a straight copy of watermark + processed_hashes.
def load_state(path: Path | None = None) -> dict:
    path = path or state_path()
    try:
        state = json.loads(path.read_text())
    except (OSError, ValueError):
        state = {}
    now = datetime.now(JAKARTA).isoformat()
    for key in ("bca", "jago_gopay"):
        state.setdefault(key, {"watermark": now, "processed_hashes": []})
    return state


def save_state(state: dict, path: Path | None = None) -> None:
    for key in ("bca", "jago_gopay"):
        hashes = state.get(key, {}).get("processed_hashes") or []
        state[key]["processed_hashes"] = sorted(hashes)[-1000:]
    _write_private(path or state_path(), json.dumps(state, indent=2))


def _run_source(client, templates, parser, entry, enqueue, path, state):
    watermark = datetime.fromisoformat(entry["watermark"])
    processed = set(entry.get("processed_hashes") or [])
    days, max_results, warning = search_window(
        watermark, datetime.now(JAKARTA))
    ids: dict[str, None] = {}
    for template in templates:
        for mid in client.list_ids(template.format(days=days), max_results):
            ids[mid] = None
    messages = []
    for mid in ids:
        msg = client.get_message(mid)
        if msg["sent"] > watermark:
            messages.append(msg)
    messages.sort(key=lambda m: m["sent"])
    queued = skipped = skipped_auth = skipped_invalid = 0
    for msg in messages:
        mh = hashlib.sha256(msg["id"].encode()).hexdigest()
        if mh not in processed:
            payload = parser(msg["from"], msg["subject"], msg["body"],
                             msg["sent"].isoformat(), msg["id"])
            if payload is None:
                skipped += 1
            elif sender_auth_verdict(msg.get("auth_results"),
                                     msg["from"]) == "fail":
                # SEC-GMAIL-02: explicit auth failure = spoof
                # signal; no draft, watermark still advances.
                skipped_auth += 1
            elif payload_reject_reason(payload):
                skipped_invalid += 1
            else:
                payload["sender_auth"] = sender_auth_verdict(
                    msg.get("auth_results"), msg["from"])
                enqueue(payload)
                queued += 1
            processed.add(mh)
        watermark = max(watermark, msg["sent"])
        entry["watermark"] = watermark.isoformat()
        entry["processed_hashes"] = sorted(processed)
        save_state(state, path)  # per message; failure never skips mail
    result = {"queued": queued, "skipped": skipped,
              "skipped_auth": skipped_auth,
              "skipped_invalid": skipped_invalid,
              "watermark": watermark.isoformat()}
    if warning:
        result["warning"] = warning
    return result


def run_all(client=None, enqueue=None, path: Path | None = None) -> dict:
    """Run BCA + Jago/GoPay once; result shape matches gmail_check
    format_summary ({bca: {...}, jago_gopay: {...}})."""
    path = path or state_path()
    state = load_state(path)
    save_state(state, path)
    enqueue = enqueue or enqueue_payload
    result: dict = {}
    try:
        client = client or GmailClient()
    except GmailAuthError as exc:
        return {"bca": {"error": str(exc)},
                "jago_gopay": {"error": str(exc)}}
    for key, templates, parser in (
            ("bca", BCA_QUERY_TEMPLATES, parse_bca),
            ("jago_gopay", JAGO_GOPAY_QUERY_TEMPLATES, parse_jago_gopay)):
        try:
            result[key] = _run_source(client, templates, parser,
                                      state[key], enqueue, path, state)
        except Exception as exc:  # per-source; other source still runs
            result[key] = {"error": str(exc)[:300]}
    return result

"""Option C local Gmail poller tests (stubbed Gmail, no network)."""
import base64
import json
import os
import stat
from datetime import datetime, timedelta

import pytest

from features.telegram import gmail_poller as gp
from features.telegram.gmail_poller import (
    GmailAuthError, extract_body, html_to_body, parse_bca,
    parse_jago_gopay, run_all,
)

BCA_HTML = """<html><body><table>
<tr><td>Status</td><td>:</td><td>Successful</td></tr>
<tr><td>Transaction Date</td><td>:</td><td>21 Dec 2026 12:56:39</td></tr>
<tr><td>Transaction Type</td><td>:</td><td>QRIS Payment</td></tr>
<tr><td>Payment to</td><td>:</td><td>ESB Restaurant Tech D</td></tr>
<tr><td>Total Payment</td><td>:</td><td>IDR 67,000.00</td></tr>
<tr><td>Reference No.</td><td>:</td><td>SECRETREF</td></tr>
</table></body></html>"""

DEBIT_HTML = """<html><body><p>TRANSAKSI BERHASIL</p><table>
<tr><td>Merchant</td></tr><tr><td>: Grab* A-TESTBOOKING01</td></tr>
<tr><td>Transaksi</td></tr><tr><td>: DEBIT ONLINE</td></tr>
<tr><td>Waktu</td></tr><tr><td>: 24-12-2026 10:07:52 WIB</td></tr>
<tr><td>Nilai Transaksi</td></tr><tr><td>: IDR 9.000</td></tr>
</table></body></html>"""

JAGO_HTML = """<html><body><p>Jumlah</p><p>Rp 80.000</p>
<p>Tanggal Transaksi</p><p>25 Desember 2026, 19:00 WIB</p>
<p>Status Transaksi</p><p>Berhasil</p></body></html>"""


def _b64(text):
    return base64.urlsafe_b64encode(text.encode()).decode()


def test_html_table_becomes_pipe_rows_and_parses():
    body = html_to_body(BCA_HTML)
    assert "| Status | : | Successful |" in body
    p = parse_bca("bca@bca.co.id", "Internet Transaction Journal", body,
                  "2026-12-21T12:56:44+07:00", "m1")
    assert p["kind"] == "expense" and p["amount"] == 67000
    assert "SECRETREF" not in str(p)


def test_debit_online_html_parses():
    p = parse_bca("PasporBCA@klikbca.com",
                  "Informasi Transaksi Online - Debit BCA [BERHASIL]",
                  html_to_body(DEBIT_HTML),
                  "2026-12-24T10:08:01+07:00", "m2")
    assert p["amount"] == 9000 and p["account_hint"] == "BCA"
    assert p["category_hint"] == "Transport"


def test_jago_html_parses():
    p = parse_jago_gopay("noreply@jago.com",
                         "Kamu telah membayar ke DEDY AYAM MAKRO",
                         html_to_body(JAGO_HTML),
                         "2026-12-25T19:00:00+07:00", "m3")
    assert p["amount"] == 80000 and p["kind"] == "expense"


def test_extract_body_prefers_html():
    payload = {"parts": [
        {"mimeType": "text/plain", "body": {"data": _b64("plain")}},
        {"mimeType": "text/html", "body": {"data": _b64(BCA_HTML)}},
    ]}
    assert "| Status |" in extract_body(payload)


class StubClient:
    def __init__(self, messages):
        self.messages = messages

    def list_ids(self, query, max_results):
        if "bca" in query or "klikbca" in query:
            return [m["id"] for m in self.messages
                    if m["from"].endswith(("bca.co.id", "klikbca.com"))]
        return [m["id"] for m in self.messages
                if m["from"] in ("noreply@jago.com",
                                 "receipts@gotagihan.gojek.com")]

    def get_message(self, message_id):
        return next(m for m in self.messages if m["id"] == message_id)


def _msg(mid, sender, subject, body, sent):
    return {"id": mid, "from": sender, "subject": subject,
            "body": body, "sent": sent}


def test_run_all_enqueues_dedupes_and_state_0600(tmp_path):
    now = datetime.now(gp.JAKARTA)
    sent = now - timedelta(minutes=5)
    messages = [
        _msg("a1", "bca@bca.co.id", "Internet Transaction Journal",
             html_to_body(BCA_HTML), sent),
        _msg("a2", "noreply@jago.com",
             "Kamu telah membayar ke DEDY AYAM MAKRO",
             html_to_body(JAGO_HTML), sent),
        _msg("a3", "evil@example.com", "Internet Transaction Journal",
             html_to_body(BCA_HTML), sent),
    ]
    enqueued = []
    path = tmp_path / "state.json"
    # seed watermark before messages
    gp.save_state({
        "bca": {"watermark": (now - timedelta(days=1)).isoformat(),
                "processed_hashes": []},
        "jago_gopay": {"watermark": (now - timedelta(days=1)).isoformat(),
                       "processed_hashes": []},
    }, path)
    result = run_all(client=StubClient(messages),
                     enqueue=enqueued.append, path=path)
    assert result["bca"]["queued"] == 1
    assert result["jago_gopay"]["queued"] == 1
    assert len(enqueued) == 2
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    # second run: watermark advanced, nothing re-queues
    result2 = run_all(client=StubClient(messages),
                      enqueue=enqueued.append, path=path)
    assert result2["bca"]["queued"] == 0
    assert result2["jago_gopay"]["queued"] == 0
    assert len(enqueued) == 2


def test_run_all_auth_error_clear_and_no_state_advance(tmp_path,
                                                        monkeypatch):
    path = tmp_path / "state.json"
    monkeypatch.setattr(gp, "GmailClient",
                        lambda: (_ for _ in ()).throw(
                            GmailAuthError("Token Gmail belum ada")))
    result = run_all(path=path)
    assert "Token Gmail" in result["bca"]["error"]
    assert "Token Gmail" in result["jago_gopay"]["error"]


def test_broader_scope_refused(monkeypatch):
    monkeypatch.setattr(gp, "_post_form", lambda url, fields: {
        "access_token": "x",
        "scope": gp.READONLY_SCOPE + " https://www.googleapis.com/"
                 "auth/gmail.modify"})
    with pytest.raises(GmailAuthError):
        gp.access_token({"client_id": "a", "client_secret": "b",
                         "refresh_token": "c"})



# SEC-GMAIL-02/05 (27 Dec 2026)
def test_sender_auth_verdict_and_bounds():
    real = ("mx.google.com; dkim=pass header.i=@bca.co.id; "
            "spf=pass smtp.mailfrom=bca@bca.co.id; dmarc=pass")
    assert gp.sender_auth_verdict([real], "bca@bca.co.id") == "pass"
    spoof = ("mx.google.com; dkim=fail; spf=fail; dmarc=fail")
    assert gp.sender_auth_verdict([spoof], "bca@bca.co.id") == "fail"
    assert gp.sender_auth_verdict([], "bca@bca.co.id") == "unverified"
    now = datetime.now(gp.JAKARTA)
    ok = {"amount": 9000,
          "tx_datetime": (now - timedelta(hours=1)).isoformat()}
    assert gp.payload_reject_reason(ok, now) is None
    assert gp.payload_reject_reason(
        dict(ok, amount=gp.MAX_DRAFT_AMOUNT + 1), now) == \
        "amount_over_bound"
    assert gp.payload_reject_reason(
        dict(ok, tx_datetime=(now + timedelta(days=2)).isoformat()),
        now) == "future_datetime"


def test_run_all_skips_auth_fail_and_invalid(tmp_path):
    now = datetime.now(gp.JAKARTA)
    sent = now - timedelta(minutes=5)
    spoof = _msg("s1", "bca@bca.co.id", "Internet Transaction Journal",
                 html_to_body(BCA_HTML), sent)
    spoof["auth_results"] = [
        "mx.google.com; dkim=fail; spf=fail; dmarc=fail"]
    good = _msg("s2", "bca@bca.co.id", "Internet Transaction Journal",
                html_to_body(BCA_HTML), sent)
    good["auth_results"] = [
        "mx.google.com; dkim=pass header.i=@bca.co.id; dmarc=pass"]
    enqueued = []
    path = tmp_path / "state.json"
    gp.save_state({
        "bca": {"watermark": (now - timedelta(days=1)).isoformat(),
                "processed_hashes": []},
        "jago_gopay": {"watermark": (now - timedelta(days=1)).isoformat(),
                       "processed_hashes": []},
    }, path)
    result = run_all(client=StubClient([spoof, good]),
                     enqueue=enqueued.append, path=path)
    assert result["bca"]["queued"] == 1
    assert result["bca"]["skipped_auth"] == 1
    assert enqueued[0]["sender_auth"] == "pass"

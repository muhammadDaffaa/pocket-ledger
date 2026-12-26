#!/usr/bin/env python3
"""Gmail readonly OAuth setup for Pocket Ledger on-demand intake.

Option C (Alex, 27 Dec 2026): token lives on the Pi, scope
gmail.readonly ONLY. Values are never printed. Flow:

1. Alex creates a Google Cloud OAuth client (Desktop app), enables
   Gmail API, downloads client_secret JSON, copies it to the Pi
   (scp via Tailscale -- never chat).
2. --client-secret PATH stores client_id/secret (0600) and prints
   the consent URL.
3. Alex opens the URL, approves readonly access. Browser redirects
   to http://127.0.0.1:8765/?code=... (page will not load -- that
   is expected). He sends that URL (or just the code) to his own
   Pocket Ledger TEST bot as:  /gmailauth <url-or-code>
   The bot exchanges it locally; the code is single-use and useless
   without the client secret on the Pi. Or: --code <url-or-code>.
4. --status verifies refresh works and scope is readonly only.
5. --revoke revokes the refresh token at Google and deletes the
   local token file.
6. --seed-state copies VM poller watermarks/hashes into the Pi
   state file at cutover so nothing re-queues.
"""
import argparse
import json
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from features.telegram.gmail_intake import _write_private
from features.telegram.gmail_poller import (
    READONLY_SCOPE, REDIRECT_URI, REVOKE_URL, TOKEN_URL,
    GmailAuthError, _post_form, access_token, load_token_store,
    state_path, token_path,
)


def _save_store(store: dict) -> None:
    _write_private(token_path(), json.dumps(store, indent=2))


def consent_url(client_id: str) -> str:
    params = {
        "client_id": client_id,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": READONLY_SCOPE,
        "access_type": "offline",
        "prompt": "consent",
    }
    return ("https://accounts.google.com/o/oauth2/v2/auth?"
            + urllib.parse.urlencode(params))


def exchange_code(raw: str) -> dict:
    """Exchange consent code/redirect URL; store refresh token 0600."""
    code = raw.strip()
    if "code=" in code:
        query = urllib.parse.urlparse(code).query or code.split("?", 1)[-1]
        code = urllib.parse.parse_qs(query).get("code", [""])[0]
    if not code:
        raise GmailAuthError("Kode consent kosong/tidak terbaca.")
    try:
        store = json.loads(token_path().read_text())
    except (OSError, ValueError) as exc:
        raise GmailAuthError(
            "Client secret belum disimpan di Pi "
            "(--client-secret dulu).") from exc
    result = _post_form(TOKEN_URL, {
        "client_id": store.get("client_id", ""),
        "client_secret": store.get("client_secret", ""),
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": REDIRECT_URI,
    })
    scope = result.get("scope", "")
    if set(scope.split()) != {READONLY_SCOPE}:
        raise GmailAuthError(
            f"Scope yang diberikan bukan readonly saja ({scope!r}); "
            "token tidak disimpan. Consent ulang.")
    if not result.get("refresh_token"):
        raise GmailAuthError(
            "Google tidak memberi refresh token; consent ulang "
            "(prompt=consent sudah dipasang).")
    store["refresh_token"] = result["refresh_token"]
    store["scope"] = scope
    _save_store(store)
    return {"ok": True, "scope": scope}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--client-secret", metavar="PATH")
    parser.add_argument("--code", metavar="CODE_OR_URL")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--revoke", action="store_true")
    parser.add_argument("--seed-state", action="store_true")
    parser.add_argument("--bca", metavar="PATH")
    parser.add_argument("--jago", metavar="PATH")
    parser.add_argument("--env", choices=("test", "production"),
                        default="test")
    args = parser.parse_args()
    try:
        if args.client_secret:
            raw = json.loads(Path(args.client_secret).read_text())
            inner = raw.get("installed") or raw.get("web") or raw
            if not inner.get("client_id") or not inner.get("client_secret"):
                raise GmailAuthError("File client secret tidak valid.")
            try:
                store = json.loads(token_path().read_text())
            except (OSError, ValueError):
                store = {}
            store["client_id"] = inner["client_id"]
            store["client_secret"] = inner["client_secret"]
            _save_store(store)
            print("Client tersimpan (0600). Buka URL consent ini, "
                  "approve akses READ-ONLY Gmail:")
            print(consent_url(inner["client_id"]))
            print("Setelah approve, browser redirect ke "
                  "127.0.0.1:8765 (tidak akan terbuka -- normal). "
                  "Kirim URL itu ke bot TEST: /gmailauth <url>")
        elif args.code:
            print(json.dumps(exchange_code(args.code)))
        elif args.status:
            store = load_token_store()
            access_token(store)
            print(json.dumps({"ok": True, "scope": store.get("scope"),
                              "token_file": str(token_path())}))
        elif args.revoke:
            store = load_token_store()
            _post_form(REVOKE_URL, {"token": store["refresh_token"]})
            token_path().unlink()
            print(json.dumps({"ok": True, "revoked": True}))
        elif args.seed_state:
            if not args.bca or not args.jago:
                raise GmailAuthError("--seed-state butuh --bca dan --jago")
            state = {
                "bca": json.loads(Path(args.bca).read_text()),
                "jago_gopay": json.loads(Path(args.jago).read_text()),
            }
            target = state_path(args.env)
            _write_private(target, json.dumps(state, indent=2))
            print(json.dumps({
                "ok": True, "state_file": str(target),
                "bca_watermark": state["bca"].get("watermark"),
                "jago_gopay_watermark":
                    state["jago_gopay"].get("watermark")}))
        else:
            parser.print_help()
            return 2
    except GmailAuthError as exc:
        print(json.dumps({"error": str(exc)}))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

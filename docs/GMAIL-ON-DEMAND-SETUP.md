# 📬 Setup Gmail On-Demand ("Cek Gmail") — Step by Step

Fitur ini bikin bot Telegram Pocket Ledger bisa membaca email transaksi
bank dari Gmail kamu **hanya saat kamu tap tombol "🔍 Cek Gmail"** —
tanpa cron polling, tanpa draft datang sendiri. Setiap transaksi yang
ketemu jadi **draft** di Telegram; tidak ada yang tercatat sebelum kamu
tap **Confirm** (draft-only, Confirm-only, tidak pernah auto-write).

Akses Gmail yang dipakai **read-only** (`gmail.readonly`): bot tidak
bisa mengirim, menghapus, atau mengubah email kamu.

## Prasyarat

- Server sendiri yang jalan 24 jam (Raspberry Pi / VPS / mini PC)
  dengan Pocket Ledger + bot Telegram sudah terpasang
  (lihat [README](../README.md) dan [Deployment](DEPLOYMENT.md)).
- Bot Telegram sendiri dari [@BotFather](https://t.me/BotFather).
- Akun Google/Gmail sendiri — email transaksi bank harus masuk ke
  Gmail ini.
- Akun bank/e-wallet dengan format email yang didukung (lihat
  [Format yang didukung](#format-email-yang-didukung)).

Biaya: **gratis**. Gmail API di Standard Tier tidak menghasilkan
tagihan dan tidak butuh billing account/kartu kredit.

## Langkah 1 — Buat project Google Cloud + enable Gmail API

1. Buka [Google Cloud Console](https://console.cloud.google.com/).
2. Buat project baru (atau pakai yang sudah ada), misalnya
   `pocket-ledger-gmail`.
3. Menu **APIs & Services → Library**, cari **Gmail API**, klik
   **Enable**.

> ⚠️ Gmail API, OAuth consent screen (Langkah 2), dan OAuth client
> (Langkah 3) harus berada di **project yang sama**. Cek project
> picker di kiri atas Console sebelum tiap langkah — gampang sekali
> tanpa sadar mengkonfigurasi project lain (mis. "My First Project").

## Langkah 2 — OAuth consent screen (Google Auth Platform)

1. Menu **APIs & Services → OAuth consent screen**. Di tampilan baru
   Google ini terbuka sebagai **Google Auth Platform** dengan menu
   **Branding / Audience / Clients / Data Access**.
2. **Branding** — isi field wajib:
   - App name, mis. `Pocket Ledger`. **Jangan pakai kata "Gmail" /
     "Google" di nama app** — itu trademark Google dan bisa
     memblokir publish.
   - User support email: email kamu.
   - Developer contact information: email kamu.
   - **Jangan upload logo** — logo memicu kewajiban verifikasi
     Google.
   - Bagian **App domain** (tidak ditandai wajib, tapi sebenarnya
     wajib untuk publish — lihat catatan di bawah):
     - Application home page: URL publik app/repo kamu, mis.
       `https://github.com/<username>/pocket-ledger`
     - Application privacy policy link: URL di domain yang sama,
       mis. `https://github.com/<username>/pocket-ledger#privacy`
     - Application terms of service link: kosongkan.
     - **Authorized domains → + Add domain**: domain dari dua URL
       di atas, mis. `github.com`.
   - Klik **Save**, tunggu notifikasi tersimpan.
3. **Data Access → Add or remove scopes** — tambahkan **hanya**
   scope ini:
   `https://www.googleapis.com/auth/gmail.readonly`

   > ⚠️ Jangan tambahkan scope lain. Kode Pocket Ledger menolak token
   > dengan scope lebih luas dari `gmail.readonly`.
4. **Audience** — User type **External**, tambahkan email Gmail kamu
   sendiri sebagai **test user**.
5. Masih di **Audience**: **Publish app → Confirm** sampai status
   **In production**.
   Ini penting: selama status app masih **Testing**, refresh token
   kedaluwarsa dalam **7 hari** dan kamu harus consent ulang tiap
   minggu. App tidak perlu diverifikasi Google untuk pemakaian
   sendiri — saat consent nanti muncul layar peringatan
   *"Google hasn't verified this app"*, klik **Advanced → Continue**.

> ⚠️ **Tombol Publish app disabled?** Pesannya: *"To publish your
> app, you must complete your configuration on the Branding page."*
> Walaupun field bertanda `*` sudah lengkap dan ter-save, Google
> tetap mengunci tombol ini sampai bagian **App domain** di Branding
> terisi: home page + privacy policy link + authorized domain yang
> cocok (Langkah 2.2). Nama app yang mengandung "Gmail"/"Google"
> juga bisa memblokir. Isi ketiganya, Save, lalu balik ke Audience.

## Langkah 3 — Buat OAuth client (Desktop app)

1. Menu **Google Auth Platform → Clients → Create client**
   (atau **APIs & Services → Credentials → Create Credentials →
   OAuth client ID**). Pastikan masih di project yang sama.
2. Application type: **Desktop app**. Beri nama bebas, mis.
   `Pocket Ledger Pi`.
3. **Download JSON** client secret-nya.

File JSON ini rahasia. Jangan kirim lewat chat/email, jangan commit
ke Git.

## Langkah 4 — Copy client JSON ke server + jalankan setup

Copy file JSON ke server kamu (scp/Tailscale/USB — jalur aman apa pun
selain chat), lalu dari folder Pocket Ledger di server:

```bash
.venv/bin/python scripts/gmail_oauth_setup.py --client-secret <path-ke-file-json>
```

Script menyimpan client secret dengan permission `0600` dan mencetak
**URL consent**.

## Langkah 5 — Consent + kirim redirect URL ke bot

1. Buka URL consent di browser, login dengan akun Gmail yang menerima
   email bank, approve akses **read-only**.
2. Browser akan redirect ke `http://127.0.0.1:8765/?code=...` dan
   halamannya tidak terbuka — **itu normal**.
3. Copy URL redirect itu utuh, lalu kirim ke bot Telegram kamu:

   ```
   /gmailauth <url-redirect>
   ```

   Bot menukar code-nya secara lokal di server (code single-use,
   tidak berguna tanpa client secret di server), memverifikasi scope
   persis `gmail.readonly`, menyimpan refresh token dengan permission
   `0600`, dan menghapus pesan kamu.

   Alternatif tanpa bot: jalankan di server
   `.venv/bin/python scripts/gmail_oauth_setup.py --code <url-redirect>`.

4. Cek status token kapan saja (tanpa menampilkan nilai token):

   ```bash
   .venv/bin/python scripts/gmail_oauth_setup.py --status
   ```

## Langkah 6 — Aktifkan tombol di bot

Set dua environment variable ini di env bot Telegram kamu, lalu
restart bot:

```bash
POCKET_LEDGER_GMAIL_ON_DEMAND=1
POCKET_LEDGER_GMAIL_LOCAL=1
```

- `POCKET_LEDGER_GMAIL_ON_DEMAND=1` — menampilkan tombol
  **🔍 Cek Gmail** (hanya untuk user utama di allowlist; user lain
  tidak melihat dan tidak bisa memakai tombol ini).
- `POCKET_LEDGER_GMAIL_LOCAL=1` — tombol menjalankan poller Gmail
  lokal di server ini (mode on-demand sebenarnya).

Kalau tombol belum muncul, tap **Refresh** di menu bot.

## Langkah 7 — Tap pertama

1. Tap **🔍 Cek Gmail**.
2. Bot menjalankan kedua poller (BCA + Jago/GoPay) sekali, lalu
   membalas ringkasan: draft baru per sumber, watermark terakhir,
   dan peringatan kalau watermark tertinggal lebih dari sehari.
3. Draft yang ketemu muncul satu per satu — edit field-nya kalau
   perlu, lalu **Confirm** untuk mencatat atau **Cancel** untuk
   membuang.

Catatan watermark: poller hanya mengambil email **setelah**
watermark terakhir, jadi transaksi lama sebelum setup tidak akan
di-backfill. Jendela pencarian mengikuti watermark (maks. 30 hari),
jadi kalau kamu lupa tap beberapa hari, sekali tap semua transaksi
yang tertinggal tetap ketarik — tidak ada yang hilang.

Transaksi yang nominal/merchant/tanggalnya sama persis dengan yang
sudah tercatat akan muncul sebagai draft dengan **peringatan
transaksi berulang** (duplicate warning), bukan dibuang diam-diam:
Confirm pertama hanya menampilkan peringatan, Confirm kedua yang
mencatat. Email yang sama tidak bisa tercatat dobel (dedupe per
message).

## Format email yang didukung

| Sumber | Format | Jadi draft |
|---|---|---|
| BCA | Internet Transaction Journal (`bca@bca.co.id`) | Expense/Transfer dari BCA |
| BCA | Credit Card Transaction Notification (`kartukreditbca@bca.co.id`) | Expense dari kartu kredit BCA |
| BCA | Debit Online (`PasporBCA@klikbca.com`, subjek "Informasi Transaksi Online - Debit BCA [BERHASIL]") | Expense dari BCA |
| BCA | Cardless cash withdrawal (subjek "Cash Withdrawal Successful") | Transfer BCA → kas fisik |
| Jago | Notifikasi pembayaran merchant | Expense dari Jago |
| Jago | Terima dari GoPay | Transfer |
| GoPay | Receipt bayar tagihan/pulsa | Expense (parsial — GoPay tidak mengirim email untuk semua transaksi) |

Pengirim di luar daftar ini tidak pernah jadi draft.

## Troubleshooting

- **Tombol tidak muncul** — pastikan kedua env flag ter-set di env
  bot (bukan cuma di shell), bot sudah direstart, lalu tap Refresh.
  Tombol hanya untuk user utama.
- **Publish app disabled** — Branding belum lengkap menurut Google:
  isi App domain (home page + privacy policy + authorized domain),
  pastikan nama app tidak mengandung "Gmail"/"Google", jangan
  upload logo, Save, lalu publish dari Audience (Langkah 2).
- **Error token belum ada / expired / revoked** — ulangi Langkah 4–5.
  Kalau refresh token mati tiap 7 hari, app OAuth kamu masih status
  **Testing** — publish ke **In production** (Langkah 2.5), lalu
  consent ulang sekali.
- **Scope ditolak** — token punya scope lebih luas dari
  `gmail.readonly`. Hapus scope lain di consent screen, revoke akses
  lama (lihat di bawah), consent ulang.
- **Draft tidak muncul padahal ada transaksi** — cek email transaksinya
  benar-benar masuk Gmail dan formatnya ada di tabel di atas; cek
  ringkasan watermark dari tap terakhir; transaksi sebelum watermark
  tidak diambil.
- **Gmail API error saat tap** — watermark tidak maju melewati email
  yang gagal, jadi tap ulang saja nanti; tidak ada email yang hilang.

## Cabut akses (revoke)

```bash
.venv/bin/python scripts/gmail_oauth_setup.py --revoke
```

Perintah ini mencabut token di Google dan menghapus file token lokal.
Alternatif manual: [myaccount.google.com](https://myaccount.google.com)
→ **Security → Third-party access** → hapus akses app kamu.

## Catatan keamanan

- Scope hanya `gmail.readonly` — bot tidak bisa mengirim/menghapus
  email, dan kode menolak scope yang lebih luas.
- Client secret, refresh token, dan state poller disimpan permission
  `0600` di server kamu; nilai token tidak pernah dicetak ke log.
- **Jangan pernah membagikan** file client JSON atau token ke siapa
  pun — setiap pengguna membuat OAuth client-nya sendiri.
- Draft hanya bisa di-Confirm oleh user utama; tidak ada auto-write.
- Nomor kartu/OTP di email diredaksi sebelum draft ditampilkan.

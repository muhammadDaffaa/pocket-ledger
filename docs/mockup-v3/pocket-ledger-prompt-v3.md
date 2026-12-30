# Pocket Ledger Mini App: REBUILD UI (bukan restyle)

## Masalah hasil sebelumnya
Cuma Home yang disentuh, itu pun ditumpuk di atas UI lama: kartu Accounts, Liabilities, Monthly, Allocation, Savings masih ada. Insight masih halaman panjang penuh teks. Jangan ulangi.

## Mandat
- pocket-ledger-mockup-v3.html adalah SPEC (layout, warna, font, tab). Mockup lama dan design system lama DIBUANG: warna, font, tab, komponen, CSS.
- "Fitur dipertahankan" = masih bisa diakses, boleh pindah tempat.
- Komponen baru, token baru, hapus CSS lama setelah layar pindah.

## Aman
- Logic write, queue, dan Confirm tidak diubah.
- Kerja di branch baru dari feature/telegram-miniapp. Deploy DEVTEST saja; Production hanya kalau gua bilang go.
- Angka dari API. Angka mockup cuma contoh (garis tren ilustrasi); jangan di-commit.

## Visual
Light dan dark setara (lihat bagian Tema). Dark: bg #0d0f14, surface #171a22, aksen #8b8cff, hijau #3ddc97, merah #ff6b6b, amber #ffb547. Font Manrope self-host (disetujui). Chart SVG sendiri. Icon SVG, tanpa emoji. Sentuh min 44px.

## Struktur
Tab: Beranda | Insight | + | Transaksi | Dompet.
- Beranda: hero saldo + tren + aman per hari; "Perlu perhatian" (maks 3, hilang kalau kosong); tagihan dan transaksi terakhir (tanpa Correction). Tidak ada kartu lain.
- Insight: segmented Arus | Budget | Utang & target. Satu layar satu pertanyaan, maks 3 kartu.
  - Arus: masuk vs keluar, banding siklus lalu di hari ke-N, kategori (tap = daftar transaksinya).
  - Budget: ber-budget dan belum ber-budget DIPISAH.
  - Utang & target: progres lunas, limit CC, alokasi, tabungan.
- Transaksi: grup per tanggal, search, filter jadi chip, Correction disembunyikan default, hapus lewat swipe/sheet + konfirmasi.
- Dompet: utang, akun, target, alokasi, Journey, Pengaturan.
- Tambah: bottom sheet. Nominal besar, tipe, akun, kategori chip, catatan. "Paid with", tanggal, periode masuk "Lainnya". Tombol nempel bawah, aman dari keyboard.

## Aturan data dan insight
1. BUDGET: UI sekarang menunjukkan 142% (Rp6.241.555 vs Rp4.390.190). Dugaan: pembilang = semua pengeluaran, pembagi = hanya 3 kategori ber-budget. Verifikasi di backend, laporkan, ubah hanya setelah disetujui.
2. Kategori tanpa ceiling = "belum ada budget", bukan "over by".
3. Satu basis waktu: siklus gajian (25). Jangan campur dengan bulan kalender.
4. Aman per hari = (saldo tersedia - tagihan jatuh tempo sebelum gajian) / sisa hari.
5. Peringatkan kalau tagihan CC > saldo tersedia.
6. Chart hanya menampilkan periode yang ada datanya; kurang dari 2 = "belum cukup data", bukan garis nol.
7. Jangan sebut selisih masuk-keluar "surplus" tanpa konteks: transfer dan bayar utang tidak termasuk.
8. Buang paragraf penjelasan dan "Data table"; taruh di ikon info.

## Cara kerja
Fase 0 (read-only): petakan tiap elemen mockup ke endpoint, cek dugaan no. 1, daftar komponen lama yang akan dihapus. STOP, tunggu SETUJU.
Lalu: (1) token + nav, (2) Beranda, (3) Insight, (4) Transaksi + Tambah, (5) Dompet + Pengaturan.
Tiap fase: build + test, screenshot 390px DISANDINGKAN dengan mockup, daftar semua perbedaan, STOP.

## Tema
- Opsi: Sistem (default) | Terang | Gelap. "Sistem" ikut Telegram colorScheme + event themeChanged.
- Semua warna dari token; nilai light ada di CSS mockup. Cek kontras di dua tema.

## Animasi (tanpa library)
- Kartu fade-up bertahap, bar tumbuh, garis chart tergambar, angka hero count-up (sekali, bukan tiap render).
- Indikator tab bergeser, bottom sheet slide-up, baris swipe, tombol mengecil saat ditekan.
- Skeleton saat loading; feedback sukses setelah Confirm + Telegram HapticFeedback.
- Durasi 150-600 ms, hanya transform/opacity/stroke, hormati prefers-reduced-motion.

## Insight tambahan (dihitung backend, endpoint read-only)
- Kekayaan bersih + perubahan antar siklus.
- Proyeksi pengeluaran akhir siklus (muncul setelah 7 hari data, diberi label perkiraan).
- 3 pengeluaran terbesar dan kategori paling naik.
- Tagihan rutin vs belanja harian.
- Kalender tagihan 30 hari + peringatan kas kurang.
- Perkiraan lunas tiap utang (label perkiraan).
- Dana cadangan cukup berapa hari (dari rata-rata belanja harian, tanpa cicilan).
- Pengeluaran per penginput (gua / istri), hanya kalau datanya ada.
- Tiap insight: satu kalimat + angka + tombol ke detail. Data kurang = jangan ditampilkan.

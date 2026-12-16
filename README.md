# Monitor Trading Binance Futures DEMO — untuk Laptop Windows

Program kecil (Python, stdlib saja, tanpa instalasi tambahan) yang memantau
posisi demo Binance tiap 45 detik: memastikan TP/SL aktif, menggeser SL ke
breakeven, menutup posisi saat momentum berbalik, dan membuka posisi baru
hanya dari setup A-grade — mengikuti semua aturan di
`Prompt-Trading-Futures-Binance.md`.

Dua cara menjalankan: di **laptop Windows** (bagian bawah) atau di
**Northflank Sandbox gratis** supaya laptop tidak harus selalu menyala
(lihat bagian "Deploy ke Northflank Sandbox").

> **DEMO secara default — LIVE hanya atas perintah eksplisit Ayah**
> (v1.7.0, 13 Des 2026). Tanpa `MONITOR_LIVE_MODE=true`, program menolak
> start bila base URL bukan `demo-fapi.binance.com` atau
> `testnet.binancefuture.com` (host produksi ditolak mentah-mentah).
> Dengan `MONITOR_LIVE_MODE=true`, host WAJIB `fapi.binance.com` —
> host demo/testnet ditolak (fail-closed dua arah). Di live, entry
> default MATI sampai `MONITOR_ENTRIES_ENABLED=true` diset eksplisit,
> dan `MONITOR_DAILY_LOSS_LIMIT_USDT` menghentikan entry baru bila PnL
> harian menyentuh −limit.
>
> **Hedge Mode didukung** (v1.7.5, 13 Des 2026): mode posisi akun
> dideteksi otomatis saat startup + berkala
> (`GET /fapi/v1/positionSide/dual`) dan dicatat di log startup + DIAG.
> Override darurat: `MONITOR_POSITION_MODE=hedge|oneway|auto`
> (default `auto`). Di Hedge semua order membawa `positionSide`
> LONG/SHORT tanpa `reduceOnly`; di One-way parameter seperti dulu.
>
> **Entry LIMIT + S/R + EMA mode Normal** (v1.7.7, 15 Des 2026):
> mode Normal tidak lagi buka posisi di harga market — entry
> pakai LIMIT (GTC) di support terdekat (LONG) / resistance
> terdekat (SHORT), TP di resistance/support terdekat (min 0,5%,
> maks 5% dari entry; fallback TP 2,5% / SL 2%), dengan veto tren
> EMA 9/20/50/200 di 5m, 15m, 1h, 4h. Order LIMIT yang tidak
> terisi dalam 30 menit dibatalkan otomatis.
>
> **Gerbang candle 1h dihapus** (v1.7.8, 16 Des 2026, perintah
> Irma): LONG tidak lagi wajib candle 1h hijau, SHORT tidak lagi
> wajib candle 1h merah. Skor diseimbangkan: MA7 15m 35 poin,
> RSI 1h 20 poin, maks tetap 100. Mode Scalp tidak berubah
> (konfirmasi 15m tetap wajib).

## Yang dibutuhkan

- Laptop Windows 10/11, Python 3.11+ (centang **Add Python to PATH** saat instal).
- Akun Binance dengan Demo Trading aktif (demo web sudah berjalan di laptop ini).
- Koneksi internet. Monitor harus jalan dari laptop ini (IP Indonesia) —
  dari server luar negeri, Binance demo memblokir akses (HTTP 451).

## Langkah 1 — Buat API key demo

1. Buka **demo.binance.com** di browser, login seperti biasa.
2. Klik ikon akun → **API Management** → **[Create API]**, beri nama misal `monitor-laptop`.
3. Aktifkan: **Enable Reading** + **Enable Futures**.
4. **Enable Withdrawals HARUS MATI.**
5. Aktifkan **Restrict access to trusted IPs only**, isi dengan IP publik laptop:
   buka https://ifconfig.me di browser laptop, salin angka IP-nya.
6. Simpan **API key** dan **secret** yang muncul (secret hanya tampil sekali).
   **Jangan kirim keduanya lewat chat / email / screenshot.**

## Langkah 2 — Isi config

1. Salin seluruh folder ini ke laptop (misal `C:\binance-demo-monitor\`).
2. Salin file log simulasi terbaru `sim-50-usdt.md` dari folder
   `workspace/goals/demo-five-coin-positions/hidden_files/` ke folder ini,
   supaya saldo virtual lanjut dari angka terakhir (per 21 Nov 2026 09:29 WIB:
   **73,36 USDT**).
3. Salin `config.example.ini` menjadi `config.ini`, lalu isi:
   - `API_KEY` dan `API_SECRET` dari langkah 1.
   - `INITIAL_VIRTUAL_BALANCE` = saldo virtual terakhir di `sim-50-usdt.md`.
   - Biarkan `READ_ONLY = true` untuk hari pertama (lihat langkah 4).
4. Jangan pernah membagikan `config.ini`.

## Langkah 3 — Uji koneksi dulu

Buka Command Prompt di folder ini, jalankan:

```
python monitor.py --config config.ini --check
```

Harus muncul `CHECK OK: demo-fapi.binance.com | ... simbol`.
Kalau muncul `HTTP 451`, berarti IP laptop diblokir — periksa koneksi/VPN
(jangan pakai VPN untuk menyamarkan lokasi). Kalau `401`, API key salah.

## Langkah 4 — Pasang & jalankan (mode baca-saja dulu)

Klik kanan `setup-laptop.bat` → **Run as administrator**. Script akan:

- Cek Python, buat folder `logs`, siapkan `config.ini` bila belum ada.
- Mendaftarkan Scheduled Task **BinanceDemoMonitor**: jalan otomatis saat
  logon, restart sendiri sampai 3x bila crash, tanpa batas waktu.

Hari pertama monitor jalan dalam **mode baca-saja**: hanya membaca posisi
dan order, menulis log perbandingan, **tidak mengirim order apa pun**.
Bandingkan isi `logs\monitor-YYYY-MM-DD.log` dengan yang terlihat di browser
demo — posisi, TP/SL, dan PnL harus cocok. Loop browser 10 menit
**tetap jalan** selama masa uji ini.

## Langkah 5 — Pindah ke mode trading

Kalau 1 hari baca-saja sudah cocok dan stabil:

1. Jalankan `stop-monitor.bat` (monitor berhenti di tick berikutnya).
2. Di `config.ini`, ubah `READ_ONLY = false`.
3. Jalankan lagi `setup-laptop.bat` sebagai Administrator.
4. Awasi log 1-2 jam pertama: setiap posisi baru harus langsung punya
   TP+SL aktif (tercatat di log). Kalau ada `KRITIS: TP/SL gagal 5x`,
   hentikan monitor dan periksa koneksi/API key — posisi dibiarkan terbuka,
   tidak ditutup otomatis karena TP/SL gagal.

## Deploy ke Northflank Sandbox (gratis, tanpa kartu) — tanpa laptop menyala

Sandbox gratis Northflank: 2 service, 2 jobs, 1 database, sampai
$20/bulan resources, **selalu nyala, tidak tidur**. Monitor ini memakai
1 service ukuran terkecil (`nf-compute-50`: 0,5 vCPU · 1 GB = $12/bulan,
masuk jatah gratis) + volume 1 GiB (~$0,12/bulan, masuk jatah gratis).
Cek pemakaian di dashboard Northflank secara berkala; kalau melewati
$20/bulan, Northflank menagih pay-as-you-go — pasang spend limit bila
ada.

> **Baca dulu — 4 peringatan jujur sebelum daftar:**
> 1. **Kartu:** halaman harga Northflank menyatakan Sandbox tanpa kartu,
>    tapi ada laporan pengguna (2026) yang diminta kartu saat signup
>    sebagai verifikasi anti-abuse. Kalau saat daftar diminta kartu:
>    **BERHENTI, jangan masukkan kartu**, laporkan ke Keen — fallback:
>    Railway trial (service ke-5, region Singapura).
> 2. **Tanpa IP statis di Sandbox:** API key demo **tidak bisa**
>    di-whitelist IP (IP keluar Northflank berubah-ubah). Perlindungan
>    yang tersisa: **Withdrawals MATI** + key hanya untuk akun **demo**
>    (tidak ada dana asli) + rotate key berkala.
> 3. **Insiden keamanan Northflank 30 Okt 2026:** Northflank meminta
>    pelanggan menganggap semua environment variable telah didekripsi.
>    Karena itu buat API key demo **setelah** deploy (atau rotate bila
>    key dibuat sebelum tanggal itu), dan rotate lagi bila ada insiden
>    baru.
> 4. **Region tidak bisa diubah** setelah project dibuat — pilih
>    **Asia Southeast (Singapura)** sejak awal. Kalau tidak tersedia di
>    Sandbox, pakai **Europe West Frankfurt**. Jangan pernah pilih
>    region AS: demo API diblokir dari IP AS (HTTP 451).

### Langkah 1 — Signup

Daftar di northflank.com (paling mudah: **Sign in with GitHub** akun
`bg-dw`, atau email). Pilih **Sandbox Free**. Jangan masukkan kartu
bila diminta (lihat peringatan 1 di atas).

### Langkah 2 — Buat project

Dashboard → **Create project** → nama misal `binance-demo-monitor` →
target **Northflank Cloud** → region **Asia Southeast** (Singapura) →
**Create project**.

### Langkah 3 — Push folder ini ke repo GitHub privat

Buat repo privat baru (misal `bg-dw/binance-demo-monitor`), push file:
`monitor.py`, `probe-demo-api.py`, `Dockerfile`, `.dockerignore`,
`config.example.ini`, `README.md`.
**JANGAN** push `config.ini`, `state.json`, `sim-50-usdt.md`, `logs/`,
file `STOP` (sudah ada di `.dockerignore`).

### Langkah 4 — Buat service (worker, tanpa port publik)

Di project → **Create service** → **Combined service** → nama
`demo-monitor` → pilih repo + branch `main` → Build type
**Dockerfile** → **jangan tambah port publik** (monitor ini worker
latar belakang, tanpa HTTP) → compute plan terkecil `nf-compute-50`
(0,5 vCPU · 1 GB) → 1 instance.

### Langkah 5 — Volume persisten (supaya saldo virtual tidak hilang)

Buat volume **1 GiB**, mount path **`/app/data`**. Di sinilah
`state.json`, `sim-50-usdt.md`, dan `logs/` tinggal. Tanpa volume,
saldo virtual kembali ke angka awal setiap kali container restart.

### Langkah 6 — Secrets (environment variable)

Service → Environment → buat secret group / runtime variables:

| Key | Nilai |
|---|---|
| `BINANCE_API_KEY` | (isi setelah langkah 8) |
| `BINANCE_API_SECRET` | (isi setelah langkah 8) |
| `MONITOR_INITIAL_VIRTUAL_BALANCE` | saldo virtual **terakhir** di `sim-50-usdt.md` (cek file log simulasi terbaru — angkanya bergerak selama loop browser jalan) |
| `MONITOR_READ_ONLY` | `true` (hari pertama; lihat langkah 9) |

Jangan isi kredensial di repo, Dockerfile, atau chat. `BINANCE_BASE_URL`
sudah default demo di Dockerfile.

### Langkah 7 — Uji probe dulu (tanpa API key)

Di project yang sama, jalankan **Job** sekali jalan dengan command:

```
python probe-demo-api.py
```

Harus muncul `demo API TERJANGKAU`. Kalau muncul **HTTP 451**,
region salah — buat project baru di region lain (Singapura/Frankfurt),
jangan lanjut. Probe ini tidak butuh kredensial dan tidak mengirim
order apa pun.

### Langkah 8 — Baru buat API key demo

Kalau probe OK: buka **demo.binance.com** → API Management →
**[Create API]** → nama misal `monitor-northflank` → aktifkan
**Enable Reading** + **Enable Futures** → **Enable Withdrawals HARUS
MATI** → **tanpa** IP whitelist (tidak bisa di Sandbox, lihat
peringatan 2). Simpan key + secret yang muncul (secret hanya tampil
sekali), masukkan ke Northflank Secrets (langkah 6).
**Jangan kirim keduanya lewat chat / email / screenshot.**

### Langkah 9 — Deploy, mode baca-saja 1 hari

Deploy service. Cek **Logs** di dashboard: harus ada tick tiap
45 detik dan tidak ada error. Hari pertama monitor jalan dalam
**mode baca-saja**: hanya membaca posisi dan order, menulis log,
**tidak mengirim order apa pun**. Bandingkan log dengan yang terlihat
di browser demo — posisi, TP/SL, dan PnL harus cocok. **Loop browser
10 menit tetap jalan selama masa uji ini.**

### Langkah 10 — Pindah ke mode trading

Kalau 1 hari baca-saja sudah cocok dan stabil:

1. Di Northflank Secrets, ubah `MONITOR_READ_ONLY=false`.
2. Restart service.
3. Awasi log 1-2 jam pertama: setiap posisi baru harus langsung punya
   TP+SL aktif. Kalau ada `KRITIS: TP/SL gagal 5x`, hentikan service
   dan periksa koneksi/API key.
4. **PENTING: begitu monitor masuk mode trading, MATIKAN loop browser
   10 menit** (cron `trading-loop-otomatis`) — dua sesi di akun demo
   yang sama akan membuka posisi ganda dan merusak hitungan (sudah
   terjadi sebelumnya: sesi paralel).

### Cek, matikan & update (Northflank)

- **Cek log:** dashboard Northflank → service → **Logs** (retensi 30 hari).
- **Cek hidup/mati:** file `heartbeat.txt` di volume — jalankan Job
  sekali jalan `cat /app/data/logs/heartbeat.txt`; kalau lebih tua dari
  5 menit, service mati (restart dari dashboard).
- **Matikan:** hentikan service di dashboard (atau hapus service).
- **Update kode:** push ke GitHub → Northflank redeploy otomatis.

### Kalau ada masalah (Northflank)

| Gejala | Artinya / yang dilakukan |
|---|---|
| `HTTP 451` di log probe | Region diblokir Binance. Buat project baru di Singapura/Frankfurt, jangan pakai region AS. |
| `401 / -2015` | API key/secret salah. Periksa Secrets, pastikan tanpa spasi. Monitor berhenti sendiri. |
| Service restart terus | Baca Logs: biasanya key salah atau config error. Perbaiki Secrets, redeploy. |
| Saldo virtual kembali ke angka awal | Volume tidak ter-mount di `/app/data`. Periksa mount volume, isi ulang `MONITOR_INITIAL_VIRTUAL_BALANCE` dari sim log terbaru. |
| Tagihan muncul | Cek pemakaian di dashboard: pastikan hanya 1 service `nf-compute-50` + volume 1 GiB (total ~$12,12/bulan, masih dalam jatah $20). |

## Cara cek & matikan

- **Cek log:** `logs\monitor-YYYY-MM-DD.log` (posisi, aksi, PnL tiap tick).
- **Cek hidup/mati:** `logs\heartbeat.txt` — berisi waktu tick terakhir.
  Kalau lebih tua dari 5 menit, monitor mati (Task Scheduler akan
  me-restart-nya; kalau tetap mati, jalankan `start-monitor.bat` untuk
  melihat pesan error di layar).
- **Matikan:** jalankan `stop-monitor.bat`. Untuk jalan lagi: hapus file
  `STOP`, lalu jalankan `setup-laptop.bat`.
- **Jalankan 1 tick saja (uji):** `python monitor.py --config config.ini --once`

## Aturan yang dikodekan (ringkas)

- Maks 2 posisi, margin $2,50/posisi, notional $50/posisi, 20x Cross
  (sejak v1.5.47: leverage efektif = min(maks simbol, 20x); bila entry
  tetap gagal -2027, simbol dilewati sampai ganti hari WIB);
  TP 2,5% harga (~$1,25) / SL 2% harga ($1,00), R:R 1,25:1.
  TP1 mode normal (v1.5.48, perintah Ayah 30 Nov 2026 15:23 WIB):
  titik tengah entry-TP2 (1,25%), tutup 60% posisi sebagai reduce-only
  LIMIT, lalu SL ke breakeven; TP2 = TP 2,5% (sisa 40%); breakeven
  +$1,00 tetap jadi backstop bila TP1 belum kena.
- Short: harga di bawah MA(7) 15 menit + RSI(14) 1 jam ≥ 60
  (spike benar-benar ekstrem). Long: sebaliknya (di atas MA(7) 15m +
  RSI ≤ 40, pantulan setelah jatuh tajam). Gerbang candle 1 jam
  (dulu: short wajib MERAH, long wajib HIJAU) DIHAPUS di v1.7.8
  (16 Des 2026, perintah Irma) — skor diseimbangkan: MA7 15m 35
  poin, RSI 1h 20 poin, maks tetap 100.
- Filter market cap ≥ $50 juta (CoinGecko, cache 1 jam, v1.5.40) + candle 1 menit aktif. Volume 1 jam DIHAPUS (perintah Ayah 29 Nov 2026 19:48 WIB).
- Universe scan mode normal: top 50 koin dengan |perubahan harga 24 jam| terbesar, campur naik+turun (v1.5.44, koreksi Ayah 29 Nov 2026 23:56 WIB — bukan gainer/loser; dulu 50+50 per sisi v1.5.43, 20+20).
- Filter funding: SHORT ditolak bila funding rate < -0,5%, LONG bila
  > +0,5% (funding ekstrem = crowding + biaya funding).
- Tren 4 jam adalah VETO di mode normal (v1.5.30, perintah Ayah 26 Nov
  2026 14:56 WIB — 9 dari 11 posisi rugi mode normal 26 Nov masuk melawan
  tren 4 jam, penalti -15 tidak menghentikan satu pun): SHORT dilarang bila
  candle 4 jam terakhir hijau kuat (body >0,5%, close di atas MA7 4h),
  LONG dilarang bila candle 4 jam terakhir merah kuat (body >0,5%, close
  di bawah MA7 4h). Kunci trend4h_penalty dihapus.
- Harga TP/SL diformat sesuai tickSize coin (fmt_price) — float mentah
  seperti 0.041100000000000005 ditolak Binance dengan -1111.
- Quantity diformat sesuai stepSize coin (fmt_qty, v1.5.25) — cerminan
  fmt_price: float mentah floor_to_step (misal 0.30000000000000004)
  ditolak Binance dengan -1111. Pelajaran dari TP1 SOXL 24 Nov 2026:
  TP1 tidak pernah terpasang di kedua trade SOXL (96 WARNING -1111)
  karena quantity dikirim apa adanya; TP2/SL lolos karena algo order
  closePosition tanpa quantity.
- Satu simbol hanya dipegang sekali (hindari posisi bergabung & notional berlipat). Guard duplikat diperkuat v1.5.31 (perintah Ayah 26 Nov 2026 15:19 WIB — penjelasan kasus AVAAI 26 Nov: BUY dibuka 01:55 dan 02:25 dengan hanya satu tutup): (1) open_position merekonsiliasi dulu tutup lama yang belum tercatat sebelum membuka yang baru (entry_time lama tidak ditimpa); limit fill harian mempertahankan entry_time terawal. (2) Tutup yang fill-nya belum terbaca tidak dibuang diam-diam — disimpan sebagai pending_close, dicoba lagi tiap tick (maks 5x), jeda 30 mnt di-seed segera; bila tetap tidak terbaca, kedua cooldown di-seed (fail-safe) + WARNING. (3) Pembacaan posisi gagal = fail-CLOSED: open ditolak bila positionRisk tidak bisa dibaca.
- RACE TP/SL HARIAN diperbaiki v1.5.32 (perintah Ayah 26 Nov 2026 16:48 WIB — insiden USELESS 26 Nov: limit SELL terisi 16:04:47 @0,0738 tapi TP/SL yang terpasang TP 0,0720 / SL 0,0753 hitungan persen normal 2,5%/2% + dua limit TP1 0,0735 dan 0,0732): (1) manage_position melewati simbol yang masih ada di pending_entries — fill handler yang memasang TP2/SL + TP1 yang benar. (2) ensure_tp_sl kini verifikasi HARGA kaki (toleransi 1 tick): kaki di harga salah dibatalkan lalu dipasang ulang yang benar; log "sudah aktif" / "terpasang & aktif" mencetak harga trigger sebenarnya dari exchange, bukan argumen. (3) TP1 anti-duplikat: _place_tp1_limit membatalkan dulu semua reduce-only LIMIT yang aktif (cancel-first); fill handler kini lewat jalur yang sama. Posisi harian yang kakinya salah harga diperbaiki juga dari manage_position bila state masih punya harga benar. Pasang-ulang TP1 0,0732 jam 16:24/16:25 penyebab pastinya belum terjelaskan (deteksi _tp1_limit_open teruji benar untuk respons standar) — cancel-first mencegah duplikatnya. CATATAN: posisi USELESS yang sedang live tidak bisa diperbaiki otomatis (state hilang saat redeploy, posisi warisan tanpa flag mode).
- SINKRON JAM ke server Binance (v1.5.33, perintah Ayah 27 Nov 2026 23:03 WIB — outage -1021 27 Nov: kedua monitor berhenti tick sejak siang (normal 12:39, harian 14:02 WIB), "Timestamp ... 1000ms ahead of the server's time", pulih hanya sesudah restart container): signed request memakai jam lokal dan monitor tidak pernah menyamakan jam ke server — server_time() ada tapi tidak pernah dipanggil. Perbaikan: offset serverTime − jam lokal (GET /fapi/v1/time, weight 1) dipakai di semua signed request; sync sekali saat startup + berkala tiap 30 menit di awal tick() + otomatis sekali bila request ditolak -1021, lalu request itu di-retry sekali (bila masih -1021, raise seperti biasa). Gagal sinkron = offset tetap 0 + WARNING, monitor tetap jalan. recvWindow TIDAK dinaikkan.
- TP dini (fleksibel/time exit) hanya bila profit >= $0,50.
- TP/SL persen tetap: TP 2,5% / SL 2% dari harga entry (sebelumnya dari ATR).
- Mode scalp (uji coba 5 trade, 21 Nov 2026): konfirmasi 15m, TP 2,5% / SL 2% (R:R 1,25:1), hold maks 10 menit, breakeven +$0,30; evaluasi 5 trade (laporan net PnL vs target +$0,50, bukan hitungan menang — v1.4.0; verdict KEMBALI dihapus v1.5.24). HASIL: 5 trade pertama net -0,76; berjalan 14 trade net -2,70, 22 Nov 2026 — NONAKTIF sejak v1.5.0.
- Mode take5 dan mode hold lama DIHAPUS di v1.5.23 (perintah Ayah 24 Nov 2026 07:55 WIB) — keduanya sudah lama nonaktif (take5 mati 22 Nov 09:00, hold lama 0 trade); kodenya dihapus, bukan sekadar dimatikan. Jeda re-entry 7 jam kini berlaku seragam di semua mode non-harian (pengecualian take5 ikut terhapus).
- Mode harian — SOP Trading Futures Kripto Harian (AKTIF, 22 Nov 2026, v1.5.7, perintah Ayah): day trading multi-timeframe top-down. SELEKSI: volume 24 jam >= $50 jt; tolak lonjakan 1 jam > 40%; funding SEARAH sejak v1.5.10 (perintah Ayah 22 Nov 2026 15:54 WIB): tolak hanya bila funding melawan arah posisi (long bayar > +0,03% atau short bayar < -0,03%); funding yang menguntungkan posisi justru diterima. SIZING SOP: risiko 2% modal/trade; SL = 1,5x ATR(14) 15m (min 0,15%); notional = risiko / jarak SL; margin = notional / leverage efektif (v1.5.47: min maks simbol, maks 20x; dulu selalu 20x — METUSDT 5x gagal -2027 di 20x) (5-10% saldo, bukan $2,50); Isolated Margin wajib. Rentang margin 5-10% saldo virtual sejak v1.5.58 (perintah Ayah 6 Des 2026 13:34 WIB — dulu batas tetap $10/posisi sejak v1.5.11): setup yang margin-nya di bawah 5% atau di atas 10% saldo dilewati. BIAS 1H saja: cukup EMA 50 > EMA 200 searah (1H dilunakkan v1.5.15; VWAP-24j dibuang dari bias sejak v1.5.12; 15m DIBUANG dari bias sejak v1.5.16, perintah Ayah 22 Nov 2026 20:41 WIB — gerbang 15m jadi pembunuh #1, 34% dari 200 Tolak; 15m tetap dipakai ATR SL); LONG altcoin ditolak bila BTC 15m dump > 0,5%. ARAH sejak v1.5.46 (perintah Ayah 30 Nov 2026 14:18 WIB — IKUT TREN): BUY bila tren 1H naik, SELL bila tren 1H turun — arah dari tren 1H, bukan lagi dari tanda perubahan 24 jam (dulu naik -> SELL, turun -> BUY, fade — itu yang membuat ~70% kandidat gugur di "harga di sisi salah EMA50 1H" pada 30 Nov 2026). UNIVERSE SCAN sejak v1.5.15: top 50 koin dengan |perubahan harga 24 jam| terbesar per scan sejak v1.5.44 (koreksi Ayah 29 Nov 2026 23:56 WIB — bukan gainer/loser; dulu 50+50 per sisi v1.5.43, 30+30 harian / 20+20 normal, 8+8) — diranking pakai perubahan harga 24 jam di KEDUA mode (ranking 6 jam harian v1.5.41 dihapus beserta fetch klines-nya; beban -400 bobot/scan). EKSEKUSI 5m & 1m: pullback EMA 21 (<= 0,3%), MACD histogram berbalik, RSI 5m < 70 (LONG) / > 30 (SHORT), candle rejection 1m + volume > 2x. Entry LIMIT (maker, fee ~0,02%); limit tidak terisi 10 mnt dibatalkan. SIZING SOP: risiko 2% modal/trade; SL = 1,5x ATR(14) 15m (min 0,15%); notional = risiko / jarak SL; margin = notional / 20x (5-10% saldo, bukan $2,50); Isolated Margin wajib. EXIT: TP1 = titik tengah entry-TP2 (1x jarak SL, v1.5.48) tutup 60%, TP2 RR 1:2 sisa 40%; sesudah TP1, SL ke entry +0,1%. Manual close (v1.5.29: hanya 60%, sisakan 40% ke TP2/SL): divergensi MACD, rejection wick vol > 3x, tembus VWAP (HANYA bila harga pernah di sisi benar VWAP sejak entry, v1.5.17 — perbaikan kasus KERNEL), anomali BTC. Sejak v1.5.34 (perintah Ayah 27 Nov 2026 23:10 WIB): tutup manual jadi PENUH bila posisi sudah rugi dalam (floating PnL <= -$0,50); bila rugi belum dalam, tetap 60% parsial. Safety net 1,2x risiko. Tutup akhir hari (ganti hari UTC). BATAS: cap harian DIHAPUS (v1.5.18, perintah Ayah 23 Nov 2026 — tidak ada batas jumlah trade/hari); 2 SL beruntun = stop hari itu. KUNCI HIJAU (v1.5.19, perintah Ayah 23 Nov 2026 — tetap mode harian + kunci hijau, kuota 3 jadi target bukan kewajiban; ambang $0,50 → $5,00 di v1.5.21, perintah Ayah 23 Nov 2026): PnL harian ≥ +$5,00 → stop buka baru hari itu; hijau (PnL > 0 di bawah +$5,00) → skor minimal 75 (v1.5.22, perintah Ayah 23 Nov 2026 23:07 WIB — menggantikan 80/90); MINUS (PnL < 0) → skor minimal 75 juga (v1.5.26, perintah Ayah 24 Nov 2026 17:24 WIB, opsi a usulan BR); PnL tepat 0 → skor minimal 70. Evaluasi 5 trade (laporan net PnL vs target +$0,50) dengan rata-rata menang vs kalah — tanpa verdict pindah mode; mode tidak pernah berpindah sendiri, pergantian mode hanya atas perintah/konfirmasi Ayah (v1.5.24). Target SOP: +$5/hari (10% modal). Jeda re-entry sesudah tutup rugi 4 jam di mode harian (v1.5.9, perintah Ayah 22 Nov 2026 12:53 WIB); jeda tutup 30 mnt tetap berlaku.
- Struktur 2 TP + tutup manual 60% (v1.5.29, 25 Nov 2026, perintah Ayah
  12:24 + 12:41 WIB — analisis A/B 25 Nov: rata-rata kalah ~$0,80 >
  rata-rata menang ~$0,50 di kedua mode): (1) mode normal kini punya TP1
  seperti harian — titik tengah entry-TP2 (v1.5.48, perintah Ayah
  30 Nov 2026 15:23 WIB): normal 1,25%, harian 1x jarak SL; tutup
  60%, lalu SL ke breakeven, TP2 = TP 2,5% yang sudah ada (normal)
  / RR 1:2 (harian); TP1 dipasang ulang tiap tick bila limit
  hilang, termasuk posisi warisan re-sync pasca-redeploy. (2) Tutup manual hanya 60% di kedua mode — divergensi
  MACD, rejection wick, tembus VWAP, anomali BTC (harian) dan TP fleksibel
  (normal); sisa 40% jalan ke TP2/SL, limit TP1 dibatalkan sesudah tutup
  parsial, dan tutup manual tidak dipicu lagi pada sisa 40%. Tetap tutup
  penuh: safety net, kena SL, kena TP2, tutup akhir hari, time-exit 30
  menit. Jeda re-entry (4 jam harian / 7 jam normal) dan jeda tutup 30 mnt
  hanya mulai saat posisi tutup penuh. BEP sesudah tutup parsial hanya
  bila harga breakeven di sisi aman dari mark — bila posisi sedang rugi,
  SL lama dipertahankan supaya sisa 40% tidak langsung kena SL entry.
  v1.5.34 (perintah Ayah 27 Nov 2026 23:10 WIB): di mode HARIAN saja,
  tutup manual jadi PENUH bila posisi sudah rugi dalam (floating PnL
  <= -$0,50, kunci baru harian_manual_close_full_loss_usdt) — mengunci
  rugi kecil; bila rugi belum dalam, tetap 60% parsial. Mode normal
  tidak berubah.
- Pengaman maks posisi (v1.3.8): open_position cek ulang jumlah posisi sesaat sebelum kirim order + peringatan log bila posisi melebihi maks.
- Jeda re-entry: coin yang tutup RUGI tidak boleh dibuka lagi dalam 7 jam berikutnya; jeda tutup 30 menit sesudah tutup APA PUN (menang/kalah, v1.4.0).
- Tiap scan kosong mencatat "Near-miss": kandidat skor tertinggi yang
  gugur + alasan gugurnya (misal RSI 1h 52), supaya terlihat coin mana
  yang paling dekat entry.
- TP/SL dipasang segera setelah entry via Algo Order API dan diverifikasi
  aktif; kalau hilang, dipasang ulang sampai berhasil — posisi tidak
  ditutup karena itu.
- Profit ≥ +$1,00 → SL digeser ke breakeven. Profit + harga mulai berbalik
  (atau profit menyusut >50% dari puncak) → tutup market SEGERA (TP
  fleksibel; sejak 21 Nov 2026 17:27 WIB candle 1 menit berlawanan arah saja
  sudah cukup, tanpa menunggu MA(7)) — sejak v1.5.29 tutup fleksibel hanya
  60%, sisakan 40% ke TP2/SL.
- Hold 15–30 menit; minus -$0,80 (SL maks, v1.4.0) → tutup market (safety net).
- Harian harus profit: kalau hari sudah hijau, ambang skor setup naik
  (80, bukan 70) supaya hari hijau dijaga; kalau masih merah, hanya A-grade.
- Tidak buka posisi < 15 menit sebelum funding (07:00, 15:00, 23:00 WIB).
- Setiap penutupan direkonsiliasi via `userTrades` dan dicatat ke
  `sim-50-usdt.md` (format tabel yang sama) + saldo virtual diperbarui.

## Kalau ada masalah

| Gejala | Artinya / yang dilakukan |
|---|---|
| `ERROR: API_KEY / API_SECRET kosong` | Key tidak terbaca dari config.ini / environment. Sejak v1.5.28, setiap start mencetak satu baris `DIAG env: ...` ke stderr SEBELUM error ini — bandingkan baris DIAG itu: `hadir=False` berarti env key tidak sampai ke container (cek Variables service), `hadir=True panjang=64` tapi tetap error berarti kode yang salah baca. Nilai key TIDAK PERNAH tampil di baris DIAG, hanya ada/tidak + panjang. |
| `HTTP 451` | IP diblokir Binance. Jalan dari laptop di Indonesia, tanpa VPN. |
| `401 / -2015` | API key/secret salah atau belum whitelist IP. Monitor berhenti sendiri. Periksa `config.ini`. |
| `429 / 418` | Rate limit. Monitor backoff otomatis, tidak kirim order baru sampai pulih. Posisi yang sudah punya TP/SL tetap terlindungi di server Binance. |
| `KRITIS: TP/SL gagal 5x` | TP/SL tidak berhasil dipasang. Posisi dibiarkan terbuka. Periksa log, koneksi, dan API key. |
| Heartbeat basi > 5 menit | Monitor mati. Task Scheduler me-restart otomatis; kalau tidak, jalankan `start-monitor.bat` untuk melihat error. |
| Saldo virtual < $2,50 | Tidak cukup untuk 1 posisi. Monitor berhenti dan minta laporan. |

## File dalam folder ini

- `monitor.py` — program utama (stdlib saja). v1.1.0: kredensial bisa
  lewat environment variable (`BINANCE_API_KEY`, `BINANCE_API_SECRET`,
  `MONITOR_*`) untuk deploy server/Northflank.
- `probe-demo-api.py` — uji jangkauan demo API dari server (tanpa
  kredensial): `python probe-demo-api.py`.
- `Dockerfile` + `.dockerignore` — image untuk deploy Northflank
  (python:3.12-slim, user non-root, data di `/app/data`).
- `config.example.ini` — template config (salin jadi `config.ini`).
- `setup-laptop.bat` — pasang + jalankan via Task Scheduler.
- `start-monitor.bat` — jalankan sekali di jendela (untuk uji).
- `stop-monitor.bat` — hentikan dengan rapi (file `STOP`).
- `logs/` — log harian + `heartbeat.txt`.
- `state.json` — dibuat otomatis (saldo virtual, posisi, peak profit).
- `sim-50-usdt.md` — salin dari log simulasi terbaru sebelum jalan pertama.

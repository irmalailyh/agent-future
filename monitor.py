#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Monitor trading Binance Futures (USDT-M) — Python stdlib saja.
Jalan terus di server (Railway Singapura), tick tiap 45 detik.

DEMO secara default — LIVE hanya atas perintah eksplisit Ayah
(v1.7.0, perintah Ayah 13 Des 2026 00:41 WIB "sekarang kita mulai
live, dengan mode normal"). Guard keras dua arah (fail-closed):
tanpa MONITOR_LIVE_MODE=true, program MENOLAK start bila base URL
bukan demo-fapi.binance.com atau testnet.binancefuture.com (host
produksi fapi.binance.com ditolak mentah-mentah seperti dulu);
dengan MONITOR_LIVE_MODE=true, host WAJIB fapi.binance.com —
host demo/testnet/asing ditolak, supaya service live tidak pernah
diam-diam jalan di akun demo (atau sebaliknya). Di live, entry
default MATI (MONITOR_ENTRIES_ENABLED harus eksplisit "true")
supaya deploy live pertama hanya verifikasi baca-saja dulu, dan
batas rugi harian MONITOR_DAILY_LOSS_LIMIT_USDT (kesepakatan Ayah
4 Des 2026: -$5 dipasang lagi saat live) menghentikan entry baru
bila PnL harian menyentuh -limit; posisi terbuka tetap dikelola.
IP publik (egress) server dicatat di log startup + DIAG (v1.7.1,
13 Des 2026) karena Binance mewajibkan whitelist IP sebelum izin
Enable Futures pada API key live bisa dicentang, dan IP egress
Railway tidak tetap — perubahan IP harus langsung ketahuan dari log.
Di live, saldo internal disinkronkan saat startup dengan saldo
wallet Futures USDT asli (v1.7.2, GET /fapi/v2/account) — nilai
env hanya cadangan bila pembacaan gagal; demo tidak berubah.
Kegagalan sinkron wallet/posisi di live TIDAK fatal (v1.7.3,
kejadian 13 Des 2026 01:18 WIB: redeploy mengganti IP egress
Railway, whitelist Binance tidak cocok, sinkron gagal -2015, dan
monitor crash-loop): proses tetap hidup, log ERROR memuat IP
publik saat ini + pesan Binance, sinkron dicoba lagi tiap tick,
dan entry baru ditahan (fail-closed) sampai sinkron wallet +
posisi pernah berhasil sejak start — sesudah whitelist
diperbaiki monitor pulih sendiri tanpa redeploy/restart. Demo
tidak berubah (401/451 tetap fatal seperti dulu).
Mode strategi live tidak boleh jatuh ke harian/tiktok secara
bawaan (v1.7.4 DARURAT, kejadian 13 Des 2026: service live jalan
HARIAN sejak 01:32 WIB padahal perintah Ayah NORMAL, karena
default harian_mode=true dan env MONITOR_HARIAN_MODE kosong di
Railway): di live, harian/tiktok hanya menyala bila env-nya
EKSPLISIT "true"; selain itu mati dan strategi live bawaan
adalah NORMAL. Demo tidak berubah (default lama persis). Baris
startup + DIAG kini menyebut mode strategi aktif secara
eksplisit, dan pematian paksa dicatat sebagai PERINGATAN.
Dukungan Hedge Mode Binance (v1.7.5, perintah Ayah 13 Des 2026
"Buat mode hedge juga" — akun live Ayah mode Hedge dan 63x open
gagal -4061 "Order's position side does not match user's
setting" sejak 11:00 WIB): mode posisi akun dideteksi saat
startup + berkala lewat GET /fapi/v1/positionSide/dual
(dualSidePosition), dicatat di log startup + DIAG; deteksi
gagal = anggap One-way + peringatan, tidak crash. Override
darurat MONITOR_POSITION_MODE=hedge|oneway|auto (default auto).
Di Hedge semua order membawa positionSide LONG/SHORT dan
reduceOnly TIDAK dikirim (Binance menolak kombinasinya);
di One-way parameter order persis seperti dulu. Satu simbol
satu posisi tetap aturan keras: dua sisi simbol yang sama
sama-sama terbuka dari luar monitor = log KRITIS dan tidak
ada entry baru di simbol itu.
Aturan S/R + EMA mode Normal (v1.7.7, perintah Irma 15 Des 2026
21:21 WIB "Tambahkan 2 hal tadi ke aturan mencari open posisi dan
tp, gunakan limit untuk open posisi, jangan harga market"):
(1) Support/resistance dari swing high/low 20 candle 1h/4h +
pivot (PP/R1/S1/R2/S2) candle 1h terakhir yang tutup — dipakai
mencari harga open DAN TP. (2) EMA 9/20/50/200 di 5m, 15m, 1h, 4h
— dipakai sebagai support/resistance dinamis DAN veto tren:
LONG ditolak bila EMA 4h tersusun penuh turun (9<20<50<200) dan
harga >3% di bawah EMA50 4h, atau EMA 1h turun (EMA50<EMA200 dan
harga di bawah EMA50); SHORT cermin. Entry mode Normal kini LIMIT
(GTC, bukan MARKET): LONG di support terdekat di bawah harga
(jarak 0,1-1,5%; bila support >1,5% di bawah, limit 0,3% di bawah
harga), SHORT di resistance terdekat di atas harga (cermin).
TP mode Normal kini di resistance/support terdekat (LONG: resistance
di atas entry; SHORT: support di bawah entry), minimal 0,5% dari
entry dan maksimal 5% (bila resistance/support terlalu jauh,
fallback TP tetap 2,5%); bila TP terlalu dekat (<0,5%) setup
ditolak. SL: support/resistance berikutnya bila jaraknya 0,5-2%,
bila tidak, tetap 2% dari entry. Order LIMIT yang belum terisi
30 menit dibatalkan (NORMAL_LIMIT_ENTRY_TIMEOUT_MINUTES); saat
terisi, TP2+SL algo + TP1 limit 40% dipasang seperti jalur
pending harian (tanpa menandai trade sebagai harian). Data EMA200
butuh 200 candle — bila klines kurang dari 50 candle, gerbang
EMA/SR dilewati (fail-open) supaya tes mock + simbol baru tetap
jalan dengan aturan lama; di Binance nyata 250 candle selalu
tersedia. Mode Harian/TikTok/Scalp TIDAK berubah.
Sisa debu sesudah tutup penuh (v1.7.6, kejadian LIVE 13 Des
2026: LITUSDT SELL qty 23,9 ditutup penjaga rugi tapi tick
tetap mendaftar "LITUSDT SELL -0.00" dan memakan 1 dari 2
slot): akar masalahnya floor float — 23.9/0.1 =
238.99999999999997 sehingga floor_to_step menghasilkan 23,8
dan menyisakan 0,1 di bursa. floor_to_step kini desimal-aman
(Decimal), tutup penuh membaca ulang positionAmt terbaru dari
sinkron posisi dan menutup qty persis itu, dan sisa debu yang
terlanjur ada dibersihkan otomatis bila terbukti sisa posisi
monitor sendiri (state qty_open) atau — bila tidak terbukti
milik monitor / bursa menolak — diabaikan dari hitungan slot
dengan log jelas tanpa menyentuh posisi asing.

Mode tidak pernah berpindah sendiri — pergantian mode hanya atas
perintah/konfirmasi Ayah (v1.5.24). Aturan "KEMBALI ke aturan
normal" dihapus: evaluasi 5 trade hanya laporan netral (net vs
target +$0,50), tanpa verdict lanjut/kembali.

Aturan yang dikodekan (dari Prompt-Trading-Futures-Binance.md):
- Simulasi modal $50: margin $2,50/posisi, maks 2 posisi, notional $50/posisi,
  20x Cross; TP 2,5% harga (~$1,25) / SL 2% harga ($1,00), R:R 1,25:1.
  TP1 mode normal (v1.5.48): titik tengah entry-TP2 (1,25%), tutup 40% posisi (v1.5.56)
  sebagai reduce-only LIMIT, lalu SL ke breakeven; TP2 = TP 2,5% (sisa 40%).
- Entry ketat: SHORT hanya setelah candle 1 jam tutup MERAH + harga di bawah
  MA(7) 15 menit + RSI(14) 1 jam >= 60 (spike benar-benar ekstrem);
  LONG sebaliknya (1 jam HIJAU + di atas MA(7) 15m + RSI <= 40).
  RSI(14) 1 jam yang tidak terhitung (None) = TOLAK (fail-closed,
  v1.5.30 — sebelumnya None lolos diam-diam di mode normal).
  Kualitas di atas kuantitas.
- Filter market cap (v1.5.40): market cap >= $50 juta (CoinGecko, cache 1 jam) + candle 1 menit aktif. Volume 1 jam DIHAPUS (perintah Ayah 29 Nov 2026 19:48 WIB) — penolak terbanyak sore 29 Nov (10-13 dari 40 kandidat/scan).
- Gerbang candle konfirmasi 1 jam DIHAPUS di mode Normal (v1.7.8,
perintah Irma 16 Des 2026 15:12 WIB — "hilangkan aturan cek candle
1 jam terakhir harus hijau"): LONG tidak lagi wajib candle 1h
hijau dan SHORT tidak lagi wajib candle 1h merah. Alasannya:
candle 1h sering merah/hijau terlambat — pantulan sudah jalan di
15m/1m. Skor diseimbangkan supaya maks tetap 100: 25 poin gerbang
candle dipindah ke MA7 15m (20 -> 35) dan RSI 1h (10 -> 20) di
mode Normal; mode Scalp TIDAK berubah (konfirmasi 15m tetap
wajib, skor lama 25/20/10). Veto tren 1h/4h (MA7) dan gerbang
S/R + EMA v1.7.7 tetap jalan — jadi arah tren besar masih
dijaga, hanya warna candle 1h terakhir yang tidak lagi
menentukan lolos/tidak.
TP/SL via Algo Order API (POST /fapi/v1/algoOrder, algoType=CONDITIONAL,
  triggerPrice, closePosition=true) — order kondisional DITOLAK di
  POST /fapi/v1/order sejak migrasi Algo Service (error -4120),
  dipasang segera setelah entry, diverifikasi aktif; kalau hilang/gagal,
  pasang ulang sampai berhasil — JANGAN tutup posisi karena itu.
- TP/SL persen tetap: TP 2,5% dan SL 2% dari harga entry (R:R 1,25:1).
  Sebelumnya dari ATR(14) 1 jam (TP 1,5x SL, SL 1-2%) — diubah 21 Nov 2026
  karena TP 3% terlalu jauh dan ATR membuat TP bervariasi.
- MODE SCALP (uji coba 5 trade, mulai 21 Nov 2026): konfirmasi pakai candle
  15 menit tutup (bukan 1 jam) + TP 2,5% (~$1,25) / SL 2% (~$1,00),
  R:R 1,25:1, hold maks 10 menit, breakeven di +$0,30. TP/SL awalnya 1%
  (21 Nov 17:05 WIB) lalu diubah jadi 2,5%/2% (21 Nov 17:24 WIB, perintah
  Ayah). Evaluasi: laporan net PnL 5 trade (bukan hitungan menang —
  v1.4.0, evaluasi 21 Nov 2026 23:30 WIB: 5/5 menang pertama
  totalnya cuma +$1,53, jadi hitungan menang menipu), net
  dibandingkan dengan target +$0,50; TIDAK ADA verdict
  lanjut/kembali — aturan KEMBALI dihapus v1.5.24, mode tidak
  pernah berpindah sendiri. HASIL: 5 trade pertama net -0,76;
  berjalan 14 trade net -2,70, 22 Nov 2026 — mode
  scalp NONAKTIF sejak v1.5.0 (22 Nov 2026, keputusan Ayah).
- MODE TAKE5 dan MODE HOLD LAMA DIHAPUS di v1.5.23 (perintah Ayah
  24 Nov 2026 07:55 WIB) — keduanya sudah lama nonaktif (take5 mati
  22 Nov 09:00, hold lama 0 trade), kodenya dihapus, bukan sekadar
  dimatikan. Jeda re-entry 7 jam kini berlaku seragam di semua mode
  non-harian (pengecualian take5 ikut terhapus); mode normal dan
  scalp tetap ada kodenya, mode harian tetap AKTIF.
- MODE HARIAN (SOP Trading Futures Kripto Harian, mulai 22 Nov 2026,
  v1.5.7, perintah Ayah "buat ini menjadi mode trading harian dan
  langsung terapkan"): day trading multi-timeframe top-down.
  SELEKSI: volume 24 jam >= $50 jt (bukan lagi vol 1 jam $20 jt);
  tolak coin yang lonjak >40% dalam 1 jam; funding SEARAH (v1.5.10,
  perintah Ayah 22 Nov 2026 15:54 WIB): tolak hanya bila funding
  melawan arah posisi (long bayar > +0,10% atau short bayar
  < -0,10%); funding yang menguntungkan posisi justru diterima.
  BIAS (1H saja): cukup EMA 50 > EMA 200 untuk LONG (cermin untuk
  SHORT) — 1H DILUNAKKAN di v1.5.15 (perintah Ayah 22 Nov 2026
  20:00 WIB): harga boleh di atas/di bawah EMA, yang dijaga hanya
  arah tren; 15m DIBUANG dari bias di v1.5.16 (perintah Ayah 22 Nov
  2026 20:41 WIB): gerbang 15m jadi pembunuh #1 (34% dari 200 Tolak
  di 20:04-20:11 WIB); 15m tetap dipakai untuk ATR(14) SL. LONG
  altcoin ditolak bila BTC 15m sedang dump (>0,5%). UNIVERSE SCAN
  (v1.5.15): 30 gainer + 30 loser teratas per scan sejak v1.5.42
  (dulu 20+20, 8+8) — universe 16 coin melawan gerbang bias dan
  itu-itu saja seharian.
  EKSEKUSI (5m & 1m): pullback ke EMA 21 (5m) dalam 0,3%; MACD
  (12,26,9) 5m — histogram berbalik arah; RSI(14) 5m < 70 (LONG)
  / > 30 (SHORT); candle rejection 1m (pin bar / engulfing) +
  lonjakan volume > 2x rata-rata 5 candle. Entry pakai LIMIT
  order (maker, fee ~0,02%) — order limit yang tidak terisi
  10 menit dibatalkan; posisi yang terisi dipantau seperti biasa.
  SIZING (SOP bagian 4): risiko 2% modal per trade, SL = 1,5x
  ATR(14) 15m (minimal 0,15% harga), notional = risiko / jarak SL,
  margin = notional / leverage efektif — margin per posisi
  dijaga dalam rentang 5-10% saldo virtual (v1.5.58, perintah
  Ayah 6 Des 2026 13:34 WIB — dulu batas tetap $10/posisi,
  v1.5.11); setup yang margin-nya di bawah 5% atau di atas 10%
  saldo dilewati dengan log alasan — tanpa batas, dua posisi SL
  rapat bisa mengunci margin melebihi modal dan order kedua
  ditolak Binance sebagai error; Isolated Margin wajib per simbol.
  EXIT: TP1 = titik tengah entry-TP2 (1x jarak SL, tutup 40%, v1.5.56), TP2 di RR 1:2
  (sisa 60%); SL algo penuh di jarak ATR; sesudah TP1 kena, SL digeser ke
  entry +0,1% buffer (risk-free trade). Manual close SOP bagian 6
  (v1.5.29: hanya 60%, sisakan 40% ke TP2/SL):
  divergensi MACD (histogram turun 3 candle berurutan), rejection
  wick volume >3x, tembus VWAP (candle 5m tutup — HANYA bila harga
  pernah di sisi benar VWAP sejak entry, v1.5.17), anomali BTC
  (gerak 15m >0,5% melawan posisi). Safety net = 1,2x risiko
  (bukan -$0,80 — SL ATR sendiri sudah ~$1,00-1,30, jadi net lama
  akan memotong sebelum SL kena). Tidak ada time exit menit —
  posisi ditutup bila ganti hari UTC (day trading). BATAS HARIAN
  (v1.5.18, perintah Ayah 23 Nov 2026 — cap harian DIHAPUS, tidak ada
  batas jumlah trade/hari); circuit breaker — 2 SL beruntun = stop hari
  itu. KUNCI HIJAU (v1.5.19, perintah Ayah 23 Nov 2026 — tetap mode
  harian + kunci hijau, kuota 3 jadi target bukan kewajiban): PnL harian
  >= +$5,00 -> STOP buka baru hari itu (hanya kelola posisi terbuka);
  hijau (PnL > 0 di bawah +$5,00) -> skor minimal 75 (v1.5.22,
  perintah Ayah 23 Nov 2026 23:07 WIB — menggantikan 80/90);
  MINUS (PnL < 0) -> skor minimal 75 juga (v1.5.26, perintah Ayah
  24 Nov 2026 17:24 WIB, opsi a usulan BR); PnL tepat 0 (belum ada
  tutup hari ini) -> skor minimal 75 juga (v1.5.59, perintah Ayah
  8 Des 2026 22:00 WIB — cabang else di scan() dipakai bersama mode
  normal, dulu 70; breakeven +$1,00 sudah berlaku di SOP). Evaluasi: laporan net PnL 5 trade (rata-rata menang vs
  kalah ditampilkan), net dibandingkan dengan target +$0,50;
  TIDAK ADA verdict lanjut/kembali — mode tidak pernah berpindah
  sendiri, pergantian mode hanya atas perintah/konfirmasi Ayah
  (v1.5.24). Target SOP: +$5/hari (10% modal,
  model 4 trade, 75% win rate, RR 1:2).
- Tiap scan yang kosong mencatat "Near-miss" — kandidat dengan skor
  tertinggi yang gugur + alasan gugurnya — supaya terlihat coin mana
  yang paling dekat entry. Sejak v1.5.3, SEMUA penolakan scan juga
  dicatat satu baris "Tolak: ..." per kandidat (simbol, arah, skor,
  alasan) — sebelumnya hanya 1 near-miss yang terlihat, jadi alasan
  gugur coin lain buta.
- Filter funding: SHORT ditolak bila funding rate < -0,5% (short yang
  bayar), LONG ditolak bila > +0,5% — funding ekstrem = pasar terlalu
  ramai di satu sisi (risiko squeeze) + biaya funding bila posisi
  melewati jam funding.
- Tren 4 jam adalah VETO di mode normal (v1.5.30, perintah Ayah 26 Nov
  2026 14:56 WIB — dasar data: 9 dari 11 posisi rugi mode normal 26 Nov
  masuk melawan tren 4 jam, penalti -15 tidak menghentikan satu pun;
  kunci trend4h_penalty dihapus): SHORT dilarang bila candle 4 jam
  terakhir hijau kuat (body >0,5%, close di atas MA7 4h), LONG dilarang
  bila candle 4 jam terakhir merah kuat (body >0,5%, close di bawah MA7
  4h). Tren 4 jam hanya dilihat dari candle 4 jam terakhir yang sudah
  tutup. Jalur harian tidak memakai tren 4 jam — bias harian tetap
  EMA 1H saja.
- GUARD DUPLIKAT (v1.5.31, perintah Ayah 26 Nov 2026 15:19 WIB —
  penjelasan kasus AVAAI 26 Nov: BUY dibuka 01:55 dan 02:25 dengan
  hanya satu tutup -0,84): (1) open_position merekonsiliasi dulu
  posisi lama yang tutup tapi belum tercatat SEBELUM membuka yang
  baru — entry_time lama tidak pernah ditimpa sebelum tutup lamanya
  tercatat; limit fill harian mempertahankan entry_time terawal.
  (2) Tutup yang fill-nya belum terbaca TIDAK dibuang diam-diam:
  disimpan sebagai pending_close dan dicoba lagi tiap tick (maks 5x);
  jeda 30 mnt di-seed segera supaya simbol tidak langsung dibuka lagi;
  bila tetap tidak terbaca, kedua cooldown di-seed (fail-safe) dan
  dicatat WARNING. (3) Pembacaan posisi gagal = fail-CLOSED:
  open_position MENOLAK buka bila positionRisk tidak bisa dibaca
  (dulu fail-open: held = set kosong).
- Harga TP/SL dikirim sebagai string dengan desimal sesuai tickSize
  (fmt_price) — float mentah seperti 0.041100000000000005 ditolak
  Binance dengan -1111.
- RACE TP/SL HARIAN (v1.5.32, perintah Ayah 26 Nov 2026 16:48 WIB —
  insiden USELESS 26 Nov: limit SELL terisi 16:04:47 @0,0738, tapi
  TP/SL yang terpasang TP 0,0720 / SL 0,0753 hitungan persen normal
  2,5%/2% + DUA limit TP1 0,0735 ($0,50) dan 0,0732 ($0,80)): akar =
  tick() menjalankan manage_position SEBELUM _check_pending_entries,
  jadi posisi harian yang baru terisi dikelola satu tick sebagai
  posisi normal (state belum punya flag harian). Perbaikan: (1)
  manage_position LEWATI simbol yang masih ada di pending_entries —
  fill handler yang memasang TP2/SL + TP1 yang benar; fill handler
  sudah menyimpan tp_price/sl_price harian ke state sejak dulu.
  (2) ensure_tp_sl kini verifikasi HARGA kaki (toleransi 1 tick):
  kaki di harga salah dibatalkan (cancel_algo_order) lalu dipasang
  ulang yang benar; log "sudah aktif" / "terpasang & aktif" mencetak
  harga trigger SEBENARNYA dari exchange, bukan argumen. (3) TP1
  anti-duplikat: _place_tp1_limit membatalkan dulu semua reduce-only
  LIMIT yang aktif (cancel-first); fill handler kini lewat jalur yang
  sama. (4) Posisi harian yang kakinya salah harga diperbaiki juga
  dari manage_position (else-branch) bila state masih punya harga
  benar. Log TP1 kini memakai fmt_price, bukan float mentah.
  Pasang-ulang TP1 0,0732 jam 16:24/16:25 penyebab pastinya BELUM
  terjelaskan dari log + kode (deteksi _tp1_limit_open teruji benar
  untuk respons standar; kemungkinan limit memang tidak ada di
  openOrders saat itu) — cancel-first mencegah duplikatnya.
  CATATAN: posisi USELESS yang sedang live TIDAK bisa diperbaiki
  otomatis oleh v1.5.32 — state.json hilang saat redeploy dan posisi
  warisan di-sync tanpa flag mode, jadi monitor tidak tahu harga
  benarnya; yang bisa dibatalkan manual hanya limit TP1 0,0735.
- SINKRON JAM (v1.5.33, perintah Ayah 27 Nov 2026 23:03 WIB — outage
  -1021 27 Nov: kedua monitor berhenti tick sejak siang (normal
  12:39, harian 14:02 WIB), "Timestamp ... 1000ms ahead of the
  server's time", pulih hanya sesudah restart container): signed
  request memakai jam lokal dan monitor TIDAK PERNAH menyamakan jam
  ke server Binance — server_time() ada tapi tidak pernah dipanggil.
  Perbaikan: BinanceClient menyimpan time_offset_ms (serverTime -
  jam lokal, dari GET /fapi/v1/time, weight 1); semua signed request
  memakai timestamp = jam lokal + offset; sync_time() dipanggil
  sekali saat startup (main) + berkala tiap 30 menit di awal tick()
  + otomatis SATU kali bila request ditolak -1021, lalu request itu
  di-retry sekali dengan timestamp terkoreksi (-1021 berarti request
  ditolak sebelum dieksekusi, jadi retry aman; bila masih -1021,
  raise seperti biasa — tidak ada retry tak berbatas). Gagal sinkron
  = offset tetap 0 + WARNING, monitor tetap jalan. recvWindow TIDAK
  dinaikkan (menutupi drift, melemahkan proteksi replay).
- Quantity dikirim sebagai string dengan desimal sesuai stepSize
  (fmt_qty, v1.5.25) — cerminan fmt_price: floor_to_step
  mengembalikan float mentah (misal 0.30000000000000004) yang
  ditolak Binance dengan -1111. Pelajaran dari TP1 SOXL 24 Nov
  2026: TP1 tidak pernah terpasang di kedua trade SOXL (96 WARNING
  -1111) karena quantity dikirim apa adanya, sementara TP2/SL
  lolos karena algo order closePosition tanpa quantity. Tanpa TP1,
  SL juga tidak pernah bergeser ke breakeven.
- Diagnostik env key (v1.5.28, 25 Nov 2026): setiap start, main()
  mencetak satu baris DIAG ke stderr SEBELUM cek key kosong — hanya
  hadir/tidak dan panjang BINANCE_API_KEY / BINANCE_API_SECRET (nilai
  key TIDAK PERNAH dicatat), ada/tidaknya config.ini, dan nilai env
  MONITOR_HARIAN_MODE. Baris ini muncul di deploy log Railway bahkan
  saat monitor menolak start. Dibuat untuk memburu crash
  demo-monitor-normal ("API_KEY / API_SECRET kosong" padahal
  Variables tampil terisi; redeploy baru maupun tempel ulang key
  tetap gagal) — bandingkan baris DIAG kedua service untuk melihat
  apakah env key sampai ke container atau tidak.
- STRUKTUR 2 TP + TUTUP MANUAL 60% (v1.5.29, 25 Nov 2026, perintah
  Ayah 12:24 + 12:41 WIB — analisis A/B 25 Nov: rata-rata kalah
  ~$0,80 > rata-rata menang ~$0,50 di kedua mode karena profit
  diambil penuh terlalu cepat sementara rugi jalan sampai pengaman):
  (1) MODE NORMAL kini punya TP1 seperti harian — target profit
  tetap $0,50 (bukan persen): harga TP1 = entry ± ($0,50 / qty),
  tutup 60% posisi sebagai reduce-only LIMIT (fmt_qty), dipasang
  saat entry bersama TP/SL; sesudah TP1 kena (qty < 90% qty_open),
  SL digeser ke breakeven (entry); TP2 = TP 2,5% yang sudah ada
  (sisa 40%); breakeven lama +$1,00 tetap jadi backstop bila TP1
  belum kena; TP1 dipasang ulang tiap tick bila limit hilang —
  termasuk posisi warisan re-sync pasca-redeploy (state tanpa
  tp1_price, dihitung dari entry + qty saat ini). Kunci baru
  normal_tp1_profit_usdt = 0.50. TP1 harian $0,80 TIDAK BERUBAH.
  (2) TUTUP MANUAL hanya 60% di kedua mode — divergensi MACD,
  rejection wick, tembus VWAP, anomali BTC (harian) dan TP
  fleksibel (normal) menutup 60% qty saat ini, sisakan 40% dengan
  TP2 + SL yang sudah aktif; sesudah tutup parsial, limit TP1
  dibatalkan (ukurannya 60% qty awal > sisa 40%) dan tutup manual
  TIDAK dipicu lagi pada sisa 40% (guard qty >= 90% qty_open).
  TETAP TUTUP PENUH: safety net, kena SL, kena TP2, tutup akhir
  hari (harian), time-exit 30 menit (normal). v1.5.34 (perintah Ayah
  27 Nov 2026 23:10 WIB): di mode HARIAN saja, tutup manual jadi
  PENUH bila posisi sudah rugi dalam saat pemicu terpicu (floating
  PnL <= -$0,50, kunci baru harian_manual_close_full_loss_usdt) —
  mengunci rugi kecil dan mengorbankan peluang TP2 sisa 40%; bila
  rugi belum dalam, tetap 60% parsial. Mode normal tidak berubah.
  v1.5.35 (perintah Ayah 28 Nov 2026 12:44 WIB): ambang PENUH
  diturunkan ke $0,00 — tutup manual harian jadi PENUH bila posisi
  sedang RUGI (floating PnL <= $0,00) saat pemicu terpicu, berapa
  pun ruginya; hanya bila posisi sedang PROFIT tutup manual tetap
  60% parsial, sisa 40% jalan ke TP2 dengan SL digeser ke
  breakeven.
  Jeda re-entry (4 jam harian / 7 jam normal) dan jeda tutup 30 mnt
  hanya mulai saat posisi TUTUP PENUH. Kunci baru manual_close_pct
  = 0.60.
  Akuntansi: net "TUTUP" akhir = total realised (tutup parsial +
  tutup akhir) karena reconcile_closed menjumlah SEMUA fill penutup
  yang belum tercatat sejak entry. Perangkap yang diperbaiki:
  BEP sesudah tutup parsial HANYA bila harga breakeven di sisi aman
  dari mark — bila posisi sedang rugi, SL di entry akan langsung
  kena dan sisa 40% tertutup saat itu juga (aturan 60% jadi
  sia-sia); bila mark belum kembali ke sisi benar, SL lama
  dipertahankan dan BEP dicoba lagi tick berikut.
  v1.5.36 (perintah Ayah 28 Nov 2026 13:06 WIB): entry_time posisi
  warisan (sesudah redeploy) diambil dari riwayat fill API
  (userTrades 24 jam, transisi kuantitas 0 -> positif terakhir) —
  tanpa ini jendela reconcile mulai sesudah parsial pra-redeploy
  dan net TUTUP salah (SKYAI 28 Nov: +0,03 padahal -0,44).
  v1.5.37 (Opsi A + C, perintah Ayah 29 Nov 2026 12:58 WIB): entry
  harian diperketat — bias 1H wajib KUAT (pisah EMA50/EMA200 >= 0,5%
  dari harga, dan harga di sisi benar EMA50; dulu arah saja cukup,
  selisih 0,01% pun lolos) + filter rezim BTC (scan harian dilewati
  bila BTC 1H ranging, pisah EMA < 0,3%; fail-open bila data BTC
  gagal). Kunci baru harian_bias_min_sep_pct = 0,005 (v1.5.49:
  diturunkan ke 0,003, perintah Ayah 30 Nov 2026 23:41 WIB) dan
  harian_btc_chop_max_sep_pct = 0,003 — kunci ini DIHAPUS di v1.5.55
  (filter rezim BTC dihapus, perintah Ayah 2 Des 2026 12:45 WIB).
  v1.5.38 (Opsi A, perintah Ayah 29 Nov 2026 13:05 WIB): penjaga
  rugi mode normal -$0,80 -> -$0,50 (kunci baru
  normal_max_loss_usdt = 0,50; sl_max_usdt tetap 0,80 sebagai
  fallback safety net harian) — kalah rata-rata -$0,93 lawan
  menang +$0,42 butuh win rate 69% untuk impas; ambang baru
  menurunkan win rate impas ke ~57%.
  v1.5.39 (perintah Ayah 29 Nov 2026 13:11 WIB): geser SL breakeven
  dibalik urutannya — PASANG dulu, baru CABUT SL lama (dulu batal
  dulu, baru pasang; bila pasang gagal -2021, posisi sempat tanpa
  SL sampai ensure_tp_sl memasang ulang, SKYAI 28 Nov ~76 detik).
  Bila pasang gagal, SL lama tetap aktif; bila batal lama gagal,
  geseran tetap dihitung berhasil dan kaki lama dibersihkan
  ensure_tp_sl tick berikut (kaki lama tidak pernah kena duluan
  karena SL breakeven lebih dekat ke harga).
  v1.5.40 (perintah Ayah 29 Nov 2026 19:48 WIB, ambang dipilih
  19:50 WIB): filter volume 1 jam mode normal DIHAPUS, diganti
  market cap >= $50 jt (kunci baru normal_min_market_cap_usdt;
  kunci lama min_volume_1h_usdt dihapus, preseden v1.5.30).
  Sumber market cap = CoinGecko API gratis (tanpa kunci), cache
  1 jam di memori, fetch batch sekali per scan untuk semua
  kandidat; simbol tidak ada di CoinGecko -> tolak, fetch gagal
  -> fail-open (kandidat lolos filter ini, cache basi dipakai).
  Komponen skor +5 kini mengikuti market cap (dulu volume).
  v1.5.41 (perintah Ayah 29 Nov 2026 20:22 WIB): universe harian
  diranking pakai perubahan harga 6 JAM, bukan 24 jam (kunci baru
  harian_universe_hours = 6; bias tetap EMA 1 jam, vol 24 jam
  tetap). Ticker /fapi/v1/ticker/24hr TIDAK punya field 6 jam
  (rolling-window ticker hanya ada di API Spot) — jadi perubahan
  6 jam dihitung dari klines 1 jam (close terakhir vs close 6 jam
  lalu, limit jam+1): pra-saring 100 gainer + 100 loser teratas
  24 jam dulu, lalu fetch klines hanya untuk pra-saringan itu
  (200 panggilan/scan, bobot 2 = +400 bobot/scan). Simbol yang
  klines-nya gagal dikeluarkan; bila data 6 jam gagal semua ->
  fail-open ke ranking 24 jam lama untuk scan itu.
  v1.5.42 (perintah Ayah 29 Nov 2026 22:43 WIB): universe harian
  20 -> 30 per sisi (kunci baru harian_universe_per_side = 30;
  pra-saring 100/sisi TETAP, gerbang entry/skor/TP-SL tidak
  berubah). Alasan: EVAA +114% 24 jam tidak pernah masuk universe
  20+20 malam 29 Nov; universe lebih lebar mengevaluasi 60
  kandidat/scan. Beban tambah ~+100 bobot/scan (evaluasi 20
  kandidat ekstra, klines 1 jam bobot 5) — total ~1100 bobot/menit
  dari batas 6000.
  v1.5.43 (perintah Ayah 29 Nov 2026 23:43 WIB, screenshot daftar
  Binance Futures USD-M diurutkan 24h Change): universe KEDUA mode
  = 50 gainer + 50 loser teratas diranking perubahan harga 24 jam
  (ticker /fapi/v1/ticker/24hr, sama seperti daftar di gambar).
  Harian: ranking 6 jam v1.5.41 DIGANTI kembali ke 24 jam + jumlah
  30 -> 50/sisi (kunci harian_universe_per_side = 50); langkah
  klines 6 jam dihapus (_perubahan_jam, pra-saring 100/sisi,
  kunci harian_universe_hours) — beban -400 bobot/scan.
  Normal: 20 -> 50/sisi (kunci baru normal_universe_per_side =
  50; kunci lama harian_scan_per_side yang namanya harian tapi
  dipakai normal dihapus); ranking normal memang sudah 24 jam.
  Gerbang entry/skor/TP-SL/funding/bias tidak berubah.
  v1.5.44 (koreksi Ayah 29 Nov 2026 23:56 WIB — "bukan
  berdasarkan gainer dan loser"): universe BUKAN 50 gainer +
  50 loser per sisi, melainkan SATU daftar top 50 koin dengan
  perubahan harga 24 jam TERBESAR secara absolut
  (|priceChangePercent|), campur naik dan turun, di KEDUA mode.
  Loser -30% mengalahkan gainer +5% karena gerakannya lebih
  besar. Ranking HANYA memilih koin yang dievaluasi (50/scan,
  bukan 100); arah BUY/SELL tiap kandidat TETAP dari gerbang
  yang sudah ada (hipotesis sisi dari tanda perubahan, bias/
  sinyal yang memutuskan). Kunci per-sisi
  (harian_universe_per_side, normal_universe_per_side) DIHAPUS,
  diganti kunci top-N per mode (harian_universe_top_n,
  normal_universe_top_n = 50). Beban turun: 50 kandidat/scan.
  v1.5.45 (perintah Ayah 30 Nov 2026 12:04 WIB — kembali ke
  urutan BATAL dulu, baru PASANG untuk geser SL breakeven):
  urutan pasang-dulu v1.5.39 ternyata GAGAL TERUS di live dengan
  -4130 — Binance menolak SL baru bertipe closePosition selagi SL
  lama (closePosition, arah sama) masih aktif (LAYERUSDT 30 Nov
  2026 00:57-06:07 WIB: BEP gagal tiap tick, SL lama 0,0418
  dipertahankan, posisi akhirnya tutup di SL lama, net +0,14
  padahal ~+0,56 bila BEP 0,0427 berhasil). Kini: batal SL lama
  dulu (algoId tersimpan), verifikasi SL lama benar-benar hilang,
  baru pasang SL breakeven + verifikasi; bila batal gagal, SL
  lama tetap dan geseran dibatalkan tanpa pasang; bila pasang
  gagal sesudah batal, log KRITIS (posisi sempat tanpa SL) dan
  geseran dicoba lagi tick berikut (ensure_tp_sl memasang ulang
  SL yang hilang). Aturan lain tidak berubah (pemicu BEP,
  guard sisi aman, TP1/TP2/SL, skor, universe).
  v1.5.46 (perintah Ayah 30 Nov 2026 14:18 WIB — harian IKUT
  TREN): arah harian TIDAK LAGI dari tanda perubahan 24 jam.
  Dulu (fade, v1.5.44 ke bawah): naik -> SELL, turun -> BUY,
  tren 1H hanya mengonfirmasi — 30 Nov 2026 ~70% kandidat gugur
  di "harga di sisi salah EMA50 1H" dan harian 0 entry seharian
  karena tren 1H penggerak besar masih searah gerakannya. Kini:
  BUY bila tren 1H naik (EMA50 di atas EMA200, pisah >= 0,5%,
  harga di atas EMA50), SELL bila tren 1H turun (kebalikannya);
  tren lemah/tidak searah -> tolak "bias 1H lemah". Arah
  diturunkan dari tren 1H di _evaluate_harian memakai klines 1H
  yang sama (tanpa fetch ganda); scan() meneruskan None untuk
  harian. Gerbang bias lama dipertahankan sebagai pengaman
  (lolos oleh konstruksi). Perubahan 24 jam HANYA memilih
  universe (top 50 |perubahan|, tidak berubah). Mode NORMAL
  tidak disentuh (tetap mean-reversion, hipotesis dari tanda
  perubahan). Gerbang lain tidak berubah (pullback, MACD, RSI,
  rejection, funding, vol, sizing, TP1/TP2, BEP, skor).
  v1.5.55 (perintah Ayah 2 Des 2026 12:45 WIB — HAPUS FILTER REZIM
  BTC, satu perubahan saja): filter rezim v1.5.37 DIHAPUS — trade
  harian tidak bergantung pada BTC. Filter itu melewati seluruh scan
  harian bila pisah EMA50/EMA200 BTC 1 jam < 0,30%; 2 Des 2026 ia
  melewati 962 scan (943x BTC chop, pisah maks 0,11%) sehingga
  harian 0 trade seharian. Dihapus: helper _btc_1h_ranging,
  pemanggilan di scan(), kunci harian_btc_chop_max_sep_pct
  (DEFAULTS, ENV, load_config). TIDAK disentuh: blok LONG bila
  candle 15m BTC turun > 0,5% (harian_btc_dump_pct) dan tutup
  manual anomali BTC — keduanya tetap jalan.
  v1.5.57 (perintah Ayah 4 Des 2026 06:58 WIB — VETO TREN 1 JAM
  MODE NORMAL, satu perubahan saja): short/long yang melawan tren
  1 jam ditolak — tren 1 jam diukur dari posisi harga terhadap
  MA7 1 jam + kemiringan MA7 (close di atas MA7 yang naik =
  uptrend, close di bawah MA7 yang turun = downtrend). Desain awal
  (veto dari warna candle 1 jam terakhir) DIBATALKAN sebelum rilis:
  dead code di mode normal — gerbang konfirmasi memakai candle yang
  sama (last_1h): SELL butuh candle merah, veto butuh hijau, jadi
  tidak pernah tercapai. Mode harian tidak disentuh; kunci config
  baru tidak ada; threshold lain tidak berubah.
  v1.5.56 (perintah Ayah 2 Des 2026 23:59 WIB — TP1 60% -> 40%
  KEDUA MODE, satu perubahan saja): payoff harian buruk 2 Des 2026
  (rata-rata menang +$0,87 vs rata-rata kalah -$0,47; 2W/10L/1D)
  — TP2 hampir tidak pernah kena, pemenang keluar lebih awal di
  TP1. Fraksi kuantitas TP1 dikecilkan 60% -> 40% di harian DAN
  normal supaya lebih banyak ukuran ikut lari ke TP2 (sisa 60%).
  Harga TP1 TETAP titik tengah entry-TP2 (v1.5.48); TP1 tetap
  reduce-only LIMIT. Kunci TP1 kini SATU untuk kedua mode:
  tp1_partial_pct = 0.40 (baru; ENV MONITOR_TP1_PARTIAL_PCT) —
  kunci lama harian_tp1_pct DIHAPUS (DEFAULTS, ENV, load_config).
  TIDAK disentuh: tutup manual parsial 60% saat profit (v1.5.35,
  manual_close_pct tetap 0.60), TP fleksibel normal 60%, pemicu
  BEP (qty < 90%), gerbang potong setengah risiko + tutup manual
  (qty >= 90%).
  v1.5.54 (perintah Ayah 1 Des 2026 23:16 WIB — HITUNG KOMISI
  ENTRY DI TUTUP, satu perbaikan saja, TANPA ubah aturan trading):
  _reconcile_one kini memotong komisi entry dari TUTUP. entry_time
  dicatat sebagai now_wib() saat posisi direkam — sesudah fill entry
  masuk — sehingga jendela userTrades yang mulai tepat di entry_ms
  melewatkan fill entry (realizedPnl 0, commission > 0); tiap TUTUP
  kelebihan ~komisi entry (normal ~$0,01, harian ~$0,01-0,03) dan
  ini menjelaskan sisa selisih normal -0,26 pada 1 Des 2026.
  Perbaikan: jalur buka posisi menyimpan entry_order_id di state
  (market normal + limit harian terisi); _reconcile_one memundurkan
  jendela ENTRY_FILL_LOOKBACK_MS (15 menit) bila entry_order_id ada
  dan menghitung juga fill ber-orderId entry itu — fill posisi lama
  di simbol yang sama (orderId lain, waktu < entry_ms) tetap tidak
  masuk. Tanpa entry_order_id (posisi lama/warisan/eksternal),
  perilaku lama dipertahankan; posisi warisan tidak kena karena
  entry_time-nya waktu fill API (v1.5.36). Dedup seen_trades
  (v1.5.53) tetap mencegah hitung ganda, retry pending (until_ms)
  dan TP1 parsial tidak berubah.
  v1.5.53 (perintah Ayah 1 Des 2026 22:51 WIB — PERBAIKI DEDUP FILL
  TUTUP, satu perbaikan saja, TANPA ubah aturan trading): kunci dedup
  seen_trades di _reconcile_one ditambah id trade userTrades
  ("SYMBOL|orderId|time|id"; fill tanpa id memakai penanda "tanpa-id",
  perilaku seperti kunci lama). Kunci lama melipat fill multi-bagian
  satu order di milidetik yang sama jadi satu — terbukti live oleh
  v1.5.52 (1 Des 2026): HUSDT 16 fill -1,38 tapi TUTUP cuma -0,13,
  DEXE -0,69, XMR -0,46, JST -0,20 terbuang; selisih income (-4,36)
  vs TUTUP (-1,63) sebesar -2,73. Fill yang sama (id sama) tetap
  dihitung sekali; TP1 parsial tetap masuk TUTUP. Kunci lama 3
  komponen tidak perlu migrasi (state.json tidak bertahan
  antar-deploy, tanpa volume).
  v1.5.52 (perintah Ayah 1 Des 2026 22:31 WIB — PERBAIKI PENGHITUNG
  PnL HARIAN, diagnostik + hitung saja, TANPA ubah aturan trading):
  refresh_daily_pnl memakai limit 1000 baris per jenis (konstanta
  INCOME_LIMIT; dulu 100 — 1 Des 2026 COMMISSION harian tepat 100
  baris sehingga jumlah komisi beku di -0,33 sejak pagi, baris sore
  tidak kehitung). Baris "Rincian income harian" v1.5.50 tidak
  berubah; tiap total berubah >= 0,01, satu baris INFO kedua
  "Rincian baris REALIZED_PNL" merinci agregat per simbol (jumlah
  baris + jumlah income) dan daftar lengkap tiap baris (simbol,
  income, jam WIB) urut waktu — untuk mengaitkan selisih jumlah
  TUTUP (-1,63) vs income (-3,06) 1 Des 2026 ke baris-barisnya (68
  baris REALIZED_PNL sementara 29 tutup + TP1 hanya menjelaskan
  ~31). Mode NORMAL tidak diubah aturannya, tapi memakai
  refresh_daily_pnl yang sama sehingga hitungannya ikut membaik.
  v1.5.51 (perintah Ayah 1 Des 2026 11:06 WIB — POTONG SETENGAH
  RISIKO, HARIAN SAJA; kasus INXUSDT 1 Des 2026: rugi merayap
  -0,01 -> -0,62 dalam 14 menit lalu kena SL -1,27, TANPA satu pun
  sinyal tutup manual — pemicu tutup manual berbasis KEJADIAN,
  bukan besar rugi): bila posisi harian berumur >= 3 mnt, qty
  masih >= 90% qty_open (sebelum TP1, syarat sama seperti tutup
  manual) dan floating PnL <= -0,5x risiko (kunci baru
  harian_potongan_risiko_pct = 0,5), tutup PENUH via market
  (alasan "potong setengah risiko"). Keluar jauh di atas harga SL,
  jadi BUKAN tutup SL untuk circuit breaker (rangkaian SL
  ter-reset seperti tutup manual lain); jeda re-entry 4 jam +
  jeda tutup 30 mnt berlaku lewat reconcile_closed. Mode NORMAL
  tidak diubah (sudah punya penjaga rugi -$0,50).
  v1.5.50 (perintah Ayah 1 Des 2026 10:10 WIB — DIAGNOSTIK selisih PnL
  harian 1 Des: jumlah TUTUP -1,83 vs penghitung income -3,48, selisih
  -1,64 belum terjawab; saldo virtual mengikuti TUTUP, jadi yang
  menyimpang hanya penghitung): refresh_daily_pnl kini ikut membaca
  FUNDING_FEE tapi HANYA dicatat di log (tidak masuk total — definisi
  PnL harian tidak berubah; dari kode, funding memang bukan penyebab
  karena tidak pernah dibaca). Tiap total berubah >= 0,01, satu baris
  INFO "Rincian income harian" mencatat jumlah baris + jumlah tiap
  jenis (REALIZED_PNL, COMMISSION, FUNDING_FEE) dan 5 REALIZED_PNL
  terbesar magnitudenya (simbol, income, jam WIB). TIDAK ada aturan
  trading yang berubah (gerbang, skor, TP/SL, sizing, cooldown tetap).
  v1.5.49 (perintah Ayah 30 Nov 2026 23:41 WIB — funding harian
  dilonggarkan 0,03% -> 0,10% + pemisah bias 1H 0,5% -> 0,3%,
  HARIAN SAJA): 30 Nov 2026 harian hanya buka 1 posisi (SONIC,
  menang +1,26) — analisa corong malam itu (~260 scan, sampel
  13 scan = 650 Tolak): bias 1H lemah 45,8%, jauh dari EMA21
  27,4%, funding 20,3%; tiga gerbang awal membunuh 93,5%
  penolakan. Gerbang funding (v1.5.10) dibuat saat harian masih
  fade — kini harian IKUT TREN (v1.5.46), funding positif di tren
  naik itu normal, jadi gerbang lama sistematis menolak BUY
  searah tren (dan SELL di tren turun). Kunci
  harian_funding_max_abs 0,0003 -> 0,001; harian_bias_min_sep_pct
  0,005 -> 0,003. Mode NORMAL tidak disentuh (funding_max_abs
  tetap 0,005 = 0,5%; tidak ada gerbang bias). Jendela hindari
  funding (funding_avoid_minutes) tidak berubah.
  v1.5.48 (perintah Ayah 30 Nov 2026 15:23 WIB — TP1 = TITIK
  TENGAH entry dan TP penuh, tutup 60%, SEMUA mode): TP1 lama
  memakai target profit tetap — harian $0,80 (v1.5.27), normal
  $0,50 (v1.5.29) — harganya entry ± (profit / qty), jadi TP1
  normal hanya 1% dari entry sementara TP2 2,5%: keduanya
  terlihat menumpuk dan TP1 jarang kena (29 Nov 2026: 7
  kekalahan normal tak pernah menyentuh TP1). Kini TP penuh
  (TP2) dibuat dulu, TP1 = (entry + TP2) / 2, dibulatkan ke
  tickSize: normal TP1 1,25% (realisasi 60% = $0,375),
  harian TP1 1x jarak SL (TP2 RR 1:2). TP1 WAJIB diturunkan
  dari harga TP2 yang AKTUAL (state tp_price / setup tp /
  tp2_price), bukan dihitung ulang dari rumus lain — bila TP2
  tidak tersedia/invalid saat TP1 mau dipasang, fail-closed
  dengan log jelas (TP1 tidak dipasang). Kunci target profit
  tetap harian_tp1_profit_usdt + normal_tp1_profit_usdt
  DIHAPUS (DEFAULTS/load_config/env/config.example.ini).
  Aturan lain tidak berubah (TP2, SL, BEP cancel-first,
  leverage efektif v1.5.47, gerbang, skor, universe).
  v1.5.47 (perintah Ayah 30 Nov 2026 ~14:49 WIB — leverage
  OTOMATIS ikut batas simbol, maks x20; tambahan ~14:50 WIB —
  bila tetap gagal -2027, lewati simbol itu): entry METUSDT
  gagal -2027 ("Exceeded the maximum allowable position at
  current leverage") 30 Nov 2026 14:31 WIB — MET kontrak
  pre-market yang leverage maksnya cuma 5x, sementara monitor
  selalu pakai 20x. Kini leverage efektif = min(maks simbol
  dari GET /fapi/v1/leverageBracket tier 1, max_leverage = 20):
  simbol 5x -> 5x, simbol 50x -> tetap 20x (cap), simbol 20x
  -> 20x. Bracket di-cache 24 jam di memori dan dibaca MALAS
  hanya saat setup sudah lolos semua gerbang (bukan tiap scan);
  fetch gagal -> fail-open ke 20x + warning. Leverage efektif
  dipakai saat set leverage sebelum entry (Isolated harian +
  Cross normal; -4028 'already exist' = sukses) DAN saat
  hitung margin (margin = notional / leverage efektif) SEBELUM
  cek batas margin — jadi MET di 5x butuh margin ~$23,60 >
  cap $10 langsung ditolak dengan alasan jelas tanpa memanggil
  Binance; normal di bawah 20x butuh margin > $2,50 juga
  ditolak. Bila entry TETAP gagal -2027 (mis. bracket gagal
  dibaca lalu fail-open 20x), simbol dilewati sampai ganti hari
  WIB berikutnya — hanya -2027 yang memicu lewati (error lain
  tidak); scan mengecualikannya seperti skip_symbols. Aturan
  lain tidak berubah (gerbang, skor, universe, TP/SL, BEP).
- Satu simbol hanya dipegang sekali: scan melewati simbol yang sudah
  ada posisinya, dan open_position menolak duplikat (posisi yang sama
  di market akan bergabung dan melipatgandakan notional + risiko SL).
- Pengaman maks posisi (v1.3.8): open_position membaca ulang jumlah posisi
  sesaat sebelum kirim order — cek di awal tick bisa kedaluwarsa bila dua
  proses jalan bersamaan (redeploy overlap), seperti USELESSUSDT 17:01 WIB
  21 Nov 2026 yang membuat posisi jadi 3 padahal maks 2.
- Jeda re-entry: coin yang tutup RUGI tidak boleh dibuka lagi dalam 7 jam
  berikutnya (dihitung dari income REALIZED_PNL; berlaku juga untuk tutup
  oleh TP/SL server). Sejak v1.4.0 (evaluasi 21 Nov 2026 23:30 WIB): jeda
  30 menit sesudah tutup APA PUN (menang/kalah) — cegah bolak-balik buka
  coin yang sama (churn, mis. SKYAI dibuka 4x dalam 2 jam).
- TP dini (fleksibel/time exit) hanya bila profit >= $0,50 — close
  di bawah itu habis dimakan fee (ETH long tutup net -0,00). Minimal
  dinaikkan dari $0,30 (v1.4.0): kemenangan TP fleksibel malam 21 Nov
  rata-rata hanya +$0,47, lebih kecil dari rata-rata kalah -$0,68.
- Breakeven: profit posisi >= +$1,00 -> geser SL ke harga entry.
- TP fleksibel: posisi profit + harga mulai berbalik -> tutup market SEGERA
  (v1.5.29: hanya 60%, sisakan 40% ke TP2/SL — perintah Ayah
  25 Nov 2026 12:24 WIB).
  Sejak 21 Nov 2026 17:27 WIB (perintah Ayah): candle 1 menit berlawanan
  arah saja sudah cukup, tanpa menunggu harga menembus MA(7).
- Hold 15-30 menit; minus -$0,80 (SL maks, v1.4.0 — dulu -$1,00) -> tutup
  market (safety net; 21 Nov 3 tutup manual melewati -$1,00, terburuk
  IDOL -1,49, karena tick 45 detik lebih lambat dari gerak harga).
- Harian harus profit: pantau PnL harian (realised bersih, WIB); kalau hari
  sudah profit, jaga jangan berbalik minus; kalau masih minus, hanya A-grade.
- Scan long (pantulan) dan short (spike 1 jam); hindari buka dekat funding
  (07:00, 15:00, 23:00 WIB).

Mode baca-saja (READ_ONLY=true, default): hanya membaca posisi/order dan
menulis log perbandingan. TIDAK open/close/pasang TP-SL. Jalankan 1 hari
dulu, bandingkan dengan loop browser, baru ubah ke READ_ONLY=false.

Kredensial TIDAK PERNAH ditulis di file ini. Isi di config.ini (dibuat dari
config.example.ini) atau lewat environment variable BINANCE_API_KEY /
BINANCE_API_SECRET (deploy Northflank). API key/secret/signature TIDAK
PERNAH masuk log.
"""

import configparser
from decimal import ROUND_FLOOR, Decimal
import hashlib
import hmac as hmac_mod
import ipaddress
import json
import logging
import math
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

VERSION = "1.7.8"

# Deteksi ulang mode posisi akun (v1.7.5): tiap sekian tick
# (~15 menit pada interval 45 detik) GET /fapi/v1/positionSide/dual
# dibaca lagi, supaya perubahan Hedge/One-way di akun (atau
# deteksi awal yang gagal) tertangkap tanpa restart. Override
# MONITOR_POSITION_MODE=hedge|oneway mematikan deteksi berkala.
POSITION_MODE_DETECT_INTERVAL_TICKS = 20

# Sinkron jam ke server Binance (v1.5.33): GET /fapi/v1/time weight 1,
# murah — dipakai sekali saat startup + berkala tiap interval ini.
TIME_SYNC_INTERVAL_SECONDS = 1800  # 30 menit

# Maks percobaan baca fill tutup yang menunggu (v1.5.31): tiap percobaan
# = 1 tick (~45 detik). Sesudah batas ini, tutup dicatat sebagai
# "tanpa fill terbaca" + kedua cooldown di-seed (fail-safe).
PENDING_CLOSE_MAX_ATTEMPTS = 5

# Batas baris tiap jenis saat membaca GET /fapi/v1/income (v1.5.52):
# dulu 100 — 1 Des 2026 COMMISSION harian tepat 100 baris sehingga
# jumlah komisi beku di -0,33 sejak pagi. Binance mengizinkan
# sampai 1000 baris per panggilan.
INCOME_LIMIT = 1000

# Jendela mundur (ms) saat membaca fill untuk rekonsiliasi tutup
# (v1.5.54): entry_time dicatat sebagai now_wib() saat posisi
# direkam — sesudah fill entry masuk — sehingga userTrades yang
# mulai tepat di entry_ms melewatkan fill entry (komisi entry tidak
# terhitung di TUTUP). Bila entry_order_id diketahui, jendela
# dimundurkan sejauh ini dan hanya fill ber-orderId entry itu yang
# diambil dari bagian mundur; fill posisi lama di simbol yang sama
# (orderId lain, waktu < entry_ms) tetap tidak masuk. Lag fill ke
# pencatatan paling banter ~2 tick (45 detik/tick), jadi 15 menit
# sangat longgar.
ENTRY_FILL_LOOKBACK_MS = 15 * 60 * 1000

# Market cap CoinGecko (v1.5.40): endpoint publik gratis tanpa kunci,
# cache 1 jam di memori — jauh di bawah batas gratis CoinGecko
# (~5-30 panggilan/menit) karena fetch hanya sekali per jam.
COINGECKO_MARKETS_URL = "https://api.coingecko.com/api/v3/coins/markets"
MARKET_CAP_CACHE_TTL_SECONDS = 3600  # 1 jam

# Leverage bracket Binance (v1.5.47): leverage maks tiap simbol
# dibaca dari GET /fapi/v1/leverageBracket (tier 1 =
# initialLeverage tertinggi), cache 24 jam di memori — bracket
# jarang berubah; fetch hanya saat setup sudah lolos semua gerbang
# dan akan dibuka (malas), bukan tiap scan.
LEVERAGE_BRACKET_TTL_SECONDS = 24 * 3600  # 24 jam

WIB = timezone(timedelta(hours=7))  # WIB = UTC+7, tanpa DST (stdlib saja)

# ---------------------------------------------------------------------------
# Guard demo/live (v1.7.0, perintah Ayah 13 Des 2026 00:41 WIB)
# ---------------------------------------------------------------------------
# Default DEMO: hanya host demo/testnet yang boleh, host produksi
# ditolak mentah-mentah (perilaku lama tidak berubah). LIVE hanya
# bila MONITOR_LIVE_MODE=true, dan saat itu host WAJIB
# fapi.binance.com — host demo/testnet/asing ditolak (fail-closed
# dua arah, supaya service live tidak diam-diam jalan di akun demo
# dan service demo tidak pernah menyentuh uang sungguhan).
ALLOWED_HOSTS = {"demo-fapi.binance.com", "testnet.binancefuture.com"}
LIVE_HOSTS = {"fapi.binance.com"}
BLOCKED_HOSTS = {
    "fapi.binance.com", "api.binance.com", "api1.binance.com",
    "api2.binance.com", "api3.binance.com", "api4.binance.com",
    "fapi1.binance.com", "fapi2.binance.com",
}


class DemoGuardError(Exception):
    """Dilempar bila konfigurasi host tidak cocok dengan mode demo/live."""


def check_base_url(base_url, live_mode=False):
    """Validasi keras host terhadap mode demo/live (fail-closed dua arah).

    Tanpa live_mode (default): hanya host demo/testnet yang boleh,
    host produksi ditolak seperti dulu. Dengan live_mode=True: host
    WAJIB fapi.binance.com — host demo/testnet/asing ditolak supaya
    service live tidak pernah diam-diam jalan di akun demo.

    Args:
        base_url: URL dasar API dari konfigurasi.
        live_mode: True bila MONITOR_LIVE_MODE=true (akun sungguhan).

    Returns:
        Host (huruf kecil) yang sudah lolos validasi.

    Raises:
        DemoGuardError: Bila host tidak cocok dengan mode yang diminta.
    """
    host = urllib.parse.urlparse(base_url).hostname or ""
    host = host.lower()
    if live_mode:
        if host in LIVE_HOSTS:
            return host
        raise DemoGuardError(
            "DITOLAK: MONITOR_LIVE_MODE=true tapi host %s bukan host "
            "LIVE. Mode live WAJIB %s — periksa BINANCE_BASE_URL."
            % (host, ", ".join(sorted(LIVE_HOSTS)))
        )
    if host in BLOCKED_HOSTS:
        raise DemoGuardError(
            "DITOLAK: %s adalah host LIVE Binance. Monitor ini DEMO SAJA "
            "tanpa MONITOR_LIVE_MODE=true." % host
        )
    if host not in ALLOWED_HOSTS:
        raise DemoGuardError(
            "DITOLAK: host %s tidak dikenal. Hanya boleh %s."
            % (host, ", ".join(sorted(ALLOWED_HOSTS)))
        )
    return host


def nama_mode_strategi(cfg):
    """Nama mode strategi aktif dari konfigurasi hasil akhir (v1.7.4).

    Precedence sama seperti scan(): tiktok > harian > scalp >
    normal. Dipakai baris startup + DIAG supaya mode strategi yang
    benar-benar jalan selalu terbaca eksplisit di log deploy —
    kejadian 13 Des 2026 service live jalan HARIAN tanpa ketahuan
    karena startup hanya menyebut TRADING/BACA-SAJA.

    Args:
        cfg: Konfigurasi hasil load_config (flag mode sudah bool;
            string "true" juga diterima supaya aman di tes).

    Returns:
        "TIKTOK", "HARIAN", "SCALP", atau "NORMAL".
    """
    def _aktif(kunci):
        """True bila flag mode di cfg menyala (bool atau string)."""
        v = cfg.get(kunci)
        if isinstance(v, str):
            return v.strip().lower() in ("1", "true", "yes", "on")
        return bool(v)

    if _aktif("tiktok_mode"):
        return "TIKTOK"
    if _aktif("harian_mode"):
        return "HARIAN"
    if _aktif("scalp_mode"):
        return "SCALP"
    return "NORMAL"


# ---------------------------------------------------------------------------
# Konfigurasi
# ---------------------------------------------------------------------------
DEFAULTS = {
    "base_url": "https://demo-fapi.binance.com",
    "recv_window": "5000",
    "interval_seconds": "45",
    "read_only": "true",
    # v1.7.0 (perintah Ayah 13 Des 2026 00:41 WIB — mulai live mode
    # normal): live_mode=false (default) = perilaku demo lama persis,
    # host produksi ditolak. live_mode=true = host WAJIB
    # fapi.binance.com (fail-closed dua arah, lihat check_base_url).
    "live_mode": "false",
    # v1.7.0: batas rugi harian (kesepakatan Ayah 4 Des 2026: -$5
    # dipasang lagi saat live; di demo mati). 0 = mati. Bila > 0 dan
    # PnL harian <= -limit, entry baru berhenti di semua mode;
    # posisi terbuka tetap dikelola penuh.
    "daily_loss_limit_usdt": "0",
    # v1.7.0: saklar entry untuk fase verifikasi. Kosong = belum
    # diset eksplisit: defaultnya True di demo, False di live
    # (deploy live pertama tidak boleh langsung membuka posisi
    # sebelum verifikasi baca-saja lolos). Nilai eksplisit
    # true/false selalu menang. Dinormalisasi di load_config.
    "entries_enabled": "",
    # v1.7.5 (perintah Ayah 13 Des 2026 "Buat mode hedge juga"):
    # mode posisi akun Binance. "auto" (default) = deteksi lewat
    # GET /fapi/v1/positionSide/dual saat startup + berkala;
    # "hedge"/"oneway" = override darurat yang memaksa mode itu
    # tanpa deteksi. Nilai lain dinormalisasi jadi "auto".
    "position_mode": "auto",
    "max_positions": "2",
    "margin_usdt": "2.5",
    "notional_usdt": "50",
    "leverage": "20",
    # v1.5.47 (perintah Ayah 30 Nov 2026 ~14:49 WIB): leverage
    # MAKSIMAL (cap) — leverage efektif = min(maks simbol, cap ini).
    "max_leverage": "20",
    "sl_max_usdt": "0.80",
    "tp_pct": "0.025",
    "sl_pct": "0.02",
    "scalp_mode": "false",
    "scalp_tp_pct": "0.025",
    "scalp_sl_pct": "0.02",
    "scalp_hold_max_minutes": "10",
    "scalp_breakeven_profit_usdt": "0.30",
    "scalp_eval_min_net_usdt": "0.50",
    "harian_mode": "true",
    "harian_min_volume_24h_usdt": "50000000",
    "harian_max_spike_1h_pct": "0.40",
    "harian_funding_max_abs": "0.001",
    "harian_risk_pct": "0.02",
    # v1.5.58 (perintah Ayah 6 Des 2026 13:34 WIB): margin harian
    # jadi rentang 5-10% saldo virtual — kunci lama max_margin_usdt
    # (batas tetap $10/posisi, v1.5.11) DIHAPUS.
    "harian_margin_min_pct": "0.05",
    "harian_margin_max_pct": "0.10",
    "harian_sl_atr_mult": "1.5",
    "harian_sl_min_pct": "0.0015",
    "harian_tp2_rr": "2.0",
    "normal_max_loss_usdt": "0.50",
    # v1.7.7 (perintah Irma 15 Des 2026): entry LIMIT mode Normal
    # kedaluwarsa 30 menit bila tidak terisi (harian 10 menit).
    "normal_limit_entry_timeout_minutes": "30",
    "normal_min_market_cap_usdt": "50000000",
    "normal_universe_top_n": "50",
    "manual_close_pct": "0.60",
    "harian_manual_close_full_loss_usdt": "0.00",
    # v1.5.51 (perintah Ayah 1 Des 2026 11:06 WIB): potong
    # setengah risiko — ambang floating PnL sebagai pecahan risiko
    # (0,5 = tutup bila rugi sudah setengah risiko).
    "harian_potongan_risiko_pct": "0.5",
    "tp1_partial_pct": "0.40",
    "harian_universe_top_n": "50",
    "harian_circuit_breaker_losses": "2",
    "harian_limit_entry_timeout_minutes": "10",
    "harian_eval_min_net_usdt": "0.50",
    "harian_lock_green": "true",
    "harian_lock_green_threshold_usdt": "5.00",
    "harian_green_score_min": "75",
    "harian_negative_score_min": "75",
    "harian_pullback_max_pct": "0.003",
    "harian_btc_dump_pct": "0.005",
    "harian_bias_min_sep_pct": "0.003",
    "harian_reentry_cooldown_hours": "4",
    # v1.6.0 (perintah Ayah 9 Des 2026 22:24 WIB): mode TIKTOK —
    # trend-following EMA 8/21/125 (dokumen setup EMA), entry
    # 30m-1h, universe top-50 volume 24 jam. SL struktural
    # (swing 6 candle 1h), TP1 0,9x SL tutup 40%, TP2 1,5x SL.
    "tiktok_mode": "false",
    "tiktok_universe_top_n": "50",
    "tiktok_min_volume_24h_usdt": "50000000",
    "tiktok_max_spike_1h_pct": "0.40",
    "tiktok_funding_max_abs": "0.001",
    "tiktok_risk_pct": "0.02",
    "tiktok_sl_min_pct": "0.005",
    "tiktok_sl_max_pct": "0.04",
    "tiktok_tp1_mult": "0.9",
    "tiktok_tp2_mult": "1.5",
    "tiktok_margin_min_pct": "0.05",
    "tiktok_margin_max_pct": "0.10",
    "tiktok_btc_dump_pct": "0.005",
    "tiktok_reentry_cooldown_hours": "4",
    "tiktok_max_positions": "2",
    "tiktok_circuit_breaker_losses": "2",
    "tiktok_lock_green": "true",
    "tiktok_lock_green_threshold_usdt": "5.00",
    # v1.6.1 (perintah Ayah 10 Des 2026 09:22 WIB): tutup balik arah —
    # profit menyusut dari puncak.
    "tiktok_reversal_peak_min_usdt": "0.30",
    "tiktok_reversal_giveback_usdt": "0.30",
    # v1.6.2 (perintah Ayah 10 Des 2026 19:59 WIB): tutup balik arah
    # juga bila profit menyusut 30% dari puncak (pemicu persen,
    # OR dengan pemicu absolut $0,30).
    "tiktok_reversal_giveback_pct": "30.0",
    "reentry_cooldown_hours": "7",
    "close_cooldown_minutes": "30",
    "rsi_period": "14",
    "rsi_short_min": "60",
    "rsi_long_max": "40",
    "breakeven_profit_usdt": "1.0",
    "tp_min_usdt": "0.50",
    "hold_min_minutes": "15",
    "hold_max_minutes": "30",
    "score_min": "75",
    "score_min_day_green": "80",
    "funding_avoid_minutes": "15",
    "funding_max_abs": "0.005",
    "initial_virtual_balance": "73.36",
    "sim_log": "sim-50-usdt.md",
    "state_file": "state.json",
    "log_dir": "logs",
    "skip_symbols": "SOXSUSDT",
}


# Environment variable yang boleh menimpa config.ini (untuk deploy server /
# Northflank: kredensial diisi lewat Secrets, bukan file). Nilai dari env
# selalu menang atas file.
ENV_OVERRIDES = {
    "BINANCE_API_KEY": "api_key",
    "BINANCE_API_SECRET": "api_secret",
    "BINANCE_BASE_URL": "base_url",
    "BINANCE_RECV_WINDOW": "recv_window",
    "MONITOR_READ_ONLY": "read_only",
    # v1.7.0 (live, perintah Ayah 13 Des 2026 00:41 WIB).
    "MONITOR_LIVE_MODE": "live_mode",
    "MONITOR_DAILY_LOSS_LIMIT_USDT": "daily_loss_limit_usdt",
    "MONITOR_ENTRIES_ENABLED": "entries_enabled",
    # v1.7.5: override mode posisi hedge|oneway|auto.
    "MONITOR_POSITION_MODE": "position_mode",
    "MONITOR_INTERVAL_SECONDS": "interval_seconds",
    "MONITOR_MAX_POSITIONS": "max_positions",
    "MONITOR_MARGIN_USDT": "margin_usdt",
    "MONITOR_NOTIONAL_USDT": "notional_usdt",
    "MONITOR_LEVERAGE": "leverage",
    "MONITOR_MAX_LEVERAGE": "max_leverage",
    "MONITOR_SL_MAX_USDT": "sl_max_usdt",
    "MONITOR_TP_PCT": "tp_pct",
    "MONITOR_SL_PCT": "sl_pct",
    "MONITOR_SCALP_MODE": "scalp_mode",
    "MONITOR_SCALP_TP_PCT": "scalp_tp_pct",
    "MONITOR_SCALP_SL_PCT": "scalp_sl_pct",
    "MONITOR_SCALP_HOLD_MAX_MINUTES": "scalp_hold_max_minutes",
    "MONITOR_SCALP_BREAKEVEN_PROFIT_USDT": "scalp_breakeven_profit_usdt",
    "MONITOR_SCALP_EVAL_MIN_NET_USDT": "scalp_eval_min_net_usdt",
    "MONITOR_HARIAN_MODE": "harian_mode",
    "MONITOR_HARIAN_MIN_VOLUME_24H_USDT": "harian_min_volume_24h_usdt",
    "MONITOR_HARIAN_MAX_SPIKE_1H_PCT": "harian_max_spike_1h_pct",
    "MONITOR_HARIAN_FUNDING_MAX_ABS": "harian_funding_max_abs",
    "MONITOR_HARIAN_RISK_PCT": "harian_risk_pct",
    "MONITOR_HARIAN_MARGIN_MIN_PCT": "harian_margin_min_pct",
    "MONITOR_HARIAN_MARGIN_MAX_PCT": "harian_margin_max_pct",
    "MONITOR_HARIAN_SL_ATR_MULT": "harian_sl_atr_mult",
    "MONITOR_HARIAN_SL_MIN_PCT": "harian_sl_min_pct",
    "MONITOR_HARIAN_TP2_RR": "harian_tp2_rr",
    "MONITOR_NORMAL_MAX_LOSS_USDT": "normal_max_loss_usdt",
    "MONITOR_NORMAL_MIN_MARKET_CAP_USDT": "normal_min_market_cap_usdt",
    "MONITOR_NORMAL_LIMIT_ENTRY_TIMEOUT_MINUTES":
        "normal_limit_entry_timeout_minutes",
    "MONITOR_NORMAL_UNIVERSE_TOP_N": "normal_universe_top_n",
    "MONITOR_MANUAL_CLOSE_PCT": "manual_close_pct",
    "MONITOR_HARIAN_MANUAL_CLOSE_FULL_LOSS_USDT":
        "harian_manual_close_full_loss_usdt",
    "MONITOR_HARIAN_POTONGAN_RISIKO_PCT":
        "harian_potongan_risiko_pct",
    "MONITOR_TP1_PARTIAL_PCT": "tp1_partial_pct",
    "MONITOR_HARIAN_UNIVERSE_TOP_N": "harian_universe_top_n",
    "MONITOR_HARIAN_CIRCUIT_BREAKER_LOSSES": "harian_circuit_breaker_losses",
    "MONITOR_HARIAN_LIMIT_ENTRY_TIMEOUT_MINUTES":
        "harian_limit_entry_timeout_minutes",
    "MONITOR_HARIAN_EVAL_MIN_NET_USDT": "harian_eval_min_net_usdt",
    "MONITOR_HARIAN_LOCK_GREEN": "harian_lock_green",
    "MONITOR_HARIAN_LOCK_GREEN_THRESHOLD_USDT":
        "harian_lock_green_threshold_usdt",
    "MONITOR_HARIAN_GREEN_SCORE_MIN": "harian_green_score_min",
    "MONITOR_HARIAN_NEGATIVE_SCORE_MIN": "harian_negative_score_min",
    "MONITOR_HARIAN_PULLBACK_MAX_PCT": "harian_pullback_max_pct",
    "MONITOR_HARIAN_BTC_DUMP_PCT": "harian_btc_dump_pct",
    "MONITOR_HARIAN_BIAS_MIN_SEP_PCT": "harian_bias_min_sep_pct",
    "MONITOR_HARIAN_REENTRY_COOLDOWN_HOURS": "harian_reentry_cooldown_hours",
    "MONITOR_TIKTOK_MODE": "tiktok_mode",
    "MONITOR_TIKTOK_UNIVERSE_TOP_N": "tiktok_universe_top_n",
    "MONITOR_TIKTOK_MIN_VOLUME_24H_USDT": "tiktok_min_volume_24h_usdt",
    "MONITOR_TIKTOK_MAX_SPIKE_1H_PCT": "tiktok_max_spike_1h_pct",
    "MONITOR_TIKTOK_FUNDING_MAX_ABS": "tiktok_funding_max_abs",
    "MONITOR_TIKTOK_RISK_PCT": "tiktok_risk_pct",
    "MONITOR_TIKTOK_SL_MIN_PCT": "tiktok_sl_min_pct",
    "MONITOR_TIKTOK_SL_MAX_PCT": "tiktok_sl_max_pct",
    "MONITOR_TIKTOK_TP1_MULT": "tiktok_tp1_mult",
    "MONITOR_TIKTOK_TP2_MULT": "tiktok_tp2_mult",
    "MONITOR_TIKTOK_MARGIN_MIN_PCT": "tiktok_margin_min_pct",
    "MONITOR_TIKTOK_MARGIN_MAX_PCT": "tiktok_margin_max_pct",
    "MONITOR_TIKTOK_BTC_DUMP_PCT": "tiktok_btc_dump_pct",
    "MONITOR_TIKTOK_REENTRY_COOLDOWN_HOURS":
        "tiktok_reentry_cooldown_hours",
    "MONITOR_TIKTOK_MAX_POSITIONS": "tiktok_max_positions",
    "MONITOR_TIKTOK_CIRCUIT_BREAKER_LOSSES":
        "tiktok_circuit_breaker_losses",
    "MONITOR_TIKTOK_LOCK_GREEN": "tiktok_lock_green",
    "MONITOR_TIKTOK_LOCK_GREEN_THRESHOLD_USDT":
        "tiktok_lock_green_threshold_usdt",
    "MONITOR_TIKTOK_REVERSAL_PEAK_MIN_USDT":
        "tiktok_reversal_peak_min_usdt",
    "MONITOR_TIKTOK_REVERSAL_GIVEBACK_USDT":
        "tiktok_reversal_giveback_usdt",
    "MONITOR_TIKTOK_REVERSAL_GIVEBACK_PCT":
        "tiktok_reversal_giveback_pct",
    "MONITOR_REENTRY_COOLDOWN_HOURS": "reentry_cooldown_hours",
    "MONITOR_CLOSE_COOLDOWN_MINUTES": "close_cooldown_minutes",
    "MONITOR_BREAKEVEN_PROFIT_USDT": "breakeven_profit_usdt",
    "MONITOR_TP_MIN_USDT": "tp_min_usdt",
    "MONITOR_HOLD_MIN_MINUTES": "hold_min_minutes",
    "MONITOR_HOLD_MAX_MINUTES": "hold_max_minutes",
    "MONITOR_SCORE_MIN": "score_min",
    "MONITOR_SCORE_MIN_DAY_GREEN": "score_min_day_green",
    "MONITOR_FUNDING_AVOID_MINUTES": "funding_avoid_minutes",
    "MONITOR_FUNDING_MAX_ABS": "funding_max_abs",
    "MONITOR_INITIAL_VIRTUAL_BALANCE": "initial_virtual_balance",
    "MONITOR_SKIP_SYMBOLS": "skip_symbols",
    "MONITOR_LOG_DIR": "log_dir",
    "MONITOR_STATE_FILE": "state_file",
    "MONITOR_SIM_LOG": "sim_log",
}


def load_config(path):
    """Baca config.ini, lalu timpa dengan environment variable bila ada.
    Tanpa file config pun bisa jalan bila kredensial diisi lewat env
    (deploy Northflank). Kredensial boleh kosong -> program menolak start
    (kecuali --check yang hanya menguji endpoint publik)."""
    cfg = dict(DEFAULTS)
    if os.path.exists(path):
        cp = configparser.ConfigParser()
        cp.read(path, encoding="utf-8")
        if cp.has_section("binance"):
            cfg.update(dict(cp.items("binance")))
        if cp.has_section("monitor"):
            cfg.update(dict(cp.items("monitor")))
        if cp.has_section("paths"):
            cfg.update(dict(cp.items("paths")))
    elif not any(k in os.environ for k in ENV_OVERRIDES):
        raise FileNotFoundError(
            "config.ini tidak ditemukan: %s\nSalin config.example.ini -> config.ini "
            "lalu isi API_KEY dan API_SECRET." % path
        )
    for env_key, cfg_key in ENV_OVERRIDES.items():
        if env_key in os.environ and os.environ[env_key] != "":
            cfg[cfg_key] = os.environ[env_key]
    # Normalisasi tipe
    cfg["recv_window"] = int(cfg["recv_window"])
    cfg["interval_seconds"] = int(cfg["interval_seconds"])
    cfg["read_only"] = cfg["read_only"].strip().lower() in ("1", "true", "yes", "on")
    # v1.7.0 (live, perintah Ayah 13 Des 2026 00:41 WIB): kunci live
    # WAJIB dinormalisasi seperti kunci lain (pelajaran v1.5.7).
    # entries_enabled tiga keadaan: kosong = belum diset eksplisit
    # -> default True di demo, False di live (fail-closed: deploy
    # live pertama hanya verifikasi baca-saja); nilai eksplisit
    # true/false selalu menang.
    cfg["live_mode"] = str(cfg["live_mode"]).strip().lower() in (
        "1", "true", "yes", "on")
    cfg["daily_loss_limit_usdt"] = float(cfg["daily_loss_limit_usdt"])
    _entries_mentah = str(cfg.get("entries_enabled", "")).strip().lower()
    if _entries_mentah == "":
        cfg["entries_enabled"] = not cfg["live_mode"]
    else:
        cfg["entries_enabled"] = _entries_mentah in (
            "1", "true", "yes", "on")
    # v1.7.5: mode posisi akun — hanya hedge/oneway/auto yang
    # dikenal; nilai lain (typo override darurat) jatuh ke auto
    # (deteksi), bukan crash dan bukan memaksa mode yang salah.
    _pm = str(cfg.get("position_mode", "auto")).strip().lower()
    cfg["position_mode"] = _pm if _pm in ("hedge", "oneway") else "auto"
    cfg["max_positions"] = int(cfg["max_positions"])
    cfg["margin_usdt"] = float(cfg["margin_usdt"])
    cfg["notional_usdt"] = float(cfg["notional_usdt"])
    cfg["leverage"] = int(cfg["leverage"])
    # v1.5.47 (perintah Ayah 30 Nov 2026 ~14:49 WIB): leverage
    # MAKSIMAL (cap) — leverage efektif = min(maks simbol, cap
    # ini). Wajib int (pelajaran v1.5.7: kunci baru tanpa
    # normalisasi melempar TypeError tiap tick saat dipakai).
    cfg["max_leverage"] = int(cfg["max_leverage"])
    cfg["sl_max_usdt"] = float(cfg["sl_max_usdt"])
    cfg["tp_pct"] = float(cfg["tp_pct"])
    cfg["sl_pct"] = float(cfg["sl_pct"])
    cfg["scalp_mode"] = cfg["scalp_mode"].strip().lower() in (
        "1", "true", "yes", "on")
    cfg["scalp_tp_pct"] = float(cfg["scalp_tp_pct"])
    cfg["scalp_sl_pct"] = float(cfg["scalp_sl_pct"])
    cfg["scalp_hold_max_minutes"] = int(cfg["scalp_hold_max_minutes"])
    cfg["scalp_breakeven_profit_usdt"] = float(
        cfg["scalp_breakeven_profit_usdt"])
    cfg["scalp_eval_min_net_usdt"] = float(cfg["scalp_eval_min_net_usdt"])
    # Mode harian (v1.5.7). WAJIB dinormalisasi seperti kunci lain:
    # tanpa ini, nilai dari DEFAULTS/config.ini/env tetap string dan
    # perbandingan di scan() ("harian_trades_today" >= "5") melempar
    # TypeError tiap tick — insiden v1.5.7 (22 Nov 2026 11:33 WIB,
    # scan crash tiap tick, tidak ada entry baru). Uji regresi:
    # test_load_config_harian_types.
    cfg["harian_mode"] = cfg["harian_mode"].strip().lower() in (
        "1", "true", "yes", "on")
    cfg["harian_min_volume_24h_usdt"] = float(
        cfg["harian_min_volume_24h_usdt"])
    cfg["harian_max_spike_1h_pct"] = float(cfg["harian_max_spike_1h_pct"])
    cfg["harian_funding_max_abs"] = float(cfg["harian_funding_max_abs"])
    cfg["harian_risk_pct"] = float(cfg["harian_risk_pct"])
    # v1.5.58 (perintah Ayah 6 Des 2026 13:34 WIB): rentang margin
    # harian 5-10% saldo — Wajib float (pelajaran v1.5.7); kunci
    # lama max_margin_usdt DIHAPUS.
    cfg["harian_margin_min_pct"] = float(cfg["harian_margin_min_pct"])
    cfg["harian_margin_max_pct"] = float(cfg["harian_margin_max_pct"])
    cfg["harian_sl_atr_mult"] = float(cfg["harian_sl_atr_mult"])
    cfg["harian_sl_min_pct"] = float(cfg["harian_sl_min_pct"])
    # v1.5.38 (Opsi A, perintah Ayah 29 Nov 2026 13:05 WIB): penjaga
    # rugi mode normal -$0,50 — kunci sendiri supaya sl_max_usdt
    # (0,80, fallback safety net harian) tidak ikut berubah.
    cfg["normal_max_loss_usdt"] = float(cfg["normal_max_loss_usdt"])
    # v1.5.40 (perintah Ayah 29 Nov 2026 19:48 WIB): filter volume
    # 1 jam DIHAPUS, diganti market cap >= $50 jt (CoinGecko) —
    # kunci lama min_volume_1h_usdt dihapus (preseden v1.5.30:
    # trend4h_penalty). Wajib float (pelajaran v1.5.7).
    cfg["normal_min_market_cap_usdt"] = float(
        cfg["normal_min_market_cap_usdt"])
    cfg["normal_limit_entry_timeout_minutes"] = int(
        cfg["normal_limit_entry_timeout_minutes"])
    cfg["manual_close_pct"] = float(cfg["manual_close_pct"])
    # v1.5.34 (perintah Ayah 27 Nov 2026 23:10 WIB) + v1.5.35
    # (perintah Ayah 28 Nov 2026 12:44 WIB): tutup manual harian
    # jadi PENUH bila posisi sedang rugi saat pemicu terpicu
    # (ambang kini $0,00 — rugi berapa pun).
    cfg["harian_manual_close_full_loss_usdt"] = float(
        cfg["harian_manual_close_full_loss_usdt"])
    # v1.5.51 (perintah Ayah 1 Des 2026 11:06 WIB): potong
    # setengah risiko harian — Wajib float (pelajaran v1.5.7).
    cfg["harian_potongan_risiko_pct"] = float(
        cfg["harian_potongan_risiko_pct"])
    # v1.5.48 (perintah Ayah 30 Nov 2026 15:23 WIB): TP1 kini titik
    # tengah entry-TP2 — kunci target profit tetap
    # harian_tp1_profit_usdt + normal_tp1_profit_usdt DIHAPUS
    # (kunci lama di config.ini/env diabaikan, tidak lagi dibaca).
    # v1.5.27 dulu: harian_tp1_rr DIHAPUS saat TP1 jadi target
    # profit tetap $0,80.
    cfg["harian_tp2_rr"] = float(cfg["harian_tp2_rr"])
    # v1.5.56 (perintah Ayah 2 Des 2026 23:59 WIB): TP1 kedua mode
    # 40% — kunci lama harian_tp1_pct DIHAPUS, diganti satu kunci
    # tp1_partial_pct (kunci lama di config.ini/env diabaikan,
    # tidak lagi dibaca).
    cfg["tp1_partial_pct"] = float(cfg["tp1_partial_pct"])
    # v1.5.18: harian_max_trades_per_day DIHAPUS (cap harian dihapus
    # perintah Ayah 23 Nov 2026) — kunci lama di config.ini/env
    # diabaikan, tidak lagi dibaca.
    # v1.5.44 (koreksi Ayah 29 Nov 2026 23:56 WIB): universe top 50
    # by |perubahan 24 jam| — kunci per-sisi v1.5.43
    # (harian_universe_per_side, normal_universe_per_side) DIHAPUS,
    # diganti kunci top-N per mode; kunci lama di config.ini/env
    # diabaikan, tidak lagi dibaca (preseden v1.5.27/v1.5.40).
    # Wajib int (pelajaran v1.5.7: kunci baru tanpa normalisasi
    # melempar TypeError tiap tick saat dipakai slicing).
    cfg["harian_universe_top_n"] = int(cfg["harian_universe_top_n"])
    cfg["normal_universe_top_n"] = int(cfg["normal_universe_top_n"])
    cfg["harian_circuit_breaker_losses"] = int(
        cfg["harian_circuit_breaker_losses"])
    cfg["harian_limit_entry_timeout_minutes"] = int(
        cfg["harian_limit_entry_timeout_minutes"])
    cfg["harian_eval_min_net_usdt"] = float(cfg["harian_eval_min_net_usdt"])
    cfg["harian_lock_green"] = cfg["harian_lock_green"].strip().lower() in (
        "1", "true", "yes", "on")
    cfg["harian_lock_green_threshold_usdt"] = float(
        cfg["harian_lock_green_threshold_usdt"])
    cfg["harian_green_score_min"] = int(cfg["harian_green_score_min"])
    cfg["harian_negative_score_min"] = int(cfg["harian_negative_score_min"])
    cfg["harian_pullback_max_pct"] = float(cfg["harian_pullback_max_pct"])
    cfg["harian_btc_dump_pct"] = float(cfg["harian_btc_dump_pct"])
    # v1.5.37 (Opsi A, perintah Ayah 29 Nov 2026 12:58 WIB):
    # ambang bias kuat — wajib float (pelajaran v1.5.7: kunci baru
    # tanpa normalisasi melempar TypeError tiap tick saat
    # dibandingkan). Filter rezim BTC (Opsi C) dihapus di v1.5.55.
    cfg["harian_bias_min_sep_pct"] = float(cfg["harian_bias_min_sep_pct"])
    cfg["harian_reentry_cooldown_hours"] = int(
        cfg["harian_reentry_cooldown_hours"])
    # v1.6.0 (mode tiktok, perintah Ayah 9 Des 2026 22:24 WIB): semua
    # kunci tiktok WAJIB dinormalisasi seperti kunci lain
    # (pelajaran v1.5.7: kunci baru tanpa normalisasi melempar
    # TypeError tiap tick saat dipakai).
    cfg["tiktok_mode"] = cfg["tiktok_mode"].strip().lower() in (
        "1", "true", "yes", "on")
    cfg["tiktok_universe_top_n"] = int(cfg["tiktok_universe_top_n"])
    cfg["tiktok_min_volume_24h_usdt"] = float(
        cfg["tiktok_min_volume_24h_usdt"])
    cfg["tiktok_max_spike_1h_pct"] = float(cfg["tiktok_max_spike_1h_pct"])
    cfg["tiktok_funding_max_abs"] = float(cfg["tiktok_funding_max_abs"])
    cfg["tiktok_risk_pct"] = float(cfg["tiktok_risk_pct"])
    cfg["tiktok_sl_min_pct"] = float(cfg["tiktok_sl_min_pct"])
    cfg["tiktok_sl_max_pct"] = float(cfg["tiktok_sl_max_pct"])
    cfg["tiktok_tp1_mult"] = float(cfg["tiktok_tp1_mult"])
    cfg["tiktok_tp2_mult"] = float(cfg["tiktok_tp2_mult"])
    cfg["tiktok_margin_min_pct"] = float(cfg["tiktok_margin_min_pct"])
    cfg["tiktok_margin_max_pct"] = float(cfg["tiktok_margin_max_pct"])
    cfg["tiktok_btc_dump_pct"] = float(cfg["tiktok_btc_dump_pct"])
    cfg["tiktok_reentry_cooldown_hours"] = int(
        cfg["tiktok_reentry_cooldown_hours"])
    cfg["tiktok_max_positions"] = int(cfg["tiktok_max_positions"])
    cfg["tiktok_circuit_breaker_losses"] = int(
        cfg["tiktok_circuit_breaker_losses"])
    cfg["tiktok_lock_green"] = cfg["tiktok_lock_green"].strip().lower() in (
        "1", "true", "yes", "on")
    cfg["tiktok_lock_green_threshold_usdt"] = float(
        cfg["tiktok_lock_green_threshold_usdt"])
    # v1.6.1 (tutup balik arah tiktok, perintah Ayah 10 Des 2026
    # 09:22 WIB): ambang puncak minimal + susut dari puncak.
    cfg["tiktok_reversal_peak_min_usdt"] = float(
        cfg["tiktok_reversal_peak_min_usdt"])
    cfg["tiktok_reversal_giveback_usdt"] = float(
        cfg["tiktok_reversal_giveback_usdt"])
    # v1.6.2 (tutup balik arah persen, perintah Ayah 10 Des 2026
    # 19:59 WIB): susut persen dari puncak — wajib float (pelajaran
    # v1.5.7).
    cfg["tiktok_reversal_giveback_pct"] = float(
        cfg["tiktok_reversal_giveback_pct"])
    cfg["reentry_cooldown_hours"] = int(cfg["reentry_cooldown_hours"])
    cfg["close_cooldown_minutes"] = int(cfg["close_cooldown_minutes"])
    cfg["rsi_period"] = int(cfg["rsi_period"])
    cfg["rsi_short_min"] = float(cfg["rsi_short_min"])
    cfg["rsi_long_max"] = float(cfg["rsi_long_max"])
    cfg["breakeven_profit_usdt"] = float(cfg["breakeven_profit_usdt"])
    cfg["tp_min_usdt"] = float(cfg["tp_min_usdt"])
    cfg["hold_min_minutes"] = int(cfg["hold_min_minutes"])
    cfg["hold_max_minutes"] = int(cfg["hold_max_minutes"])
    cfg["score_min"] = int(cfg["score_min"])
    cfg["score_min_day_green"] = int(cfg["score_min_day_green"])
    cfg["funding_avoid_minutes"] = int(cfg["funding_avoid_minutes"])
    cfg["funding_max_abs"] = float(cfg["funding_max_abs"])
    cfg["initial_virtual_balance"] = float(cfg["initial_virtual_balance"])
    cfg["skip_symbols"] = {
        s.strip().upper() for s in cfg["skip_symbols"].split(",") if s.strip()
    }
    # v1.7.4 DARURAT (kejadian 13 Des 2026: service live jalan
    # HARIAN sejak 01:32 WIB padahal perintah Ayah NORMAL — default
    # harian_mode=true + env MONITOR_HARIAN_MODE kosong di Railway):
    # di LIVE, harian/tiktok HANYA menyala bila env-nya EKSPLISIT
    # "true". Env kosong/tidak ada/selain "true" (termasuk "1"/"yes"
    # dan nilai config.ini) = mati, strategi live bawaan NORMAL.
    # Demo tidak berubah sama sekali (default lama persis). Mode
    # yang tadinya akan menyala tapi dimatikan aturan ini dicatat
    # di cfg["mode_dimatikan_paksa"] untuk PERINGATAN di startup +
    # DIAG, supaya pematiannya tidak diam-diam.
    cfg["mode_dimatikan_paksa"] = []
    if cfg["live_mode"]:
        for _kunci, _env_key, _nama in (
                ("harian_mode", "MONITOR_HARIAN_MODE", "HARIAN"),
                ("tiktok_mode", "MONITOR_TIKTOK_MODE", "TIKTOK")):
            _eksplisit = (os.environ.get(_env_key, "")
                          .strip().lower() == "true")
            if cfg[_kunci] and not _eksplisit:
                cfg["mode_dimatikan_paksa"].append(_nama)
            cfg[_kunci] = _eksplisit
    # v1.7.0: guard dua arah — live_mode menentukan host yang wajib
    # (fapi.binance.com) vs yang dilarang (produksi tanpa flag live).
    cfg["host"] = check_base_url(cfg["base_url"], cfg["live_mode"])
    return cfg


def env_key_diag(cfg_path):
    """Diagnostik env key (v1.5.28) — HANYA ada/tidak + panjang, TIDAK
    PERNAH mengembalikan atau mencatat nilai key/secret.

    Dibuat untuk memburu crash demo-monitor-normal di Railway
    (25 Nov 2026): proses menolak start dengan "API_KEY / API_SECRET
    kosong" padahal tab Variables menampilkan BINANCE_API_KEY dan
    BINANCE_API_SECRET terisi — dan redeploy baru yang dipicu perubahan
    variabel maupun tempel ulang key tetap gagal. Baris DIAG dari helper
    ini dicetak main() ke stderr sebelum cek key kosong, jadi terlihat
    di deploy log Railway bahkan saat monitor menolak start, dan
    membedakan: env tidak sampai ke container (hadir=False) vs nilai
    tersimpan kosong (hadir=False, panjang 0) vs kode yang salah baca
    (hadir=True tapi cek tetap gagal)."""
    key = os.environ.get("BINANCE_API_KEY", "")
    secret = os.environ.get("BINANCE_API_SECRET", "")
    return {
        "api_key_in_env": key != "",
        "api_key_len": len(key),
        "api_secret_in_env": secret != "",
        "api_secret_len": len(secret),
        "config_ini_exists": os.path.exists(cfg_path),
        "harian_mode_env": os.environ.get("MONITOR_HARIAN_MODE", ""),
        "tiktok_mode_env": os.environ.get("MONITOR_TIKTOK_MODE", ""),
        # v1.7.0: env live/entry ikut didiagnosis (nilai mentah env,
        # bukan rahasia) supaya salah set terlihat di deploy log.
        "live_mode_env": os.environ.get("MONITOR_LIVE_MODE", ""),
        "entries_enabled_env": os.environ.get(
            "MONITOR_ENTRIES_ENABLED", ""),
        # v1.7.5: override mode posisi ikut didiagnosis.
        "position_mode_env": os.environ.get(
            "MONITOR_POSITION_MODE", ""),
        "base_url_env": os.environ.get("BINANCE_BASE_URL", ""),
    }


# IP publik server (v1.7.1, 13 Des 2026): Binance mewajibkan
# whitelist IP sebelum izin Enable Futures pada API key live bisa
# dicentang, sedangkan IP egress Railway tidak tetap. IP publik
# dicatat sekali saat startup di baris DIAG + log startup supaya
# bisa di-whitelist dan perubahan IP langsung ketahuan dari log.
PUBLIC_IP_URL = "https://api.ipify.org"
PUBLIC_IP_TIMEOUT_SECONDS = 3


def _fetch_public_ip_text(url, timeout):
    """Mengambil teks mentah dari URL pemeriksa IP publik (best-effort).

    Args:
        url: URL layanan IP publik (mengembalikan IP sebagai teks).
        timeout: Batas waktu tunggu dalam detik.

    Returns:
        Isi respons sebagai teks (belum divalidasi)."""
    req = urllib.request.Request(
        url, headers={"User-Agent": "BinanceDemoMonitor/%s" % VERSION})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "replace")


def public_ip(fetcher=None):
    """Mengembalikan IP publik (egress) server untuk whitelist Binance.

    Best-effort murni diagnostik: kegagalan apa pun (jaringan,
    timeout, respons bukan alamat IP) menghasilkan "tidak terbaca"
    dan TIDAK PERNAH melempar exception, supaya start monitor tidak
    gagal/tertunda berarti hanya gara-gara pencatatan IP ini.

    Args:
        fetcher: Fungsi pengambil teks (url, timeout) -> str untuk
            uji; None berarti memakai _fetch_public_ip_text.

    Returns:
        Alamat IP publik sebagai string, atau "tidak terbaca"."""
    try:
        text = (fetcher or _fetch_public_ip_text)(
            PUBLIC_IP_URL, PUBLIC_IP_TIMEOUT_SECONDS)
        return str(ipaddress.ip_address(text.strip()))
    except Exception:
        return "tidak terbaca"


def saldo_wallet_usdt(data):
    """Mengambil saldo wallet Futures USDT dari respons GET /fapi/v2/account.

    Diutamakan aset USDT pada daftar ``assets`` (field
    ``walletBalance`` — saldo wallet asli, belum termasuk PnL belum
    terealisasi); bila aset USDT tidak ada, dipakai
    ``totalWalletBalance`` akun. Dipakai sinkron saldo live v1.7.2
    supaya saldo internal monitor sama dengan saldo wallet asli,
    bukan tebakan env yang bisa meleset oleh funding/komisi.

    Args:
        data: Kamus JSON respons account() dari Binance.

    Returns:
        Saldo wallet USDT sebagai float (>= 0).

    Raises:
        ValueError: Bila respons bukan kamus, field saldo tidak ada,
            bukan angka, negatif, atau tidak hingga — pemanggil
            yang memutuskan fallback ke nilai env."""
    if not isinstance(data, dict):
        raise ValueError("respons account bukan kamus: %r" % (data,))
    nilai = None
    for aset in data.get("assets") or []:
        if isinstance(aset, dict) and aset.get("asset") == "USDT":
            nilai = aset.get("walletBalance")
            break
    if nilai is None:
        nilai = data.get("totalWalletBalance")
    if nilai is None:
        raise ValueError("field saldo wallet tidak ada di respons "
                         "account")
    saldo = float(nilai)
    if not math.isfinite(saldo) or saldo < 0:
        raise ValueError("saldo wallet tidak masuk akal: %r" % (nilai,))
    return saldo


# ---------------------------------------------------------------------------
# Util
# ---------------------------------------------------------------------------
def now_wib():
    """Mengembalikan waktu sekarang dalam zona WIB."""
    return datetime.now(WIB)


def ts_ms(dt=None):
    """Mengembalikan waktu sebagai milidetik epoch.

    Args:
        dt: Datetime yang dikonversi; bila kosong dipakai waktu UTC sekarang.

    Returns:
        Milidetik epoch (int) dari dt."""
    dt = dt or datetime.now(timezone.utc)
    return int(dt.timestamp() * 1000)


def wib_day_start_ms(dt=None):
    """Awal hari kalender WIB dalam ms epoch (untuk income harian)."""
    dt = dt or now_wib()
    start = dt.replace(hour=0, minute=0, second=0, microsecond=0)
    return int(start.timestamp() * 1000)


def _ringkas_income_harian(rows_rp, rows_com, rows_fund):
    """Mengagregasi baris income harian menjadi total dan satu baris log
    rincian, untuk menyelidiki selisih jumlah TUTUP vs penghitung
    income (v1.5.50).

    Total hanya REALIZED_PNL + COMMISSION; FUNDING_FEE dihitung dan
    dicatat tapi TIDAK masuk total, supaya definisi PnL harian tidak
    berubah.

    Args:
        rows_rp: Baris income jenis REALIZED_PNL (dict dengan symbol,
            income, time ms epoch).
        rows_com: Baris income jenis COMMISSION.
        rows_fund: Baris income jenis FUNDING_FEE.

    Returns:
        Tuple (total, baris): total PnL harian (float) dan satu baris
        log berisi jumlah baris + jumlah tiap jenis serta 5 baris
        REALIZED_PNL terbesar magnitudenya (simbol, income, jam WIB)."""
    jumlah = {}
    total = 0.0
    for nama, rows in (("REALIZED_PNL", rows_rp), ("COMMISSION", rows_com),
                       ("FUNDING_FEE", rows_fund)):
        s = 0.0
        for r in rows or []:
            try:
                s += float(r.get("income", 0))
            except (TypeError, ValueError):
                continue
        jumlah[nama] = s
        if nama != "FUNDING_FEE":
            total += s
    rp = []
    for r in rows_rp or []:
        try:
            v = float(r.get("income", 0))
        except (TypeError, ValueError):
            continue
        rp.append((abs(v), r.get("symbol", "?"), v, r.get("time")))
    rp.sort(key=lambda t: t[0], reverse=True)
    terbesar = []
    for _, sym, v, t in rp[:5]:
        if t is None:
            jam = "??:??"
        else:
            try:
                jam = datetime.fromtimestamp(int(t) / 1000,
                                             WIB).strftime("%H:%M")
            except (TypeError, ValueError, OSError):
                jam = "??:??"
        terbesar.append("%s %+.2f @%s" % (sym, v, jam))
    n = len(rows_rp or []) + len(rows_com or []) + len(rows_fund or [])
    baris = ("Rincian income harian: %d baris (REALIZED_PNL %d: %+.2f, "
             "COMMISSION %d: %+.2f, FUNDING_FEE %d: %+.2f) | total %+.2f | "
             "terbesar: %s" % (
                 n, len(rows_rp or []), jumlah["REALIZED_PNL"],
                 len(rows_com or []), jumlah["COMMISSION"],
                 len(rows_fund or []), jumlah["FUNDING_FEE"], total,
                 ", ".join(terbesar) if terbesar else "-"))
    return total, baris


def _jam_wib(ms):
    """Memformat milidetik epoch menjadi jam WIB "HH:MM" untuk baris log
    rincian income; "??:??" bila waktu tidak valid.

    Args:
        ms: Milidetik epoch (int).

    Returns:
        String jam "HH:MM" zona WIB, atau "??:??"."""
    try:
        t = int(ms)
        if t <= 0:
            return "??:??"
        return datetime.fromtimestamp(t / 1000, WIB).strftime("%H:%M")
    except (TypeError, ValueError, OSError):
        return "??:??"


def _rincian_baris_income_harian(rows_rp):
    """Membuat baris log rincian tiap baris income REALIZED_PNL harian
    (v1.5.52): agregat per simbol (jumlah baris + jumlah income) dan
    daftar lengkap tiap baris (simbol, income, jam WIB) urut waktu —
    untuk mengaitkan selisih jumlah TUTUP vs penghitung income ke
    baris-barisnya (1 Des 2026: 68 baris REALIZED_PNL sementara 29
    tutup + TP1 hanya menjelaskan ~31).

    Args:
        rows_rp: Baris income jenis REALIZED_PNL (dict dengan symbol,
            income, time ms epoch).

    Returns:
        Baris log rincian; "" bila tidak ada baris REALIZED_PNL."""
    rows = []
    for r in rows_rp or []:
        try:
            v = float(r.get("income", 0))
        except (TypeError, ValueError):
            continue
        try:
            t = int(r.get("time", 0) or 0)
        except (TypeError, ValueError):
            t = 0
        rows.append((t, r.get("symbol", "?"), v))
    if not rows:
        return ""
    rows.sort(key=lambda t: t[0])
    agregat = {}
    for _, sym, v in rows:
        n, s = agregat.get(sym, (0, 0.0))
        agregat[sym] = (n + 1, s + v)
    per_simbol = sorted(agregat.items(), key=lambda kv: abs(kv[1][1]),
                        reverse=True)
    bagian_agregat = "; ".join(
        "%s %d baris %+.2f" % (sym, n, s) for sym, (n, s) in per_simbol)
    daftar = "; ".join(
        "%s %+.2f @%s" % (sym, v, _jam_wib(t)) for t, sym, v in rows)
    return ("Rincian baris REALIZED_PNL (%d baris): %s | %s"
            % (len(rows), bagian_agregat, daftar))


def fmt_id(x, decimals=4):
    """Format angka gaya Indonesia (koma desimal) seperti sim-50-usdt.md."""
    s = ("%.*f" % (decimals, x)).rstrip("0").rstrip(".")
    return s.replace(".", ",")


def floor_to_step(value, step):
    """Membulatkan nilai ke bawah ke kelipatan step, desimal-aman.

    v1.7.6 (kejadian LIVE LITUSDT 13 Des 2026): floor float
    murni math.floor(value/step)*step menyisakan debu posisi —
    23.9/0.1 = 238.99999999999997 sehingga qty tutup penuh
    23,9 ter-floor jadi 23,8 dan sisa 0,1 tertinggal di bursa
    memakan slot. Pembagian kini lewat Decimal(str(...))
    supaya kelipatan step yang persis (23,9 pada step 0,1)
    tidak turun satu step karena galat biner float; nilai yang
    sungguh di bawah kelipatan berikutnya tetap ter-floor
    seperti dulu.

    Args:
        value: Nilai yang akan dibulatkan.
        step: Ukuran langkah (misalnya stepSize quantity).

    Returns:
        Nilai terbesar yang tidak melebihi value dan merupakan kelipatan step; value apa adanya bila step <= 0."""
    if step <= 0:
        return value
    d_step = Decimal(str(step))
    kelipatan = (Decimal(str(value)) / d_step).to_integral_value(
        rounding=ROUND_FLOOR)
    return float(kelipatan * d_step)


def round_to_tick(value, tick):
    """Membulatkan harga ke kelipatan tick size terdekat.

    Args:
        value: Harga yang akan dibulatkan.
        tick: Ukuran tick (tickSize).

    Returns:
        Harga yang sudah dibulatkan ke kelipatan tick; value apa adanya bila tick <= 0."""
    if tick <= 0:
        return value
    return round(value / tick) * tick


def fmt_price(value, tick):
    """Format harga sebagai string dengan desimal sesuai tickSize.

    Float mentah dari round_to_tick (misal 0.041100000000000005)
    ditolak Binance dengan -1111 (precision over maximum) — Binance
    menghitung presisi dari string yang dikirim, bukan dari nilainya.
    """
    if tick <= 0:
        return str(value)
    dec = max(0, -Decimal(str(tick)).as_tuple().exponent)
    return "%.*f" % (dec, round_to_tick(value, tick))


def fmt_qty(value, step):
    """Format quantity sebagai string dengan desimal sesuai stepSize.

    Cerminan fmt_price (v1.5.25): floor_to_step mengembalikan float
    mentah (misal 0.30000000000000004) yang ditolak Binance dengan
    -1111 — Binance menghitung presisi dari string yang dikirim,
    bukan dari nilainya. Pelajaran dari TP1 SOXL 24 Nov 2026: TP1
    tidak pernah terpasang di kedua trade SOXL (96 WARNING -1111)
    karena quantity dikirim apa adanya; TP2/SL lolos karena algo
    order closePosition tanpa quantity. Semua pengiriman quantity
    (entry LIMIT/market, TP1 awal + pasang ulang, tutup market)
    wajib lewat fmt_qty.
    """
    if step <= 0:
        return str(value)
    dec = max(0, -Decimal(str(step)).as_tuple().exponent)
    return "%.*f" % (dec, floor_to_step(value, step))


def sign_params(secret, query_string):
    """HMAC SHA256 hex lowercase atas query string (dok. resmi Binance)."""
    return hmac_mod.new(
        secret.encode("utf-8"), query_string.encode("utf-8"), hashlib.sha256
    ).hexdigest()


def setup_logger(log_dir):
    """Logger harian: logs/monitor-YYYY-MM-DD.log (+ console)."""
    os.makedirs(log_dir, exist_ok=True)
    logger = logging.getLogger("binance_demo_monitor")
    logger.setLevel(logging.INFO)
    logger.handlers = []
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s",
                            datefmt="%Y-%m-%d %H:%M:%S")
    fh = logging.FileHandler(
        os.path.join(log_dir, "monitor-%s.log" % now_wib().strftime("%Y-%m-%d")),
        encoding="utf-8",
    )
    fh.setFormatter(fmt)
    logger.addHandler(fh)
    ch = logging.StreamHandler(sys.stdout)
    ch.setFormatter(fmt)
    logger.addHandler(ch)
    return logger


# ---------------------------------------------------------------------------
# Client Binance REST (stdlib urllib)
# ---------------------------------------------------------------------------
class BinanceApiError(Exception):
    def __init__(self, status, code, msg):
        """Membuat galat API Binance dengan status HTTP, kode Binance, dan pesan.

        Args:
            status: Status HTTP respons (0 bila gagal koneksi).
            code: Kode galat Binance (misalnya -1021, -1111).
            msg: Pesan galat dari Binance."""
        super().__init__("HTTP %s code %s: %s" % (status, code, msg))
        self.status = status
        self.code = code
        self.msg = msg


class BinanceClient:
    def __init__(self, cfg, logger):
        """Menyiapkan klien REST Binance dari konfigurasi.

        Args:
            cfg: Kamus konfigurasi (base_url, api_key, api_secret, recv_window).
            logger: Logger untuk mencatat peringatan galat dan rate limit."""
        self.base = cfg["base_url"].rstrip("/")
        self.key = cfg.get("api_key", "").strip()
        self.secret = cfg.get("api_secret", "").strip()
        self.recv_window = cfg["recv_window"]
        self.log = logger
        self.used_weight_1m = 0
        self.backoff_until = 0.0
        # Offset jam server - jam lokal (ms, v1.5.33). Dipakai di semua
        # signed request supaya timestamp tidak ditolak -1021 bila jam
        # container meleset dari jam server Binance.
        self.time_offset_ms = 0

    # -- low level ------------------------------------------------------
    def _request(self, method, path, params=None, signed=False, timeout=15,
                 _retried_1021=False):
        """Satu request HTTP. TIDAK PERNAH log query string (berisi signature)."""
        params = dict(params or {})
        if signed:
            if not self.key or not self.secret:
                raise BinanceApiError(0, 0, "API key/secret kosong di config.ini")
            # v1.5.33: timestamp = jam lokal + offset hasil sinkron jam.
            params["timestamp"] = ts_ms() + self.time_offset_ms
            params["recvWindow"] = self.recv_window
        # Urutkan param agar signature deterministik (Binance tidak mewajibkan,
        # tapi memudahkan debug); signature HARUS di akhir.
        query = urllib.parse.urlencode(sorted(params.items()))
        if signed:
            query += "&signature=" + sign_params(self.secret, query)
        url = self.base + path
        if query:
            url += "?" + query
        req = urllib.request.Request(url, method=method)
        req.add_header("X-MBX-APIKEY", self.key)
        req.add_header("User-Agent", "BinanceDemoMonitor/%s" % VERSION)
        # Throttle lunak: jangan kirim bila weight 1 menit sudah tinggi.
        if self.used_weight_1m > 4000:
            self.log.warning("Weight 1 menit %s > 4000, tidur 10 dtk",
                             self.used_weight_1m)
            time.sleep(10)
        # Backoff setelah 429/418.
        wait = self.backoff_until - time.time()
        if wait > 0:
            self.log.warning("Backoff rate-limit %.0f dtk", wait)
            time.sleep(wait)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                self.used_weight_1m = int(
                    resp.headers.get("X-MBX-USED-WEIGHT-1M", 0) or 0)
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            try:
                data = json.loads(body)
                code, msg = data.get("code"), data.get("msg")
            except ValueError:
                code, msg = None, body[:200]
            if e.code in (429, 418):
                # 429 = limit, 418 = IP ban sementara. JANGAN spam.
                self.backoff_until = time.time() + (120 if e.code == 418 else 30)
                self.log.error("Rate limit HTTP %s (%s). Backoff, tidak kirim "
                               "order baru sampai pulih.", e.code, msg)
            if code == -1021 and signed and not _retried_1021:
                # v1.5.33 (outage 27 Nov 2026): timestamp ditolak karena
                # jam lokal meleset dari jam server. -1021 berarti request
                # DITOLAK sebelum dieksekusi, jadi retry aman (tidak ada
                # risiko order ganda). Sinkron ulang sekali, lalu retry
                # request ini SATU kali dengan timestamp terkoreksi.
                self.log.warning("Timestamp -1021: sinkron ulang jam lalu "
                                 "retry sekali.")
                self.sync_time()
                return self._request(method, path, params, signed=signed,
                                     timeout=timeout, _retried_1021=True)
            raise BinanceApiError(e.code, code, msg)
        except urllib.error.URLError as e:
            raise BinanceApiError(0, 0, "Koneksi gagal: %s" % e.reason)
        except TimeoutError:
            raise BinanceApiError(0, 0, "Koneksi timeout (server lambat / "
                                        "tidak menjawab dalam %d dtk)" % timeout)
        except OSError as e:
            raise BinanceApiError(0, 0, "Koneksi gagal: %s" % e)

    # -- publik (tanpa signature) ---------------------------------------
    def ping(self):
        """Memanggil endpoint publik GET /fapi/v1/ping untuk menguji konektivitas ke server Binance.

        Returns:
            Respons JSON server (kamus kosong bila server menjawab)."""
        return self._request("GET", "/fapi/v1/ping")

    def server_time(self):
        """Memanggil endpoint publik GET /fapi/v1/time untuk membaca jam server Binance.

        Returns:
            Kamus JSON berisi serverTime dalam milidetik epoch."""
        return self._request("GET", "/fapi/v1/time")

    def sync_time(self):
        """Samakan jam lokal ke jam server Binance (v1.5.33).

        Outage 27 Nov 2026: jam container Railway ~1 detik lebih cepat
        dari server Binance -> semua signed request ditolak -1021 dan
        kedua monitor berhenti tick sejak siang (normal 12:39, harian
        14:02 WIB) sampai container di-restart. Akar masalah: signed
        request memakai jam lokal (ts_ms) dan monitor TIDAK PERNAH
        menyamakan jam ke server — server_time() ada tapi tidak pernah
        dipanggil. Offset = serverTime - jam lokal, dipakai di semua
        signed request. Menaikkan recvWindow BUKAN perbaikannya: itu
        menutupi drift dan melemahkan proteksi replay.
        Gagal (tanpa jaringan / server tidak menjawab) = offset tetap 0
        + WARNING; TIDAK PERNAH raise — jangan menggagalkan startup.
        """
        try:
            data = self.server_time()
            server_ms = int(data.get("serverTime", 0))
            if not server_ms:
                raise BinanceApiError(0, 0, "serverTime kosong")
            self.time_offset_ms = server_ms - ts_ms()
            self.log.info("Sinkron jam: offset server %+d ms",
                          self.time_offset_ms)
        except (BinanceApiError, ValueError, TypeError, KeyError) as e:
            self.log.warning("Sinkron jam gagal (%s) — pakai jam lokal "
                             "(offset 0)", e)

    def exchange_info(self):
        """Memanggil endpoint publik GET /fapi/v1/exchangeInfo untuk membaca daftar simbol, filter harga/kuantitas, dan batas rate limit.

        Returns:
            Kamus JSON exchangeInfo dari Binance."""
        return self._request("GET", "/fapi/v1/exchangeInfo")

    def klines(self, symbol, interval, limit=100):
        """Memanggil endpoint publik GET /fapi/v1/klines untuk mengambil data candle (OHLCV) suatu simbol.

        Args:
            symbol: Simbol, misalnya BTCUSDT.
            interval: Interval candle, misalnya 1m, 5m, 15m, atau 1h.
            limit: Jumlah candle yang diambil (default 100).

        Returns:
            Daftar candle, tiap candle berupa list [waktu buka, open, high, low, close, ...]."""
        return self._request("GET", "/fapi/v1/klines", {
            "symbol": symbol, "interval": interval, "limit": limit})

    def ticker_24h(self, symbol=None):
        """Memanggil endpoint publik GET /fapi/v1/ticker/24hr untuk membaca statistik harga 24 jam.

        Args:
            symbol: Simbol yang ditanyakan; bila kosong dikembalikan statistik semua simbol.

        Returns:
            Kamus statistik 24 jam (atau daftar kamus bila tanpa simbol)."""
        p = {"symbol": symbol} if symbol else {}
        return self._request("GET", "/fapi/v1/ticker/24hr", p)

    def premium_index(self, symbol=None):
        """Funding rate terakhir per simbol (public, weight 1)."""
        p = {"symbol": symbol} if symbol else {}
        return self._request("GET", "/fapi/v1/premiumIndex", p)

    # -- signed ----------------------------------------------------------
    def position_risk(self, symbol=None):
        """Memanggil endpoint bertanda tangan GET /fapi/v2/positionRisk untuk membaca posisi terbuka dan risikonya.

        Args:
            symbol: Simbol yang ditanyakan; bila kosong dikembalikan semua posisi.

        Returns:
            Daftar kamus posisi (positionAmt, entryPrice, markPrice, unRealizedProfit, leverage)."""
        p = {"symbol": symbol} if symbol else {}
        return self._request("GET", "/fapi/v2/positionRisk", p, signed=True)

    def position_side_dual(self):
        """Memanggil endpoint bertanda tangan GET /fapi/v1/positionSide/dual untuk membaca mode posisi akun (v1.7.5).

        Returns:
            Kamus JSON berisi dualSidePosition: True berarti akun
            Hedge Mode (posisi LONG/SHORT terpisah), False berarti
            One-way Mode."""
        return self._request("GET", "/fapi/v1/positionSide/dual",
                             signed=True)

    def account(self):
        """Memanggil endpoint bertanda tangan GET /fapi/v2/account untuk membaca saldo dan aset akun.

        Returns:
            Kamus JSON akun (saldo, margin, posisi) dari Binance."""
        return self._request("GET", "/fapi/v2/account", signed=True)

    def open_orders(self, symbol=None):
        """Memanggil endpoint bertanda tangan GET /fapi/v1/openOrders untuk membaca order biasa yang masih terbuka.

        Args:
            symbol: Simbol yang ditanyakan; bila kosong dikembalikan semua order terbuka.

        Returns:
            Daftar kamus order terbuka."""
        p = {"symbol": symbol} if symbol else {}
        return self._request("GET", "/fapi/v1/openOrders", p, signed=True)

    def open_algo_orders(self, symbol=None):
        """Semua algo order terbuka (termasuk TP/SL, juga yang dari web)."""
        p = {"symbol": symbol} if symbol else {}
        return self._request("GET", "/fapi/v1/openAlgoOrders", p, signed=True)

    def place_algo_order(self, **params):
        """Memanggil endpoint bertanda tangan POST /fapi/v1/algoOrder untuk memasang algo order (misalnya TP/SL kondisional).

        Args:
            **params: Parameter algo order (algoType, symbol, side, type, triggerPrice, closePosition, dan lain-lain).

        Returns:
            Kamus JSON hasil pembuatan algo order dari Binance."""
        return self._request("POST", "/fapi/v1/algoOrder", params, signed=True)

    def cancel_algo_order(self, symbol, algo_id):
        """Memanggil endpoint bertanda tangan DELETE /fapi/v1/algoOrder untuk membatalkan satu algo order.

        Args:
            symbol: Simbol algo order.
            algo_id: ID algo order yang dibatalkan.

        Returns:
            Kamus JSON hasil pembatalan dari Binance."""
        return self._request("DELETE", "/fapi/v1/algoOrder",
                             {"symbol": symbol, "algoId": algo_id}, signed=True)

    def user_trades(self, symbol, start_time=None, limit=50):
        """Memanggil endpoint bertanda tangan GET /fapi/v1/userTrades untuk membaca riwayat fill (trade) akun pada suatu simbol.

        Args:
            symbol: Simbol yang ditanyakan.
            start_time: Batas bawah waktu trade dalam milidetik epoch (opsional).
            limit: Jumlah baris yang diambil (default 50).

        Returns:
            Daftar kamus trade (id unik per fill, orderId, harga,
            quantity, waktu, komisi)."""
        p = {"symbol": symbol, "limit": limit}
        if start_time:
            p["startTime"] = start_time
        return self._request("GET", "/fapi/v1/userTrades", p, signed=True)

    def income(self, income_type=None, start_time=None, limit=100):
        """Memanggil endpoint bertanda tangan GET /fapi/v1/income untuk membaca riwayat pemasukan akun (PnL terealisasi, komisi, funding).

        Args:
            income_type: Jenis pemasukan, misalnya REALIZED_PNL atau COMMISSION (opsional).
            start_time: Batas bawah waktu dalam milidetik epoch (opsional).
            limit: Jumlah baris yang diambil (default 100).

        Returns:
            Daftar kamus pemasukan (symbol, income, time)."""
        p = {"limit": limit}
        if income_type:
            p["incomeType"] = income_type
        if start_time:
            p["startTime"] = start_time
        return self._request("GET", "/fapi/v1/income", p, signed=True)

    def place_order(self, **params):
        """Memanggil endpoint bertanda tangan POST /fapi/v1/order untuk memasang order biasa (market/limit).

        Args:
            **params: Parameter order (symbol, side, type, quantity, price, dan lain-lain).

        Returns:
            Kamus JSON hasil pembuatan order dari Binance."""
        return self._request("POST", "/fapi/v1/order", params, signed=True)

    def set_margin_type(self, symbol, margin_type="ISOLATED"):
        """Ubah mode margin simbol (SOP harian: Isolated wajib).
        Binance menjawab error -4046 bila sudah dalam mode itu —
        pemanggil harus menganggap -4046 sebagai sukses."""
        return self._request("POST", "/fapi/v1/marginType",
                             {"symbol": symbol, "marginType": margin_type},
                             signed=True)

    def leverage_bracket(self, symbol):
        """Baca tangga leverage simbol (GET /fapi/v1/leverageBracket,
        bertanda tangan, bobot 1). Leverage maks simbol =
        initialLeverage bracket 1 (dok Binance: 'The maximum is
        symbol-specific: use initialLeverage of bracket 1').
        Kembalikan list mentah Binance."""
        return self._request("GET", "/fapi/v1/leverageBracket",
                             {"symbol": symbol}, signed=True)

    def set_leverage(self, symbol, leverage):
        """Ubah leverage awal simbol (POST /fapi/v1/leverage,
        bertanda tangan, bobot 1). Binance menjawab error -4028
        bila leverage diminta sudah terpasang ('already exist') —
        pemanggil harus menganggap itu sukses, seperti -4046 pada
        set_margin_type."""
        return self._request("POST", "/fapi/v1/leverage",
                             {"symbol": symbol, "leverage": int(leverage)},
                             signed=True)

    def cancel_order(self, symbol, order_id):
        """Memanggil endpoint bertanda tangan DELETE /fapi/v1/order untuk membatalkan satu order biasa.

        Args:
            symbol: Simbol order.
            order_id: ID order yang dibatalkan.

        Returns:
            Kamus JSON hasil pembatalan dari Binance."""
        return self._request("DELETE", "/fapi/v1/order",
                             {"symbol": symbol, "orderId": order_id}, signed=True)

    def amend_order(self, symbol, order_id, **params):
        """Memanggil endpoint bertanda tangan PUT /fapi/v1/order untuk mengubah harga atau quantity order biasa yang masih terbuka.

        Args:
            symbol: Simbol order.
            order_id: ID order yang diubah.
            **params: Field yang diubah (misalnya price atau quantity).

        Returns:
            Kamus JSON hasil perubahan order dari Binance."""
        p = {"symbol": symbol, "orderId": order_id}
        p.update(params)
        return self._request("PUT", "/fapi/v1/order", p, signed=True)

    # -- aksi tingkat tinggi ---------------------------------------------
    def place_tp_sl_leg(self, symbol, side, kind, price, hedge=False):
        """Pasang SATU kaki TP/SL (kind "tp"/"sl") via Algo Order API.

        Perbaikan v1.5.20 (race TP/SL, insiden BR/AERO/AGT 23 Nov 2026):
        kaki dipasang dan ditangani sendiri-sendiri. Binance menolak
        kaki yang sudah ada dengan -4130 (order closePosition sudah
        ada) — itu BUKAN kegagalan, melainkan "kaki sudah terpasang",
        jadi dikembalikan sebagai {"already_placed": True} supaya
        pemanggil tetap lanjut ke kaki satunya, bukan berhenti.

        Args:
            symbol: Simbol posisi.
            side: Sisi posisi ("BUY" long / "SELL" short).
            kind: "tp" atau "sl".
            price: Harga trigger (string presisi tickSize).
            hedge: True bila akun Hedge Mode (v1.7.5) — order
                membawa positionSide LONG/SHORT sesuai sisi posisi;
                False (One-way) parameter persis seperti dulu.
        """
        close_side = "BUY" if side == "SELL" else "SELL"
        otype = ("TAKE_PROFIT_MARKET" if kind == "tp" else "STOP_MARKET")
        params = dict(algoType="CONDITIONAL", symbol=symbol,
                      side=close_side, type=otype, triggerPrice=price,
                      closePosition="true")
        if hedge:
            params["positionSide"] = "LONG" if side == "BUY" else "SHORT"
        try:
            return self.place_algo_order(**params)
        except Exception as e:
            if "-4130" in str(e) or getattr(e, "code", None) == -4130:
                self.log.info("%s %s sudah terpasang (-4130) — anggap "
                              "aktif, verifikasi menyusul.",
                              symbol, kind.upper())
                return {"already_placed": True}
            raise

    def place_tp_sl(self, symbol, side, tp_price, sl_price, hedge=False):
        """Pasang TP + SL via Algo Order API. Kembalikan dict order.

        Sejak migrasi conditional order Binance ke Algo Service (efektif
        9 Des 2025), STOP_MARKET/TAKE_PROFIT_MARKET DITOLAK di
        POST /fapi/v1/order (error -4120) dan wajib lewat
        POST /fapi/v1/algoOrder dengan algoType=CONDITIONAL,
        triggerPrice, dan closePosition=true (tanpa quantity).

        Tiap kaki dipasang lewat place_tp_sl_leg: -4130 di satu kaki
        tidak menggagalkan kaki satunya (dulu TP yang ditolak -4130
        membuat SL tidak pernah dipasang).
        """
        return {"tp": self.place_tp_sl_leg(symbol, side, "tp", tp_price,
                                           hedge=hedge),
                "sl": self.place_tp_sl_leg(symbol, side, "sl", sl_price,
                                           hedge=hedge)}

    def close_market(self, symbol, side, quantity, hedge=False):
        """Tutup posisi di market.

        One-way (hedge=False): reduceOnly=true seperti dulu.
        Hedge (v1.7.5): sisi berlawanan + positionSide LONG/SHORT
        sesuai sisi posisi, TANPA reduceOnly — Binance menolak
        kombinasi reduceOnly di Hedge Mode, dan quantity pada
        positionSide itu sendiri yang membatasi tutupnya.

        Args:
            symbol: Simbol posisi.
            side: Sisi posisi ("BUY" long / "SELL" short).
            quantity: Kuantitas yang ditutup (string fmt_qty).
            hedge: True bila akun Hedge Mode."""
        close_side = "BUY" if side == "SELL" else "SELL"
        if hedge:
            return self.place_order(
                symbol=symbol, side=close_side, type="MARKET",
                quantity=quantity,
                positionSide="LONG" if side == "BUY" else "SHORT")
        return self.place_order(
            symbol=symbol, side=close_side, type="MARKET",
            quantity=quantity, reduceOnly="true")


# ---------------------------------------------------------------------------
# Data pasar & indikator (dari klines API)
# ---------------------------------------------------------------------------
def closes(klines):
    """Mengambil daftar harga tutup dari daftar candle.

    Args:
        klines: Daftar candle Binance (harga tutup di indeks 4).

    Returns:
        Daftar harga tutup (float)."""
    return [float(k[4]) for k in klines]


def ma(values, period):
    """Menghitung rata-rata bergerak sederhana (SMA) dari nilai-nilai terakhir.

    Args:
        values: Daftar nilai.
        period: Jumlah nilai terakhir yang dirata-rata.

    Returns:
        Rata-rata periode terakhir, atau None bila data kurang dari period."""
    if len(values) < period:
        return None
    return sum(values[-period:]) / period


def rsi(closes_list, period=14):
    """RSI Wilder (0-100) dari harga tutup. Butuh >= period+1 harga."""
    if len(closes_list) < period + 1:
        return None
    diffs = [closes_list[i] - closes_list[i - 1]
             for i in range(1, len(closes_list))]
    avg_g = sum(max(d, 0.0) for d in diffs[:period]) / period
    avg_l = sum(max(-d, 0.0) for d in diffs[:period]) / period
    for d in diffs[period:]:
        avg_g = (avg_g * (period - 1) + max(d, 0.0)) / period
        avg_l = (avg_l * (period - 1) + max(-d, 0.0)) / period
    if avg_l == 0:
        return 100.0
    return 100.0 - 100.0 / (1.0 + avg_g / avg_l)


def atr(klines, period=14):
    """Average True Range Wilder dari klines [t,o,h,l,c,...]."""
    if len(klines) < period + 1:
        return None
    trs = []
    for i in range(1, len(klines)):
        h, l = float(klines[i][2]), float(klines[i][3])
        pc = float(klines[i - 1][4])
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    if len(trs) < period:
        return None
    a = sum(trs[:period]) / period
    for tr in trs[period:]:
        a = (a * (period - 1) + tr) / period
    return a


def ema(values, period):
    """EMA Wilder (seed SMA periode pertama). Butuh >= period nilai."""
    if len(values) < period:
        return None
    k = 2.0 / (period + 1)
    e = sum(values[:period]) / period
    for v in values[period:]:
        e = v * k + e * (1 - k)
    return e


def _pivot_levels(k):
    """Pivot (PP/R1/S1/R2/S2) dari satu candle tutup [o,h,l,c,...]."""
    h, low, c = float(k[2]), float(k[3]), float(k[4])
    pp = (h + low + c) / 3.0
    return {"pp": pp, "r1": 2 * pp - low, "s1": 2 * pp - h,
            "r2": pp + (h - low), "s2": pp - (h - low)}


def _swing_levels(klines, n=20):
    """High/low swing dari n candle terakhir yang sudah tutup.

    Klines Binance menyertakan candle berjalan di akhir — candle
    itu dibuang supaya high/low tidak berubah-ubah tiap tick.
    None bila data kurang dari 2 candle."""
    closed = klines[:-1] if len(klines) > 1 else klines
    if len(closed) < 2:
        return None, None
    seg = closed[-n:]
    return (min(float(k[3]) for k in seg),
            max(float(k[2]) for k in seg))


def _emas_for(closes):
    """EMA 9/20/50/200 dari daftar close; None per periode bila
    data kurang (ema() butuh >= periode nilai)."""
    return {p: ema(closes, p) for p in (9, 20, 50, 200)}


def macd(closes_list, fast=12, slow=26, signal=9):
    """MACD (12,26,9): (macd_terakhir, signal_terakhir, histogram) atau
    None bila data kurang (butuh >= slow + signal harga tutup)."""
    if len(closes_list) < slow + signal:
        return None

    def _ema_series(vals, period):
        """Menghitung deret EMA (seed SMA periode pertama) untuk dipakai MACD.

        Args:
            vals: Daftar nilai masukan.
            period: Periode EMA.

        Returns:
            Daftar sepanjang vals: None untuk period-1 elemen awal, lalu nilai EMA tiap langkah."""
        k = 2.0 / (period + 1)
        e = sum(vals[:period]) / period
        series = [None] * (period - 1) + [e]
        for v in vals[period:]:
            e = v * k + e * (1 - k)
            series.append(e)
        return series

    ef = _ema_series(closes_list, fast)
    es = _ema_series(closes_list, slow)
    mv = [a - b for a, b in zip(ef, es) if a is not None and b is not None]
    if len(mv) < signal:
        return None
    sig = _ema_series(mv, signal)
    hist = [m - s for m, s in zip(mv, sig) if s is not None]
    if not hist:
        return None
    return mv[-1], sig[-1], hist


def vwap(klines):
    """VWAP = Σ(harga tipikal x volume) / Σvolume. Volume di sini
    quote volume (index 7) — sama untuk semua interval Binance."""
    num = den = 0.0
    for k in klines:
        typ = (float(k[2]) + float(k[3]) + float(k[4])) / 3.0
        vol = float(k[7])
        num += typ * vol
        den += vol
    return num / den if den else None


def rejection_candle(k, side, prev=None):
    """Pin bar / engulfing penolakan arah `side` pada candle k.
    LONG: sumbu bawah >= 40% range + tutup di separuh atas, ATAU
    bullish engulfing terhadap prev. SHORT: cermin."""
    o, h, l, c = float(k[1]), float(k[2]), float(k[3]), float(k[4])
    rng = h - l
    if rng <= 0:
        return False
    if side == "BUY":
        lower_wick = min(o, c) - l
        upper_wick = h - max(o, c)
        # Pin bar: sumbu bawah panjang (>= 40% range) DAN mendominasi
        # sumbu atas (>= 2x) — doji simetris bukan pin bar.
        if (lower_wick >= 0.4 * rng and lower_wick >= 2 * upper_wick
                and c >= l + 0.5 * rng):
            return True
        if (prev is not None and candle_is_red(prev)
                and c > float(prev[1]) and o < float(prev[4])):
            return True
        return False
    upper_wick = h - max(o, c)
    lower_wick = min(o, c) - l
    if (upper_wick >= 0.4 * rng and upper_wick >= 2 * lower_wick
            and c <= l + 0.5 * rng):
        return True
    if (prev is not None and candle_is_green(prev)
            and c < float(prev[1]) and o > float(prev[4])):
        return True
    return False


def last_closed(klines):
    """Kline terakhir masih berjalan; kembalikan candle terakhir yang TUTUP."""
    if len(klines) < 2:
        return None
    return klines[-2]


def candle_is_red(k):
    """Memeriksa apakah candle merah (harga tutup di bawah harga buka).

    Args:
        k: Satu candle Binance [waktu, open, high, low, close, ...].

    Returns:
        True bila close < open, False bila sebaliknya."""
    return float(k[4]) < float(k[1])


def candle_is_green(k):
    """Memeriksa apakah candle hijau (harga tutup di atas harga buka).

    Args:
        k: Satu candle Binance [waktu, open, high, low, close, ...].

    Returns:
        True bila close > open, False bila sebaliknya."""
    return float(k[4]) > float(k[1])


def candle_body_pct(k):
    """Menghitung besar body candle sebagai persentase harga buka.

    Args:
        k: Satu candle Binance [waktu, open, high, low, close, ...].

    Returns:
        |close - open| / open (0 bila harga buka 0)."""
    o, c = float(k[1]), float(k[4])
    return abs(c - o) / o if o else 0.0


def recent_range_pct(klines_1m, n=10):
    """Pergerakan candle 1 menit aktif? (max-min close n candle terakhir)."""
    cs = closes(klines_1m)[-n:]
    if len(cs) < 2 or cs[-1] == 0:
        return 0.0
    return (max(cs) - min(cs)) / cs[-1]


# Sentinel: market cap TIDAK DIKETAHUI (fetch CoinGecko gagal / simbol
# belum dihangatkan ke cache) — berbeda dari None (= fetch sukses tapi
# simbol tidak ada di CoinGecko). _market_cap() mengembalikan sentinel
# ini supaya _evaluate fail-open (v1.5.40).
_MC_UNKNOWN = object()


def coingecko_symbol(symbol):
    """Petakan simbol Binance (mis. BTCUSDT) ke simbol CoinGecko (btc).

    Buang akhiran USDT lalu huruf kecil. Awalan angka pengali
    denominasi Binance (1000, 10000, 1000000 — mis. 1000PEPEUSDT,
    1000000MOGUSDT) dibuang karena CoinGecko memakai nama koinnya
    (pepe, mog); angka di awal nama koin ASLI dipertahankan, mis.
    1INCHUSDT -> 1inch (bukan "inch") — pengali selalu "1" diikuti
    nol semua dan panjang >= 4, sedangkan "1" di 1INCH berdiri sendiri.

    Args:
        symbol: Simbol Binance, mis. "BTCUSDT".

    Returns:
        Simbol CoinGecko huruf kecil, mis. "btc"."""
    base = symbol[:-4] if symbol.endswith("USDT") else symbol
    digits = ""
    for ch in base:
        if ch.isdigit():
            digits += ch
        else:
            break
    if (len(digits) >= 4 and digits[0] == "1"
            and digits[1:] == "0" * (len(digits) - 1)):
        base = base[len(digits):]
    return base.lower()


def fetch_market_caps(symbols):
    """Ambil market cap USD dari CoinGecko untuk daftar simbol Binance.

    Satu panggilan batch GET /coins/markets?vs_currency=usd&symbols=...
    (endpoint publik gratis, tanpa kunci). Bila satu simbol CoinGecko
    cocok dengan beberapa koin (mis. beberapa koin bernama sama),
    diambil market_cap TERBESAR — koin yang diperdagangkan di Binance
    hampir selalu yang terbesar; heuristik ini dicatat di sini supaya
    tidak jadi asumsi diam-diam.

    Args:
        symbols: Daftar simbol Binance, mis. ["BTCUSDT", "1000PEPEUSDT"].

    Returns:
        Dict {simbol Binance: market_cap float, atau None bila simbol
        itu tidak ditemukan di CoinGecko}.

    Raises:
        Exception: Bila request gagal (jaringan / HTTP error / JSON
            rusak) — pemanggil yang memutuskan fail-open; fungsi ini
            tidak pernah menelan error diam-diam."""
    symbols = list(dict.fromkeys(symbols))
    if not symbols:
        return {}
    cg_syms = {}
    for s in symbols:
        cg_syms.setdefault(coingecko_symbol(s), []).append(s)
    query = urllib.parse.urlencode({
        "vs_currency": "usd",
        "symbols": ",".join(sorted(cg_syms)),
        "per_page": "250",
    })
    url = COINGECKO_MARKETS_URL + "?" + query
    req = urllib.request.Request(
        url, headers={"User-Agent": "binance-demo-monitor/" + VERSION})
    with urllib.request.urlopen(req, timeout=15) as resp:
        rows = json.load(resp)
    out = {s: None for s in symbols}
    for row in rows:
        sym = str(row.get("symbol", "")).lower()
        mc = row.get("market_cap")
        if sym in cg_syms and mc is not None:
            for s in cg_syms[sym]:
                cur = out[s]
                out[s] = float(mc) if cur is None else max(cur, float(mc))
    return out


# ---------------------------------------------------------------------------
# Monitor utama
# ---------------------------------------------------------------------------
class Monitor:
    def __init__(self, cfg, client, logger):
        """Menyiapkan monitor utama: jalur state, filter exchange, jeda re-entry, dan penampung data scan.

        Args:
            cfg: Kamus konfigurasi dari load_config.
            client: BinanceClient untuk memanggil API Binance.
            logger: Logger monitor."""
        self.cfg = cfg
        self.client = client
        self.log = logger
        self.base_dir = os.path.dirname(os.path.abspath(__file__))
        self.state_path = os.path.join(self.base_dir, cfg["state_file"])
        self.sim_path = os.path.join(self.base_dir, cfg["sim_log"])
        self.stop_path = os.path.join(self.base_dir, "STOP")
        self.state = self._load_state()
        # v1.7.2: saldo wallet asli hasil sinkron live (None di demo
        # atau bila sinkron gagal) — dicantumkan di log startup run().
        self._saldo_wallet_asli = None
        # v1.7.3: keadaan sinkron wallet/posisi sejak start (live).
        # Entry baru ditahan (fail-closed) sampai KEDUANYA pernah
        # berhasil; kegagalan sinkron (mis. -2015 whitelist IP
        # tidak cocok sesudah redeploy mengganti IP egress) tidak
        # fatal — dicoba lagi tiap tick dan pulih sendiri sesudah
        # whitelist diperbaiki. Di demo keduanya dianggap berhasil
        # sejak awal: perilaku lama persis, tanpa gerbang baru.
        self._sinkron_wallet_berhasil = not cfg.get("live_mode")
        self._sinkron_posisi_berhasil = not cfg.get("live_mode")
        self._sinkron_pernah_gagal = False
        self._sinkron_pulih_dicatat = False
        # v1.7.5: mode posisi akun (Hedge vs One-way). Dideteksi
        # di sini (startup) dan berkala di tick(); override
        # MONITOR_POSITION_MODE=hedge|oneway memaksa tanpa deteksi.
        # Semua jalur order membaca self._hedge_mode.
        self._hedge_mode = False
        self._mode_posisi_sumber = "belum terdeteksi"
        self._tick_sejak_deteksi_posisi = 0
        self._dual_side_warned = set()
        self._deteksi_mode_posisi(awal=True)
        self._sinkron_saldo_live()
        self.filters = {}          # symbol -> {tickSize, stepSize, minQty, minNotional}
        self._load_filters()
        self._seed_loss_cooldown()
        self._near_miss = None     # kandidat terbaik yang gugur di scan terakhir
        self._rejects = []         # SEMUA penolakan di scan terakhir (v1.5.3)
        self._funding = {}         # symbol -> lastFundingRate
        self._mc_cache = {}        # symbol Binance -> market cap USD (float) atau None (tidak ada di CoinGecko); v1.5.40
        self._mc_cache_ts = 0.0    # epoch detik fetch CoinGecko terakhir (v1.5.40)
        self._last_time_sync = 0.0  # epoch detik sinkron jam terakhir (v1.5.33)
        self._leverage_cache = {}  # symbol -> (leverage maks, ms epoch fetch); v1.5.47
        self._skip_2027 = {}       # symbol -> ms epoch kedaluwarsa (ganti hari WIB); v1.5.47
        self._last_income_log_total = None  # total PnL harian terakhir yang dirinci di log (v1.5.50)

    # -- state persisten ---------------------------------------------------
    def _load_state(self):
        """Memuat state persisten (saldo virtual, posisi, cooldown, trade yang sudah dicatat) dari state.json, atau memakai state awal bila file belum ada atau rusak.

        Returns:
            Kamus state monitor."""
        st = {
            "virtual_balance": self.cfg["initial_virtual_balance"],
            "daily_date": now_wib().strftime("%Y-%m-%d"),
            "daily_realized_net": 0.0,
            "positions": {},       # symbol -> dict state posisi
            "pending_close": {},   # symbol -> {st, attempts, first_seen_ms}
                                   # tutup yang fill-nya belum terbaca (v1.5.31)
            "seen_trades": [],     # "SYMBOL|orderId|time|id" yang sudah dicatat (v1.5.53; tanpa id -> "tanpa-id")
            "loss_cooldown": {},   # symbol -> ms epoch tutup rugi terakhir
            "close_cooldown": {},  # symbol -> ms epoch tutup terakhir (menang/kalah)
            "scalp_eval": {"wins": 0, "losses": 0, "trades": []},
        }
        if os.path.exists(self.state_path):
            try:
                with open(self.state_path, "r", encoding="utf-8") as f:
                    saved = json.load(f)
                st.update(saved)
            except (ValueError, OSError) as e:
                self.log.warning("state.json rusak, mulai dari awal: %s", e)
        return st

    def _label_saldo(self, kapital=False):
        """Mengembalikan sebutan saldo internal untuk log.

        Di live (v1.7.2) saldo internal disinkronkan dengan saldo
        wallet asli, jadi disebut "saldo" saja; di demo tetap
        "saldo virtual" seperti dulu. Baris TUTUP TIDAK memakai
        label ini — formatnya acuan rekap dan tidak diubah.

        Args:
            kapital: True untuk huruf awal besar (awal kalimat).

        Returns:
            "saldo"/"Saldo" di live, "saldo virtual"/"Saldo virtual"
            di demo."""
        label = "saldo" if self.cfg.get("live_mode") else "saldo virtual"
        return label.capitalize() if kapital else label

    def _nama_mode_posisi(self):
        """Mengembalikan nama mode posisi akun yang sedang dipakai.

        Returns:
            "HEDGE" bila akun Hedge Mode, "ONE-WAY" bila tidak."""
        return "HEDGE" if self._hedge_mode else "ONE-WAY"

    def _ps_params(self, side):
        """Parameter positionSide untuk satu order (v1.7.5).

        Args:
            side: Sisi posisi ("BUY" long / "SELL" short).

        Returns:
            {"positionSide": "LONG"/"SHORT"} di Hedge Mode;
            kamus kosong di One-way (parameter order persis
            seperti sebelum v1.7.5)."""
        if not self._hedge_mode:
            return {}
        return {"positionSide": "LONG" if side == "BUY" else "SHORT"}

    def _kw_hedge(self):
        """Kata kunci hedge untuk panggilan klien tingkat tinggi.

        Hanya diteruskan bila Hedge Mode aktif, supaya klien
        lama/tiruan tanpa parameter hedge tidak pernah menerima
        kata kunci asing di jalur One-way.

        Returns:
            {"hedge": True} di Hedge Mode, kamus kosong di
            One-way."""
        return {"hedge": True} if self._hedge_mode else {}

    def _deteksi_mode_posisi(self, awal=False):
        """Menentukan mode posisi akun: Hedge atau One-way (v1.7.5).

        Override cfg position_mode "hedge"/"oneway" (env
        MONITOR_POSITION_MODE) memaksa mode itu tanpa panggilan
        API — jalan darurat bila deteksi tidak bisa dipercaya.
        "auto" membaca GET /fapi/v1/positionSide/dual:
        dualSidePosition true = Hedge, false = One-way. Deteksi
        gagal (exception/respons aneh/klien tanpa metode itu)
        TIDAK crash: mode dianggap One-way (perilaku lama) +
        log peringatan, dan deteksi berkala di tick() akan
        mencoba lagi. Perubahan mode sesudah startup dicatat
        sebagai peringatan supaya terlihat di log.

        Args:
            awal: True pada deteksi startup (hasil selalu
                dicatat); False pada deteksi berkala (hanya
                perubahan/kegagalan yang dicatat).

        Returns:
            True bila mode hasil akhir Hedge, False bila One-way."""
        override = str(self.cfg.get("position_mode", "auto")).lower()
        lama = self._hedge_mode
        if override in ("hedge", "oneway"):
            self._hedge_mode = override == "hedge"
            self._mode_posisi_sumber = (
                "override MONITOR_POSITION_MODE=%s" % override)
        else:
            try:
                data = self.client.position_side_dual()
                dual = data.get("dualSidePosition")
                if not isinstance(dual, bool):
                    raise BinanceApiError(
                        0, 0, "dualSidePosition tidak terbaca: %r"
                        % (dual,))
                self._hedge_mode = dual
                self._mode_posisi_sumber = (
                    "deteksi dualSidePosition=%s"
                    % str(dual).lower())
            except Exception as e:
                self._hedge_mode = False
                self._mode_posisi_sumber = (
                    "deteksi gagal, anggap one-way")
                self.log.warning(
                    "Deteksi mode posisi akun gagal (%s) — anggap "
                    "ONE-WAY (perilaku lama); deteksi dicoba lagi "
                    "berkala, atau paksa lewat "
                    "MONITOR_POSITION_MODE=hedge|oneway.", e)
        self._tick_sejak_deteksi_posisi = 0
        if awal:
            self.log.info("Mode posisi akun: %s (%s).",
                          self._nama_mode_posisi(),
                          self._mode_posisi_sumber)
        elif self._hedge_mode != lama:
            self.log.warning(
                "Mode posisi akun BERUBAH: %s -> %s (%s) — order "
                "berikutnya memakai parameter mode baru.",
                "HEDGE" if lama else "ONE-WAY",
                self._nama_mode_posisi(), self._mode_posisi_sumber)
        return self._hedge_mode

    def _tangani_galat_4061(self, e):
        """Menangani penolakan -4061 mode posisi tidak cocok (v1.7.5).

        -4061 berarti parameter positionSide order tidak cocok
        dengan mode posisi akun — mode yang dipegang monitor
        basi/salah (kejadian 13 Des 2026: akun live Hedge,
        monitor One-way, 63x open gagal). Deteksi ulang segera
        (bila tidak di-override) supaya entry berikutnya memakai
        parameter yang benar, bukan menunggu deteksi berkala.

        Args:
            e: Exception dari panggilan order yang gagal.

        Returns:
            True bila galatnya -4061 dan deteksi ulang dijalankan."""
        if "-4061" not in str(e) \
                and getattr(e, "code", None) != -4061:
            return False
        if str(self.cfg.get("position_mode", "auto")).lower() \
                in ("hedge", "oneway"):
            self.log.error(
                "Order ditolak -4061 padahal mode posisi di-override "
                "%s — periksa MONITOR_POSITION_MODE terhadap mode "
                "akun Binance.", self.cfg["position_mode"])
            return True
        self.log.warning(
            "Order ditolak -4061 (mode posisi tidak cocok) — "
            "deteksi ulang mode posisi akun sekarang.")
        self._deteksi_mode_posisi()
        return True

    def _sinkron_berhasil(self):
        """Memeriksa apakah sinkron wallet + posisi sudah pernah berhasil.

        Entry baru hanya boleh jalan bila keduanya pernah berhasil
        sejak start (v1.7.3, fail-closed): membuka posisi live
        tanpa pernah berhasil membaca wallet/posisi berarti
        membuka dalam gelap (saldo dan posisi lama tidak diketahui).
        Di demo kedua flag dianggap berhasil sejak __init__, jadi
        gerbang ini tidak pernah menahan entry demo.

        Returns:
            True bila sinkron wallet dan posisi sama-sama pernah
            berhasil sejak start (selalu True di demo)."""
        return (self._sinkron_wallet_berhasil
                and self._sinkron_posisi_berhasil)

    def _segarkan_ip_publik(self):
        """Membaca ulang IP publik server dan menyimpannya ke cfg.

        Dipakai saat sinkron live gagal (v1.7.3): IP egress Railway
        bisa berganti antar-redeploy/restart, jadi IP yang dicatat
        di log ERROR harus yang terkini supaya whitelist Binance
        bisa diperbarui ke IP yang benar. Best-effort lewat
        public_ip() — kegagalan menghasilkan "tidak terbaca" dan
        tidak pernah melempar.

        Returns:
            IP publik terkini sebagai string, atau "tidak terbaca"."""
        self.cfg["public_ip"] = public_ip()
        return self.cfg["public_ip"]

    def _periksa_pemulihan_sinkron(self):
        """Mencatat pemulihan sinkron wallet/posisi ke log (sekali).

        Dipanggil sesudah tiap sinkron yang berhasil (v1.7.3): bila
        sinkron pernah gagal sejak start dan sekarang wallet +
        posisi sama-sama berhasil, satu baris INFO menyebut
        pemulihannya, saldo wallet asli hasil sinkron, dan IP
        publik saat ini — tanda blokir entry lepas sendiri tanpa
        redeploy/restart sesudah whitelist diperbaiki."""
        if (self._sinkron_pernah_gagal
                and not self._sinkron_pulih_dicatat
                and self._sinkron_berhasil()):
            self._sinkron_pulih_dicatat = True
            self.log.info(
                "Sinkron wallet/posisi PULIH — saldo wallet asli "
                "$%.2f, IP publik %s; blokir entry lepas, monitor "
                "kembali normal tanpa redeploy/restart.",
                self.state["virtual_balance"],
                self.cfg.get("public_ip", "tidak terbaca"))

    def _sinkron_saldo_live(self):
        """Menyamakan saldo internal dengan saldo wallet asli (live).

        Hanya di live_mode (v1.7.2, pertanyaan Ayah 13 Des 2026:
        di live saldonya asli, bukan virtual): saldo wallet Futures
        USDT dibaca lewat GET /fapi/v2/account (client.account())
        dan state["virtual_balance"] diset ke angka itu, menggantikan
        nilai env/state lama yang bisa meleset oleh funding, komisi
        buka, dan reset redeploy. Di demo fungsi ini langsung
        kembali tanpa panggilan API apa pun (perilaku lama persis).

        Kegagalan membaca saldo (exception/respons aneh, termasuk
        -2015 whitelist IP tidak cocok) TIDAK fatal dan tidak
        menggagalkan start (v1.7.3): saldo internal tetap nilai
        env/state, log ERROR memuat IP publik saat ini + pesan
        Binance, entry ditahan sampai sinkron berhasil, dan
        tick() mencoba lagi tiap tick sampai pulih sendiri.

        Returns:
            True bila saldo wallet asli berhasil dibaca dan
            disinkronkan (atau demo: tidak ada yang perlu
            disinkronkan), False bila pembacaan gagal."""
        if not self.cfg.get("live_mode"):
            return True
        try:
            saldo = saldo_wallet_usdt(self.client.account())
        except Exception as e:
            self._sinkron_pernah_gagal = True
            self.log.error(
                "Sinkron saldo wallet asli GAGAL (%s) — IP publik "
                "saat ini %s; saldo internal memakai nilai "
                "env/state $%.2f dan entry DITAHAN sampai sinkron "
                "berhasil (fail-closed). Proses tetap hidup, "
                "sinkron dicoba lagi tiap tick — periksa API "
                "key/IP whitelist Binance (whitelist harus memuat "
                "IP publik di atas).",
                e, self.cfg.get("public_ip", "tidak terbaca"),
                self.state["virtual_balance"])
            return False
        self._saldo_wallet_asli = saldo
        self.state["virtual_balance"] = saldo
        self._sinkron_wallet_berhasil = True
        self._periksa_pemulihan_sinkron()
        return True

    def _save_state(self):
        """Menyimpan state monitor ke state.json secara atomik lewat file sementara lalu os.replace."""
        tmp = self.state_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.state, f, indent=2)
        os.replace(tmp, self.state_path)

    # -- jeda re-entry sesudah tutup rugi ------------------------------------
    def _seed_loss_cooldown(self):
        """Isi jeda re-entry dari penutupan rugi dalam N jam terakhir
        (income REALIZED_PNL negatif). Supaya aturan berlaku juga untuk
        kerugian yang terjadi sebelum proses ini start."""
        try:
            window_ms = self._reentry_hours() * 3600 * 1000
            rows = self.client.income(income_type="REALIZED_PNL",
                                      start_time=ts_ms() - window_ms,
                                      limit=100)
        except Exception as e:
            self.log.warning("Seed jeda re-entry gagal (%s); mulai kosong.", e)
            return
        cd = self.state.setdefault("loss_cooldown", {})
        for r in rows or []:
            try:
                inc = float(r.get("income", 0))
                t = int(r.get("time", 0))
            except (TypeError, ValueError):
                continue
            sym = r.get("symbol")
            if sym and t and inc < 0 and t > cd.get(sym, 0):
                cd[sym] = t
        if cd:
            self.log.info("Jeda re-entry aktif dari riwayat: %s",
                          ", ".join(sorted(cd)))

    def _cooldown_until_ms(self, symbol):
        """Menghitung akhir jeda re-entry sesudah tutup rugi untuk satu simbol.

        Args:
            symbol: Simbol yang ditanyakan.

        Returns:
            Milidetik epoch berakhirnya jeda, atau None bila simbol tidak sedang dalam jeda."""
        ts = self.state.setdefault("loss_cooldown", {}).get(symbol)
        if ts is None:
            return None
        return int(ts) + self._reentry_hours() * 3600 * 1000

    def _in_loss_cooldown(self, symbol):
        """Memeriksa apakah suatu simbol masih dalam jeda re-entry sesudah tutup rugi; entri yang sudah kedaluwarsa dibersihkan.

        Args:
            symbol: Simbol yang ditanyakan.

        Returns:
            True bila jeda masih berlaku, False bila tidak ada atau sudah habis."""
        until = self._cooldown_until_ms(symbol)
        if until is None:
            return False
        if ts_ms() >= until:
            self.state.setdefault("loss_cooldown", {}).pop(symbol, None)
            return False
        return True

    def _close_cooldown_until_ms(self, symbol):
        """Menghitung akhir jeda sesudah penutupan apa pun (menang/kalah) untuk satu simbol.

        Args:
            symbol: Simbol yang ditanyakan.

        Returns:
            Milidetik epoch berakhirnya jeda, atau None bila simbol tidak sedang dalam jeda."""
        ts = self.state.setdefault("close_cooldown", {}).get(symbol)
        if ts is None:
            return None
        return int(ts) + self.cfg["close_cooldown_minutes"] * 60 * 1000

    def _in_close_cooldown(self, symbol):
        """Jeda 30 menit sesudah tutup apa pun (v1.4.0): cegah churn —
        buka-tutup-buka coin yang sama dalam hitungan menit."""
        until = self._close_cooldown_until_ms(symbol)
        if until is None:
            return False
        if ts_ms() >= until:
            self.state.setdefault("close_cooldown", {}).pop(symbol, None)
            return False
        return True

    # -- exchange filters (tick/step/min notional) -------------------------
    def _load_filters(self):
        """Memuat filter exchange (tickSize, stepSize, minQty, minNotional) semua simbol dari exchangeInfo ke self.filters; bila gagal, pembulatan cadangan 4 desimal dipakai sampai berhasil dimuat."""
        try:
            info = self.client.exchange_info()
        except Exception as e:
            self.log.warning("exchangeInfo gagal (%s); pakai pembulatan 4 desimal "
                             "sampai berhasil dimuat.", e)
            return
        for s in info.get("symbols", []):
            f = {"tickSize": 0.0001, "stepSize": 0.001,
                 "minQty": 0.0, "minNotional": 0.0}
            for flt in s.get("filters", []):
                if flt["filterType"] == "PRICE_FILTER":
                    f["tickSize"] = float(flt["tickSize"])
                elif flt["filterType"] == "LOT_SIZE":
                    f["stepSize"] = float(flt["stepSize"])
                    f["minQty"] = float(flt["minQty"])
                elif flt["filterType"] == "MIN_NOTIONAL":
                    f["minNotional"] = float(flt["notional"])
            self.filters[s["symbol"]] = f
        self.log.info("Filter dimuat untuk %d simbol.", len(self.filters))

    def _flt(self, symbol):
        """Mengambil filter exchange satu simbol.

        Args:
            symbol: Simbol yang ditanyakan.

        Returns:
            Kamus filter {tickSize, stepSize, minQty, minNotional}; filter cadangan bila simbol belum dimuat."""
        return self.filters.get(symbol, {"tickSize": 0.0001, "stepSize": 0.001,
                                         "minQty": 0.0, "minNotional": 0.0})

    # -- heartbeat & stop ----------------------------------------------------
    def heartbeat(self):
        """Menulis waktu WIB sekarang ke heartbeat.txt di folder log sebagai tanda monitor masih hidup."""
        try:
            with open(os.path.join(self.cfg["log_dir"], "heartbeat.txt"),
                      "w", encoding="utf-8") as f:
                f.write(now_wib().isoformat() + "\n")
        except OSError:
            pass

    def stop_requested(self):
        """Memeriksa apakah penghentian diminta lewat keberadaan file STOP di folder monitor.

        Returns:
            True bila file STOP ada, False bila tidak."""
        return os.path.exists(self.stop_path)

    # -- PnL harian (realised bersih, hari kalender WIB) ---------------------
    def refresh_daily_pnl(self):
        """Hitung ulang PnL harian dari /fapi/v1/income (REALIZED_PNL +
        COMMISSION) sejak awal hari WIB. Dipakai aturan 'harian harus profit'.
        Sejak v1.5.50: FUNDING_FEE ikut dibaca tapi hanya dicatat di log
        (tidak masuk total); tiap total berubah >= 0,01, satu baris INFO
        berisi rincian per jenis + 5 REALIZED_PNL terbesar magnitudenya.
        Sejak v1.5.52: limit tiap jenis 1000 baris (INCOME_LIMIT; dulu
        100 — 1 Des 2026 COMMISSION harian tepat 100 baris sehingga jumlah
        komisi beku); tiap total berubah, satu baris INFO kedua merinci
        tiap baris REALIZED_PNL (agregat per simbol + daftar lengkap
        urut waktu)."""
        today = now_wib().strftime("%Y-%m-%d")
        if self.state.get("daily_date") != today:
            self.state["daily_date"] = today
            self.state["daily_realized_net"] = 0.0
        try:
            start = wib_day_start_ms()
            rows_rp = self.client.income(income_type="REALIZED_PNL",
                                         start_time=start,
                                         limit=INCOME_LIMIT)
            rows_com = self.client.income(income_type="COMMISSION",
                                          start_time=start,
                                          limit=INCOME_LIMIT)
            rows_fund = self.client.income(income_type="FUNDING_FEE",
                                           start_time=start,
                                           limit=INCOME_LIMIT)
            total, baris = _ringkas_income_harian(rows_rp, rows_com,
                                                  rows_fund)
            baris_rinci = _rincian_baris_income_harian(rows_rp)
            self.state["daily_realized_net"] = total
            if (self._last_income_log_total is None
                    or abs(total - self._last_income_log_total) >= 0.01):
                self.log.info(baris)
                if baris_rinci:
                    self.log.info(baris_rinci)
                self._last_income_log_total = total
        except Exception as e:
            self.log.warning("Income harian gagal dibaca (%s); pakai nilai lama "
                             "%.2f.", e, self.state["daily_realized_net"])
        return self.state["daily_realized_net"]

    # -- posisi & order ------------------------------------------------------
    def get_positions(self):
        """Posisi terbuka: list dict {symbol, side, qty, entry, mark, pnl}.

        Hedge Mode (v1.7.5): positionRisk mengembalikan baris
        LONG dan SHORT terpisah per simbol dengan positionAmt
        bertanda menurut sisi (LONG positif, SHORT negatif) dan
        field positionSide. Sisi posisi diambil dari
        positionSide bila LONG/SHORT; BOTH/tidak ada (One-way)
        memakai tanda positionAmt seperti dulu. Hasilnya bentuk
        yang sama untuk logika pengelolaan. Dua sisi simbol yang
        sama sama-sama terbuka (dibuka dari luar monitor —
        aturan keras satu simbol satu posisi) dicatat KRITIS
        sekali per simbol sampai keadaannya selesai; simbol itu
        otomatis terlarang untuk entry baru karena sudah
        terpegang (scan exclude + cek duplikat open_position)."""
        out = []
        for p in self.client.position_risk():
            amt = float(p.get("positionAmt", 0))
            if amt == 0:
                continue
            ps = str(p.get("positionSide", "BOTH")).upper()
            if ps == "LONG":
                side = "BUY"
            elif ps == "SHORT":
                side = "SELL"
            else:
                ps = "BOTH"
                side = "SELL" if amt < 0 else "BUY"   # SELL = short
            out.append({
                "symbol": p["symbol"],
                "side": side,
                "position_side": ps,
                "qty": abs(amt),
                "entry": float(p["entryPrice"]),
                "mark": float(p["markPrice"]),
                "pnl": float(p["unRealizedProfit"]),
                "leverage": int(float(p.get("leverage", 20))),
            })
        sisi_per_simbol = {}
        for p in out:
            sisi_per_simbol.setdefault(p["symbol"], set()).add(p["side"])
        dual = {s for s, sisi in sisi_per_simbol.items()
                if len(sisi) > 1}
        for symbol in sorted(dual - self._dual_side_warned):
            self.log.error(
                "KRITIS: %s LONG dan SHORT sama-sama terbuka "
                "(dibuka dari luar monitor?) — aturan satu simbol "
                "satu posisi dilanggar; tidak ada entry baru di "
                "simbol ini sampai salah satu sisi tutup.", symbol)
        self._dual_side_warned = dual
        return out

    def get_tp_sl(self, symbol, side=None):
        """TP/SL aktif (algoStatus NEW) untuk satu simbol dari openAlgoOrders.

        TP/SL — termasuk yang dipasang lewat web — hidup sebagai algo order,
        jadi dideteksi lewat GET /fapi/v1/openAlgoOrders, bukan openOrders
        (yang tidak menampilkan algo order). Field-nya orderType /
        algoStatus / triggerPrice, bukan type / status / stopPrice.

        Hedge Mode (v1.7.5): bila side posisi diberikan, kaki
        ber-positionSide LONG/SHORT yang tidak cocok dengan sisi
        posisi dilewati — kaki sisi seberang bukan TP/SL posisi
        ini. Kaki BOTH/tanpa positionSide tetap diterima
        (One-way / warisan)."""
        tp = sl = None
        ps_minta = None
        if self._hedge_mode and side in ("BUY", "SELL"):
            ps_minta = "LONG" if side == "BUY" else "SHORT"
        for o in self.client.open_algo_orders(symbol):
            if o.get("algoStatus") != "NEW":
                continue
            if ps_minta:
                ps = str(o.get("positionSide", "BOTH")).upper()
                if ps in ("LONG", "SHORT") and ps != ps_minta:
                    continue
            t = o.get("orderType")
            if t in ("TAKE_PROFIT_MARKET", "TAKE_PROFIT"):
                tp = o
            elif t in ("STOP_MARKET", "STOP"):
                sl = o
        return tp, sl

    def _position_open(self, symbol):
        """Apakah posisi simbol ini masih terbuka di exchange?

        True = masih ada, False = sudah tutup (tidak ada di positionRisk),
        None = tidak bisa dipastikan (baca positionRisk gagal) — pemanggil
        harus fail-open (anggap masih terbuka) supaya TP/SL tetap dicoba.
        """
        try:
            return any(p["symbol"] == symbol for p in self.get_positions())
        except Exception as e:
            self.log.warning("%s cek posisi gagal (%s); anggap masih terbuka.",
                             symbol, e)
            return None

    def ensure_tp_sl(self, pos, tp_price, sl_price):
        """Pastikan TP+SL aktif. Kalau hilang/gagal, pasang ulang sampai
        berhasil (maks 5x). JANGAN tutup posisi karena TP/SL gagal.

        Perbaikan v1.4.1 (insiden MAGMA 22 Nov 2026 02:18 WIB): sebelum
        tiap percobaan, cek dulu posisi masih ada di exchange. Kalau
        posisi sudah tutup sendiri (TP/SL kena di exchange), berhenti
        dengan tenang — jangan retry 5x dengan error -4509 lalu menulis
        KRITIS seolah posisi terbuka tanpa perlindungan.

        Perbaikan v1.5.20 (race TP/SL, insiden BR/AERO/AGT 23 Nov 2026):
        sebelum tiap percobaan, cek kaki mana yang sudah aktif lewat
        get_tp_sl dan HANYA pasang kaki yang hilang — jangan pasang
        ulang pasangan utuh. Dulu retry memasang ulang TP dulu dan
        ditolak -4130 sebelum baris SL sempat jalan, sehingga SL
        tidak pernah terpasang walau di-retry 5x.

        Perbaikan v1.5.32 (race TP/SL harian, insiden USELESS 26 Nov
        2026): verifikasi HARGA kaki, bukan hanya keberadaan. Kaki
        yang ada di harga SALAH dibatalkan (cancel_algo_order) lalu
        dipasang ulang yang benar; yang sudah benar tidak disentuh.
        Log "sudah aktif" / "terpasang & aktif" mencetak harga trigger
        SEBENARNYA yang dibaca dari exchange, bukan argumen — dulu
        log mencetak argumen sehingga kaki salah (TP/SL persen normal
        di posisi harian) terlihat benar di log."""
        if self.cfg["read_only"]:
            self.log.info("[BACA-SAJA] %s butuh TP/SL (TP %s / SL %s) — tidak "
                          "dipasang karena mode baca-saja.",
                          pos["symbol"], tp_price, sl_price)
            return False
        # Harga HARUS string presisi tickSize: float mentah seperti
        # 0.041100000000000005 ditolak Binance dengan -1111.
        tick = self._flt(pos["symbol"])["tickSize"]
        tp_req = fmt_price(tp_price, tick)
        sl_req = fmt_price(sl_price, tick)

        def _harga_benar(leg, req):
            """Memeriksa apakah harga trigger kaki TP/SL yang sudah aktif sama dengan harga yang diminta (selisih paling banyak satu tick).

            Args:
                leg: Kamus algo order kaki TP/SL dari exchange.
                req: Harga trigger yang diminta (string hasil fmt_price).

            Returns:
                True bila harga kaki benar, False bila salah atau datanya tidak bisa dibaca."""
            try:
                return abs(float(leg["triggerPrice"]) - float(req)) <= tick
            except (KeyError, TypeError, ValueError):
                return False

        for attempt in range(1, 6):
            if self._position_open(pos["symbol"]) is False:
                self.log.info("%s posisi sudah tutup di exchange — batal "
                              "pasang TP/SL (bukan error).", pos["symbol"])
                return True
            try:
                tp0, sl0 = self.get_tp_sl(pos["symbol"], pos["side"])
            except Exception as e:
                self.log.warning("%s cek TP/SL aktif gagal (%s); anggap "
                                 "keduanya hilang.", pos["symbol"], e)
                tp0, sl0 = None, None
            # Kaki hilang ATAU di harga salah -> pasang (ulang).
            to_place = []
            for kind, leg, req in (("tp", tp0, tp_req), ("sl", sl0, sl_req)):
                if leg is None:
                    to_place.append(kind)
                elif not _harga_benar(leg, req):
                    try:
                        self.client.cancel_algo_order(
                            pos["symbol"], int(leg["algoId"]))
                        self.log.warning(
                            "%s %s di harga salah %s (minta %s) — "
                            "dibatalkan, pasang ulang.",
                            pos["symbol"], kind.upper(),
                            leg["triggerPrice"], req)
                    except Exception as e:
                        self.log.warning(
                            "%s batal %s harga salah gagal (%s) — coba "
                            "lagi.", pos["symbol"], kind.upper(), e)
                    to_place.append(kind)
            if not to_place:
                self.log.info("%s TP/SL sudah aktif (TP %s / SL %s).",
                              pos["symbol"], tp0["triggerPrice"],
                              sl0["triggerPrice"])
                return True
            try:
                for kind in to_place:
                    price = tp_req if kind == "tp" else sl_req
                    self.client.place_tp_sl_leg(pos["symbol"], pos["side"],
                                                kind, price,
                                                **self._kw_hedge())
                time.sleep(1)
                tp, sl = self.get_tp_sl(pos["symbol"], pos["side"])
                if tp and sl and _harga_benar(tp, tp_req) \
                        and _harga_benar(sl, sl_req):
                    self.log.info("%s TP/SL terpasang & aktif (TP %s / SL %s).",
                                  pos["symbol"], tp["triggerPrice"],
                                  sl["triggerPrice"])
                    return True
                self.log.warning("%s TP/SL belum terverifikasi aktif "
                                 "(percobaan %d/5), coba lagi.", pos["symbol"],
                                 attempt)
            except Exception as e:
                # -4509 = order ditolak karena posisi sudah tidak ada:
                # cek ulang, jangan langsung retry buta.
                if "-4509" in str(e) \
                        and self._position_open(pos["symbol"]) is False:
                    self.log.info("%s posisi sudah tutup di exchange "
                                  "(tolak -4509) — batal pasang TP/SL.",
                                  pos["symbol"])
                    return True
                self.log.warning("%s pasang TP/SL gagal (percobaan %d/5): %s",
                                 pos["symbol"], attempt, e)
                time.sleep(2)
        self.log.error("KRITIS: %s TP/SL gagal 5x. Posisi DIBIARKAN TERBUKA, "
                       "coba lagi tick berikutnya. JANGAN tutup posisi.",
                       pos["symbol"])
        return False

    def move_sl_to_breakeven(self, pos, price=None):
        """Geser SL ke harga entry (atau `price` bila diisi — SOP harian:
        entry +0,1% buffer sesudah TP1). BATALKAN SL lama dulu, BARU
        pasang SL baru (v1.5.45, perintah Ayah 30 Nov 2026 12:04
        WIB — kembali ke urutan lama v1.5.38). Algo order tidak bisa
        di-PUT (PUT /fapi/v1/order hanya untuk order biasa), jadi
        breakeven selalu batal+pasang via Algo API. Urutan pasang-dulu
        v1.5.39 ternyata GAGAL TERUS di live dengan -4130: Binance
        menolak SL baru bertipe closePosition selagi SL lama
        (closePosition, arah sama) masih aktif (LAYERUSDT 30 Nov
        2026 00:57-06:07 WIB — BEP gagal tiap tick, SL lama 0,0418
        dipertahankan, posisi akhirnya tutup di SL lama, net +0,14
        padahal ~+0,56 bila BEP 0,0427 berhasil). Dengan urutan
        batal-dulu: bila batal gagal, SL lama tetap aktif dan
        geseran dibatalkan (return False, tidak ada pasang); bila
        batal berhasil tapi pasang gagal, posisi sempat tanpa SL —
        log keras (KRITIS) dan geseran dicoba lagi tick berikut
        (ensure_tp_sl memasang ulang SL yang hilang).
        """
        symbol = pos["symbol"]
        f = self._flt(symbol)
        be_price = round_to_tick(price if price is not None else pos["entry"],
                                 f["tickSize"])
        if self.cfg["read_only"]:
            self.log.info("[BACA-SAJA] %s profit >= $%.2f, SL seharusnya "
                          "digeser ke breakeven %s — tidak dilakukan (baca-saja).",
                          symbol, self.cfg["breakeven_profit_usdt"], be_price)
            return False
        _, sl = self.get_tp_sl(symbol, pos["side"])
        old_id = int(sl["algoId"]) if sl else None
        # 1) Batalkan SL lama DULU — bila gagal, berhenti: SL lama tetap
        # aktif, tidak ada pasang, geseran dicoba lagi tick berikut.
        if old_id is not None:
            try:
                self.client.cancel_algo_order(symbol, old_id)
                self.log.info("%s SL algo lama dibatalkan (algoId %s).",
                              symbol, old_id)
            except Exception as e:
                self.log.warning("%s batal SL lama (algoId %s) gagal (%s) — "
                                 "SL lama dipertahankan, geseran dibatalkan.",
                                 symbol, old_id, e)
                return False
            time.sleep(1)
            # 2) Verifikasi SL lama benar-benar hilang dari algo order
            # aktif — bila masih ada, jangan pasang (Binance menolak
            # SL closePosition kedua dengan -4130).
            try:
                legs = self.client.open_algo_orders(symbol)
            except Exception as e:
                self.log.error("KRITIS: %s verifikasi batal SL lama gagal "
                               "(%s) sesudah batal — SL baru tidak dipasang, "
                               "posisi mungkin TANPA SL, coba lagi tick "
                               "berikut.", symbol, e)
                return False
            if any(str(o.get("algoId")) == str(old_id) for o in legs):
                self.log.warning("%s SL lama (algoId %s) masih aktif sesudah "
                                 "batal — geseran dibatalkan, SL baru tidak "
                                 "dipasang.", symbol, old_id)
                return False
        # 3) Pasang SL baru di harga breakeven. Bila gagal sesudah batal,
        # posisi sempat tanpa SL — log keras, geseran dicoba lagi tick
        # berikut (ensure_tp_sl memasang ulang SL yang hilang).
        try:
            self.client.place_algo_order(
                algoType="CONDITIONAL", symbol=symbol,
                side="BUY" if pos["side"] == "SELL" else "SELL",
                type="STOP_MARKET",
                triggerPrice=fmt_price(be_price, f["tickSize"]),
                closePosition="true", **self._ps_params(pos["side"]))
        except Exception as e:
            self.log.error("KRITIS: %s pasang SL breakeven %s gagal (%s) "
                           "sesudah SL lama dibatalkan — posisi TANPA SL, "
                           "coba lagi tick berikut.", symbol, be_price, e)
            return False
        time.sleep(1)
        # 4) Verifikasi kaki baru aktif di harga breakeven.
        try:
            legs = self.client.open_algo_orders(symbol)
        except Exception as e:
            self.log.error("KRITIS: %s verifikasi SL breakeven gagal (%s) "
                           "sesudah SL lama dibatalkan — posisi mungkin "
                           "TANPA SL, coba lagi tick berikut.", symbol, e)
            return False
        ok = False
        for o in legs:
            try:
                # v1.7.5: di Hedge, kaki sisi seberang bukan bukti
                # SL breakeven posisi ini terpasang.
                ps = str(o.get("positionSide", "BOTH")).upper()
                if self._hedge_mode and ps in ("LONG", "SHORT") \
                        and ps != ("LONG" if pos["side"] == "BUY"
                                   else "SHORT"):
                    continue
                if (o.get("algoStatus") == "NEW"
                        and o.get("orderType") in ("STOP_MARKET", "STOP")
                        and abs(float(o["triggerPrice"]) - be_price)
                        < f["tickSize"] * 2):
                    ok = True
                    break
            except (KeyError, TypeError, ValueError):
                continue
        if not ok:
            self.log.error("KRITIS: %s SL breakeven %s tidak terverifikasi "
                           "aktif sesudah SL lama dibatalkan — posisi "
                           "mungkin TANPA SL, coba lagi tick berikut.",
                           symbol, be_price)
            return False
        self.log.info("%s SL digeser ke breakeven %s (batal dulu, baru pasang).",
                      symbol, be_price)
        return True

    def _qty_posisi_terbaru(self, pos):
        """Membaca ulang qty posisi dari sinkron posisi (v1.7.6).

        Tutup penuh harus memakai positionAmt TERBARU persis,
        bukan qty tercatat saat tick mulai — TP1/parsial bisa
        terisi di antara sinkron tick dan order tutup, dan qty
        basi yang lebih besar di Hedge (tanpa reduceOnly) bisa
        membuka posisi lawan. Pencocokan per simbol + sisi.

        Args:
            pos: Kamus posisi dari get_positions.

        Returns:
            Qty terbaru (float > 0) bila posisi cocok terbaca;
            0.0 bila sinkron berhasil tapi posisi dari sinkron
            (membawa position_side) sudah tidak ada — sudah
            tutup di bursa; None bila tidak bisa dipastikan
            (baca gagal / posisi tanpa position_side) sehingga
            pemanggil memakai qty tercatat."""
        try:
            segar = self.get_positions()
        except Exception as e:
            self.log.warning("%s baca ulang qty sebelum tutup gagal "
                             "(%s); pakai qty tercatat %s.",
                             pos["symbol"], e, pos["qty"])
            return None
        for p in segar:
            if p["symbol"] == pos["symbol"] \
                    and p["side"] == pos["side"]:
                return p["qty"]
        if "position_side" in pos:
            return 0.0
        return None

    def close_position(self, pos, reason):
        """Tutup posisi PENUH di market dengan qty positionAmt
        terbaru persis (v1.7.6: tanpa floor yang menyisakan debu
        — fmt_qty kini desimal-aman, jadi qty kelipatan step
        terkirim utuh; sisa di bawah satu step tidak mungkin
        ada karena positionAmt bursa sendiri kelipatan step).
        Hanya dari aturan (bukan karena TP/SL gagal). Posisi
        yang ternyata sudah tutup di bursa tidak diorder lagi
        (di Hedge order tutup tanpa posisi bisa membuka posisi
        lawan)."""
        if self.cfg["read_only"]:
            self.log.info("[BACA-SAJA] %s seharusnya ditutup (%s) — tidak "
                          "dilakukan (baca-saja).", pos["symbol"], reason)
            return False
        qty_terbaru = self._qty_posisi_terbaru(pos)
        if qty_terbaru == 0.0:
            self.log.info("%s sudah tidak ada di bursa saat mau "
                          "ditutup (%s) — tidak ada order tutup "
                          "dikirim.", pos["symbol"], reason)
            return True
        qty_pos = qty_terbaru if qty_terbaru is not None else pos["qty"]
        f = self._flt(pos["symbol"])
        qty = fmt_qty(qty_pos, f["stepSize"])
        try:
            r = self.client.close_market(pos["symbol"], pos["side"], qty,
                                         **self._kw_hedge())
            self.log.info("%s ditutup market qty %s (%s), orderId %s.",
                          pos["symbol"], qty, reason, r.get("orderId"))
            return True
        except Exception as e:
            self.log.error("%s tutup market gagal (%s): %s",
                           pos["symbol"], reason, e)
            return False

    # -- TP1 titik tengah entry-TP2 + tutup manual parsial (v1.5.48) -------
    def _tp1_for(self, symbol, side, entry, qty, tp2_price):
        """Hitung harga + qty TP1 dari titik tengah (v1.5.48, perintah
        Ayah 30 Nov 2026 15:23 WIB): TP penuh (TP2) dibuat dulu,
        TP1 = (entry + TP2) / 2, dibulatkan ke tickSize; qty =
        tp1_partial_pct (40% posisi, kedua mode, v1.5.56),
        di-floor ke stepSize,
        diformat fmt_qty saat dikirim. TP2 diambil dari harga TP2
        yang AKTUAL (state tp_price / setup tp / tp2_price) — bukan
        dihitung ulang dari rumus lain. Kembalikan (harga, qty)
        atau (None, 0) bila tidak valid (fail-closed: qty <= 0,
        TP2 kosong / tidak di sisi benar entry, atau harga hasil
        pembulatan tick tidak lagi di antara entry dan TP2)."""
        f = self._flt(symbol)
        if qty <= 0 or tp2_price is None:
            return None, 0.0
        if side == "BUY":
            if not tp2_price > entry:
                return None, 0.0
            price = round_to_tick(entry + (tp2_price - entry) / 2,
                                  f["tickSize"])
            if not entry < price < tp2_price:
                return None, 0.0
        else:
            if not tp2_price < entry:
                return None, 0.0
            price = round_to_tick(entry - (entry - tp2_price) / 2,
                                  f["tickSize"])
            if not entry > price > tp2_price:
                return None, 0.0
        tp1_qty = floor_to_step(qty * self.cfg["tp1_partial_pct"],
                                f["stepSize"])
        if tp1_qty <= 0:
            return None, 0.0
        return price, tp1_qty

    def _adalah_tp1_limit(self, o, side=None):
        """Memeriksa apakah satu order terbuka adalah limit TP1 (v1.7.5).

        One-way: LIMIT reduceOnly seperti dulu. Hedge: LIMIT sisi
        berlawanan posisi dengan positionSide cocok (LONG untuk
        posisi BUY, SHORT untuk SELL) — reduceOnly tidak ada di
        Hedge, dan limit entry harian tidak ikut terbaca karena
        sisinya searah posisi. Tanpa side di Hedge, LIMIT
        ber-positionSide LONG/SHORT mana pun dianggap TP1.

        Args:
            o: Kamus order terbuka dari openOrders.
            side: Sisi posisi ("BUY"/"SELL") bila diketahui.

        Returns:
            True bila order itu limit TP1 posisi ini."""
        if o.get("type") != "LIMIT":
            return False
        if not self._hedge_mode:
            return o.get("reduceOnly") in ("true", True)
        ps = str(o.get("positionSide", "BOTH")).upper()
        if side in ("BUY", "SELL"):
            return (ps == ("LONG" if side == "BUY" else "SHORT")
                    and o.get("side")
                    == ("SELL" if side == "BUY" else "BUY"))
        return ps in ("LONG", "SHORT")

    def _tp1_limit_open(self, symbol, tp1_price, side=None):
        """Apakah limit TP1 (LIMIT di harga tp1_price) masih aktif?
        Fail-open True bila cek gagal — jangan spam pasang ulang.
        Di Hedge limit TP1 dikenali lewat positionSide (v1.7.5),
        bukan reduceOnly."""
        f = self._flt(symbol)
        try:
            return any(self._adalah_tp1_limit(o, side)
                       and abs(float(o.get("price", 0)) - tp1_price)
                       <= f["tickSize"] * 2
                       for o in self.client.open_orders(symbol))
        except Exception as e:
            self.log.warning("%s cek TP1 gagal (%s).", symbol, e)
            return True

    def _place_tp1_limit(self, symbol, side, tp1_price, tp1_qty):
        """Pasang limit TP1 reduce-only (qty fmt_qty, harga fmt_price).
        Kembalikan True bila terpasang; gagal = False, dicoba lagi
        tick berikut (jangan tutup posisi karena TP1 gagal).

        v1.5.32 (insiden USELESS 26 Nov 2026): batalkan DULU semua
        limit TP1 yang masih aktif sebelum pasang yang baru
        (cancel-first) — jangan biarkan limit TP1 harga salah (mis.
        TP1 mode normal dari race manage sebelum fill) atau duplikat
        pasang-ulang hidup berdampingan dengan yang benar.
        Hedge (v1.7.5): sisi berlawanan + positionSide posisi,
        TANPA reduceOnly; One-way reduceOnly seperti dulu."""
        if self.cfg["read_only"] or not tp1_price or tp1_qty <= 0:
            return False
        f = self._flt(symbol)
        self._cancel_tp1_limit(symbol, side)
        params = dict(
            symbol=symbol,
            side="BUY" if side == "SELL" else "SELL",
            type="LIMIT",
            quantity=fmt_qty(tp1_qty, f["stepSize"]),
            price=fmt_price(tp1_price, f["tickSize"]),
            timeInForce="GTC")
        if self._hedge_mode:
            params.update(self._ps_params(side))
        else:
            params["reduceOnly"] = "true"
        try:
            self.client.place_order(**params)
            self.log.info("%s TP1 limit %s qty %s terpasang (%.0f%% posisi).",
                          symbol, fmt_price(tp1_price, f["tickSize"]),
                          tp1_qty, self.cfg["tp1_partial_pct"] * 100)
            return True
        except Exception as e:
            self.log.warning("%s pasang TP1 gagal (%s) — dicoba lagi tick "
                             "berikut.", symbol, e)
            return False

    def _cancel_tp1_limit(self, symbol, side=None):
        """Batalkan limit TP1 yang masih aktif (v1.7.5: di Hedge
        dikenali lewat positionSide, di One-way reduceOnly).
        Dipanggil sesudah tutup manual parsial: tutup manual 60%
        menyisakan 40% posisi — sama besar dengan TP1 (40% qty awal,
        v1.5.56) — jadi jangan biarkan order-nya hidup, kalau tidak
        limit itu menutup seluruh sisa di harga TP1; sisanya jalan ke
        TP2/SL yang sudah aktif. Dipanggil juga sebelum pasang TP1
        baru (v1.5.32, cancel-first)."""
        try:
            orders = self.client.open_orders(symbol)
        except Exception as e:
            self.log.warning("%s cek order TP1 gagal (%s).", symbol, e)
            return
        for o in orders:
            if self._adalah_tp1_limit(o, side):
                try:
                    self.client.cancel_order(symbol, o["orderId"])
                    self.log.info("%s limit TP1 lama dibatalkan "
                                  "(orderId %s).", symbol, o["orderId"])
                except Exception as e:
                    self.log.warning("%s batal limit TP1 gagal (%s).",
                                     symbol, e)

    def close_position_partial(self, pos, reason):
        """Tutup SEBAGIAN posisi di market (v1.5.29, perintah Ayah
        25 Nov 2026 12:24 WIB): tutup manual hanya manual_close_pct
        (60%) dari qty saat ini, sisakan 40% dengan TP2 + SL yang
        sudah aktif. Sesudah tutup parsial, limit TP1 dibatalkan
        (ukurannya 60% qty awal > sisa 40%). Jeda re-entry / jeda
        tutup 30 mnt TIDAK dimulai di sini — keduanya hanya dicatat
        reconcile_closed saat posisi TUTUP PENUH (hilang dari
        positionRisk). Kembalikan True bila order tutup terkirim
        (posisi masih terbuka dengan sisa qty — pemanggil jangan
        memproses lagi tick ini); False bila gagal (coba lagi tick
        berikut)."""
        if self.cfg["read_only"]:
            self.log.info("[BACA-SAJA] %s seharusnya ditutup sebagian "
                          "(%s) — tidak dilakukan (baca-saja).",
                          pos["symbol"], reason)
            return False
        f = self._flt(pos["symbol"])
        qty = floor_to_step(pos["qty"] * self.cfg["manual_close_pct"],
                            f["stepSize"])
        if qty <= 0:
            self.log.warning("%s tutup parsial gagal: qty hasil %.0f%% = 0.",
                             pos["symbol"],
                             self.cfg["manual_close_pct"] * 100)
            return False
        if qty >= pos["qty"]:
            # Qty terlalu kecil untuk parsial (mis. sisa 1 lot) —
            # tutup penuh saja.
            return self.close_position(pos, reason)
        try:
            r = self.client.close_market(pos["symbol"], pos["side"],
                                         fmt_qty(qty, f["stepSize"]),
                                         **self._kw_hedge())
            self.log.info("%s ditutup market SEBAGIAN %.0f%% qty %s (%s), "
                          "orderId %s — sisa %.0f%% jalan ke TP2/SL.",
                          pos["symbol"],
                          self.cfg["manual_close_pct"] * 100, qty, reason,
                          r.get("orderId"),
                          (1 - self.cfg["manual_close_pct"]) * 100)
        except Exception as e:
            self.log.error("%s tutup market sebagian gagal (%s): %s",
                           pos["symbol"], reason, e)
            return False
        self._cancel_tp1_limit(pos["symbol"], pos["side"])
        return True

    def _klasifikasi_debu(self, pos, st, milik_monitor):
        """Mengklasifikasi posisi sisa debu (v1.7.6).

        Debu = sisa sangat kecil sesudah tutup yang seharusnya
        penuh (kejadian LITUSDT 13 Des 2026: sisa 0,1 dari qty
        buka 23,9, floating -0,00, memakan slot). Dua kelas:
        "milik" — terbukti sisa posisi monitor sendiri (state
        sebelum tick ini mencatat qty_open sisi yang sama dan
        qty kini <= 5% qty_open, serta notional di bawah
        minNotional atau qty <= 2 stepSize) sehingga aman
        dibersihkan; "asing" — tidak terbukti milik monitor
        (mis. state hilang sesudah redeploy) tapi notional di
        bawah minNotional dan |floating| <= $0,01, jadi tidak
        disentuh sama sekali, hanya diabaikan dari slot.
        Posisi normal (notional wajar / qty masih besar)
        bukan debu.

        Args:
            pos: Kamus posisi dari get_positions.
            st: State posisi simbol ini (boleh kamus kosong).
            milik_monitor: True bila state sebelum tick ini
                mencatat qty_open untuk simbol+sisi ini.

        Returns:
            "milik", "asing", atau None bila bukan debu."""
        f = self._flt(pos["symbol"])
        min_notional = f["minNotional"] if f["minNotional"] > 0 else 5.0
        notional = pos["qty"] * pos["mark"]
        if milik_monitor:
            qty_open = (st or {}).get("qty_open") or 0
            if qty_open > 0 and pos["qty"] <= 0.05 * qty_open and (
                    notional < min_notional
                    or pos["qty"] <= 2 * f["stepSize"]):
                return "milik"
            return None
        if notional < min_notional and abs(pos["pnl"]) <= 0.01:
            return "asing"
        return None

    def _tangani_debu(self, positions, milik_map):
        """Menangani sisa debu posisi tick ini (v1.7.6).

        Debu milik monitor dibersihkan sekali lewat tutup
        market qty persis; bila bursa menolak (mis. di bawah
        minimum) atau debu tidak terbukti milik monitor,
        posisi itu diabaikan dari pengelolaan + hitungan slot
        dengan log jelas (sekali per simbol) — simbolnya tetap
        terlarang untuk entry baru selama debu ada supaya
        posisi baru tidak tercampur. Posisi asing tidak pernah
        diorder.

        Args:
            positions: Daftar posisi dari get_positions.
            milik_map: {symbol: bool} bukti kepemilikan dari
                state sebelum tick ini.

        Returns:
            Himpunan simbol debu yang dilewati manage + slot."""
        lewati = set()
        for pos in positions:
            symbol = pos["symbol"]
            st = self.state["positions"].get(symbol, {})
            kelas = self._klasifikasi_debu(
                pos, st, milik_map.get(symbol, False))
            if kelas is None:
                continue
            lewati.add(symbol)
            if kelas == "milik" and not self.cfg["read_only"] \
                    and not st.get("debu_bersih_dicoba"):
                st["debu_bersih_dicoba"] = True
                self.log.warning(
                    "%s sisa debu qty %s (qty buka %s, floating "
                    "$%.2f) — dibersihkan tutup market.",
                    symbol, pos["qty"], st.get("qty_open"),
                    pos["pnl"])
                if self.close_position(
                        pos, "pembersihan debu sisa tutup"):
                    continue
                self.log.warning(
                    "%s debu gagal dibersihkan — diabaikan dari "
                    "slot, simbol tetap terlarang entry baru "
                    "selama debu ada.", symbol)
                continue
            if not st.get("debu_diabaikan_dicatat"):
                st["debu_diabaikan_dicatat"] = True
                self.log.warning(
                    "%s sisa debu qty %s notional $%.2f floating "
                    "$%.2f (%s) — diabaikan dari pengelolaan + "
                    "hitungan slot, simbol tetap terlarang entry "
                    "baru selama debu ada.",
                    symbol, pos["qty"], pos["qty"] * pos["mark"],
                    pos["pnl"],
                    "sisa monitor, pembersihan sudah dicoba"
                    if kelas == "milik"
                    else "tidak terbukti milik monitor, tidak "
                         "disentuh")
        return lewati

    def _ensure_tp1_normal(self, pos, st):
        """TP1 mode normal (v1.5.48, perintah Ayah 30 Nov 2026
        15:23 WIB): struktur 2 TP mirror harian — TP1 = titik
        tengah entry dan TP2 yang AKTUAL (st tp_price, diisi
        manage_position dari kaki TP exchange / state / default
        2,5%), tutup 40% (v1.5.56), lalu SL ke breakeven; TP2 = TP 2,5%
        yang sudah ada. Hitung sekali untuk posisi warisan
        (re-sync pasca-redeploy, state tanpa tp1_price), pasang
        ulang tiap tick bila limit hilang, dan geser SL ke
        breakeven sesudah TP1 kena (qty < 90% qty_open).
        Fail-closed: TP2 tidak valid -> TP1 TIDAK dipasang
        (log warning, dicoba lagi tick berikut) — jangan pasang
        TP1 harga asal."""
        if st.get("harian"):
            return
        if not st.get("tp1_price"):
            tp2 = st.get("tp_price") or self._tp_price(pos)
            price, qty = self._tp1_for(
                pos["symbol"], pos["side"], pos["entry"], pos["qty"],
                tp2)
            if price is None or qty <= 0:
                self.log.warning(
                    "%s TP1 tidak dipasang: TP2 tidak valid (%s) — "
                    "dicoba lagi tick berikut.",
                    pos["symbol"], tp2)
                return
            st["tp1_price"] = price
            st["tp1_qty"] = qty
            st.setdefault("qty_open", pos["qty"])
        qty_open = st.get("qty_open") or pos["qty"]
        if pos["qty"] >= 0.9 * qty_open and not self.cfg["read_only"]:
            if not self._tp1_limit_open(pos["symbol"], st["tp1_price"], pos["side"]):
                self._place_tp1_limit(pos["symbol"], pos["side"],
                                      st["tp1_price"], st["tp1_qty"])
        if qty_open and pos["qty"] < 0.9 * qty_open \
                and not st.get("breakeven_done"):
            # SL breakeven HANYA bila entry di sisi aman dari mark
            # (penjelasan lengkap di _manage_harian): sesudah tutup
            # manual parsial pada posisi yang sedang rugi, SL di entry
            # akan langsung kena dan sisa 40% tertutup saat itu juga.
            mark = pos.get("mark")
            safe = mark is not None and (
                (pos["side"] == "BUY" and pos["entry"] < mark) or
                (pos["side"] == "SELL" and pos["entry"] > mark))
            if safe and self.move_sl_to_breakeven(pos):
                st["breakeven_done"] = True
                st["sl_price"] = pos["entry"]
                self.log.info("%s TP1 kena (qty %.0f%%) — SL digeser ke "
                              "breakeven (%s).", pos["symbol"],
                              pos["qty"] / qty_open * 100, pos["entry"])


    def _manual_close_harian(self, pos, reason):
        """Tutup manual harian (v1.5.35, perintah Ayah 28 Nov 2026
        12:44 WIB; v1.5.34 memakai ambang -$0,50): bila posisi
        sedang RUGI saat pemicu manual terpicu — floating PnL
        (pos["pnl"], sumber SAMA seperti safety net:
        unrealisedProfit dari positionRisk) <=
        -harian_manual_close_full_loss_usdt (default $0,00, jadi
        rugi berapa pun) — tutup PENUH: posisi saat ini ditutup
        seluruhnya (kunci rugi kecil, korbankan peluang TP2 sisa
        40%); bila posisi sedang PROFIT, tutup 60% parsial seperti
        v1.5.29, sisa 40% jalan ke TP2 dengan SL digeser ke
        breakeven.
        Tutup penuh membatalkan limit TP1 yang masih aktif (seperti
        parsial) dan dicatat reconcile_closed sebagai satu tutup
        penuh biasa (jeda re-entry + jeda tutup 30 mnt dimulai).
        Kembalikan True bila order tutup terkirim."""
        pnl = pos.get("pnl")
        if pnl is not None and pnl <= -self.cfg[
                "harian_manual_close_full_loss_usdt"]:
            self.log.info("%s manual close PENUH: %s (rugi $%.2f).",
                          pos["symbol"], reason, pnl)
            if not self.close_position(
                    pos, reason + " (tutup penuh, posisi rugi)"):
                return False
            self._cancel_tp1_limit(pos["symbol"], pos["side"])
            return True
        return self.close_position_partial(pos, reason)

    def _manage_tiktok(self, pos, st, age_min):
        """Aturan exit mode tiktok (v1.6.0) untuk satu posisi.
        TP1/TP2 + BEP + safety net + tutup balik arah (v1.6.1,
        perintah Ayah 10 Des 2026 09:22 WIB; v1.6.2 perintah Ayah
        10 Des 2026 19:59 WIB tambah pemicu persen): bila floating
        PnL pernah mencapai puncak >= $0,30 lalu menyusut >= $0,30
        dari puncak itu ATAU menyusut >= 30% dari puncak itu, tutup
        PENUH via market — profit yang berkurang jangan dibiarkan
        berbalik jadi rugi. TIDAK ada tutup manual,
        potong setengah risiko, time exit, TP fleksibel, penjaga
        rugi normal, atau tutup akhir hari (rancangan mode tiktok
        §6; posisi boleh lintas hari). Kembalikan True bila posisi
        ditutup monitor."""
        symbol = pos["symbol"]
        f = self._flt(symbol)
        # Puncak floating PnL (v1.6.1): dilacak naik saja di
        # st["peak_float_usdt"], diperbarui tiap tick manage.
        # Posisi warisan sesudah redeploy (state tanpa kunci ini)
        # mulai dari max(0, floating saat pertama terlihat) —
        # rugi yang sudah berjalan sebelum redeploy tidak dihitung
        # sebagai puncak. Kunci terpisah dari st["peak"] (dipakai
        # TP fleksibel normal, ambang 50% + tutup parsial).
        peak = st.get("peak_float_usdt")
        if peak is None:
            peak = max(0.0, pos["pnl"])
            st["peak_float_usdt"] = peak
        elif pos["pnl"] > peak:
            peak = pos["pnl"]
            st["peak_float_usdt"] = peak
        # TP1 hilang (gagal pasang saat fill) tapi posisi masih utuh:
        # pasang ulang 1x per tick (pola yang sama seperti harian).
        qty_open = st.get("qty_open")
        if (st.get("tp1_price") and st.get("tp1_qty", 0) > 0
                and qty_open and pos["qty"] >= 0.9 * qty_open
                and not self.cfg["read_only"]
                and not self._tp1_limit_open(symbol, st["tp1_price"], pos["side"])):
            self._place_tp1_limit(symbol, pos["side"], st["tp1_price"],
                                  st["tp1_qty"])
        # BEP: sesudah TP1 kena (qty tinggal 60%), geser SL ke entry
        # +0,1% buffer — aturan safe-side yang sama seperti harian
        # (v1.5.29): hanya bila harga breakeven di sisi aman dari
        # mark saat ini, supaya SL baru tidak langsung kena pada
        # posisi yang sedang rugi.
        if (qty_open and pos["qty"] < 0.9 * qty_open
                and not st.get("breakeven_done")):
            buf = 1.001 if pos["side"] == "BUY" else 0.999
            be_price = pos["entry"] * buf
            mark = pos.get("mark")
            safe = mark is not None and (
                (pos["side"] == "BUY" and be_price < mark) or
                (pos["side"] == "SELL" and be_price > mark))
            if safe and self.move_sl_to_breakeven(pos, price=be_price):
                st["breakeven_done"] = True
                st["sl_price"] = be_price
                self.log.info("%s TP1 kena (qty %.0f%%) — SL digeser ke "
                              "entry +0,1%% (%s).", symbol,
                              pos["qty"] / qty_open * 100, be_price)
        # Tutup balik arah (v1.6.1, perintah Ayah 10 Des 2026
        # 09:22 WIB — "jika open posisi sudah mulai berbalik arah
        # menuju minus atau profit mulai berkurang, close posisi";
        # v1.6.2, perintah Ayah 10 Des 2026 19:59 WIB — tambah
        # pemicu persen): puncak pernah >= ambang minimal DAN
        # floating kini sudah susut >= ambang giveback absolut
        # ($0,30) ATAU >= ambang giveback persen (30% dari puncak)
        # -> tutup PENUH via market, berlaku juga untuk sisa posisi
        # sesudah TP1 (qty 60%). Pemicu persen lebih dulu kena bila
        # puncak < $1,00 (30% dari puncak < $0,30), pemicu absolut
        # lebih dulu kena bila puncak > $1,00. Posisi yang belum
        # pernah untung sampai ambang minimal tidak ditutup aturan
        # ini — kerugiannya tetap ditangani SL / safety net. Tutup
        # penuh membatalkan limit TP1 yang masih aktif (pola yang
        # sama seperti _manual_close_harian). Dicatat
        # reconcile_closed sebagai tutup manual biasa: harga keluar
        # bukan harga SL, jadi rangkaian SL circuit breaker
        # ter-reset (bukan tutup SL). Log menyebut pemicu mana yang
        # kena ("susut $X" vs "susut Y%").
        peak_min = self.cfg["tiktok_reversal_peak_min_usdt"]
        giveback = self.cfg["tiktok_reversal_giveback_usdt"]
        giveback_pct = self.cfg["tiktok_reversal_giveback_pct"]
        by_abs = pos["pnl"] <= peak - giveback
        by_pct = pos["pnl"] <= peak * (1 - giveback_pct / 100.0)
        if peak >= peak_min and (by_abs or by_pct):
            if by_abs:
                pemicu = ("susut $%.2f >= $%.2f"
                          % (peak - pos["pnl"], giveback))
            else:
                pemicu = ("susut %.0f%% >= %.0f%%"
                          % ((peak - pos["pnl"]) / peak * 100.0,
                             giveback_pct))
            self.log.info(
                "%s balik arah: puncak $%+.2f, kini $%+.2f (%s) — "
                "tutup penuh.", symbol, peak, pos["pnl"], pemicu)
            if self.close_position(
                    pos, "balik arah (puncak $%+.2f, kini $%+.2f)"
                    % (peak, pos["pnl"])):
                self._cancel_tp1_limit(symbol, pos["side"])
                return True
            return False
        # Safety net tiktok: 1,2x risiko (seperti harian).
        risk = st.get("risk_usdt") or self.cfg["sl_max_usdt"]
        if pos["pnl"] <= -risk * 1.2:
            self.log.warning("%s minus $%.2f melewati pengaman tiktok "
                             "$%.2f — tutup manual.", symbol, pos["pnl"],
                             risk * 1.2)
            return self.close_position(pos, "minus lewat pengaman tiktok")
        return False

    def _manage_harian(self, pos, st, age_min):
        """Aturan exit mode harian (SOP bagian 5-6) untuk satu posisi.
        Kembalikan True bila posisi ditutup monitor."""
        symbol = pos["symbol"]
        f = self._flt(symbol)
        # TP1 hilang (gagal pasang saat fill) tapi posisi masih utuh:
        # pasang ulang 1x per tick (helper v1.5.29, dipakai juga mode
        # normal).
        qty_open = st.get("qty_open")
        if (st.get("tp1_price") and st.get("tp1_qty", 0) > 0
                and qty_open and pos["qty"] >= 0.9 * qty_open
                and not self.cfg["read_only"]
                and not self._tp1_limit_open(symbol, st["tp1_price"], pos["side"])):
            self._place_tp1_limit(symbol, pos["side"], st["tp1_price"],
                                  st["tp1_qty"])
        # BEP SOP bagian 5: sesudah TP1 kena (qty tinggal 60%),
        # geser SL ke entry +0,1% buffer — posisi jadi risk-free.
        # v1.5.29: SL breakeven HANYA bila harganya di sisi aman dari
        # mark saat ini. Sesudah tutup manual parsial pada posisi yang
        # sedang rugi (mark di sisi salah dari entry), SL di entry akan
        # langsung kena karena trigger-nya sudah terpenuhi — sisa 40%
        # tertutup saat itu juga dan aturan 60% jadi sia-sia. Bila mark
        # belum kembali ke sisi benar, biarkan SL lama (posisi tetap
        # terlindungi) dan coba lagi tick berikut.
        if (qty_open and pos["qty"] < 0.9 * qty_open
                and not st.get("breakeven_done")):
            buf = 1.001 if pos["side"] == "BUY" else 0.999
            be_price = pos["entry"] * buf
            mark = pos.get("mark")
            safe = mark is not None and (
                (pos["side"] == "BUY" and be_price < mark) or
                (pos["side"] == "SELL" and be_price > mark))
            if safe and self.move_sl_to_breakeven(pos, price=be_price):
                st["breakeven_done"] = True
                st["sl_price"] = be_price
                self.log.info("%s TP1 kena (qty %.0f%%) — SL digeser ke "
                              "entry +0,1%% (%s).", symbol,
                              pos["qty"] / qty_open * 100, be_price)
        # Safety net harian: 1,2x risiko (SL ATR sendiri ~$1,00-1,30,
        # jadi net -$0,80 lama akan memotong sebelum SL kena).
        risk = st.get("risk_usdt") or self.cfg["sl_max_usdt"]
        if pos["pnl"] <= -risk * 1.2:
            self.log.warning("%s minus $%.2f melewati pengaman harian "
                             "$%.2f — tutup manual.", symbol, pos["pnl"],
                             risk * 1.2)
            return self.close_position(pos, "minus lewat pengaman harian")
        # Potong setengah risiko (v1.5.51, perintah Ayah 1 Des 2026
        # 11:06 WIB — kasus INXUSDT 1 Des 2026: rugi merayap -0,01 ->
        # -0,62 dalam 14 menit lalu kena SL -1,27, TANPA satu pun
        # sinyal tutup manual; pemicu manual berbasis KEJADIAN, bukan
        # besar rugi): bila floating PnL sudah <= -0,5x risiko
        # (kunci harian_potongan_risiko_pct), tutup PENUH lewat
        # _manual_close_harian (posisi sedang rugi -> selalu penuh,
        # alasan "potong setengah risiko" tercatat di baris
        # "ditutup market (...)"). Syarat sama seperti tutup manual:
        # umur >= 3 mnt + qty masih >= 90% qty_open (sebelum TP1).
        # Keluar jauh di atas harga SL, jadi BUKAN tutup SL untuk
        # circuit breaker (rangkaian SL ter-reset seperti tutup
        # manual lain); jeda re-entry + jeda tutup 30 mnt berlaku
        # lewat reconcile_closed. Dicek sebelum pemicu manual yang
        # butuh klines — tidak ada fetch sia-sia bila sudah kepotong.
        if age_min >= 3 and qty_open and pos["qty"] >= 0.9 * qty_open:
            if pos["pnl"] <= -risk * self.cfg[
                    "harian_potongan_risiko_pct"]:
                self.log.info("%s potong setengah risiko: floating "
                              "$%.2f <= -%.0f%% risiko ($%.2f) — tutup "
                              "penuh.", symbol, pos["pnl"],
                              self.cfg["harian_potongan_risiko_pct"] * 100,
                              risk * self.cfg["harian_potongan_risiko_pct"])
                return self._manual_close_harian(
                    pos, "potong setengah risiko")
        # Manual close SOP bagian 6 — pemicu teknikal, tanpa menunggu
        # SL/TP2. Umur < 3 mnt dilewati (entry baru di dekat VWAP/EMA
        # rawan whipsaw). v1.5.29 (perintah Ayah 25 Nov 2026 12:24 WIB):
        # tutup manual hanya 60% (close_position_partial) — sisakan
        # 40% dengan TP2 + SL yang sudah aktif. v1.5.34 (perintah Ayah
        # 27 Nov 2026 23:10 WIB): bila posisi SUDAH rugi dalam saat
        # pemicu terpicu (floating PnL <= -$0,50), tutup PENUH lewat
        # _manual_close_harian — mengunci rugi kecil. Guard qty >= 90%
        # qty_open: jangan picu lagi tutup manual pada sisa 40%
        # (sudah parsial sekali). Safety net (di atas) dan tutup akhir
        # hari (di bawah) TETAP tutup penuh.
        if age_min >= 3 and qty_open and pos["qty"] >= 0.9 * qty_open:
            try:
                k5m = self.client.klines(symbol, "5m", limit=60)
                k1m = self.client.klines(symbol, "1m", limit=12)
            except Exception as e:
                self.log.warning("%s klines manual close gagal (%s).",
                                 symbol, e)
                k5m = k1m = None
            if k5m:
                # (3) Tembus VWAP: candle 5m terakhir TUTUP kembali ke
                # sisi berlawanan dari VWAP-24j — HANYA bila harga
                # PERNAH di sisi benar VWAP sejak entry (v1.5.17).
                # Dulu: long yang masuk di bawah VWAP langsung
                # ditutup candle 5m pertama (KERNEL 22 Nov 2026,
                # -0,81 dalam 4 menit) walau tidak pernah cross.
                # Tanda "pernah benar" disimpan di st["vwap_ok"]:
                # candle 5m tutup di sisi benar, atau harga entry
                # sendiri sudah di sisi benar.
                vwap24 = self._vwap_24h(symbol)
                last5 = last_closed(k5m)
                if last5 is not None and vwap24 is not None:
                    c5 = float(last5[4])
                    good = (pos["side"] == "BUY" and c5 > vwap24) or \
                           (pos["side"] == "SELL" and c5 < vwap24)
                    if good:
                        st["vwap_ok"] = True
                    else:
                        # Pernah benar? Dari candle sebelumnya (flag)
                        # atau dari harga entry sendiri.
                        was_good = st.get("vwap_ok")
                        if not was_good:
                            e = st.get("entry_price", pos.get("entry"))
                            if e is not None:
                                was_good = (pos["side"] == "BUY"
                                            and e > vwap24) or \
                                           (pos["side"] == "SELL"
                                            and e < vwap24)
                        if was_good:
                            self.log.info("%s manual close: tembus VWAP "
                                          "(5m tutup %s vs VWAP %s).",
                                          symbol, c5, vwap24)
                            return self._manual_close_harian(
                                pos, "tembus VWAP")
                # (1) Divergensi MACD: histogram 5m bergerak 3 candle
                # berurutan melawan posisi (proxy divergensi).
                m5 = macd(closes(k5m[:-1]))
                if m5 is not None:
                    _, _, hist = m5
                    if len(hist) >= 3:
                        if (pos["side"] == "BUY"
                                and hist[-1] < hist[-2] < hist[-3]):
                            self.log.info("%s manual close: divergensi MACD "
                                          "(histogram turun 3 candle).",
                                          symbol)
                            return self._manual_close_harian(
                                pos, "divergensi MACD")
                        if (pos["side"] == "SELL"
                                and hist[-1] > hist[-2] > hist[-3]):
                            self.log.info("%s manual close: divergensi MACD "
                                          "(histogram naik 3 candle).",
                                          symbol)
                            return self._manual_close_harian(
                                pos, "divergensi MACD")
            if k1m:
                # (2) Rejection wick volume tinggi: candle 1m berlawanan
                # dengan sumbu panjang + volume > 3x rata-rata 5 candle.
                last1 = last_closed(k1m)
                if last1 is not None and len(k1m) >= 8:
                    against = (pos["side"] == "BUY" and candle_is_red(last1)) \
                        or (pos["side"] == "SELL"
                            and candle_is_green(last1))
                    if against:
                        o, h, l, c = (float(last1[i]) for i in (1, 2, 3, 4))
                        rng = h - l
                        wick = (h - max(o, c) if pos["side"] == "BUY"
                                else min(o, c) - l)
                        vols = [float(k[5]) for k in k1m[-7:-2]]
                        vavg = sum(vols) / len(vols) if vols else 0.0
                        if (rng > 0 and wick >= 0.4 * rng and vavg
                                and float(last1[5]) > 3.0 * vavg):
                            self.log.info(
                                "%s manual close: rejection wick volume "
                                "tinggi (vol %.1fx).", symbol,
                                float(last1[5]) / vavg)
                            return self._manual_close_harian(
                                pos, "rejection wick volume tinggi")
            # (4) Anomali BTC: BTC 15m bergerak impulsif > 0,5% melawan
            # posisi altcoin.
            if symbol != "BTCUSDT":
                btc = self._btc_15m_change()
                if btc is not None:
                    if (pos["side"] == "BUY"
                            and btc < -self.cfg["harian_btc_dump_pct"]) or \
                       (pos["side"] == "SELL"
                            and btc > self.cfg["harian_btc_dump_pct"]):
                        self.log.info("%s manual close: anomali BTC 15m "
                                      "%+.2f%%.", symbol, btc * 100)
                        return self._manual_close_harian(pos, "anomali BTC")
        # Day trading: tutup bila sudah ganti hari UTC.
        try:
            entry_dt = datetime.fromisoformat(st["entry_time"])
            if entry_dt.astimezone(timezone.utc).date() != \
                    datetime.now(timezone.utc).date():
                self.log.info("%s tutup akhir hari (SOP harian): ganti "
                              "hari UTC.", symbol)
                return self.close_position(pos, "tutup akhir hari")
        except ValueError:
            pass
        return False

    # -- manajemen satu posisi ----------------------------------------------
    def manage_position(self, pos):
        """Terapkan aturan ke satu posisi terbuka. Kembalikan True bila posisi
        ditutup oleh monitor (agar tidak diproses lagi tick ini)."""
        symbol = pos["symbol"]
        if symbol in self.state.get("pending_entries", {}):
            # v1.5.32 (race TP/SL, insiden USELESS 26 Nov 2026): limit
            # harian baru terisi tapi _check_pending_entries belum jalan
            # tick ini — state belum punya flag harian / tp_price, jadi
            # manage akan menganggapnya posisi normal (TP/SL persen
            # 2,5%/2% + TP1 titik tengah). Lewati satu tick; fill handler yang
            # memasang TP2/SL + TP1 yang benar.
            self.log.info("%s limit baru terisi, masih pending entry — "
                          "lewati manage tick ini.", symbol)
            return False
        st = self.state["positions"].setdefault(symbol, {
            "entry_time": now_wib().isoformat(),
            "peak": pos["pnl"],
            "breakeven_done": False,
        })
        # Peak profit untuk TP fleksibel (profit menyusut >50% dari puncak).
        if pos["pnl"] > st.get("peak", pos["pnl"]):
            st["peak"] = pos["pnl"]
        entry_dt = datetime.fromisoformat(st["entry_time"])
        age_min = (now_wib() - entry_dt).total_seconds() / 60.0

        tp, sl = self.get_tp_sl(symbol, pos["side"])
        if not tp or not sl:
            # Level TP/SL dari state, atau hitung dari entry bila belum ada.
            tp_p = st.get("tp_price") or self._tp_price(pos)
            sl_p = st.get("sl_price") or self._sl_price(pos)
            self.log.warning("%s TP/SL TIDAK LENGKAP (TP=%s SL=%s). Pasang ulang.",
                             symbol, bool(tp), bool(sl))
            self.ensure_tp_sl(pos, tp_p, sl_p)
            st["tp_price"], st["sl_price"] = tp_p, sl_p
            # v1.4.1: kalau posisi ternyata sudah tutup di exchange saat
            # pasang ulang (insiden MAGMA), jangan lanjut pakai data basi.
            if self._position_open(symbol) is False:
                return False
        else:
            # v1.5.32: posisi harian/tiktok — kaki yang ada harus di
            # harga yang benar (TP2/SL dari setup, tersimpan di state
            # saat fill). Bila salah (sisa race lama / proses lama
            # saat overlap deploy), JANGAN timpa state dengan harga
            # salah — panggil ensure_tp_sl dengan harga benar
            # (membatalkan + memasang ulang kaki yang salah), lalu
            # baca ulang.
            if (st.get("harian") or st.get("tiktok")) \
                    and st.get("tp_price") and st.get("sl_price"):
                try:
                    tick = self._flt(symbol)["tickSize"]
                    tp_ok = abs(float(tp["triggerPrice"])
                                - float(st["tp_price"])) <= tick
                    sl_ok = abs(float(sl["triggerPrice"])
                                - float(st["sl_price"])) <= tick
                except (KeyError, TypeError, ValueError):
                    tp_ok = sl_ok = False
                if not (tp_ok and sl_ok):
                    self.log.warning(
                        "%s TP/SL di harga salah (TP %s / SL %s, minta "
                        "TP %s / SL %s) — perbaiki.",
                        symbol, tp["triggerPrice"], sl["triggerPrice"],
                        st["tp_price"], st["sl_price"])
                    self.ensure_tp_sl(pos, st["tp_price"], st["sl_price"])
                    tp, sl = self.get_tp_sl(symbol, pos["side"])
            if tp and sl:
                st["tp_price"] = float(tp["triggerPrice"])
                st["sl_price"] = float(sl["triggerPrice"])

        # Mode tiktok (v1.6.0): exit sendiri (TP1 0,9x SL / TP2 1,5x
        # SL + BEP + safety net 1,2x risiko). Aturan generik di bawah
        # (breakeven +$1,00, TP fleksibel, safety net -$0,80, time
        # exit) dan aturan harian (tutup manual, potong risiko,
        # tutup akhir hari) TIDAK berlaku untuk posisi tiktok.
        if st.get("tiktok"):
            return self._manage_tiktok(pos, st, age_min)

        # Mode harian (SOP, v1.5.7): exit sendiri (TP1/TP2 + BEP + manual
        # close + pengaman 1,2x risiko + tutup akhir hari). Aturan
        # generik di bawah (breakeven +$1,00, TP fleksibel $0,50,
        # safety net -$0,80, time exit) TIDAK berlaku untuk posisi harian.
        if st.get("harian"):
            return self._manage_harian(pos, st, age_min)

        # TP1 mode normal (v1.5.48): struktur 2 TP mirror harian —
        # TP1 titik tengah entry-TP2 (40%) + BEP sesudah TP1. Lihat _ensure_tp1_normal.
        self._ensure_tp1_normal(pos, st)

        # Breakeven: profit >= ambang -> SL ke harga entry
        # (normal +$1,00; mode scalp +$0,30). Backstop bila TP1 belum
        # kena (v1.5.29): bila TP1 sudah kena, breakeven_done sudah
        # True dan blok ini dilewati.
        if (pos["pnl"] >= self._breakeven_profit()
                and not st.get("breakeven_done")):
            if self.move_sl_to_breakeven(pos):
                st["breakeven_done"] = True
                st["sl_price"] = pos["entry"]

        # TP fleksibel: posisi PROFIT + harga mulai berbalik -> tutup market
        # SEGERA (perintah Ayah 21 Nov 2026 17:27 WIB). Candle 1 menit yang
        # berlawanan arah saja sudah cukup — tidak menunggu harga menembus
        # MA(7). Hanya bila profit sudah >= TP minimal ($0,50 normal).
        # v1.5.29 (perintah Ayah 25 Nov 2026 12:24 WIB): tutup fleksibel
        # hanya 60% (close_position_partial) — sisakan 40% dengan TP2 +
        # SL yang sudah aktif. Guard qty >= 90% qty_open: jangan picu
        # lagi pada sisa 40% (sudah parsial sekali / TP1 sudah kena).
        qty_open = st.get("qty_open") or pos["qty"]
        if pos["pnl"] >= self._tp_min(st) \
                and pos["qty"] >= 0.9 * qty_open:
            if self._momentum_reversed(pos) or self._reversal_candle(pos):
                self.log.info("%s TP fleksibel: profit $%.2f, momentum berbalik.",
                              symbol, pos["pnl"])
                return self.close_position_partial(
                    pos, "TP fleksibel (momentum berbalik)")
            peak = st.get("peak", pos["pnl"])
            if peak > 0 and pos["pnl"] < 0.5 * peak:
                self.log.info("%s TP fleksibel: profit menyusut $%.2f -> $%.2f "
                              "(>50%% dari puncak).", symbol, peak, pos["pnl"])
                return self.close_position_partial(
                    pos, "TP fleksibel (profit menyusut)")

        # Penjaga rugi mode normal (v1.5.38, Opsi A, perintah Ayah
        # 29 Nov 2026 13:05 WIB): minus sudah lewat -$0,50 tapi SL
        # server belum kena — dulu -$0,80 (kalah rata-rata -$0,93
        # lawan menang +$0,42, butuh win rate 69% untuk impas).
        # Kunci sendiri normal_max_loss_usdt; sl_max_usdt tetap 0,80
        # sebagai fallback safety net harian.
        if pos["pnl"] <= -self.cfg["normal_max_loss_usdt"]:
            self.log.warning("%s minus $%.2f melewati penjaga rugi "
                             "normal $%.2f — tutup manual.",
                             symbol, pos["pnl"],
                             self.cfg["normal_max_loss_usdt"])
            return self.close_position(pos, "minus lewat penjaga rugi")

        # Time exit: umur > hold maks (normal 30 mnt, scalp 10 mnt),
        # masih profit, momentum datar/berbalik.
        hold_max = self._hold_max()
        if (age_min >= hold_max
                and pos["pnl"] >= self._tp_min(st)):
            if self._momentum_reversed(pos, weak=True):
                self.log.info("%s time exit: umur %.0f mnt, profit $%.2f.",
                              symbol, age_min, pos["pnl"])
                return self.close_position(pos, "time exit %.0f mnt" % age_min)
        return False

    def _momentum_reversed(self, pos, weak=False):
        """Cek candle 1 menit + MA(7) 1 menit melawan arah posisi.
        weak=True: candle doji/flat juga dihitung berbalik (untuk time exit)."""
        try:
            k1 = self.client.klines(pos["symbol"], "1m", limit=12)
        except Exception as e:
            self.log.warning("%s klines 1m gagal (%s); lewati cek momentum.",
                             pos["symbol"], e)
            return False
        if len(k1) < 9:
            return False
        last = k1[-1]
        prev = k1[-2]
        ma7 = ma(closes(k1), 7)
        mark = pos["mark"]
        if pos["side"] == "SELL":  # short: berbalik = harga naik
            green = candle_is_green(last) or (weak and float(last[4]) >= float(last[1]))
            above_ma7 = ma7 is not None and mark > ma7
            return green and above_ma7
        # long: berbalik = harga turun
        red = candle_is_red(last) or (weak and float(last[4]) <= float(last[1]))
        below_ma7 = ma7 is not None and mark < ma7
        return red and below_ma7

    def _reversal_candle(self, pos):
        """Candle 1 menit terakhir melawan arah posisi (tanpa syarat MA).
        Dipakai TP fleksibel: begitu harga mulai berbalik, langsung tutup
        bila sedang profit — tidak menunggu konfirmasi MA(7)."""
        try:
            k1 = self.client.klines(pos["symbol"], "1m", limit=12)
        except Exception as e:
            self.log.warning("%s klines 1m gagal (%s); lewati cek candle.",
                             pos["symbol"], e)
            return False
        if len(k1) < 9:
            return False
        last = k1[-1]
        if pos["side"] == "SELL":  # short: berbalik = candle hijau
            return candle_is_green(last)
        return candle_is_red(last)  # long: berbalik = candle merah

    def _scalp(self):
        """Memeriksa apakah mode scalp aktif dari konfigurasi.

        Returns:
            True bila scalp_mode aktif, False bila tidak."""
        return bool(self.cfg.get("scalp_mode"))

    def _harian(self):
        """Mode harian (SOP) aktif? String-robust."""
        v = self.cfg.get("harian_mode")
        if isinstance(v, str):
            return v.strip().lower() in ("1", "true", "yes", "on")
        return bool(v)

    def _tiktok(self):
        """Mode tiktok (EMA 8/21/125, v1.6.0) aktif? String-robust.
        Precedence mode: tiktok > harian > scalp > normal — bila
        tiktok aktif, harian/scalp diabaikan walau flag-nya ikut
        menyala (keputusan Ayah 9 Des 2026 22:24 WIB: tiktok jalan
        di akun yang dulu harian)."""
        v = self.cfg.get("tiktok_mode")
        if isinstance(v, str):
            return v.strip().lower() in ("1", "true", "yes", "on")
        return bool(v)

    def _max_positions(self):
        """Maks posisi terbuka: kunci tiktok bila mode tiktok aktif,
        kunci umum bila tidak (nilai sama 2 — kunci sendiri supaya
        tiktok bisa diubah tanpa menyentuh mode lain)."""
        if self._tiktok():
            return self.cfg["tiktok_max_positions"]
        return self.cfg["max_positions"]

    def _reentry_hours(self):
        """Jeda re-entry sesudah tutup rugi (jam): 4 jam di mode harian
        (v1.5.9, perintah Ayah 22 Nov 2026 12:53 WIB) dan 4 jam di
        mode tiktok (v1.6.0 — sinyal 30m-1h lebih jarang, 7 jam
        dinilai terlalu membatasi), 7 jam di mode lain. Dipakai
        _seed_loss_cooldown, _cooldown_until_ms, dan log penutupan
        rugi — satu tempat, supaya tidak ada lagi angka 7 yang
        terselip di jalur harian/tiktok."""
        if self._harian():
            return self.cfg["harian_reentry_cooldown_hours"]
        if self._tiktok():
            return self.cfg["tiktok_reentry_cooldown_hours"]
        return self.cfg["reentry_cooldown_hours"]

    def _tp_min(self, st=None):
        """TP minimal untuk TP fleksibel/time exit: $0,50. Dipakai di
        manage_position untuk kedua gerbang profit."""
        return self.cfg["tp_min_usdt"]


    def _tp_pct(self):
        """Mengambil jarak take-profit sebagai fraksi harga entry: nilai scalp bila mode scalp aktif, nilai normal bila tidak.

        Returns:
            Fraksi TP (misalnya 0.025 untuk 2,5%)."""
        return self.cfg["scalp_tp_pct"] if self._scalp() else self.cfg["tp_pct"]

    def _sl_pct(self):
        """Mengambil jarak stop-loss sebagai fraksi harga entry: nilai scalp bila mode scalp aktif, nilai normal bila tidak.

        Returns:
            Fraksi SL (misalnya 0.02 untuk 2%)."""
        return self.cfg["scalp_sl_pct"] if self._scalp() else self.cfg["sl_pct"]

    def _hold_max(self):
        """Mengambil lama tahan posisi maksimum dalam menit: nilai scalp bila mode scalp aktif, nilai normal bila tidak.

        Returns:
            Batas menit menahan posisi."""
        return (self.cfg["scalp_hold_max_minutes"] if self._scalp()
                else self.cfg["hold_max_minutes"])

    def _breakeven_profit(self):
        # Trade cepat (scalp) lindungi profit lebih awal: +$0,30.
        """Mengambil ambang profit untuk menggeser SL ke breakeven dalam USDT: nilai scalp ($0,30) bila mode scalp aktif, nilai normal bila tidak.

        Returns:
            Ambang profit dalam USDT."""
        return (self.cfg["scalp_breakeven_profit_usdt"]
                if self._scalp()
                else self.cfg["breakeven_profit_usdt"])

    def _tp_price(self, pos):
        """TP default (bila state kosong): 2,5% dari harga entry
        (mode scalp: 1%)."""
        f = self._flt(pos["symbol"])
        dist = self._tp_pct() * pos["entry"]
        if pos["side"] == "SELL":
            return round_to_tick(pos["entry"] - dist, f["tickSize"])
        return round_to_tick(pos["entry"] + dist, f["tickSize"])

    def _sl_price(self, pos):
        """SL default (bila state kosong): 2% dari harga entry
        (mode scalp: 1%)."""
        f = self._flt(pos["symbol"])
        dist = self._sl_pct() * pos["entry"]
        if pos["side"] == "SELL":
            return round_to_tick(pos["entry"] + dist, f["tickSize"])
        return round_to_tick(pos["entry"] - dist, f["tickSize"])

    # -- scan & open ---------------------------------------------------------
    def _near_funding(self):
        """True bila < N menit lagi menuju funding (00:00/08:00/16:00 UTC)."""
        now_utc = datetime.now(timezone.utc)
        nxt = now_utc.replace(minute=0, second=0, microsecond=0)
        for h in (0, 8, 16):
            cand = now_utc.replace(hour=h, minute=0, second=0, microsecond=0)
            if cand > now_utc:
                nxt = cand
                break
        else:
            nxt = (now_utc + timedelta(days=1)).replace(
                hour=0, minute=0, second=0, microsecond=0)
        return (nxt - now_utc).total_seconds() / 60.0 < self.cfg["funding_avoid_minutes"]

    def _note_reject(self, symbol, side, score, reason):
        """Catat kandidat yang gugur; simpan yang skornya tertinggi, dan
        arsipkan SEMUA penolakan scan ini untuk log detail (v1.5.3)."""
        self._rejects.append({"symbol": symbol, "side": side,
                              "score": score, "reason": reason})
        nm = self._near_miss
        if nm is None or score > nm["score"]:
            self._near_miss = {"symbol": symbol, "side": side,
                               "score": score, "reason": reason}

    def _effective_leverage(self, symbol):
        """Leverage efektif untuk simbol (v1.5.47, perintah Ayah
        30 Nov 2026 ~14:49 WIB — leverage otomatis ikut batas
        simbol, maks x20): min(leverage maks simbol dari
        leverageBracket tier 1, max_leverage). Cache 24 jam di
        memori; dipanggil MALAS hanya dari evaluasi setup yang
        sudah lolos semua gerbang (bukan tiap scan), jadi nyaris
        tanpa beban API. Fetch gagal -> fail-open ke max_leverage
        + warning (tidak lebih buruk dari hari ini: dulu selalu
        20x apa pun simbolnya).

        Args:
            symbol: Simbol Binance, mis. "METUSDT".

        Returns:
            Leverage efektif (int, >= 1)."""
        now = ts_ms()
        hit = self._leverage_cache.get(symbol)
        if hit is not None and \
                now - hit[1] < LEVERAGE_BRACKET_TTL_SECONDS * 1000:
            return max(1, min(hit[0], self.cfg["max_leverage"]))
        try:
            data = self.client.leverage_bracket(symbol)
            brackets = data[0]["brackets"]
            sym_max = int(brackets[0]["initialLeverage"])
        except Exception as e:
            self.log.warning(
                "%s leverageBracket gagal (%s); pakai %dx (fail-open).",
                symbol, e, self.cfg["max_leverage"])
            return self.cfg["max_leverage"]
        if sym_max <= 0:
            self.log.warning(
                "%s leverageBracket aneh (maks %s); pakai %dx (fail-open).",
                symbol, sym_max, self.cfg["max_leverage"])
            return self.cfg["max_leverage"]
        self._leverage_cache[symbol] = (sym_max, now)
        return max(1, min(sym_max, self.cfg["max_leverage"]))

    def _prune_skip_2027(self):
        """Buang entri lewati -2027 yang sudah lewat ganti hari WIB
        (v1.5.47). Dipanggil malas sebelum daftar lewati dibaca."""
        now = ts_ms()
        for symbol in [s for s, exp in self._skip_2027.items()
                       if exp <= now]:
            del self._skip_2027[symbol]

    def _active_skip_2027(self):
        """Kumpulan simbol yang sedang dilewati karena -2027
        (v1.5.47), sesudah membuang yang kedaluwarsa di ganti hari
        WIB. Dipakai scan() untuk mengecualikan simbol dari
        universe, seperti skip_symbols.

        Returns:
            Set simbol yang sedang dilewati (bisa kosong)."""
        self._prune_skip_2027()
        return set(self._skip_2027)

    def _note_entry_failed_2027(self, symbol, err):
        """Catat entry yang gagal -2027 (v1.5.47, tambahan Ayah
        30 Nov 2026 ~14:50 WIB — 'jika tetap gagal, lewati simbol
        tersebut'): simbol dilewati sampai ganti hari WIB
        berikutnya, lalu boleh dicoba lagi besok. Hanya -2027
        (penolakan deterministik Binance — tidak akan sembuh
        dengan coba lagi); error lain (mis. -1021 jam, -2019
        margin, timeout jaringan) TIDAK memicu lewati.

        Args:
            symbol: Simbol yang entry-nya gagal.
            err: Galat dari Binance (dicek mengandung '-2027').

        Returns:
            True bila simbol dimasukkan daftar lewati."""
        if "-2027" not in str(err):
            return False
        expiry = wib_day_start_ms() + 24 * 3600 * 1000
        self._skip_2027[symbol] = expiry
        self.log.warning(
            "%s dilewati sampai ganti hari WIB (entry gagal -2027: "
            "posisi melebihi batas leverage simbol) — tidak dicoba "
            "lagi hari ini.", symbol)
        return True

    def scan(self, daily_net, exclude=None):
        """Cari setup A-grade terbaik (short spike vs long pantulan).
        Kembalikan dict {symbol, side, entry, tp, sl, qty, score, alasan}
        atau None bila tidak ada yang lolos. Simbol di `exclude` (sudah
        dipegang) tidak dipertimbangkan."""
        # v1.7.0 (live, perintah Ayah 13 Des 2026 00:41 WIB): dua
        # gerbang entry berlaku SEMUA mode, sejajar kunci hijau /
        # circuit breaker di bawah — posisi terbuka tetap dikelola
        # tick (manage_position jalan terus), hanya entry baru yang
        # berhenti.
        if not self.cfg["entries_enabled"]:
            self.log.info("Scan dilewati: entry dimatikan "
                          "(MONITOR_ENTRIES_ENABLED=false) — hanya "
                          "sinkron + kelola posisi terbuka.")
            return None
        # v1.7.3 (live): entry ditahan sampai sinkron wallet +
        # posisi pernah berhasil sejak start (fail-closed) —
        # membuka posisi tanpa pernah berhasil membaca wallet/
        # posisi berarti membuka dalam gelap. Posisi terbuka
        # tetap dikelola tick; blokir lepas sendiri begitu
        # sinkron pulih. Di demo gerbang ini tidak pernah menahan.
        if not self._sinkron_berhasil():
            self.log.info("Scan dilewati: entry ditahan — sinkron "
                          "wallet/posisi belum pernah berhasil "
                          "sejak start (fail-closed); hanya sinkron "
                          "+ kelola posisi terbuka.")
            return None
        if (self.cfg["daily_loss_limit_usdt"] > 0
                and daily_net <= -self.cfg["daily_loss_limit_usdt"]):
            self.log.info("Batas rugi harian: PnL harian %+.2f <= "
                          "-$%.2f — stop buka baru hari ini.",
                          daily_net,
                          self.cfg["daily_loss_limit_usdt"])
            return None
        if self._near_funding():
            self.log.info("Scan dilewati: dekat jam funding.")
            return None
        if self._tiktok():
            # v1.6.0 (mode tiktok): kunci hijau +$5,00 dan circuit
            # breaker 2 SL beruntun — sama seperti harian, dengan
            # kunci dan counter sendiri (tiktok_consec_sl). Posisi
            # terbuka tetap dikelola tick (manage_position jalan
            # terus). Precedence tiktok > harian: bila tiktok aktif,
            # blok harian di bawah tidak ikut jalan.
            if (self.cfg["tiktok_lock_green"]
                    and daily_net
                    >= self.cfg["tiktok_lock_green_threshold_usdt"]):
                self.log.info("Kunci hijau: PnL harian %+.2f >= +$%.2f — "
                              "stop buka baru hari ini.",
                              daily_net,
                              self.cfg["tiktok_lock_green_threshold_usdt"])
                return None
            if (self.state.get("tiktok_consec_sl", 0)
                    >= self.cfg["tiktok_circuit_breaker_losses"]):
                self.log.info("Scan dilewati: circuit breaker tiktok — "
                              "2 SL beruntun, stop hari ini.")
                return None
        elif self._harian():
            # SOP bagian 8: cap harian DIHAPUS v1.5.18 (perintah Ayah
            # 23 Nov 2026) — tidak ada batas jumlah trade/hari.
            # Yang tersisa: circuit breaker (2 SL beruntun = stop hari
            # itu). Penghitung harian_trades_today tetap dicatat
            # sebagai statistik (log "trade harian #N").
            # KUNCI HIJAU v1.5.19 (ambang +$5,00 sejak v1.5.21; perintah Ayah 23 Nov 2026 — tetap
            # mode harian + kunci hijau): PnL harian (realised, WIB)
            # >= +$5,00 -> STOP buka baru hari itu; posisi terbuka
            # tetap dikelola tick (manage_position jalan terus).
            if (self.cfg["harian_lock_green"]
                    and daily_net
                    >= self.cfg["harian_lock_green_threshold_usdt"]):
                self.log.info("Kunci hijau: PnL harian %+.2f >= +$%.2f — "
                              "stop buka baru hari ini.",
                              daily_net,
                              self.cfg["harian_lock_green_threshold_usdt"])
                return None
            if (self.state.get("harian_consec_sl", 0)
                    >= self.cfg["harian_circuit_breaker_losses"]):
                self.log.info("Scan dilewati: circuit breaker — 2 SL beruntun, "
                              "stop hari ini.")
                return None
        if self._tiktok():
            # v1.6.0: tiktok TIDAK pakai skor — semua gerbang lolos =
            # A-grade (setup membawa skor 100). Ambang 100 di sini
            # hanya supaya log "Setup A-grade ... (ambang 100)" dan
            # perbandingan best["score"] >= score_min tetap jalan
            # tanpa cabang khusus; hari merah/hijau tidak mengubah
            # gerbang di v1.
            score_min = 100
        elif (self._harian() and self.cfg["harian_lock_green"]
                and daily_net > 0):
            # Hijau (v1.5.22, perintah Ayah 23 Nov 2026 23:07 WIB):
            # skor minimal 75 untuk SEMUA zona hijau di bawah kunci
            # +$5,00 — menggantikan 80 (hijau 0-0,10) dan 90 (hijau
            # tipis 0,10-5,00). Kunci di +$5,00 tetap di atas.
            score_min = self.cfg["harian_green_score_min"]
        elif (self._harian() and self.cfg["harian_lock_green"]
                and daily_net < 0):
            # Minus (v1.5.26, perintah Ayah 24 Nov 2026 17:24 WIB,
            # opsi a usulan BR): skor minimal 75 juga — hanya setup
            # lebih kuat yang boleh masuk saat hari sudah merah.
            # PnL tepat 0 jatuh ke cabang else (ambang 75, v1.5.59).
            score_min = self.cfg["harian_negative_score_min"]
        else:
            # v1.5.59 (perintah Ayah 8 Des 2026 22:00 WIB — naikkan
            # skor minimal mode NORMAL saja): skor minimal 75 saat
            # hari merah/nol, 80 saat hari hijau
            # (score_min_day_green tetap 80). Cabang else ini
            # dipakai bersama harian saat PnL tepat 0, jadi harian
            # di titik nol persis ikut 70 -> 75; kunci harian
            # (harian_green_score_min / harian_negative_score_min
            # = 75) TIDAK disentuh.
            score_min = (self.cfg["score_min_day_green"] if daily_net > 0
                         else self.cfg["score_min"])
        exclude = exclude or set()
        # v1.5.47: simbol yang gagal -2027 dilewati sampai ganti
        # hari WIB — kecualikan dari universe seperti skip_symbols.
        skipped_2027 = self._active_skip_2027()
        if skipped_2027:
            self.log.info("Scan melewati simbol -2027: %s.",
                          ", ".join(sorted(skipped_2027)))
        try:
            tickers = self.client.ticker_24h()
        except Exception as e:
            self.log.warning("ticker/24hr gagal (%s); scan dilewati.", e)
            return None
        try:
            prem = self.client.premium_index()
            self._funding = {p["symbol"]: float(p["lastFundingRate"])
                             for p in prem}
        except Exception as e:
            self.log.warning("premiumIndex gagal (%s); filter funding "
                             "dilewati.", e)
            self._funding = {}
        # Kandidat (v1.5.15): top 50 koin dengan perubahan harga 24 jam
        # TERBESAR secara absolut (|priceChangePercent|), satu daftar
        # campur naik dan turun sejak v1.5.44 (dulu 50+50 per sisi
        # v1.5.43, 30+30 harian / 20+20 normal, 8+8). Koreksi Ayah
        # 29 Nov 2026 23:56 WIB: BUKAN gainer/loser — loser -30%
        # mengalahkan gainer +5% karena gerakannya lebih besar.
        # Ranking HANYA memilih koin yang dievaluasi. Arah BUY/SELL
        # tiap kandidat: mode NORMAL dari tanda perubahan (naik ->
        # SELL, turun -> BUY — mean-reversion, tidak berubah);
        # mode HARIAN sejak v1.5.46 (perintah Ayah 30 Nov 2026
        # 14:18 WIB — IKUT TREN): arah dari tren 1H (BUY bila tren
        # naik, SELL bila tren turun), diturunkan di
        # _evaluate_harian dari klines 1H yang sama — scan()
        # meneruskan None untuk harian. Dulu arah harian juga dari
        # tanda perubahan (fade) dan gerbang bias hanya
        # mengonfirmasi; 30 Nov 2026 ~70% kandidat gugur di
        # "harga di sisi salah EMA50 1H".
        # v1.5.43 (perintah Ayah 29 Nov 2026 23:43 WIB, screenshot
        # daftar Binance Futures diurutkan 24h Change): KEDUA mode
        # meranking pakai perubahan harga 24 jam dari ticker
        # (priceChangePercent) — ranking 6 jam harian v1.5.41
        # dihapus. Harian lewat _universe_harian, normal langsung
        # di sini; jumlah dari kunci universe_top_n masing-masing
        # mode.
        usdt = [t for t in tickers
                if t["symbol"].endswith("USDT")
                and t["symbol"] not in self.cfg["skip_symbols"]
                and t["symbol"] not in exclude
                and t["symbol"] not in skipped_2027]
        if self._tiktok():
            universe = self._universe_tiktok(usdt)
        elif self._harian():
            universe = self._universe_harian(usdt)
        else:
            universe = sorted(
                usdt, key=lambda t: abs(float(t["priceChangePercent"])),
                reverse=True)[:self.cfg["normal_universe_top_n"]]
        if not self._harian():
            # v1.5.40: hangatkan cache market cap SEKALI per scan (batch)
            # untuk semua kandidat — _evaluate hanya membaca cache, tidak
            # pernah memanggil CoinGecko sendiri. Mode harian tidak
            # memakai market cap (seleksinya vol 24j), jadi dilewati.
            self._warm_market_cap_cache([t["symbol"] for t in universe])
        best = None
        self._near_miss = None
        self._rejects = []
        for t in universe:
            # Arah kandidat: NORMAL dari tanda perubahan 24 jam
            # (naik -> SELL, turun -> BUY); HARIAN sejak v1.5.46
            # diteruskan None — arah diturunkan dari tren 1H di
            # _evaluate_harian (BUY bila tren naik, SELL bila tren
            # turun), lalu dipakai semua gerbang di sana. TIKTOK
            # sejak v1.6.0 diteruskan None juga — arah diturunkan
            # dari EMA 8/21/125 1H di _evaluate_tiktok.
            if self._harian() or self._tiktok():
                side = None
            else:
                side = ("SELL" if float(t["priceChangePercent"]) > 0
                        else "BUY")
            s = self._evaluate(t, side)
            if s and (best is None or s["score"] > best["score"]):
                best = s
        if best and best["score"] >= score_min:
            self.log.info("Setup A-grade: %s %s skor %d/100 (ambang %d). %s",
                          best["symbol"], best["side"], best["score"],
                          score_min, best["alasan"])
            return best
        if best:
            self.log.info("Setup terbaik %s %s skor %d < ambang %d — dilewati.",
                          best["symbol"], best["side"], best["score"], score_min)
        else:
            self.log.info("Scan: tidak ada kandidat yang lolos filter dasar.")
        nm = self._near_miss
        if nm and (best is None or nm["score"] > best["score"]):
            self.log.info("Near-miss: %s %s skor %d/100 — gugur: %s",
                          nm["symbol"], nm["side"], nm["score"], nm["reason"])
        # v1.5.3: detail SEMUA penolakan scan ini — sebelumnya hanya 1
        # near-miss yang terlihat, alasan gugur coin lain buta.
        for r in self._rejects:
            self.log.info("Tolak: %s %s skor %d — %s",
                          r["symbol"], r["side"], r["score"], r["reason"])
        return None

    def _evaluate(self, ticker, side):
        """Nilai satu kandidat. Kembalikan setup atau None.
        `side` arah hipotesis ('BUY'/'SELL') — untuk harian boleh
        None: scan() meneruskan None dan _evaluate_harian
        menurunkannya dari tren 1H (v1.5.46); sebelum arah
        diketahui, penolakan mencatat sisi '?'."""
        symbol = ticker["symbol"]
        # v1.5.46: harian meneruskan side=None; '?' sebagai label
        # penolakan sebelum arah diturunkan dari tren 1H.
        side = side if side is not None else "?"
        # Jeda re-entry 7 jam sesudah tutup rugi (4 jam di mode harian,
        # v1.5.9) berlaku seragam — pengecualian take5 dihapus v1.5.23
        # bersama modenya. Jeda tutup 30 mnt tetap berlaku di semua mode.
        if self._in_loss_cooldown(symbol):
            left_h = (self._cooldown_until_ms(symbol) - ts_ms()) / 3600000.0
            self._note_reject(symbol, side, 0,
                              "baru tutup rugi, jeda re-entry %.1f jam lagi"
                              % left_h)
            return None
        if self._in_close_cooldown(symbol):
            left_m = (self._close_cooldown_until_ms(symbol) - ts_ms()) / 60000.0
            self._note_reject(symbol, side, 0,
                              "baru tutup, jeda %.0f mnt lagi" % left_m)
            return None
        if self._tiktok():
            # Mode tiktok (v1.6.0): entry EMA 8/21/125 1H + konfirmasi
            # candle 30m. Jeda re-entry 4 jam (kunci tiktok) dan jeda
            # tutup 30 mnt di atas tetap berlaku.
            return self._evaluate_tiktok(ticker, side)
        if self._harian():
            # Mode harian (SOP, v1.5.7): entry multi-timeframe sendiri —
            # bias EMA + pullback + MACD + RSI + rejection. Jeda
            # re-entry 4 jam (v1.5.9) dan jeda tutup 30 mnt di atas
            # tetap berlaku.
            return self._evaluate_harian(ticker, side)
        # v1.5.40 (perintah Ayah 29 Nov 2026 19:48 WIB): filter volume
        # 1 jam DIHAPUS — diganti market cap >= ambang (CoinGecko,
        # cache 1 jam, dihangatkan sekali per scan di scan()).
        # Simbol tidak ada di CoinGecko -> tolak; fetch gagal / belum
        # di-cache -> fail-open (lolos filter ini, tanpa +5 skor).
        mc = self._market_cap(symbol)
        if mc is _MC_UNKNOWN:
            pass
        elif mc is None:
            self._note_reject(symbol, side, 0, "tidak ada di CoinGecko")
            return None
        elif mc < self.cfg["normal_min_market_cap_usdt"]:
            self._note_reject(symbol, side, 0,
                              "market cap $%.0f jt (< $%.0f jt)"
                              % (mc / 1e6,
                                 self.cfg["normal_min_market_cap_usdt"] / 1e6))
            return None
        try:
            k1h = self.client.klines(symbol, "1h", limit=30)
            k15 = self.client.klines(symbol, "15m", limit=30)
            k1m = self.client.klines(symbol, "1m", limit=12)
            k4h = self.client.klines(symbol, "4h", limit=10)
        except Exception as e:
            self.log.warning("%s klines gagal (%s).", symbol, e)
            self._note_reject(symbol, side, 0, "klines gagal")
            return None
        if len(k1h) < 2 or len(k15) < 8 or len(k1m) < 8 or len(k4h) < 8:
            self._note_reject(symbol, side, 0, "data klines kurang")
            return None
        last_1h = last_closed(k1h)
        price = float(k1m[-1][4])
        ma7_15 = ma(closes(k15), 7)
        ma7_4h = ma(closes(k4h), 7)
        ma7_1h = ma(closes(k1h), 7)
        k1h_closed = k1h[:-1]  # candle terakhir masih berjalan
        rsi_1h = rsi(closes(k1h_closed), self.cfg["rsi_period"])
        last_4h = last_closed(k4h)
        if ma7_15 is None or ma7_4h is None or ma7_1h is None:
            self._note_reject(symbol, side, 0, "MA tidak tersedia")
            return None
        # Candle konfirmasi: HANYA mode scalp (15 menit) — mode
        # Normal TIDAK lagi memakai candle konfirmasi 1h (v1.7.8,
        # perintah Irma 16 Des 2026: gerbang 1h hijau/merah dihapus).
        conf = "15m"
        last_conf = last_closed(k15)
        score, alasan = 0, []
        if side == "SELL":
            if self._scalp():
                if not candle_is_red(last_conf):
                    self._note_reject(symbol, side, 0,
                                      "15m hijau (short butuh merah)")
                    return None  # scalp: candle 15m HARUS merah
                score += 25
                alasan.append("15m merah")
            if price >= ma7_15:
                self._note_reject(symbol, side, score,
                                  "di atas MA7 15m")
                return None  # harga HARUS di bawah MA(7) 15m
            # v1.7.8: mode Normal MA7 35 poin (dulu 20 + 25 candle).
            score += 20 if self._scalp() else 35
            alasan.append("di bawah MA7 15m")
            if rsi_1h is None:
                self._note_reject(symbol, side, score,
                                  "RSI 1h tidak tersedia")
                return None  # RSI tidak terhitung: tolak (fail-closed, v1.5.30)
            if rsi_1h < self.cfg["rsi_short_min"]:
                self._note_reject(symbol, side, score,
                                  "RSI 1h %.0f (< 60)" % rsi_1h)
                return None  # spike belum ekstrem (RSI 1h < 60)
            # v1.7.8: mode Normal RSI 20 poin (dulu 10 + 25 candle).
            score += 10 if self._scalp() else 20
            alasan.append("RSI 1h %.0f" % rsi_1h)
            if candle_is_red(k1m[-2]):
                score += 15
                alasan.append("1m merah")
            if float(ticker["lastPrice"]) <= float(ticker["highPrice"]) * 0.995:
                score += 10
                alasan.append("ditolak di high 24j")
            if last_4h and candle_is_green(last_4h) and candle_body_pct(last_4h) > 0.005 \
                    and float(last_4h[4]) > ma7_4h:
                self._note_reject(symbol, side, score,
                                  "4h uptrend (veto)")
                return None  # tren 4 jam = VETO (v1.5.30): short melawan uptrend 4h dilarang
            if float(last_1h[4]) > ma7_1h and ma7_1h > ma(closes(k1h)[:-7], 7):
                self._note_reject(symbol, side, score,
                                  "1h uptrend (veto)")
                return None  # tren 1 jam = VETO (v1.5.57): short melawan uptrend 1 jam dilarang
            if recent_range_pct(k1m) >= 0.002:
                score += 15
                alasan.append("1m aktif")
            if mc is not _MC_UNKNOWN:
                score += 5  # market cap sudah lolos filter (v1.5.40)
                alasan.append("market cap $%.0f jt" % (mc / 1e6))
            else:
                alasan.append("market cap tidak diketahui (fail-open)")
        else:  # BUY (pantulan)
            if self._scalp():
                if not candle_is_green(last_conf):
                    self._note_reject(symbol, side, 0,
                                      "15m merah (long butuh hijau)")
                    return None  # scalp: candle 15m HARUS hijau
                score += 25
                alasan.append("15m hijau")
            if price <= ma7_15:
                self._note_reject(symbol, side, score,
                                  "di bawah MA7 15m")
                return None  # harga HARUS di atas MA(7) 15m
            # v1.7.8: mode Normal MA7 35 poin (dulu 20 + 25 candle).
            score += 20 if self._scalp() else 35
            alasan.append("di atas MA7 15m")
            if rsi_1h is None:
                self._note_reject(symbol, side, score,
                                  "RSI 1h tidak tersedia")
                return None  # RSI tidak terhitung: tolak (fail-closed, v1.5.30)
            if rsi_1h > self.cfg["rsi_long_max"]:
                self._note_reject(symbol, side, score,
                                  "RSI 1h %.0f (> 40)" % rsi_1h)
                return None  # pantulan belum ekstrem (RSI 1h > 40)
            # v1.7.8: mode Normal RSI 20 poin (dulu 10 + 25 candle).
            score += 10 if self._scalp() else 20
            alasan.append("RSI 1h %.0f" % rsi_1h)
            if candle_is_green(k1m[-2]):
                score += 15
                alasan.append("1m hijau")
            if float(ticker["lastPrice"]) >= float(ticker["lowPrice"]) * 1.005:
                score += 10
                alasan.append("pantul dari low 24j")
            if last_4h and candle_is_red(last_4h) and candle_body_pct(last_4h) > 0.005 \
                    and float(last_4h[4]) < ma7_4h:
                self._note_reject(symbol, side, score,
                                  "4h downtrend (veto)")
                return None  # tren 4 jam = VETO (v1.5.30): long melawan downtrend 4h dilarang
            if float(last_1h[4]) < ma7_1h and ma7_1h < ma(closes(k1h)[:-7], 7):
                self._note_reject(symbol, side, score,
                                  "1h downtrend (veto)")
                return None  # tren 1 jam = VETO (v1.5.57): long melawan downtrend 1 jam dilarang
            if recent_range_pct(k1m) >= 0.002:
                score += 15
                alasan.append("1m aktif")
            if mc is not _MC_UNKNOWN:
                score += 5  # market cap sudah lolos filter (v1.5.40)
                alasan.append("market cap $%.0f jt" % (mc / 1e6))
            else:
                alasan.append("market cap tidak diketahui (fail-open)")
        rate = self._funding.get(symbol)
        if rate is not None:
            if side == "SELL" and rate < -self.cfg["funding_max_abs"]:
                self._note_reject(symbol, side, score,
                                  "funding %.2f%% (short bayar)"
                                  % (rate * 100))
                return None
            if side == "BUY" and rate > self.cfg["funding_max_abs"]:
                self._note_reject(symbol, side, score,
                                  "funding +%.2f%% (long bayar)"
                                  % (rate * 100))
                return None
        # v1.7.7 (perintah Irma 15 Des 2026): entry LIMIT di S/R +
        # EMA 9/20/50/200 (5m/15m/1h/4h); TP di resistance/support
        # terdekat, SL di level berikutnya / 2%. Bila data EMA/SR
        # kurang (< 50 candle 1h), fallback aturan lama: TP 2,5% /
        # SL 2% dari harga, entry LIMIT 0,3% dari harga (tetap LIMIT,
        # bukan market).
        f = self._flt(symbol)
        levels, tolak_sr = self._sr_ema_normal(symbol, side, price)
        if tolak_sr:
            self._note_reject(symbol, side, score, tolak_sr)
            return None
        if levels is not None:
            entry_price = levels["entry"]
            tp = round_to_tick(levels["tp"], f["tickSize"])
            sl = round_to_tick(levels["sl"], f["tickSize"])
            alasan.append("S/R+EMA: entry limit %s, TP di %s %s, SL %s"
                          % (fmt_price(entry_price, f["tickSize"]),
                             "resistance" if side == "BUY" else "support",
                             fmt_price(tp, f["tickSize"]),
                             fmt_price(sl, f["tickSize"])))
        else:
            entry_price = price * 0.997 if side == "BUY" else price * 1.003
            sl_dist = self._sl_pct() * entry_price
            tp_dist = self._tp_pct() * entry_price
            if side == "SELL":
                sl = round_to_tick(entry_price + sl_dist, f["tickSize"])
                tp = round_to_tick(entry_price - tp_dist, f["tickSize"])
            else:
                sl = round_to_tick(entry_price - sl_dist, f["tickSize"])
                tp = round_to_tick(entry_price + tp_dist, f["tickSize"])
        qty = floor_to_step(self.cfg["notional_usdt"] / entry_price,
                            f["stepSize"])
        if qty <= 0 or qty < f["minQty"]:
            self._note_reject(symbol, side, score, "qty < minQty")
            return None
        notional = qty * entry_price
        if notional < f["minNotional"]:
            self._note_reject(symbol, side, score,
                              "notional < minNotional")
            return None
        if abs(entry_price - sl) * qty < 0.30:
            self._note_reject(symbol, side, score,
                              "SL terlalu rapat (< $0,30)")
            return None  # SL terlalu rapat, rawan noise
        # v1.5.47 (perintah Ayah 30 Nov 2026 ~14:49 WIB): leverage
        # efektif = min(maks simbol, max_leverage), dibaca MALAS
        # dari leverageBracket hanya di titik ini (setup sudah lolos
        # semua gerbang). Margin = notional / leverage efektif:
        # simbol 5x butuh margin 4x lipat dari 20x — bila melebihi
        # margin tetap $2,50, tolak dengan alasan jelas tanpa
        # memanggil Binance (dulu entry-nya gagal -2027 di Binance).
        lev = self._effective_leverage(symbol)
        margin_needed = notional / lev
        if margin_needed > self.cfg["margin_usdt"]:
            self._note_reject(symbol, side, score,
                              "margin $%.2f (> $%.2f) di leverage %dx "
                              "(maks simbol)"
                              % (margin_needed, self.cfg["margin_usdt"], lev))
            return None
        if self._scalp():
            alasan.append("scalp: konfirmasi 15m, TP 2,5%/SL 2%")
        return {"symbol": symbol, "side": side, "entry": entry_price,
                "tp": tp, "sl": sl, "qty": qty, "score": score,
                "alasan": "; ".join(alasan), "leverage": lev,
                "margin_usdt": margin_needed,
                "support": levels["support"] if levels else None,
                "resistance": levels["resistance"] if levels else None,
                "limit_entry": True}


    def _sr_ema_normal(self, symbol, side, price):
        """S/R + EMA mode Normal (v1.7.7, perintah Irma 15 Des 2026).

        Hitung support/resistance (swing 20 candle 1h/4h + pivot
        1h) dan EMA 9/20/50/200 (5m, 15m, 1h, 4h), lalu turunkan
        harga entry LIMIT, TP (di resistance/support terdekat) dan
        SL dari level-level itu.

        Returns:
            (levels, None) bila lolos — levels berisi entry/tp/sl/
            support/resistance/emas.
            (None, None) bila data kurang (< 50 candle 1h) — pemanggil
            fail-open memakai aturan lama (TP 2,5%/SL 2% dari harga).
            (None, alasan) bila ditolak (veto tren EMA / TP terlalu
            dekat) — pemanggil mencatat penolakan dan return None.
        """
        try:
            ks = {iv: self.client.klines(symbol, iv, limit=250)
                  for iv in ("5m", "15m", "1h", "4h")}
        except Exception as e:
            self.log.warning("%s klines EMA/SR gagal (%s).", symbol, e)
            return None, None
        k1h, k4h = ks.get("1h") or [], ks.get("4h") or []
        if len(k1h) < 50:
            return None, None  # data kurang: fail-open (tes mock dll)
        emas = {iv: _emas_for(closes(ks[iv]))
                for iv in ("5m", "15m", "1h", "4h")
                if ks.get(iv)}
        e4 = emas.get("4h", {})
        e1 = emas.get("1h", {})
        # Veto tren EMA (v1.7.7): jangan lawan tren besar.
        if all(e4.get(p) is not None for p in (9, 20, 50, 200)):
            if side == "BUY" and e4[9] < e4[20] < e4[50] < e4[200] \
                    and price < e4[50] * 0.97:
                return None, ("EMA 4h turun penuh (9<20<50<200), harga "
                              "%.1f%% di bawah EMA50 4h"
                              % ((price / e4[50] - 1) * 100))
            if side == "SELL" and e4[9] > e4[20] > e4[50] > e4[200] \
                    and price > e4[50] * 1.03:
                return None, ("EMA 4h naik penuh (9>20>50>200), harga "
                              "+%.1f%% di atas EMA50 4h"
                              % ((price / e4[50] - 1) * 100))
        if all(e1.get(p) is not None for p in (50, 200)):
            if side == "BUY" and e1[50] < e1[200] and price < e1[50]:
                return None, "EMA 1h turun (EMA50<EMA200, harga di bawah EMA50)"
            if side == "SELL" and e1[50] > e1[200] and price > e1[50]:
                return None, "EMA 1h naik (EMA50>EMA200, harga di atas EMA50)"
        low20_1h, high20_1h = _swing_levels(k1h)
        low20_4h, high20_4h = _swing_levels(k4h)
        piv = _pivot_levels(last_closed(k1h)) if last_closed(k1h) else None
        e15 = emas.get("15m", {})
        if side == "BUY":
            support_c = [v for v in (low20_1h,
                                     piv["s1"] if piv else None,
                                     e15.get(20), e1.get(20), e15.get(50))
                         if v is not None and v < price]
            support = max(support_c) if support_c else None
            resist_c = [v for v in (high20_1h,
                                    piv["r1"] if piv else None,
                                    e1.get(50), e4.get(20))
                        if v is not None and v > price]
            resistance = min(resist_c) if resist_c else None
            if support is not None and 0.001 <= (price - support) / price <= 0.015:
                entry = support
            else:
                entry = price * 0.997  # support terlalu jauh: limit 0,3% di bawah harga
            if resistance is not None and (resistance - entry) / entry >= 0.005:
                tp = resistance if (resistance - entry) / entry <= 0.05 else entry * 1.025
            elif resistance is not None:
                return None, "TP di resistance terlalu dekat (<0,5% dari entry)"
            else:
                tp = entry * 1.025
            sl_c = [v for v in (piv["s2"] if piv else None, low20_4h)
                    if v is not None and v < entry]
            sl_below = max(sl_c) if sl_c else None
            if sl_below is not None and 0.005 <= (entry - sl_below) / entry <= 0.02:
                sl = sl_below
            else:
                sl = entry * 0.98
        else:  # SELL: entry di resistance, TP di support
            resist_c = [v for v in (high20_1h,
                                    piv["r1"] if piv else None,
                                    e15.get(20), e1.get(20), e15.get(50))
                        if v is not None and v > price]
            resistance = min(resist_c) if resist_c else None
            support_c = [v for v in (low20_1h,
                                     piv["s1"] if piv else None,
                                     e1.get(50), e4.get(20))
                         if v is not None and v < price]
            support = max(support_c) if support_c else None
            if resistance is not None and 0.001 <= (resistance - price) / price <= 0.015:
                entry = resistance
            else:
                entry = price * 1.003
            if support is not None and (entry - support) / entry >= 0.005:
                tp = support if (entry - support) / entry <= 0.05 else entry * 0.975
            elif support is not None:
                return None, "TP di support terlalu dekat (<0,5% dari entry)"
            else:
                tp = entry * 0.975
            sl_c = [v for v in (piv["r2"] if piv else None, high20_4h)
                    if v is not None and v > entry]
            sl_above = min(sl_c) if sl_c else None
            if sl_above is not None and 0.005 <= (sl_above - entry) / entry <= 0.02:
                sl = sl_above
            else:
                sl = entry * 1.02
        return {"entry": entry, "tp": tp, "sl": sl, "support": support,
                "resistance": resistance, "emas": emas}, None

    def _vwap_24h(self, symbol):
        """VWAP 24 jam (24 candle 1 jam terakhir yang sudah tutup).
        Dipakai pemicu manual close (tembus VWAP). Bias SOP tidak lagi
        memakai VWAP sejak v1.5.12. VWAP 'sesi' SOP didekati dengan 24
        jam bergulir — Binance tidak menyediakan endpoint VWAP langsung."""
        try:
            k1h = self.client.klines(symbol, "1h", limit=30)
        except Exception as e:
            self.log.warning("%s klines 1h gagal (%s); VWAP tidak tersedia.",
                             symbol, e)
            return None
        closed = k1h[:-1]
        if len(closed) < 24:
            return None
        return vwap(closed[-24:])

    def _btc_15m_change(self):
        """Perubahan candle 15m BTC terakhir yang sudah tutup (fraksi).
        None bila data gagal (fail-open: pemanggil tidak memblokir)."""
        try:
            kb = self.client.klines("BTCUSDT", "15m", limit=5)
        except Exception as e:
            self.log.warning("klines BTC 15m gagal (%s); cek BTC dilewati.", e)
            return None
        last = last_closed(kb)
        if last is None:
            return None
        o = float(last[1])
        return (float(last[4]) - o) / o if o else None

    def _warm_market_cap_cache(self, symbols):
        """Hangatkan cache market cap CoinGecko (v1.5.40) untuk daftar simbol.

        Fetch batch SEKALI (fetch_market_caps) hanya bila cache kosong
        atau sudah lewat TTL 1 jam; bila masih segar, tidak ada panggilan
        jaringan sama sekali. Bila fetch gagal (jaringan/rate limit/HTTP
        error), cache lama dipertahankan (basi lebih baik daripada tidak
        ada) dan _market_cap() mengembalikan _MC_UNKNOWN untuk simbol
        yang tidak ada di cache — _evaluate lalu fail-open, trading
        tidak pernah mati karena CoinGecko.

        Args:
            symbols: Daftar simbol Binance yang akan dievaluasi scan ini."""
        now = time.time()
        if self._mc_cache and now - self._mc_cache_ts < MARKET_CAP_CACHE_TTL_SECONDS:
            return
        try:
            data = fetch_market_caps(list(dict.fromkeys(symbols)))
        except Exception as e:
            self.log.warning("market cap CoinGecko gagal (%s); pakai cache "
                             "lama / fail-open.", e)
            return
        self._mc_cache = data
        self._mc_cache_ts = now

    def _market_cap(self, symbol):
        """Market cap USD simbol dari cache CoinGecko (v1.5.40).

        Args:
            symbol: Simbol Binance, mis. "BTCUSDT".

        Returns:
            float bila diketahui; None bila fetch sukses tapi simbol
            tidak ada di CoinGecko (pemanggil MENOLAK kandidat);
            _MC_UNKNOWN bila tidak ada data (fetch gagal / belum
            dihangatkan — pemanggil fail-open)."""
        if symbol in self._mc_cache:
            return self._mc_cache[symbol]
        return _MC_UNKNOWN

    def _universe_harian(self, usdt):
        """Susun universe harian: top 50 koin dengan perubahan harga
        24 jam TERBESAR secara absolut (|priceChangePercent|), satu
        daftar campur naik dan turun (v1.5.44, koreksi Ayah 29 Nov
        2026 23:56 WIB — BUKAN per-sisi gainer/loser seperti
        v1.5.43). Loser -30% mengalahkan gainer +5% karena
        gerakannya lebih besar. Ranking HANYA memilih koin yang
        dievaluasi; arah BUY/SELL tiap kandidat sejak v1.5.46 dari
        tren 1H (BUY bila tren naik, SELL bila tren turun —
        perintah Ayah 30 Nov 2026 14:18 WIB, IKUT TREN; dulu arah
        dari tanda perubahan: naik -> SELL, turun -> BUY, fade).
        Tidak ada fetch klines untuk ranking (ticker 24 jam selalu
        tersedia di scan(); gagal -> scan dilewati di sana). Bias
        tetap EMA 1 jam (v1.5.37), vol 24 jam tetap; yang berubah
        HANYA seleksi universe.

        Args:
            usdt: Daftar ticker 24 jam yang sudah disaring (USDT,
                bukan skip/exclude).

        Returns:
            Daftar ticker terurut |perubahan 24 jam| menurun
            (maks harian_universe_top_n).
        """
        top_n = self.cfg["harian_universe_top_n"]
        return sorted(usdt,
                      key=lambda t: abs(float(t["priceChangePercent"])),
                      reverse=True)[:top_n]

    def _universe_tiktok(self, usdt):
        """Susun universe tiktok: top 50 koin dengan volume trading
        24 jam TERBESAR (quoteVolume menurun, v1.6.0, perintah Ayah
        9 Des 2026 22:19 WIB — bukan |perubahan 24 jam| seperti
        normal/harian). Ranking HANYA memilih koin yang dievaluasi;
        arah BUY/SELL tiap kandidat diturunkan dari EMA 8/21/125
        1H di _evaluate_tiktok.

        Args:
            usdt: Daftar ticker 24 jam yang sudah disaring (USDT,
                bukan skip/exclude).

        Returns:
            Daftar ticker terurut quoteVolume menurun
            (maks tiktok_universe_top_n).
        """
        top_n = self.cfg["tiktok_universe_top_n"]
        return sorted(usdt,
                      key=lambda t: float(t["quoteVolume"]),
                      reverse=True)[:top_n]

    def _tiktok_structural_sl(self, closed_1h, side):
        """SL struktural mode tiktok (v1.6.0): BUY -> low terendah
        6 candle 1 jam terakhir yang sudah tutup, minus buffer
        0,1%; SELL cermin (high tertinggi 6 candle + 0,1%).

        Args:
            closed_1h: Klines 1 jam yang sudah tutup.
            side: Arah posisi ("BUY"/"SELL").

        Returns:
            Harga SL (float) atau None bila data kurang dari 6
            candle.
        """
        if len(closed_1h) < 6:
            return None
        window = closed_1h[-6:]
        if side == "BUY":
            return min(float(k[3]) for k in window) * 0.999
        return max(float(k[2]) for k in window) * 1.001

    def _tp1_for_tiktok(self, symbol, side, entry, qty, tp2_price,
                        sl_dist):
        """Hitung harga + qty TP1 mode tiktok (v1.6.0): TP1 = entry
        ± 0,9x jarak SL (bukan titik tengah seperti mode lain),
        qty = tp1_partial_pct (40% posisi, v1.5.56), di-floor ke
        stepSize. TP2 diambil dari harga TP2 yang AKTUAL — bukan
        dihitung ulang dari rumus lain. Kembalikan (harga, qty)
        atau (None, 0) bila tidak valid (fail-closed: qty <= 0,
        jarak SL <= 0, TP2 tidak di sisi benar entry, atau harga
        hasil pembulatan tick tidak lagi di antara entry dan TP2)."""
        f = self._flt(symbol)
        if qty <= 0 or sl_dist is None or sl_dist <= 0 \
                or tp2_price is None:
            return None, 0.0
        mult = self.cfg["tiktok_tp1_mult"]
        if side == "BUY":
            if not tp2_price > entry:
                return None, 0.0
            price = round_to_tick(entry + mult * sl_dist, f["tickSize"])
            if not entry < price < tp2_price:
                return None, 0.0
        else:
            if not tp2_price < entry:
                return None, 0.0
            price = round_to_tick(entry - mult * sl_dist, f["tickSize"])
            if not entry > price > tp2_price:
                return None, 0.0
        tp1_qty = floor_to_step(qty * self.cfg["tp1_partial_pct"],
                                f["stepSize"])
        if tp1_qty <= 0:
            return None, 0.0
        return price, tp1_qty

    def _evaluate_tiktok(self, ticker, side):
        """Entry mode tiktok (v1.6.0, perintah Ayah 9 Des 2026
        22:19 WIB — dokumen setup EMA 8/21/125): tren 1H (harga vs
        EMA 125 + EMA 8 vs EMA 21 + keselarasan EMA 8>EMA 21>EMA 125)
        -> pullback ke zona EMA 8-21 (1H) -> konfirmasi candle 30m
        (engulfing/pin bar, detektor yang sama seperti harian) ->
        filter funding searah, lonjakan 1H, BTC dump, market cap.
        Arah diturunkan dari tren 1H di sini (BUY bila tren naik,
        SELL bila tren turun); `side` boleh None (scan() meneruskan
        None). Tidak ada skor: semua gerbang lolos/gugur — setup
        yang lolos membawa skor 100 supaya scan() menerimanya
        tanpa tangga skor. Sizing: risiko 2% modal, SL struktural
        (swing 6 candle 1H, 0,5-4% harga), notional = risiko /
        jarak SL, margin = notional/leverage efektif (rentang
        5-10% saldo). Setup membawa tp1 (0,9x jarak SL, tutup
        40%), tp2 (1,5x jarak SL, sisa 60%), dan margin_usdt —
        entry-nya MARKET (bukan limit)."""
        symbol = ticker["symbol"]
        side = side if side is not None else "?"
        # Seleksi: volume 24 jam >= $50 jt.
        vol_24h = float(ticker["quoteVolume"])
        if vol_24h < self.cfg["tiktok_min_volume_24h_usdt"]:
            self._note_reject(symbol, side, 0,
                              "vol 24j $%.0f jt (< $%.0f jt)"
                              % (vol_24h / 1e6,
                                 self.cfg["tiktok_min_volume_24h_usdt"] / 1e6))
            return None
        # Klines: 1H untuk tren/pullback/SL (EMA 125 butuh >= 125
        # candle tutup), 30m untuk konfirmasi candle.
        try:
            k1h = self.client.klines(symbol, "1h", limit=150)
            k30m = self.client.klines(symbol, "30m", limit=30)
        except Exception as e:
            self.log.warning("%s klines gagal (%s).", symbol, e)
            self._note_reject(symbol, side, 0, "klines gagal")
            return None
        if len(k1h) < 126 or len(k30m) < 3:
            self._note_reject(symbol, side, 0,
                              "data klines kurang (EMA125)")
            return None
        closed_1h = k1h[:-1]
        cl1h = closes(closed_1h)
        price = float(ticker["lastPrice"])
        e8_1h, e21_1h, e125_1h = (ema(cl1h, 8), ema(cl1h, 21),
                                  ema(cl1h, 125))
        if e8_1h is None or e21_1h is None or e125_1h is None:
            self._note_reject(symbol, side, 0, "EMA 1H tidak tersedia")
            return None
        last_1h = last_closed(k1h)
        if last_1h is None:
            self._note_reject(symbol, side, 0,
                              "data klines kurang (EMA125)")
            return None
        # Arah dari tren 1H + keselarasan MA (gerbang keras, keputusan
        # Ayah 9 Des 2026 22:24 WIB): BUY bila harga di atas EMA 125
        # DAN EMA 8 > EMA 21 > EMA 125 (tataan bullish rapi); SELL
        # cermin. Sinyal campuran (mis. harga di atas EMA 125 tapi
        # EMA 8 di bawah EMA 21) ditolak — bukan setup tiktok.
        if price > e125_1h and e8_1h > e21_1h > e125_1h:
            side = "BUY"
        elif price < e125_1h and e8_1h < e21_1h < e125_1h:
            side = "SELL"
        else:
            self._note_reject(symbol, side, 0,
                              "tren 1H tidak searah (EMA 8/21/125)")
            return None
        # Funding SEARAH (ambang 0,10%, seperti harian): tolak hanya
        # bila funding melawan arah posisi. Funding None (premiumIndex
        # gagal) tetap lolos (fail-open).
        rate = self._funding.get(symbol)
        if rate is not None:
            if side == "SELL" and rate < -self.cfg["tiktok_funding_max_abs"]:
                self._note_reject(symbol, side, 0,
                                  "funding %.2f%% (short bayar)"
                                  % (rate * 100))
                return None
            if side == "BUY" and rate > self.cfg["tiktok_funding_max_abs"]:
                self._note_reject(symbol, side, 0,
                                  "funding +%.2f%% (long bayar)"
                                  % (rate * 100))
                return None
        # Tolak coin yang baru lonjak >40% dalam 1 jam.
        o1h = float(last_1h[1])
        spike = (abs(float(last_1h[4]) - o1h) / o1h) if o1h else 0.0
        if spike > self.cfg["tiktok_max_spike_1h_pct"]:
            self._note_reject(symbol, side, 0,
                              "lonjakan 1 jam %.0f%% (> 40%%)"
                              % (spike * 100))
            return None
        # LONG altcoin ditolak bila BTC 15m sedang dump (> 0,5%).
        if side == "BUY" and symbol != "BTCUSDT":
            btc = self._btc_15m_change()
            if btc is not None and btc < -self.cfg["tiktok_btc_dump_pct"]:
                self._note_reject(symbol, side, 0,
                                  "BTC 15m dump %.2f%%" % (btc * 100))
                return None
        # Market cap >= $50 jt (CoinGecko, seperti normal): simbol
        # tidak ada di CoinGecko -> tolak; fetch gagal / belum
        # di-cache -> fail-open (lolos filter ini).
        mc = self._market_cap(symbol)
        if mc is _MC_UNKNOWN:
            pass
        elif mc is None:
            self._note_reject(symbol, side, 0, "tidak ada di CoinGecko")
            return None
        elif mc < self.cfg["normal_min_market_cap_usdt"]:
            self._note_reject(symbol, side, 0,
                              "market cap $%.0f jt (< $%.0f jt)"
                              % (mc / 1e6,
                                 self.cfg["normal_min_market_cap_usdt"] / 1e6))
            return None
        # Pullback (1H): low candle 1H terakhir yang tutup masuk ke
        # zona EMA 8-21, dan candle itu tutup kembali di sisi benar
        # EMA 21 (zona tidak tembus). Plus: harga pernah di sisi
        # benar EMA 8 dalam 6 candle 1H terakhir — memastikan ini
        # pullback, bukan harga yang sudah lama di sisi salah EMA 8.
        last_low = float(last_1h[3])
        last_high = float(last_1h[2])
        last_close = float(last_1h[4])
        if side == "BUY":
            if not (e21_1h <= last_low <= e8_1h
                    and last_close > e21_1h):
                self._note_reject(symbol, side, 0,
                                  "tidak ada pullback ke zona EMA 8-21 (1h)")
                return None
            if not any(float(k[2]) > e8_1h for k in closed_1h[-6:]):
                self._note_reject(symbol, side, 0,
                                  "harga tidak pernah di atas EMA 8 "
                                  "(6 candle 1h)")
                return None
        else:
            if not (e8_1h <= last_high <= e21_1h
                    and last_close < e21_1h):
                self._note_reject(symbol, side, 0,
                                  "tidak ada pullback ke zona EMA 8-21 (1h)")
                return None
            if not any(float(k[3]) < e8_1h for k in closed_1h[-6:]):
                self._note_reject(symbol, side, 0,
                                  "harga tidak pernah di bawah EMA 8 "
                                  "(6 candle 1h)")
                return None
        # Konfirmasi candle (30m): candle terakhir yang tutup adalah
        # engulfing atau pin bar searah posisi — detektor
        # rejection_candle yang sama seperti harian (di sana sebagai
        # penolak di 1m, di sini sebagai syarat masuk di 30m).
        last_30m = last_closed(k30m)
        prev_30m = k30m[-3] if len(k30m) >= 3 else None
        if last_30m is None or not rejection_candle(last_30m, side,
                                                    prev_30m):
            self._note_reject(symbol, side, 0,
                              "tidak ada candle konfirmasi 30m")
            return None
        # Sizing: SL struktural (swing 6 candle 1H) 0,5-4% harga;
        # risiko 2% modal; notional = risiko / jarak SL.
        sl_price = self._tiktok_structural_sl(closed_1h, side)
        if sl_price is None:
            self._note_reject(symbol, side, 0,
                              "SL struktural tidak tersedia")
            return None
        if side == "BUY" and not sl_price < price:
            self._note_reject(symbol, side, 0, "SL di sisi salah entry")
            return None
        if side == "SELL" and not sl_price > price:
            self._note_reject(symbol, side, 0, "SL di sisi salah entry")
            return None
        sl_dist = abs(price - sl_price)
        sl_pct = sl_dist / price if price else 0
        if sl_pct < self.cfg["tiktok_sl_min_pct"]:
            self._note_reject(symbol, side, 0,
                              "jarak SL %.2f%% (terlalu dekat, min %.2f%%)"
                              % (sl_pct * 100,
                                 self.cfg["tiktok_sl_min_pct"] * 100))
            return None
        if sl_pct > self.cfg["tiktok_sl_max_pct"]:
            self._note_reject(symbol, side, 0,
                              "jarak SL %.2f%% (terlalu jauh, maks %.2f%%)"
                              % (sl_pct * 100,
                                 self.cfg["tiktok_sl_max_pct"] * 100))
            return None
        risk = self.state["virtual_balance"] * self.cfg["tiktok_risk_pct"]
        notional = risk / sl_pct
        f = self._flt(symbol)
        qty = floor_to_step(notional / price, f["stepSize"])
        if qty <= 0 or qty < f["minQty"]:
            self._note_reject(symbol, side, 0, "qty < minQty")
            return None
        notional = qty * price
        if notional < f["minNotional"]:
            self._note_reject(symbol, side, 0, "notional < minNotional")
            return None
        if sl_dist * qty < 0.30:
            self._note_reject(symbol, side, 0, "SL terlalu rapat (< $0,30)")
            return None
        # v1.5.47: leverage efektif = min(maks simbol, max_leverage)
        # — dibaca MALAS dari leverageBracket hanya di titik ini
        # (setup sudah lolos semua gerbang). Margin dihitung dari
        # leverage efektif SEBELUM cek rentang margin.
        lev = self._effective_leverage(symbol)
        margin = notional / lev
        # v1.6.0: margin tiktok jadi RENTANG 5-10% saldo virtual
        # (seperti harian v1.5.58): margin di bawah 5% saldo
        # (posisi terlalu kecil) atau di atas 10% saldo (terlalu
        # besar) dilewati — dengan risiko 2%, rentang ini membatasi
        # jarak SL efektif menjadi ~1-2% pada leverage 20x.
        saldo_virtual = self.state["virtual_balance"]
        margin_min = saldo_virtual * self.cfg["tiktok_margin_min_pct"]
        margin_max = saldo_virtual * self.cfg["tiktok_margin_max_pct"]
        if margin < margin_min:
            self._note_reject(symbol, side, 0,
                              "margin $%.2f (di bawah %.0f%% saldo = $%.2f) "
                              "di leverage %dx (maks simbol)"
                              % (margin,
                                 self.cfg["tiktok_margin_min_pct"] * 100,
                                 margin_min, lev))
            return None
        if margin > margin_max:
            self._note_reject(symbol, side, 0,
                              "margin $%.2f (di atas %.0f%% saldo = $%.2f) "
                              "di leverage %dx (maks simbol)"
                              % (margin,
                                 self.cfg["tiktok_margin_max_pct"] * 100,
                                 margin_max, lev))
            return None
        # TP2 = 1,5x jarak SL; TP1 = 0,9x jarak SL (bukan titik
        # tengah). Fail-closed: TP1 hasil pembulatan tick tidak lagi
        # di antara entry dan TP2 -> setup ditolak.
        if side == "BUY":
            sl = round_to_tick(sl_price, f["tickSize"])
            tp2 = round_to_tick(price + self.cfg["tiktok_tp2_mult"] * sl_dist,
                                f["tickSize"])
        else:
            sl = round_to_tick(sl_price, f["tickSize"])
            tp2 = round_to_tick(price - self.cfg["tiktok_tp2_mult"] * sl_dist,
                                f["tickSize"])
        tp1, _tp1_qty = self._tp1_for_tiktok(symbol, side, price, qty,
                                            tp2, sl_dist)
        if tp1 is None:
            self._note_reject(symbol, side, 0,
                              "TP1 tidak valid (di luar entry-TP2)")
            return None
        if (side == "BUY" and not (price < tp1 < tp2)) or \
                (side == "SELL" and not (price > tp1 > tp2)):
            self._note_reject(symbol, side, 0,
                              "TP1 tidak valid (di luar entry-TP2)")
            return None
        alasan = ("tren 1H EMA 8/21/125 searah; pullback zona EMA 8-21; "
                  "konfirmasi 30m; SL struktural %.2f%% (risiko $%.2f, "
                  "margin $%.2f @%dx, TP1 0,9x SL, TP2 1,5x SL)"
                  % (sl_pct * 100, risk, margin, lev))
        if rate is not None:
            alasan += "; funding %+.3f%%" % (rate * 100)
        alasan += "; vol 24j $%.0f jt" % (vol_24h / 1e6)
        return {"symbol": symbol, "side": side, "entry": price,
                "tp": tp2, "sl": sl, "qty": qty, "score": 100,
                "alasan": alasan, "tiktok": True,
                "tp1_price": tp1, "tp2_price": tp2,
                "tp1_qty": floor_to_step(qty * self.cfg["tp1_partial_pct"],
                                         f["stepSize"]),
                "risk_usdt": risk, "margin_usdt": margin,
                "sl_dist": sl_dist, "leverage": lev}

    def _evaluate_harian(self, ticker, side):
        """Entry mode harian (SOP Trading Futures Kripto Harian, v1.5.7).
        Top-down: bias 1H & 15m (EMA 50/200 + korelasi BTC)
        -> eksekusi 5m & 1m (pullback EMA 21, MACD, RSI, rejection).
        Arah sejak v1.5.46 (perintah Ayah 30 Nov 2026 14:18 WIB —
        IKUT TREN): BUY bila tren 1H naik, SELL bila tren 1H turun;
        arah diturunkan dari tren 1H di sini (bukan dari tanda
        perubahan 24 jam seperti v1.5.44 ke bawah). `side` boleh
        None (scan() meneruskan None untuk harian); sisi usang yang
        diteruskan pemanggil diabaikan — derivasi tren yang menang.
        Sizing SOP bagian 4: risiko 2% modal, SL = 1,5x ATR(14) 15m
        (min 0,15%), notional = risiko / jarak SL, margin =
        notional/leverage efektif (v1.5.47: min maks simbol,
        max_leverage — dulu selalu 20x).
        Setup membawa tp1 (titik tengah entry-TP2, tutup 40%,
        v1.5.56), tp2 (RR 1:2, sisa 60%), dan margin_usdt —
        entry-nya LIMIT (bukan market)."""
        symbol = ticker["symbol"]
        # `side` boleh None (scan() harian meneruskan None); '?' untuk
        # penolakan sebelum arah diturunkan dari tren 1H.
        side = side if side is not None else "?"
        # Seleksi SOP bagian 1: volume 24 jam >= $50 jt.
        vol_24h = float(ticker["quoteVolume"])
        if vol_24h < self.cfg["harian_min_volume_24h_usdt"]:
            self._note_reject(symbol, side, 0,
                              "vol 24j $%.0f jt (< $%.0f jt)"
                              % (vol_24h / 1e6,
                                 self.cfg["harian_min_volume_24h_usdt"] / 1e6))
            return None
        # Klines diambil DULU (v1.5.46): arah harian diturunkan dari
        # tren 1H, jadi klines 1H dibutuhkan SEBELUM gerbang funding
        # (yang arahnya bergantung pada sisi). Fetch tetap sekali per
        # kandidat — tidak ada fetch ganda.
        try:
            k1h = self.client.klines(symbol, "1h", limit=250)
            k15 = self.client.klines(symbol, "15m", limit=250)
            k5m = self.client.klines(symbol, "5m", limit=60)
            k1m = self.client.klines(symbol, "1m", limit=30)
        except Exception as e:
            self.log.warning("%s klines gagal (%s).", symbol, e)
            self._note_reject(symbol, side, 0, "klines gagal")
            return None
        if len(k1h) < 201 or len(k15) < 201 or len(k5m) < 40 or len(k1m) < 10:
            self._note_reject(symbol, side, 0, "data klines kurang (EMA200)")
            return None
        cl1h = closes(k1h[:-1])
        price = float(k1m[-1][4])
        # Bias 1H dilunakkan (v1.5.15): cukup arah EMA 50 vs EMA 200
        # (v1.5.12: VWAP-24j dibuang dari bias; VWAP tetap dipakai
        # manual close "tembus VWAP" lewat _vwap_24h).
        e50_1h, e200_1h = ema(cl1h, 50), ema(cl1h, 200)
        if e50_1h is None or e200_1h is None:
            self._note_reject(symbol, side, 0, "EMA 1H tidak tersedia")
            return None
        # Arah dari tren 1H (v1.5.46, perintah Ayah 30 Nov 2026 14:18
        # WIB — harian IKUT TREN): BUY bila tren 1H naik (EMA50 di
        # atas EMA200, pisah >= ambang, harga di atas EMA50), SELL
        # bila tren 1H turun (kebalikannya). Dulu (v1.5.44 ke bawah)
        # arah dari tanda perubahan 24 jam — naik -> SELL, turun ->
        # BUY (fade) — dan gerbang bias hanya mengonfirmasi; 30 Nov
        # 2026 ~70% kandidat gugur di "harga di sisi salah EMA50
        # 1H" karena tren 1H penggerak besar masih searah
        # gerakannya. Pisah EMA < ambang (v1.5.37, Opsi A) atau tren
        # dan harga tidak searah -> tolak "bias 1H lemah".
        sep_1h = abs(e50_1h - e200_1h) / price if price else 0.0
        if sep_1h < self.cfg["harian_bias_min_sep_pct"]:
            self._note_reject(symbol, side, 0,
                              "bias 1H lemah, pisah EMA %.2f%% < %.2f%%"
                              % (sep_1h * 100,
                                 self.cfg["harian_bias_min_sep_pct"] * 100))
            return None
        if e50_1h > e200_1h and price > e50_1h:
            side = "BUY"
        elif e50_1h < e200_1h and price < e50_1h:
            side = "SELL"
        else:
            self._note_reject(symbol, side, 0,
                              "bias 1H lemah (tren 1H dan harga tidak "
                              "searah)")
            return None
        # Funding SOP bagian 1, SEARAH (v1.5.10, perintah Ayah
        # 22 Nov 2026 15:54 WIB): tolak hanya bila funding melawan
        # arah posisi (kita yang bayar). Funding positif dibayar long
        # ke short — jadi SHORT saat funding positif justru MENERIMA,
        # dan LONG saat funding negatif juga MENERIMA. Aturan lama
        # (|funding| > 0,03% dua arah) menolak 9 dari 16 kandidat di
        # scan 22 Nov 14:43 WIB, padahal sebagian besar hanya
        # merugikan satu arah. Funding None (premiumIndex gagal)
        # tetap lolos seperti sebelumnya (fail-open). Pola sama dengan
        # filter funding mode normal (threshold di sana +-0,5%).
        # Sejak v1.5.46 gerbang ini memakai sisi turunan tren 1H.
        rate = self._funding.get(symbol)
        if rate is not None:
            if side == "SELL" and rate < -self.cfg["harian_funding_max_abs"]:
                self._note_reject(symbol, side, 0,
                                  "funding %.2f%% (short bayar)"
                                  % (rate * 100))
                return None
            if side == "BUY" and rate > self.cfg["harian_funding_max_abs"]:
                self._note_reject(symbol, side, 0,
                                  "funding +%.2f%% (long bayar)"
                                  % (rate * 100))
                return None
        # Tolak coin yang baru lonjak >40% dalam 1 jam (fase distribusi).
        last_1h = last_closed(k1h)
        if last_1h is not None:
            o1h = float(last_1h[1])
            spike = (abs(float(last_1h[4]) - o1h) / o1h) if o1h else 0.0
            if spike > self.cfg["harian_max_spike_1h_pct"]:
                self._note_reject(symbol, side, 0,
                                  "lonjakan 1 jam %.0f%% (> 40%%)" % (spike * 100))
                return None
        # Pengaman bias (v1.5.46): gerbang bias lama dipertahankan —
        # untuk harian harus lolos oleh konstruksi (arah diturunkan
        # dari tren yang sama di atas); bila entah bagaimana tidak
        # cocok, tetap tolak seperti sebelumnya.
        if side == "BUY" and not (price > e50_1h):
            self._note_reject(symbol, side, 0,
                              "harga di sisi salah EMA50 1H")
            return None
        if side == "SELL" and not (price < e50_1h):
            self._note_reject(symbol, side, 0,
                              "harga di sisi salah EMA50 1H")
            return None
        # Bias 15m DIBUANG (v1.5.16, perintah Ayah 22 Nov 2026 20:41
        # WIB): gerbang 15m jadi pembunuh #1 (34% dari 200 Tolak di
        # 20:04-20:11 WIB) sesudah v1.5.15 — tiap pelonggaran
        # memindahkan bottleneck ke gerbang berikutnya. Bias kini
        # hanya arah tren 1H (EMA50 vs EMA200); 15m tetap dipakai
        # untuk ATR(14) SL.
        score, alasan = 70, []
        if side == "BUY":
            if not (e50_1h > e200_1h):
                self._note_reject(symbol, side, 0,
                                  "bias 1H tidak long (EMA)")
                return None
            alasan.append("bias 1H long (EMA50>EMA200)")
            # Korelasi BTC SOP bagian 3A: jangan long altcoin saat BTC dump.
            if symbol != "BTCUSDT":
                btc = self._btc_15m_change()
                if btc is not None and btc < -self.cfg["harian_btc_dump_pct"]:
                    self._note_reject(symbol, side, score,
                                      "BTC 15m dump %.2f%%" % (btc * 100))
                    return None
        else:  # SELL
            if not (e50_1h < e200_1h):
                self._note_reject(symbol, side, 0,
                                  "bias 1H tidak short (EMA)")
                return None
            alasan.append("bias 1H short (EMA50<EMA200)")
        # Eksekusi 5m: pullback ke EMA 21 + MACD + RSI.
        cl5m = closes(k5m[:-1])
        e21_5m = ema(cl5m, 21)
        if e21_5m is None:
            self._note_reject(symbol, side, 0, "EMA21 5m tidak tersedia")
            return None
        pull = abs(price - e21_5m) / price if price else 1.0
        if pull > self.cfg["harian_pullback_max_pct"]:
            self._note_reject(symbol, side, score,
                              "jauh dari EMA21 5m (%.2f%%)" % (pull * 100))
            return None
        alasan.append("pullback EMA21 5m (%.2f%%)" % (pull * 100))
        if pull <= 0.001:
            score += 5
            alasan.append("pullback rapat (+5)")
        m = macd(cl5m)
        if m is None:
            self._note_reject(symbol, side, 0, "MACD 5m tidak tersedia")
            return None
        _, _, hist = m
        if len(hist) < 2:
            self._note_reject(symbol, side, 0, "histogram MACD kurang")
            return None
        # SOP bagian 3B: histogram MACD mulai berbalik arah.
        if side == "BUY" and not (hist[-1] > hist[-2]):
            self._note_reject(symbol, side, score, "histogram MACD belum naik")
            return None
        if side == "SELL" and not (hist[-1] < hist[-2]):
            self._note_reject(symbol, side, score, "histogram MACD belum turun")
            return None
        alasan.append("MACD 5m berbalik arah")
        rsi_5m = rsi(cl5m, self.cfg["rsi_period"])
        if rsi_5m is None:
            self._note_reject(symbol, side, 0, "RSI 5m tidak tersedia")
            return None
        if side == "BUY" and rsi_5m >= 70:
            self._note_reject(symbol, side, score, "RSI 5m %.0f (>= 70)" % rsi_5m)
            return None
        if side == "SELL" and rsi_5m <= 30:
            self._note_reject(symbol, side, score, "RSI 5m %.0f (<= 30)" % rsi_5m)
            return None
        alasan.append("RSI 5m %.0f" % rsi_5m)
        # Eksekusi 1m: candle rejection + lonjakan volume > 2x.
        last_1m = last_closed(k1m)
        prev_1m = k1m[-3] if len(k1m) >= 3 else None
        if last_1m is None or not rejection_candle(last_1m, side, prev_1m):
            self._note_reject(symbol, side, score,
                              "tidak ada candle rejection 1m")
            return None
        vols = [float(k[5]) for k in k1m[-7:-2]]
        vol_now = float(last_1m[5])
        vol_avg = sum(vols) / len(vols) if vols else 0.0
        if not vol_avg or vol_now <= 2.0 * vol_avg:
            self._note_reject(symbol, side, score,
                              "volume rejection tidak melonjak (%.1fx)"
                              % (vol_now / vol_avg if vol_avg else 0))
            return None
        alasan.append("rejection 1m + vol %.1fx" % (vol_now / vol_avg))
        if vol_now > 3.0 * vol_avg:
            score += 5
            alasan.append("vol melonjak >3x (+5)")
        alasan.append("vol 24j $%.0f jt" % (vol_24h / 1e6))
        if rate is not None:
            alasan.append("funding %+.3f%%" % (rate * 100))
        # Sizing SOP bagian 4: SL = 1,5x ATR(14) 15m (min 0,15% harga);
        # risiko 2% modal; notional = risiko / jarak SL.
        atr15 = atr(k15[:-1], self.cfg["rsi_period"])
        if atr15 is None or atr15 <= 0:
            self._note_reject(symbol, side, score, "ATR 15m tidak tersedia")
            return None
        sl_dist = max(self.cfg["harian_sl_atr_mult"] * atr15,
                      self.cfg["harian_sl_min_pct"] * price)
        risk = self.state["virtual_balance"] * self.cfg["harian_risk_pct"]
        sl_pct = sl_dist / price if price else 0
        if sl_pct <= 0:
            self._note_reject(symbol, side, score, "jarak SL nol")
            return None
        notional = risk / sl_pct
        f = self._flt(symbol)
        qty = floor_to_step(notional / price, f["stepSize"])
        if qty <= 0 or qty < f["minQty"]:
            self._note_reject(symbol, side, score, "qty < minQty")
            return None
        notional = qty * price
        if notional < f["minNotional"]:
            self._note_reject(symbol, side, score, "notional < minNotional")
            return None
        if sl_dist * qty < 0.30:
            self._note_reject(symbol, side, score, "SL terlalu rapat (< $0,30)")
            return None
        # v1.5.47 (perintah Ayah 30 Nov 2026 ~14:49 WIB): leverage
        # efektif = min(maks simbol, max_leverage) — dibaca MALAS
        # dari leverageBracket hanya di titik ini (setup sudah lolos
        # semua gerbang). Margin dihitung dari leverage efektif
        # SEBELUM cek batas margin: simbol 5x (mis. METUSDT) butuh
        # margin 4x lipat dibanding 20x dan langsung ditolak di
        # sini dengan alasan jelas, tanpa memanggil Binance.
        lev = self._effective_leverage(symbol)
        margin = notional / lev
        # v1.5.58 (perintah Ayah 6 Des 2026 13:34 WIB): margin harian
        # jadi RENTANG 5-10% saldo virtual (dulu batas tetap $10,
        # v1.5.11): margin di bawah 5% saldo (posisi terlalu kecil)
        # atau di atas 10% saldo (terlalu besar) dilewati dengan log
        # alasan — tanpa batas, dua posisi SL rapat bisa mengunci
        # margin melebihi modal dan order kedua ditolak Binance
        # sebagai error. Saldo yang dipakai = saldo virtual yang
        # sama dengan perhitungan risiko di atas. Berlaku untuk mode
        # harian (margin SOP variabel); mode normal margin-nya
        # tetap $2,50 jadi tidak pernah kena aturan ini.
        saldo_virtual = self.state["virtual_balance"]
        margin_min = saldo_virtual * self.cfg["harian_margin_min_pct"]
        margin_max = saldo_virtual * self.cfg["harian_margin_max_pct"]
        if margin < margin_min:
            self._note_reject(symbol, side, score,
                              "margin $%.2f (di bawah %.0f%% saldo = $%.2f) "
                              "di leverage %dx (maks simbol)"
                              % (margin,
                                 self.cfg["harian_margin_min_pct"] * 100,
                                 margin_min, lev))
            return None
        if margin > margin_max:
            self._note_reject(symbol, side, score,
                              "margin $%.2f (di atas %.0f%% saldo = $%.2f) "
                              "di leverage %dx (maks simbol)"
                              % (margin,
                                 self.cfg["harian_margin_max_pct"] * 100,
                                 margin_max, lev))
            return None
        # TP2 tetap RR 1:2 dari jarak SL. TP1 (v1.5.48, perintah Ayah
        # 30 Nov 2026 15:23 WIB) = TITIK TENGAH entry-TP2 — dulu
        # target profit tetap $0,80 (v1.5.27, harga TP1 = entry ±
        # ($0,80 / qty final)), kini 1x jarak SL. TP1 diturunkan
        # dari harga TP2 yang BARU dihitung di sini (bukan dari
        # rumus lain). Fail-closed: qty nol, TP2 tidak valid, atau
        # TP1 hasil pembulatan tick tidak lagi di antara entry dan
        # TP2 -> setup ditolak, jangan buat TP1.
        if side == "BUY":
            sl = round_to_tick(price - sl_dist, f["tickSize"])
            tp2 = round_to_tick(price + self.cfg["harian_tp2_rr"] * sl_dist,
                                f["tickSize"])
        else:
            sl = round_to_tick(price + sl_dist, f["tickSize"])
            tp2 = round_to_tick(price - self.cfg["harian_tp2_rr"] * sl_dist,
                                f["tickSize"])
        tp1, _tp1_qty = self._tp1_for(symbol, side, price, qty, tp2)
        if tp1 is None:
            self._note_reject(symbol, side, score,
                              "TP1 tidak valid (di luar entry-TP2)")
            return None
        if (side == "BUY" and not (price < tp1 < tp2)) or \
                (side == "SELL" and not (price > tp1 > tp2)):
            self._note_reject(symbol, side, score,
                              "TP1 tidak valid (di luar entry-TP2)")
            return None
        alasan.append("SL ATR %.2f%% (risiko $%.2f, margin $%.2f @%dx, "
                      "TP1 tengah 1x SL)"
                      % (sl_pct * 100, risk, margin, lev))
        return {"symbol": symbol, "side": side, "entry": price,
                "tp": tp2, "sl": sl, "qty": qty, "score": score,
                "alasan": "; ".join(alasan), "harian": True,
                "tp1_price": tp1, "tp2_price": tp2,
                "tp1_qty": floor_to_step(qty * self.cfg["tp1_partial_pct"],
                                         f["stepSize"]),
                "risk_usdt": risk, "margin_usdt": margin,
                "sl_dist": sl_dist, "leverage": lev}


    def _reset_harian_day(self):
        """Reset penghitung harian SOP (statistik trade/hari + SL
        beruntun) bila sudah ganti hari WIB. Hanya jalan di mode
        harian. v1.5.18: penghitung trade bukan lagi cap — hanya
        statistik, scan tidak lagi dibatasi jumlah trade/hari."""
        if not self._harian():
            return
        today = now_wib().strftime("%Y-%m-%d")
        if self.state.get("harian_day") != today:
            self.state["harian_day"] = today
            self.state["harian_trades_today"] = 0
            self.state["harian_consec_sl"] = 0

    def _reset_tiktok_day(self):
        """Reset penghitung harian tiktok (statistik trade/hari + SL
        beruntun) bila sudah ganti hari WIB. Hanya jalan di mode
        tiktok. Pola yang sama seperti _reset_harian_day; counter
        SL beruntun dipakai circuit breaker di scan()."""
        if not self._tiktok():
            return
        today = now_wib().strftime("%Y-%m-%d")
        if self.state.get("tiktok_day") != today:
            self.state["tiktok_day"] = today
            self.state["tiktok_trades_today"] = 0
            self.state["tiktok_consec_sl"] = 0

    def _check_pending_entries(self):
        """Cek order LIMIT entry (mode harian DAN mode normal v1.7.7)
        yang menunggu fill.
        - Terisi (posisi muncul di positionRisk): batalkan sisa order
          limit bila masih ada, buat state posisi berflag harian,
          pasang TP2+SL algo + TP1 limit reduce-only 40%, hitung
          1 trade harian.
        - Belum terisi > 10 mnt: batalkan, hapus pending.
        - Hilang tanpa posisi: dibatalkan dari luar — hapus pending."""
        pending = self.state.setdefault("pending_entries", {})
        if not pending:
            return
        try:
            positions = {p["symbol"]: p for p in self.get_positions()}
        except Exception as e:
            self.log.warning("cek pending entry gagal (positionRisk): %s", e)
            return
        for symbol, pe in list(pending.items()):
            pos = positions.get(symbol)
            if pos is not None:
                # Terisi — batalkan sisa limit (bila masih NEW) supaya
                # tidak menambah qty ke posisi yang sudah ada.
                try:
                    for o in self.client.open_orders(symbol):
                        if str(o.get("orderId")) == str(pe["order_id"]):
                            self.client.cancel_order(symbol, o["orderId"])
                            self.log.info("%s sisa limit entry dibatalkan "
                                        "(sudah terisi).", symbol)
                except Exception as e:
                    self.log.warning("%s batal sisa limit gagal (%s).",
                                     symbol, e)
                f = self._flt(symbol)
                qty = pos["qty"]
                tp1_qty = floor_to_step(qty * self.cfg["tp1_partial_pct"],
                                        f["stepSize"])
                st = {
                    "entry_time": now_wib().isoformat(),
                    "entry_order_id": pe["order_id"],
                    "peak": pos["pnl"],
                    "breakeven_done": False,
                    "tp_price": pe["tp2_price"],
                    "sl_price": pe["sl_price"],
                    "tp1_price": pe["tp1_price"],
                    "tp1_qty": tp1_qty,
                    "tp2_price": pe["tp2_price"],
                    "risk_usdt": pe["risk_usdt"],
                    "margin_usdt": pe["margin_usdt"],
                    "qty_open": qty,
                    "harian": pe.get("mode", "harian") == "harian",
                    "scalp": False,
                    "entry_price": pos["entry"],
                    "qty": qty,
                    "side": pos["side"],
                }
                # v1.5.31 (lubang 1, jalur fill): bila state sudah punya
                # entry untuk simbol ini (mis. posisi dibuka dari luar
                # lalu tutup saat limit menunggu), JANGAN timpa
                # entry_time-nya — pertahankan yang terawal supaya
                # rekonsiliasi nanti membaca fill sejak entry lama dan
                # tutup lama tidak hilang dari catatan.
                old = self.state["positions"].get(symbol)
                if old is not None and old.get("entry_time"):
                    st["entry_time"] = old["entry_time"]
                    self.log.info("%s limit TERISI tapi state lama masih "
                                  "ada — entry_time terawal %s dipertahankan "
                                  "(tutup lama ikut tercatat saat posisi ini "
                                  "tutup).", symbol, st["entry_time"])
                self.state["positions"][symbol] = st
                if pe.get("mode", "harian") == "harian":
                    self.state["harian_trades_today"] = \
                        self.state.get("harian_trades_today", 0) + 1
                    self.log.info("%s limit entry TERISI @%s qty %s — trade "
                                  "harian #%d hari ini.",
                                  symbol, pos["entry"], qty,
                                  self.state["harian_trades_today"])
                else:
                    self.log.info("%s limit entry TERISI @%s qty %s "
                                  "(mode normal).",
                                  symbol, pos["entry"], qty)
                del pending[symbol]
                # TP2 + SL algo SEGERA (TP algo = TP2, closePosition).
                ok = self.ensure_tp_sl(pos, pe["tp2_price"], pe["sl_price"])
                if not ok:
                    self.log.error("KRITIS: %s terisi TANPA TP/SL "
                                   "terverifikasi. Dicoba lagi tiap tick.",
                                   symbol)
                # TP1: limit reduce-only 40% qty (sebagian posisi).
                # v1.5.32: lewat _place_tp1_limit (cancel-first) — bila
                # race manage sebelum fill sempat memasang TP1 mode
                # normal yang salah harga, limit itu dibatalkan dulu
                # sebelum TP1 yang benar dipasang.
                if not self.cfg["read_only"] and tp1_qty > 0:
                    self._place_tp1_limit(symbol, pos["side"],
                                          pe["tp1_price"], tp1_qty)
                self._save_state()
                continue
            # Belum ada posisi: cek umur order (normal 30 mnt,
            # harian 10 mnt; pending lama tanpa "mode" = harian).
            timeout = (self.cfg["normal_limit_entry_timeout_minutes"]
                       if pe.get("mode") == "normal"
                       else self.cfg["harian_limit_entry_timeout_minutes"])
            age_min = (ts_ms() - pe["placed_ms"]) / 60000.0
            if age_min >= timeout:
                try:
                    self.client.cancel_order(symbol, pe["order_id"])
                except Exception as e:
                    self.log.warning("%s batal limit kedaluwarsa gagal (%s).",
                                     symbol, e)
                del pending[symbol]
                self.log.info("%s limit entry kedaluwarsa (%.0f mnt, tidak "
                              "terisi) — dibatalkan.", symbol, age_min)
                self._save_state()

    def _set_leverage(self, symbol, lev):
        """Set leverage efektif sebelum entry (v1.5.47). -4028
        'already exist' = leverage sudah terpasang, sukses (seperti
        -4046 pada set_margin_type). Gagal lain -> False; pemanggil
        batal buka (fail-closed — entry di leverage yang salah akan
        gagal -2027 juga).

        Args:
            symbol: Simbol Binance.
            lev: Leverage efektif (min maks simbol, max_leverage).

        Returns:
            True bila leverage sudah sesuai (diset atau sudah ada)."""
        try:
            self.client.set_leverage(symbol, lev)
            return True
        except Exception as e:
            if "-4028" in str(e) and "already exist" in str(e):
                self.log.info("%s leverage sudah %dx.", symbol, lev)
                return True
            self.log.error("%s batal buka: set leverage %dx gagal (%s).",
                           symbol, lev, e)
            return False

    def open_position(self, setup):
        """Buka posisi — mode Normal/Harian pakai LIMIT (v1.7.7),
        TikTok/Scalp market — lalu PASANG TP/SL SEGERA + verifikasi
        aktif (untuk LIMIT: sesudah fill, di _check_pending_entries)."""
        symbol = setup["symbol"]
        if self.cfg["read_only"]:
            self.log.info("[BACA-SAJA] Setup A-grade %s %s (skor %d) ditemukan — "
                          "tidak dibuka (baca-saja).", symbol, setup["side"],
                          setup["score"])
            return False
        # v1.7.0: saklar entry (fase verifikasi live) — pengaman
        # kedua sesudah gerbang scan(), sejajar baca-saja di atas.
        if not self.cfg["entries_enabled"]:
            self.log.info("[ENTRY MATI] Setup A-grade %s %s (skor %d) "
                          "ditemukan — tidak dibuka "
                          "(MONITOR_ENTRIES_ENABLED=false).",
                          symbol, setup["side"], setup["score"])
            return False
        # v1.7.3 (live): pengaman kedua gerbang sinkron scan() —
        # jangan buka posisi sebelum sinkron wallet + posisi
        # pernah berhasil sejak start (fail-closed).
        if not self._sinkron_berhasil():
            self.log.info("[SINKRON GAGAL] Setup A-grade %s %s "
                          "(skor %d) ditemukan — tidak dibuka, "
                          "entry ditahan sampai sinkron "
                          "wallet/posisi berhasil.",
                          symbol, setup["side"], setup["score"])
            return False
        # Pengaman duplikat: jangan buka simbol yang sudah dipegang —
        # order market kedua akan BERGABUNG ke posisi yang sama dan
        # melipatgandakan notional + risiko SL.
        # v1.5.31 (lubang 3): pembacaan posisi gagal = fail-CLOSED.
        # Dulu except mengeset held = set() (fail-open): bila
        # positionRisk error sesaat, cek duplikat dilewati seluruhnya.
        try:
            held = {p["symbol"] for p in self.get_positions()}
        except Exception as e:
            self.log.error("%s batal buka: posisi tidak bisa dibaca (%s) — "
                           "fail-closed, jangan buka dalam gelap.", symbol, e)
            return False
        if symbol in held:
            self.log.warning("%s sudah dipegang — batal buka (hindari "
                             "duplikat posisi).", symbol)
            return False
        # Pengaman maks posisi: baca ulang JUMLAH posisi sesaat sebelum
        # kirim order — cek di awal tick bisa kedaluwarsa bila dua proses
        # jalan bersamaan (misal saat redeploy overlap), seperti
        # USELESSUSDT 21 Nov 2026 17:01 WIB yang membuat posisi jadi 3.
        if len(held) >= self._max_positions():
            self.log.warning("%s batal buka: posisi sudah %d (maks %d) — "
                             "cek ulang sebelum order.", symbol, len(held),
                             self._max_positions())
            return False
        # v1.5.31 (lubang 1): posisi lama yang tutup tapi belum
        # tercatat (tutup sesudah bacaan posisi terakhir di tick ini,
        # mis. TP/SL kena saat scan) JANGAN ditimpa entry_time-nya —
        # catat dulu tutup lamanya, baru buka yang baru. Bila tutup
        # lama masuk pending_close, jeda 30 mnt sudah di-seed dan cek
        # cooldown di bawah akan menolak buka ini; bila userTrades
        # gagal, jangan buka dalam gelap.
        if symbol in self.state["positions"]:
            old = self.state["positions"].pop(symbol)
            res = self._reconcile_one(symbol, old)
            if res != "recorded":
                self.log.warning("%s batal buka: tutup lama belum tercatat "
                                 "(%s).", symbol, res)
                self._save_state()
                return False
        # Jeda re-entry sesudah tutup rugi berlaku seragam (lihat
        # _evaluate; pengecualian take5 dihapus v1.5.23).
        if self._in_loss_cooldown(symbol):
            self.log.warning("%s masih dalam jeda re-entry sesudah tutup "
                             "rugi — batal buka.", symbol)
            return False
        if self._in_close_cooldown(symbol):
            self.log.warning("%s masih dalam jeda 30 mnt sesudah tutup — "
                             "batal buka.", symbol)
            return False
        if setup.get("harian"):
            # Mode harian (SOP): entry LIMIT (maker) + Isolated Margin.
            # Order limit dicatat sebagai pending; fill-nya dicek tiap
            # tick oleh _check_pending_entries (TP1/TP2/SL dipasang di
            # sana, sesudah posisi benar-benar terisi).
            margin = setup.get("margin_usdt", self.cfg["margin_usdt"])
            if self.state["virtual_balance"] < margin:
                self.log.error("%s batal buka: %s %.2f < margin "
                               "SOP $%.2f.", symbol, self._label_saldo(),
                               self.state["virtual_balance"], margin)
                return False
            try:
                self.client.set_margin_type(symbol, "ISOLATED")
            except Exception as e:
                # -4046 = sudah Isolated (sukses); gagal lain = lanjut
                # dengan Cross + peringatan di log.
                if "-4046" in str(e):
                    self.log.info("%s sudah Isolated.", symbol)
                else:
                    self.log.warning("%s set Isolated gagal (%s) — lanjut "
                                     "dengan mode margin yang ada.", symbol, e)
            # v1.5.47: set leverage efektif (min maks simbol,
            # max_leverage) sebelum entry — simbol 5x (mis. METUSDT)
            # ditolak Binance -2027 bila dibuka di 20x.
            lev = setup.get("leverage", self.cfg["max_leverage"])
            if not self._set_leverage(symbol, lev):
                return False
            f = self._flt(symbol)
            entry = round_to_tick(setup["entry"], f["tickSize"])
            qty = floor_to_step(setup["qty"], f["stepSize"])
            try:
                r = self.client.place_order(
                    symbol=symbol, side=setup["side"], type="LIMIT",
                    quantity=fmt_qty(qty, f["stepSize"]),
                    price=fmt_price(entry, f["tickSize"]),
                    timeInForce="GTC", **self._ps_params(setup["side"]))
            except Exception as e:
                self.log.error("%s limit entry gagal: %s", symbol, e)
                self._tangani_galat_4061(e)
                self._note_entry_failed_2027(symbol, e)
                return False
            self.state.setdefault("pending_entries", {})[symbol] = {
                "mode": "harian",
                "side": setup["side"], "qty": qty, "price": entry,
                "order_id": r.get("orderId"), "placed_ms": ts_ms(),
                "tp1_price": setup["tp1_price"],
                "tp2_price": setup["tp2_price"],
                "tp1_qty": setup["tp1_qty"],
                "sl_price": setup["sl"],
                "risk_usdt": setup["risk_usdt"],
                "margin_usdt": margin,
                "sl_dist": setup["sl_dist"],
            }
            self.log.info("%s %s LIMIT entry %s qty %s (orderId %s, "
                          "TP1 %s / TP2 %s / SL %s, margin $%.2f) — menunggu "
                          "fill.", symbol, setup["side"], entry, qty,
                          r.get("orderId"), setup["tp1_price"],
                          setup["tp2_price"], setup["sl"], margin)
            self._save_state()
            return True
        if not setup.get("tiktok") and not self._scalp():
            # v1.7.7 (perintah Irma 15 Des 2026): mode Normal TIDAK
            # lagi MARKET — entry LIMIT (GTC) di harga setup["entry"]
            # (support/resistance dari _sr_ema_normal). Order dicatat
            # pending; fill-nya dicek tiap tick oleh
            # _check_pending_entries (TP2+SL algo + TP1 limit 40%
            # dipasang di sana, sesudah posisi benar-benar terisi).
            # TikTok dan Scalp tetap MARKET seperti dulu.
            lev = setup.get("leverage", self.cfg["max_leverage"])
            if not self._set_leverage(symbol, lev):
                return False
            f = self._flt(symbol)
            entry = round_to_tick(setup["entry"], f["tickSize"])
            qty = floor_to_step(setup["qty"], f["stepSize"])
            tp1_price, tp1_qty = self._tp1_for(
                symbol, setup["side"], entry, qty, setup["tp"])
            try:
                r = self.client.place_order(
                    symbol=symbol, side=setup["side"], type="LIMIT",
                    quantity=fmt_qty(qty, f["stepSize"]),
                    price=fmt_price(entry, f["tickSize"]),
                    timeInForce="GTC", **self._ps_params(setup["side"]))
            except Exception as e:
                self.log.error("%s limit entry gagal: %s", symbol, e)
                self._tangani_galat_4061(e)
                self._note_entry_failed_2027(symbol, e)
                return False
            self.state.setdefault("pending_entries", {})[symbol] = {
                "mode": "normal",
                "side": setup["side"], "qty": qty, "price": entry,
                "order_id": r.get("orderId"), "placed_ms": ts_ms(),
                "tp1_price": tp1_price,
                "tp2_price": setup["tp"],
                "tp1_qty": tp1_qty,
                "sl_price": setup["sl"],
                "risk_usdt": abs(entry - setup["sl"]) * qty,
                "margin_usdt": setup.get("margin_usdt",
                                         self.cfg["margin_usdt"]),
                "sl_dist": abs(entry - setup["sl"]),
            }
            self.log.info("%s %s LIMIT entry %s qty %s (orderId %s, "
                          "TP %s / SL %s, margin $%.2f) — menunggu fill "
                          "(maks %d mnt).",
                          symbol, setup["side"], entry, qty,
                          r.get("orderId"), setup["tp"], setup["sl"],
                          setup.get("margin_usdt", self.cfg["margin_usdt"]),
                          self.cfg["normal_limit_entry_timeout_minutes"])
            self._save_state()
            return True
        # v1.5.47: set leverage efektif (min maks simbol,
        # max_leverage) sebelum entry — simbol 5x (mis. METUSDT)
        # ditolak Binance -2027 bila dibuka di 20x.
        lev = setup.get("leverage", self.cfg["max_leverage"])
        if not self._set_leverage(symbol, lev):
            return False
        f = self._flt(symbol)
        try:
            r = self.client.place_order(
                symbol=symbol,
                side=setup["side"], type="MARKET",
                quantity=fmt_qty(setup["qty"], f["stepSize"]),
                **self._ps_params(setup["side"]))
            self.log.info("%s %s dibuka market qty %s, orderId %s, entry ~%s.",
                          symbol, setup["side"], setup["qty"],
                          r.get("orderId"), setup["entry"])
        except Exception as e:
            self.log.error("%s open gagal: %s", symbol, e)
            self._tangani_galat_4061(e)
            self._note_entry_failed_2027(symbol, e)
            return False
        # TP/SL SEGERA, tanpa langkah lain di antaranya.
        pos = {"symbol": symbol, "side": setup["side"], "qty": setup["qty"],
               "entry": setup["entry"], "mark": setup["entry"], "pnl": 0.0}
        ok = self.ensure_tp_sl(pos, setup["tp"], setup["sl"])
        if not ok:
            self.log.error("KRITIS: %s terbuka TANPA TP/SL terverifikasi. "
                           "Akan dicoba lagi tiap tick sampai berhasil.",
                           symbol)
        # TP1 mode normal (v1.5.48): limit reduce-only 40% di TITIK
        # TENGAH entry dan TP2 (setup tp) — dipasang bersama TP/SL,
        # dipasang ulang tiap tick bila hilang (manage_position ->
        # _ensure_tp1_normal). Mode tiktok (v1.6.0): TP1 = 0,9x jarak
        # SL (bukan titik tengah), dipasang ulang tiap tick bila
        # hilang (manage_position -> _manage_tiktok). TP1 gagal
        # pasang bukan KRITIS: dicoba lagi tick berikut. TP2 tidak
        # valid -> TP1 tidak dipasang.
        if setup.get("tiktok"):
            tp1_price, tp1_qty = self._tp1_for_tiktok(
                symbol, setup["side"], setup["entry"], setup["qty"],
                setup["tp"], setup["sl_dist"])
        else:
            tp1_price, tp1_qty = self._tp1_for(
                symbol, setup["side"], setup["entry"], setup["qty"],
                setup["tp"])
        if tp1_price is not None and tp1_qty > 0:
            self._place_tp1_limit(symbol, setup["side"], tp1_price, tp1_qty)
        st_pos = {
            "entry_time": now_wib().isoformat(),
            "entry_order_id": r.get("orderId"),
            "peak": 0.0,
            "breakeven_done": False,
            "tp_price": setup["tp"],
            "sl_price": setup["sl"],
            "tp1_price": tp1_price,
            "tp1_qty": tp1_qty,
            "qty_open": setup["qty"],
            "scalp": self._scalp(),
        }
        if setup.get("tiktok"):
            # Flag mode + angka risiko disimpan supaya manage_position
            # mengarahkan posisi ke _manage_tiktok (bukan jalur
            # normal) dan safety net memakai risiko setup, bukan
            # fallback sl_max_usdt.
            st_pos["tiktok"] = True
            st_pos["tp2_price"] = setup["tp2_price"]
            st_pos["risk_usdt"] = setup["risk_usdt"]
            st_pos["margin_usdt"] = setup["margin_usdt"]
            st_pos["sl_dist"] = setup["sl_dist"]
            self.state["tiktok_trades_today"] = \
                self.state.get("tiktok_trades_today", 0) + 1
            self.log.info("trade tiktok #%d hari ini.",
                          self.state["tiktok_trades_today"])
        self.state["positions"][symbol] = st_pos
        self._save_state()
        return True


    # -- rekonsiliasi fill & log simulasi ------------------------------------
    def _entry_time_from_api(self, symbol, side):
        """Cari waktu entry posisi warisan dari riwayat fill API
        (v1.5.36, perintah Ayah 28 Nov 2026 13:06 WIB): sesudah
        redeploy, state hilang sehingga entry_time posisi warisan
        tadinya diisi waktu pertama terlihat — jendela userTrades di
        _reconcile_one jadi mulai sesudah parsial pra-redeploy dan
        rugi parsial itu hilang dari net TUTUP (kasus SKYAI 28 Nov
        2026: TUTUP +0,03 padahal total -0,44). Helper ini menarik
        userTrades 24 jam terakhir, mengurutkan per waktu, lalu
        menelusuri kuantitas: fill searah posisi menambah, fill
        berlawanan mengurangi; waktu entry = transisi TERAKHIR
        kuantitas 0 -> positif (posisi sebelumnya sudah tutup penuh,
        jadi transisi itu milik posisi yang sedang terbuka).
        Kembalikan epoch ms waktu entry, atau None bila tidak
        ketemu/API gagal — pemanggil memakai waktu sekarang
        (perilaku lama) dan mencatat WARNING. Tidak pernah raise."""
        try:
            now_ms = ts_ms()
            trades = self.client.user_trades(
                symbol, start_time=now_ms - 24 * 3600 * 1000, limit=100)
        except Exception as e:
            self.log.warning("%s entry warisan dari API gagal (%s); "
                             "pakai waktu pertama terlihat.", symbol, e)
            return None
        try:
            ordered = sorted(trades, key=lambda t: int(t.get("time", 0)))
        except Exception:
            return None
        qty = 0.0
        entry_ms = None
        for t in ordered:
            try:
                q = float(t.get("qty", 0))
                ts = int(t.get("time", 0))
            except (TypeError, ValueError):
                continue
            if q <= 0 or ts <= 0:
                continue
            before = qty
            if t.get("side") == side:
                qty += q
            elif t.get("side") in ("BUY", "SELL"):
                qty -= q
            else:
                continue
            if before <= 0 < qty:
                entry_ms = ts
        return entry_ms

    def reconcile_closed(self, open_symbols):
        """Posisi yang hilang dari positionRisk = sudah tutup. Ambil fill-nya
        dari userTrades, hitung bersih setelah fee, catat ke sim log dan
        update saldo virtual. Hindari dobel catat via seen_trades."""
        for symbol in list(self.state["positions"].keys()):
            if symbol in open_symbols:
                continue
            st = self.state["positions"].pop(symbol)
            res = self._reconcile_one(symbol, st)
            if res == "failed":
                # userTrades gagal — kembalikan, coba lagi tick berikut.
                self.state["positions"][symbol] = st
        # v1.5.31 (lubang 2): coba lagi tutup yang fill-nya menunggu.
        self._retry_pending_closes(open_symbols)
        self._save_state()

    def _reconcile_one(self, symbol, st, until_ms=None):
        """Rekonsiliasi SATU posisi yang hilang dari positionRisk.
        Mengembalikan "recorded" (TUTUP tercatat), "pending" (tutup
        masuk/masih menunggu fill — lihat _defer_pending_close), atau
        "failed" (userTrades gagal — pemanggil yang mengembalikan
        state-nya ke state["positions"] atau membiarkannya di
        pending_close). `st` sudah di-pop pemanggil; helper ini tidak
        mengembalikannya ke state["positions"]. `until_ms`: bila diisi,
        hanya fill dengan time <= until_ms yang dihitung — dipakai
        retry pending saat simbol sudah terbuka lagi (posisi baru),
        supaya fill posisi baru tidak tercampur ke tutup lama.
        Dedup fill memakai seen_trades dengan kunci
        "SYMBOL|orderId|time|id" (v1.5.53; id = field "id" userTrades,
        unik per fill) — fill yang sama (id sama) tetap dihitung sekali,
        tapi fill multi-bagian satu order di milidetik yang sama kini
        dihitung semuanya. Fill tanpa id memakai penanda "tanpa-id"
        (perilaku seperti kunci lama). Kunci lama 3 komponen tidak
        perlu migrasi: state.json tidak bertahan antar-deploy.
        v1.5.54: TUTUP JUGA memotong komisi entry. entry_time dicatat
        sebagai now_wib() saat posisi direkam — sesudah fill entry
        masuk — sehingga jendela userTrades yang mulai tepat di
        entry_ms melewatkan fill entry (realizedPnl 0, commission
        > 0). Bila st membawa entry_order_id (diisi jalur buka
        posisi), jendela dimundurkan ENTRY_FILL_LOOKBACK_MS dan
        fill ber-orderId entry itu ikut dihitung; fill posisi lama
        di simbol yang sama (orderId lain, waktu < entry_ms) tetap
        tidak masuk. Tanpa entry_order_id (posisi lama/warisan/
        eksternal), perilaku lama dipertahankan: jendela mulai di
        entry_ms — posisi warisan tidak kena karena entry_time-nya
        diambil dari waktu fill API (v1.5.36), jadi fill entry sudah
        masuk jendela (startTime Binance inklusif)."""
        try:
            entry_ms = int(datetime.fromisoformat(
                st["entry_time"]).timestamp() * 1000)
        except ValueError:
            entry_ms = None
        entry_order_id = st.get("entry_order_id")
        if entry_ms is not None and entry_order_id is not None:
            start_time = entry_ms - ENTRY_FILL_LOOKBACK_MS
        else:
            start_time = entry_ms
        try:
            trades = self.client.user_trades(
                symbol, start_time=start_time, limit=100)
        except Exception as e:
            self.log.warning("%s userTrades gagal (%s); penutupan belum "
                             "dicatat, coba lagi tick berikut.", symbol, e)
            return "failed"
        # Kelompokkan fill MILIK posisi ini: fill penutup (waktu >=
        # entry_ms) plus — v1.5.54 — fill entry (orderId entry, bisa
        # jadi waktunya < entry_ms karena entry_time dicatat sesudah
        # fill masuk). Fill posisi SEBELUMNYA di simbol yang sama
        # (orderId lain, waktu < entry_ms) sengaja tidak masuk.
        closes = []
        for t in trades:
            try:
                t_ms = int(t.get("time", 0))
            except (TypeError, ValueError):
                continue
            milik_posisi = (
                entry_order_id is not None
                and str(t.get("orderId")) == str(entry_order_id)
            ) or (
                entry_ms is not None and t_ms >= entry_ms
            ) or (
                entry_ms is None and entry_order_id is None
            )
            if not milik_posisi:
                continue
            if float(t.get("realizedPnl", 0)) != 0 \
                    or t.get("buyer") is not None:
                closes.append(t)
        if until_ms is not None:
            closes = [t for t in closes
                      if int(t.get("time", 0)) <= until_ms]
        net = 0.0
        fee = 0.0
        exit_price = None
        exit_time = None
        for t in closes:
            # v1.5.53: kunci dedup ditambah id trade (field "id"
            # userTrades, unik per fill). Kunci lama symbol|orderId|time
            # melipat fill multi-bagian satu order di milidetik yang sama
            # jadi satu — 1 Des 2026 HUSDT 16 fill -1,38 tapi TUTUP cuma
            # -0,13 (DEXE -0,69, XMR -0,46, JST -0,20 ikut terbuang;
            # selisih income vs TUTUP -2,73). Fill tanpa id memakai
            # penanda "tanpa-id" — perilakunya sama seperti kunci lama.
            tid = t.get("id")
            key = "%s|%s|%s|%s" % (
                symbol, t.get("orderId"), t.get("time"),
                tid if tid is not None else "tanpa-id")
            if key in self.state["seen_trades"]:
                continue
            self.state["seen_trades"].append(key)
            net += float(t.get("realizedPnl", 0))
            fee += float(t.get("commission", 0))
            exit_price = float(t["price"])
            exit_time = int(t["time"])
        # Binance realizedPnl di userTrades sudah bersih fee per fill?
        # Tidak: realizedPnl = PnL kotor; commission terpisah. Bersih = gross - fee.
        gross = net
        net = gross - fee
        if exit_price is None:
            # v1.5.31 (lubang 2): JANGAN buang diam-diam — simpan
            # sebagai menunggu fill, coba lagi tick berikut.
            self._defer_pending_close(symbol, st)
            return "pending"
        if net < 0:
            # Tutup rugi: coin ini tidak boleh dibuka lagi selama
            # jeda re-entry (4 jam mode harian, 7 jam mode lain).
            self.state.setdefault("loss_cooldown", {})[symbol] = exit_time
            self.log.info("%s tutup RUGI %+.2f — jeda re-entry %d jam.",
                          symbol, net,
                          self._reentry_hours())
        # Jeda 30 mnt sesudah tutup apa pun (menang/kalah, v1.4.0).
        self.state.setdefault("close_cooldown", {})[symbol] = exit_time
        if st.get("scalp"):
            ev = self.state.setdefault(
                "scalp_eval", {"wins": 0, "losses": 0, "net": 0.0,
                               "trades": []})
            ev["trades"].append({"symbol": symbol, "net": round(net, 4),
                                "time": exit_time})
            ev["net"] = round(ev.get("net", 0.0) + net, 4)
            if net > 0:
                ev["wins"] += 1
            else:
                ev["losses"] += 1
            n = len(ev["trades"])
            self.log.info("Evaluasi scalp: %d/5 (menang %d, kalah %d, "
                          "net %+.2f).",
                          n, ev["wins"], ev["losses"], ev["net"])
            if n >= 5:
                # v1.5.24: evaluasi hanya laporan NETRAL — net vs
                # target +$0,50, tanpa verdict lanjut/kembali.
                # Mode TIDAK PERNAH berpindah sendiri; pergantian
                # mode hanya atas perintah/konfirmasi Ayah.
                _w = [t["net"] for t in ev["trades"] if t["net"] > 0]
                _l = [t["net"] for t in ev["trades"] if t["net"] <= 0]
                _aw = sum(_w) / len(_w) if _w else 0.0
                _al = sum(_l) / len(_l) if _l else 0.0
                self.log.info("Evaluasi scalp SELESAI: net %+.2f/5 "
                              "(target +$%.2f, menang %d, kalah %d, "
                              "rata-rata menang %+.2f vs kalah "
                              "%+.2f). Mode tetap scalp — pergantian "
                              "mode hanya atas konfirmasi Ayah.",
                              ev["net"],
                              self.cfg["scalp_eval_min_net_usdt"],
                              ev["wins"], ev["losses"], _aw, _al)
        if st.get("harian"):
            ev = self.state.setdefault(
                "harian_eval", {"wins": 0, "losses": 0, "net": 0.0,
                                "trades": []})
            ev["trades"].append({"symbol": symbol, "net": round(net, 4),
                                "time": exit_time})
            ev["net"] = round(ev.get("net", 0.0) + net, 4)
            if net > 0:
                ev["wins"] += 1
            else:
                ev["losses"] += 1
            n = len(ev["trades"])
            _w = [t["net"] for t in ev["trades"] if t["net"] > 0]
            _l = [t["net"] for t in ev["trades"] if t["net"] <= 0]
            avg_w = sum(_w) / len(_w) if _w else 0.0
            avg_l = sum(_l) / len(_l) if _l else 0.0
            self.log.info("Evaluasi harian: %d/5 (menang %d, kalah %d, "
                          "net %+.2f, rata-rata menang %+.2f vs "
                          "kalah %+.2f).",
                          n, ev["wins"], ev["losses"], ev["net"],
                          avg_w, avg_l)
            if n >= 5:
                # v1.5.24: evaluasi hanya laporan NETRAL — net vs
                # target +$0,50, tanpa verdict lanjut/kembali.
                # Mode TIDAK PERNAH berpindah sendiri; pergantian
                # mode hanya atas perintah/konfirmasi Ayah.
                self.log.info("Evaluasi harian SELESAI: net %+.2f/5 "
                              "(target +$%.2f, menang %d, kalah %d, "
                              "rata-rata menang %+.2f vs kalah "
                              "%+.2f). Mode tetap harian — pergantian "
                              "mode hanya atas konfirmasi Ayah.",
                              ev["net"],
                              self.cfg["harian_eval_min_net_usdt"],
                              ev["wins"], ev["losses"], avg_w, avg_l)
            # Circuit breaker SOP bagian 8: 2 SL beruntun = stop
            # hari itu. SL dikenali dari harga keluar yang sama
            # dengan harga SL state (toleransi 0,2%). Menang
            # mereset; rugi non-SL memutus rangkaian.
            sl_p = st.get("sl_price")
            if net < 0 and sl_p and exit_price is not None \
                    and abs(exit_price - sl_p) / sl_p <= 0.002:
                self.state["harian_consec_sl"] = \
                    self.state.get("harian_consec_sl", 0) + 1
                self.log.info("%s tutup SL ke-%d beruntun hari ini.",
                              symbol, self.state["harian_consec_sl"])
            elif net > 0 or net < 0:
                self.state["harian_consec_sl"] = 0
        if st.get("tiktok"):
            # Circuit breaker tiktok (v1.6.0): 2 SL beruntun = stop
            # hari itu — sama seperti harian, dengan counter sendiri
            # (tiktok_consec_sl). SL dikenali dari harga keluar yang
            # sama dengan harga SL state (toleransi 0,2%). Menang
            # mereset; rugi non-SL memutus rangkaian.
            sl_p = st.get("sl_price")
            if net < 0 and sl_p and exit_price is not None \
                    and abs(exit_price - sl_p) / sl_p <= 0.002:
                self.state["tiktok_consec_sl"] = \
                    self.state.get("tiktok_consec_sl", 0) + 1
                self.log.info("%s tutup SL tiktok ke-%d beruntun hari ini.",
                              symbol, self.state["tiktok_consec_sl"])
            elif net > 0 or net < 0:
                self.state["tiktok_consec_sl"] = 0
        self.state["virtual_balance"] += net
        self._append_sim_row(symbol, st, exit_price, exit_time, gross, fee,
                             net)
        self.log.info("%s TUTUP @%s | bersih %+.2f (fee %.4f) | saldo "
                      "virtual %.2f USDT", symbol, exit_price, net, fee,
                      self.state["virtual_balance"])
        return "recorded"

    def _defer_pending_close(self, symbol, st):
        """Simpan tutup yang fill-nya belum terbaca sebagai menunggu
        (v1.5.31, lubang 2). Jeda 30 mnt di-seed segera supaya simbol
        tidak langsung dibuka lagi. Sesudah PENDING_CLOSE_MAX_ATTEMPTS
        percobaan tanpa fill, tutup dicatat sebagai 'tanpa fill
        terbaca' + KEDUA cooldown di-seed (fail-safe: anggap rugi) —
        tanpa baris TUTUP/saldo, tapi dengan WARNING yang jelas."""
        pending = self.state.setdefault("pending_close", {})
        rec = pending.get(symbol)
        attempts = (rec["attempts"] + 1) if rec else 1
        if attempts >= PENDING_CLOSE_MAX_ATTEMPTS:
            now = ts_ms()
            self.state.setdefault("close_cooldown", {})[symbol] = now
            self.state.setdefault("loss_cooldown", {})[symbol] = now
            pending.pop(symbol, None)
            self.log.warning(
                "%s tutup TANPA FILL TERBACA sesudah %d percobaan — "
                "tidak ada TUTUP/saldo yang dicatat; jeda 30 mnt + jeda "
                "re-entry %d jam di-seed (fail-safe), cek manual di "
                "rekap.", symbol, attempts, self._reentry_hours())
            return
        pending[symbol] = {
            "st": st, "attempts": attempts,
            "first_seen_ms": rec["first_seen_ms"] if rec else ts_ms(),
        }
        if attempts == 1:
            # Blokir re-entry segera (exit_time tidak diketahui).
            self.state.setdefault("close_cooldown", {})[symbol] = ts_ms()
        self.log.warning("%s tutup tanpa fill terbaca di userTrades "
                         "(percobaan %d/%d) — menunggu fill, re-entry "
                         "ditahan 30 mnt; coba lagi tick berikut.",
                         symbol, attempts, PENDING_CLOSE_MAX_ATTEMPTS)

    def _retry_pending_closes(self, open_symbols):
        """Coba lagi fill tutup yang menunggu (v1.5.31, lubang 2).
        Bila simbol sudah terbuka lagi (posisi baru), fill dibatasi
        sampai first_seen_ms supaya fill posisi baru tidak tercampur
        ke tutup lama; fill posisi baru sudah ditandai seen oleh
        rekonsiliasinya sendiri. Bila userTrades gagal, catatan
        pending dibiarkan (tidak dikembalikan ke state["positions"]
        — simbol mungkin sudah punya posisi baru)."""
        pending = self.state.setdefault("pending_close", {})
        if not pending:
            return
        for symbol in list(pending.keys()):
            rec = pending[symbol]
            until = rec.get("first_seen_ms") \
                if symbol in open_symbols else None
            res = self._reconcile_one(symbol, rec["st"], until_ms=until)
            if res == "recorded":
                pending.pop(symbol, None)
            # "pending": _defer_pending_close sudah memperbarui catatan
            # (atau menutupnya sesudah batas percobaan). "failed":
            # catatan dibiarkan, coba lagi tick berikut.

    def _append_sim_row(self, symbol, st, exit_price, exit_time, gross, fee,
                        net):
        """Tambah baris ke sim-50-usdt.md (format tabel yang sama) + saldo."""
        side = "Short" if st.get("side", "SELL") == "SELL" else "Long"
        entry = st.get("entry_price", 0)
        qty = st.get("qty", 0)
        dt = datetime.fromtimestamp(exit_time / 1000, WIB)
        row = ("| %s | %s | %s | %s (%s, margin $%s) | %s | %s | %s | %s |\n"
               % (dt.strftime("%d %b %Y %H:%M"), symbol, side,
                  fmt_id(entry), fmt_id(qty, 0),
                  fmt_id(st.get("margin_usdt", 2.5), 2),
                  fmt_id(exit_price),
                  fmt_id(net), fmt_id(fee),
                  fmt_id(self.state["virtual_balance"])))
        line = ("Run monitor %s: %s %s tutup @%s, bersih %s USDT "
                "(fee %s). Saldo virtual saat ini: %s USDT.\n"
                % (dt.strftime("%d %b %Y %H:%M"), symbol, side,
                   fmt_id(exit_price), fmt_id(net), fmt_id(fee),
                   fmt_id(self.state["virtual_balance"])))
        try:
            with open(self.sim_path, "a", encoding="utf-8") as f:
                f.write(row)
                f.write(line)
        except OSError as e:
            self.log.error("Gagal tulis sim log (%s): %s", self.sim_path, e)

    # -- satu tick -------------------------------------------------------------
    def _maybe_sync_time(self):
        """Sinkron ulang jam tiap TIME_SYNC_INTERVAL_SECONDS (v1.5.33).

        Dipanggil di awal tick(); interval dihitung dari sinkron terakhir
        (bukan tiap tick — GET /fapi/v1/time weight 1, tapi tidak perlu
        tiap 45 detik). Gagal sinkron pun interval tetap jalan supaya
        tidak membanjiri endpoint saat jaringan mati; kasus akut -1021
        ditangani langsung oleh retry di _request().
        """
        now = time.time()
        if now - self._last_time_sync >= TIME_SYNC_INTERVAL_SECONDS:
            try:
                self.client.sync_time()
            except Exception as e:
                self.log.warning("Sinkron jam berkala gagal (%s) — lanjut "
                                 "dengan offset lama", e)
            self._last_time_sync = now

    def tick(self):
        """Menjalankan satu siklus monitor: sinkron jam, heartbeat, hitung PnL harian, kelola posisi terbuka, rekonsiliasi posisi yang sudah tutup, cek entry limit yang menunggu, lalu scan dan buka setup baru bila ada slot kosong.

        Returns:
            "ok" bila siklus selesai, "retry" bila gagal sementara (termasuk kegagalan sinkron wallet/posisi di live, v1.7.3 — tidak fatal, dicoba lagi tick berikut), atau "fatal" bila harus berhenti (misalnya API key tidak valid atau geo-block 451 di demo, atau saldo tidak cukup)."""
        self._maybe_sync_time()
        self.heartbeat()
        # v1.7.5: deteksi ulang mode posisi akun berkala (hanya
        # mode auto) — perubahan Hedge/One-way di akun atau
        # deteksi awal yang gagal tertangkap tanpa restart.
        self._tick_sejak_deteksi_posisi += 1
        if self._tick_sejak_deteksi_posisi \
                >= POSITION_MODE_DETECT_INTERVAL_TICKS \
                and str(self.cfg.get("position_mode", "auto")).lower() \
                not in ("hedge", "oneway"):
            self._deteksi_mode_posisi()
        daily_net = self.refresh_daily_pnl()
        self._reset_harian_day()
        self._reset_tiktok_day()
        mode = "BACA-SAJA" if self.cfg["read_only"] else "TRADING"
        # v1.7.3 (live): sinkron wallet yang belum pernah berhasil
        # dicoba lagi tiap tick (jeda alami interval tick, tidak
        # membanjiri API) — sesudah whitelist IP diperbaiki monitor
        # pulih sendiri tanpa redeploy/restart. IP publik
        # disegarkan dulu supaya log ERROR memuat IP terkini yang
        # harus di-whitelist. Di demo blok ini tidak pernah jalan.
        if self.cfg.get("live_mode") \
                and not self._sinkron_wallet_berhasil:
            self._segarkan_ip_publik()
            self._sinkron_saldo_live()
        try:
            positions = self.get_positions()
        except Exception as e:
            if self.cfg.get("live_mode"):
                # v1.7.3: kegagalan sinkron posisi di live TIDAK
                # fatal (kejadian 13 Des 2026 01:18 WIB: IP egress
                # berganti sesudah redeploy, whitelist tidak cocok,
                # -2015 membuat monitor crash-loop). Proses tetap
                # hidup, entry ditahan sampai sinkron berhasil,
                # dicoba lagi tick berikut; TP/SL yang sudah
                # terpasang di bursa tetap melindungi posisi.
                self._sinkron_pernah_gagal = True
                self.log.error(
                    "Sinkron posisi GAGAL (%s) — IP publik saat ini "
                    "%s; entry DITAHAN sampai sinkron wallet/posisi "
                    "berhasil (fail-closed), pengelolaan posisi "
                    "dilanjutkan begitu sinkron pulih. Proses "
                    "tetap hidup, dicoba lagi tick berikut — "
                    "periksa API key/IP whitelist Binance "
                    "(whitelist harus memuat IP publik di atas).",
                    e, self._segarkan_ip_publik())
                return "retry"
            if isinstance(e, BinanceApiError) and e.status in (401,):
                self.log.error("API key tidak valid (401/-2015). BERHENTI. "
                               "Periksa API key/secret di config.ini.")
                return "fatal"
            if isinstance(e, BinanceApiError) and e.status == 451:
                self.log.error("HTTP 451: IP mesin ini diblokir Binance. "
                               "Monitor harus jalan dari laptop di Indonesia.")
                return "fatal"
            self.log.warning("positionRisk gagal: %s", e)
            return "retry"
        if self.cfg.get("live_mode"):
            self._sinkron_posisi_berhasil = True
            self._periksa_pemulihan_sinkron()

        open_symbols = {p["symbol"] for p in positions}
        self.log.info("[%s] Tick | Posisi (%d) %s | PnL harian %.2f USDT "
                      "(%s) | %s %.2f",
                      mode, len(positions),
                      ", ".join("%s %s %+.2f" % (p["symbol"], p["side"], p["pnl"])
                                for p in positions) or "-",
                      daily_net, "HIJAU" if daily_net > 0 else "MERAH",
                      self._label_saldo(kapital=True),
                      self.state["virtual_balance"])
        # v1.7.6: bukti kepemilikan debu diambil dari state
        # SEBELUM tick ini (qty_open + sisi tercatat) — sesudah
        # loop warisan di bawah, semua posisi punya state dan
        # debu asing tidak bisa lagi dibedakan dari sisa monitor.
        milik_map = {}
        for p in positions:
            st_lama = self.state["positions"].get(p["symbol"], {})
            milik_map[p["symbol"]] = bool(
                st_lama.get("qty_open")
                and st_lama.get("side", p["side"]) == p["side"])
        # Sinkronkan state posisi (posisi dari loop browser/sesi lain ikut
        # dipantau). Posisi warisan (tidak ada di state, mis. sesudah
        # redeploy): entry_time diambil dari riwayat fill API v1.5.36 —
        # bila gagal, pakai waktu pertama terlihat (perilaku lama).
        for p in positions:
            if p["symbol"] not in self.state["positions"]:
                entry_ms = self._entry_time_from_api(p["symbol"], p["side"])
                if entry_ms:
                    entry_iso = datetime.fromtimestamp(
                        entry_ms / 1000, tz=WIB).isoformat()
                    self.log.info("%s posisi warisan — entry_time dari "
                                  "API %s.", p["symbol"], entry_iso)
                else:
                    entry_iso = now_wib().isoformat()
                st_baru = {
                    "entry_time": entry_iso,
                    "peak": p["pnl"],
                    "breakeven_done": False,
                }
                if self._tiktok():
                    # Posisi warisan di service tiktok dikelola sebagai
                    # tiktok (v1.6.0): tanpa flag ini, manage_position
                    # akan menganggapnya posisi normal dan
                    # _ensure_tp1_normal akan MENGGANTI limit TP1
                    # 0,9x SL dengan TP1 titik tengah. Posisi harian
                    # warisan sengaja TIDAK diberi flag (perilaku lama:
                    # dikelola sebagai normal — TP1 harian memang titik
                    # tengah, jadi tidak ada yang rusak).
                    st_baru["tiktok"] = True
                self.state["positions"][p["symbol"]] = st_baru
            st = self.state["positions"][p["symbol"]]
            st["entry_price"] = p["entry"]
            st["qty"] = p["qty"]
            st["side"] = p["side"]
        # v1.7.6: sisa debu dibersihkan/diabaikan sebelum manage
        # supaya tidak dipasangi TP/SL lagi dan tidak memakan slot.
        simbol_debu = self._tangani_debu(positions, milik_map)
        closed_any = False
        for p in positions:
            if p["symbol"] in simbol_debu:
                continue
            try:
                if self.manage_position(p):
                    closed_any = True
            except Exception as e:
                self.log.error("%s manage gagal: %s", p["symbol"], e)
        # Rekonsiliasi posisi yang sudah tidak ada (tutup oleh TP/SL/server).
        if not closed_any:
            self.reconcile_closed(open_symbols)
        else:
            # Tutup manual barusan: beri jeda, rekonsiliasi tick berikut.
            time.sleep(2)
            self.reconcile_closed({p["symbol"] for p in self.get_positions()})
        # Order LIMIT entry mode harian yang menunggu fill (bisa jadi
        # posisi baru — baca ulang posisi sesudahnya).
        self._check_pending_entries()
        positions = self.get_positions()
        # Isi slot kosong dengan setup A-grade. Entry limit yang masih
        # menunggu ikut dihitung sebagai slot terisi. Debu (v1.7.6)
        # tidak memakan slot, tapi simbolnya tetap di held supaya
        # entry baru tidak tercampur dengan sisa debu.
        n_open = (len([p for p in positions
                       if p["symbol"] not in simbol_debu])
                  + len(self.state.get("pending_entries", {})))
        if n_open > self._max_positions():
            self.log.warning("Posisi %d MELEBIHI maks %d — tidak buka baru "
                             "sampai kembali di bawah maks.", n_open,
                             self._max_positions())
        if n_open < self._max_positions():
            if self.state["virtual_balance"] < self.cfg["margin_usdt"]:
                self.log.error("%s %.2f < $%.2f — tidak cukup untuk "
                               "1 posisi. BERHENTI, laporkan ke pengguna.",
                               self._label_saldo(kapital=True),
                               self.state["virtual_balance"],
                               self.cfg["margin_usdt"])
                return "fatal"
            held = ({p["symbol"] for p in positions}
                    | set(self.state.get("pending_entries", {})))
            setup = self.scan(daily_net, exclude=held)
            if setup:
                self.open_position(setup)
        self._save_state()
        return "ok"

    # -- loop utama ------------------------------------------------------------
    def run(self, once=False):
        """Menjalankan loop utama monitor: memanggil tick berulang tiap interval_seconds sampai file STOP ditemukan, kondisi fatal, atau sekali saja bila once=True.

        Args:
            once: Bila True, hanya menjalankan satu tick lalu berhenti (untuk uji).

        Returns:
            0 bila berhenti normal, 1 bila berhenti karena kondisi fatal."""
        # v1.7.0: startup menyebut jelas LIVE atau DEMO + host +
        # keadaan saklar entry + batas rugi harian, supaya log
        # deploy pertama langsung membuktikan service jalan di akun
        # yang benar. v1.7.2: di live ditambah saldo wallet asli
        # hasil sinkron (vs env awal) supaya sinkronnya terlihat;
        # demo tanpa segmen saldo (log lama tidak berubah).
        segmen_saldo = ""
        if self.cfg["live_mode"]:
            if self._saldo_wallet_asli is not None:
                segmen_saldo = (" | saldo wallet asli $%.2f "
                                "(env awal $%.2f)"
                                % (self._saldo_wallet_asli,
                                   self.cfg["initial_virtual_balance"]))
            else:
                segmen_saldo = (" | saldo env $%.2f (sinkron wallet "
                                "asli GAGAL)"
                                % self.state["virtual_balance"])
        self.log.info("Monitor v%s start | %s host %s | mode %s | "
                      "strategi %s | posisi %s (%s) | entry %s | "
                      "batas rugi harian $%.2f | "
                      "IP publik %s%s | interval %ds",
                      VERSION,
                      "LIVE" if self.cfg["live_mode"] else "DEMO",
                      self.cfg["host"],
                      "BACA-SAJA" if self.cfg["read_only"] else "TRADING",
                      nama_mode_strategi(self.cfg),
                      self._nama_mode_posisi(),
                      self._mode_posisi_sumber,
                      "AKTIF" if self.cfg["entries_enabled"] else "MATI",
                      self.cfg["daily_loss_limit_usdt"],
                      self.cfg.get("public_ip", "tidak terbaca"),
                      segmen_saldo,
                      self.cfg["interval_seconds"])
        if self.cfg.get("mode_dimatikan_paksa"):
            # v1.7.4: mode strategi yang default lamanya menyala
            # dimatikan paksa di live karena env-nya tidak eksplisit
            # "true" — catat jelas supaya operator tahu strategi
            # yang jalan bukan yang default lama, dan cara
            # menyalakannya bila memang diperintahkan Ayah.
            self.log.warning(
                "PERINGATAN: mode strategi %s dimatikan paksa di "
                "LIVE — env MONITOR_HARIAN_MODE/MONITOR_TIKTOK_MODE "
                "tidak eksplisit \"true\" (default lama "
                "menyalakannya); strategi live bawaan NORMAL. Set "
                "env mode itu =true hanya bila memang "
                "diperintahkan.",
                "/".join(self.cfg["mode_dimatikan_paksa"]))
        if self.cfg["live_mode"] and not self.cfg["entries_enabled"]:
            self.log.info("Mode LIVE dengan entry MATI: hanya sinkron "
                          "+ kelola posisi terbuka (fase verifikasi). "
                          "Set MONITOR_ENTRIES_ENABLED=true untuk "
                          "mulai membuka posisi.")
        if self.cfg["live_mode"] and not self._sinkron_berhasil():
            # v1.7.3: sinkron awal gagal (mis. whitelist IP tidak
            # cocok) — tegaskan di startup bahwa proses tetap
            # hidup, entry ditahan, dan IP mana yang harus
            # di-whitelist supaya operator tidak mengira monitor
            # mati/crash-loop seperti kejadian 13 Des 2026.
            self.log.error(
                "Sinkron wallet/posisi belum berhasil — entry "
                "DITAHAN (fail-closed) sampai sinkron pulih; "
                "proses tetap hidup dan mencoba lagi tiap tick. "
                "IP publik saat ini %s — pastikan IP ini "
                "di-whitelist di API key Binance.",
                self.cfg.get("public_ip", "tidak terbaca"))
        if self.cfg["read_only"]:
            self.log.info("Mode baca-saja: TIDAK ada order yang dikirim. "
                          "Jalankan 1 hari, bandingkan dengan loop browser.")
        while True:
            if self.stop_requested():
                self.log.info("File STOP ditemukan — monitor berhenti dengan rapi.")
                return 0
            try:
                res = self.tick()
            except BinanceApiError as e:
                self.log.error("Tick gagal (API %s): %s", e.status, e)
                res = "retry"
            except Exception as e:
                self.log.exception("Tick gagal tak terduga: %s", e)
                res = "retry"
            if res == "fatal":
                self.log.error("Monitor berhenti karena kondisi fatal.")
                return 1
            if once:
                return 0
            time.sleep(self.cfg["interval_seconds"])


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main(argv=None):
    """Titik masuk program: membaca argumen --config/--once/--check, memuat konfigurasi, menyinkronkan jam ke server Binance, lalu menjalankan mode cek koneksi atau loop monitor.

    Args:
        argv: Argumen baris perintah (None berarti memakai sys.argv).

    Returns:
        Kode keluar: 0 sukses, 1 gagal cek/koneksi, 2 konfigurasi atau kredensial tidak valid."""
    import argparse
    ap = argparse.ArgumentParser(
        description="Monitor trading Binance Futures (demo default; "
                    "live hanya dengan MONITOR_LIVE_MODE=true).")
    ap.add_argument("--config", default="config.ini",
                    help="path config.ini (default: config.ini)")
    ap.add_argument("--once", action="store_true",
                    help="jalan 1 tick lalu berhenti (untuk uji)")
    ap.add_argument("--check", action="store_true",
                    help="cek guard + koneksi endpoint publik, lalu berhenti")
    args = ap.parse_args(argv)
    base_dir = os.path.dirname(os.path.abspath(__file__))
    cfg_path = args.config
    if not os.path.isabs(cfg_path):
        cfg_path = os.path.join(base_dir, cfg_path)
    try:
        cfg = load_config(cfg_path)
    except (FileNotFoundError, DemoGuardError, ValueError) as e:
        print("ERROR: %s" % e, file=sys.stderr)
        return 2
    # Diagnostik env key (v1.5.28): dicetak ke stderr SEBELUM cek key
    # kosong, jadi muncul di deploy log Railway bahkan saat monitor
    # menolak start. Hanya hadir/panjang — nilai key TIDAK PERNAH
    # dicatat. Lihat env_key_diag().
    _diag = env_key_diag(cfg_path)
    # v1.7.1: IP publik server (best-effort, tidak pernah menggagalkan
    # start) untuk whitelist IP API key live Binance — dicatat di
    # DIAG + log startup; disimpan di cfg supaya run() ikut mencatat.
    cfg["public_ip"] = public_ip()
    # v1.7.0: DIAG menyebut jelas LIVE atau DEMO + host + keadaan
    # entry + batas rugi harian (dari cfg yang sudah lolos guard),
    # plus env mentah live/entry/base_url untuk memburu salah set.
    # v1.7.4: ditambah strategi hasil akhir + mode yang dimatikan
    # paksa di live, supaya salah mode ketahuan dari DIAG saja.
    print("DIAG env: BINANCE_API_KEY hadir=%s panjang=%d; "
          "BINANCE_API_SECRET hadir=%s panjang=%d; "
          "config.ini ada=%s; MONITOR_HARIAN_MODE env=%s; "
          "MONITOR_TIKTOK_MODE env=%s; "
          "%s host=%s; strategi=%s; dimatikan_paksa=%s; "
          "mode_posisi=%s (MONITOR_POSITION_MODE env=%s; hasil "
          "deteksi di log startup); "
          "entry=%s; batas_rugi_harian=%.2f; "
          "IP publik=%s; "
          "MONITOR_LIVE_MODE env=%s; MONITOR_ENTRIES_ENABLED env=%s; "
          "BINANCE_BASE_URL env=%s"
          % (_diag["api_key_in_env"], _diag["api_key_len"],
             _diag["api_secret_in_env"], _diag["api_secret_len"],
             _diag["config_ini_exists"], _diag["harian_mode_env"],
             _diag["tiktok_mode_env"],
             "LIVE" if cfg["live_mode"] else "DEMO", cfg["host"],
             nama_mode_strategi(cfg),
             "/".join(cfg.get("mode_dimatikan_paksa") or []) or "-",
             cfg.get("position_mode", "auto"),
             _diag["position_mode_env"],
             "AKTIF" if cfg["entries_enabled"] else "MATI",
             cfg["daily_loss_limit_usdt"],
             cfg["public_ip"],
             _diag["live_mode_env"], _diag["entries_enabled_env"],
             _diag["base_url_env"]),
          file=sys.stderr)
    os.makedirs(cfg["log_dir"], exist_ok=True)
    logger = setup_logger(cfg["log_dir"])
    client = BinanceClient(cfg, logger)
    # Sinkron jam sekali saat startup (v1.5.33, best-effort — sync_time
    # tidak pernah raise; gagal = offset 0 + WARNING, monitor tetap jalan).
    client.sync_time()
    if args.check:
        # Uji guard + endpoint publik tanpa kredensial.
        try:
            client.ping()
            info = client.exchange_info()
            n = len(info.get("symbols", []))
            w = [r for r in info.get("rateLimits", [])
                 if r.get("rateLimitType") == "REQUEST_WEIGHT"]
            logger.info("CHECK OK: host %s menjawab ping; %d simbol; "
                        "limit %s.", cfg["host"], n, w)
            print("CHECK OK: %s | %d simbol | limit %s"
                  % (cfg["host"], n, w))
            return 0
        except BinanceApiError as e:
            logger.error("CHECK GAGAL: HTTP %s %s", e.status, e.msg)
            print("CHECK GAGAL: HTTP %s %s" % (e.status, e.msg),
                  file=sys.stderr)
            return 1
    if not cfg.get("api_key") or not cfg.get("api_secret"):
        print("ERROR: API_KEY / API_SECRET kosong di config.ini / environment. "
              "Isi dulu (lihat README.md).", file=sys.stderr)
        return 2
    mon = Monitor(cfg, client, logger)
    return mon.run(once=args.once)


if __name__ == "__main__":
    sys.exit(main())

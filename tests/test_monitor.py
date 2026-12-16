#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pengujian monitor.py — tanpa kredensial, tanpa trade sungguhan.
Jalankan:  python tests/test_monitor.py
Uji: (1) signing HMAC vs vektor RFC 4231 + openssl,
(2) guard demo-only, (3) endpoint publik testnet (200) & demo (451),
(4) satu tick penuh dengan client tiruan (mock) mode baca-saja & trading.
"""
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import monitor as M

RESULTS = []


def check(name, ok, detail=""):
    """Mencatat hasil satu pemeriksaan ke daftar RESULTS dan mencetak PASS/FAIL ke layar; param name nama pemeriksaan, ok True bila lolos, detail keterangan tambahan bila ada."""
    RESULTS.append((name, bool(ok), detail))
    print("%s %s%s" % ("PASS" if ok else "FAIL", name,
                       (" — " + str(detail)) if detail else ""))


# ---------------------------------------------------------------------------
# 1. Signing HMAC
# ---------------------------------------------------------------------------
def test_signing():
    # RFC 4231 Test Case 1: key = 20x 0x0b, data = "Hi There".
    """Menguji penandatanganan HMAC-SHA256: cocok dengan vektor uji RFC 4231 kasus 1 dan dengan hasil openssl untuk contoh query dari dokumentasi Binance."""
    got = M.sign_params("\x0b" * 20, "Hi There")
    exp = ("b0344c61d8db38535ca8afceaf0bf12b881dc200c9833da726e9376c2e32cff7")
    check("HMAC RFC 4231 test case 1", got == exp, got)
    # Cross-check dengan openssl (contoh query dari dok. resmi Binance).
    q = ("symbol=BTCUSDT&side=BUY&type=LIMIT&quantity=1&price=9000"
         "&timeInForce=GTC&recvWindow=5000&timestamp=1591702613943")
    secret = "testsecret123"
    try:
        out = subprocess.run(
            ["openssl", "dgst", "-sha256", "-hmac", secret],
            input=q.encode(), capture_output=True, timeout=10)
        ossl = out.stdout.decode().strip().split("= ")[-1]
        check("HMAC cocok dengan openssl (contoh dok. Binance)",
              M.sign_params(secret, q) == ossl, ossl)
    except (FileNotFoundError, subprocess.SubprocessError) as e:
        print("SKIP openssl cross-check (openssl tidak ada): %s" % e)


# ---------------------------------------------------------------------------
# 2. Guard demo-only
# ---------------------------------------------------------------------------
def test_guard():
    """Menguji penjaga demo-only: host demo dan testnet diloloskan, sedangkan host live Binance dan host asing ditolak dengan DemoGuardError."""
    for host in ("https://demo-fapi.binance.com",
                 "https://testnet.binancefuture.com"):
        try:
            M.check_base_url(host)
            check("Guard lolos: %s" % host, True)
        except M.DemoGuardError as e:
            check("Guard lolos: %s" % host, False, e)
    for host in ("https://fapi.binance.com",
                 "https://api.binance.com",
                 "https://evil.example.com"):
        try:
            M.check_base_url(host)
            check("Guard menolak: %s" % host, False, "tidak ditolak!")
        except M.DemoGuardError:
            check("Guard menolak: %s" % host, True)


# ---------------------------------------------------------------------------
# 3. Endpoint publik (jaringan)
# ---------------------------------------------------------------------------
def _get(url, timeout=15):
    """Mengambil URL lewat GET dan mengembalikan pasangan (kode status, isi badan); kesalahan HTTP dikembalikan sebagai kode dan badan singkat, kesalahan lain sebagai kode 0."""
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:200]
    except Exception as e:
        return 0, str(e).encode()


def test_public_endpoints():
    """Menguji endpoint publik lewat jaringan: ping dan exchangeInfo testnet harus 200, sedangkan host demo dari VM ini diharapkan 451 karena geo-block yang sudah diketahui."""
    st, _ = _get("https://testnet.binancefuture.com/fapi/v1/ping")
    check("Testnet /fapi/v1/ping = 200", st == 200, "HTTP %s" % st)
    st, body = _get("https://testnet.binancefuture.com/fapi/v1/exchangeInfo")
    ok = False
    try:
        n = len(json.loads(body).get("symbols", []))
        ok = st == 200 and n > 100
    except ValueError:
        n = 0
    check("Testnet exchangeInfo terbaca", ok, "HTTP %s, %s simbol" % (st, n))
    st, _ = _get("https://demo-fapi.binance.com/fapi/v1/ping")
    check("Demo host 451 dari VM ini (geo-block, sudah diketahui)",
          st == 451, "HTTP %s" % st)


# ---------------------------------------------------------------------------
# 4. Mock client + tick penuh
# ---------------------------------------------------------------------------
def kline(o, c, qvol=30000000, t=1700000000000):
    """Membuat satu baris kline tiruan dari harga buka dan tutup; high/low dihitung 0,1% di atas/di bawah harga, dan volume quote mengikuti parameter qvol."""
    h, l = max(o, c) * 1.001, min(o, c) * 0.999
    return [t, "%.8f" % o, "%.8f" % h, "%.8f" % l, "%.8f" % c,
            "1000", t + 60000, "%.2f" % qvol, 10, "500", "500", "0"]


class MockClient:
    """Client tiruan: tanpa jaringan, merekam order yang 'dikirim'."""

    def __init__(self):
        """Menyiapkan client tiruan: daftar kosong untuk perekam panggilan order, algo, dan margin, posisi dan ticker kosong, serta jam server awal."""
        self.place_calls = []
        self.cancel_calls = []
        self.amend_calls = []
        self.close_calls = []
        self.algo_calls = []
        self.margin_calls = []
        self.leverage_calls = []   # v1.5.47: (symbol, leverage) yang diset
        self.bracket_calls = []    # v1.5.47: simbol yang bracket-nya dibaca
        self.bracket_max = 125     # v1.5.47: leverage maks tiruan simbol
        self._orders = []
        self._algo_orders = []
        self._next_id = 1000
        self.positions = []
        self.tickers = []
        self.sync_calls = 0          # v1.5.33: berapa kali sync_time dipanggil
        self.server_time_ms = 1700000000000
        self.account_calls = 0       # v1.7.2: panggilan account()
        self.account_data = {"totalWalletBalance": "60.38", "assets": [
            {"asset": "USDT", "walletBalance": "60.38"}]}
        self.account_error = None    # v1.7.2: exception account() bila diisi
        self.position_error = None   # v1.7.3: exception position_risk() bila diisi
        self.dual_side = False       # v1.7.5: dualSidePosition tiruan
        self.dual_error = None       # v1.7.5: exception position_side_dual()
        self.dual_calls = 0          # v1.7.5: panggilan deteksi mode posisi

    def server_time(self):
        """Mengembalikan jam server tiruan dalam milidetik dari atribut server_time_ms."""
        return {"serverTime": self.server_time_ms}

    def sync_time(self):
        # v1.5.33: tiruan sinkron jam — cukup hitung panggilan.
        """Meniru sinkronisasi jam ke server: hanya menambah penghitung sync_calls, tanpa jaringan."""
        self.sync_calls += 1

    def exchange_info(self):
        """Mengembalikan info exchange tiruan untuk TESTUSDT berisi filter harga, lot, dan notional minimum beserta batas laju permintaan."""
        return {"symbols": [{"symbol": "TESTUSDT", "filters": [
            {"filterType": "PRICE_FILTER", "tickSize": "0.0001"},
            {"filterType": "LOT_SIZE", "stepSize": "1", "minQty": "1"},
            {"filterType": "MIN_NOTIONAL", "notional": "5"}]}],
            "rateLimits": [{"rateLimitType": "REQUEST_WEIGHT",
                            "limit": 6000, "interval": "MINUTE"}]}

    def position_risk(self, symbol=None):
        """Mengembalikan salinan daftar posisi terbuka yang sedang disimulasikan; melempar position_error bila diisi (v1.7.3, meniru -2015 whitelist IP tidak cocok)."""
        if self.position_error is not None:
            raise self.position_error
        return list(self.positions)

    def position_side_dual(self):
        """Meniru GET /fapi/v1/positionSide/dual: menghitung
        panggilan, melempar dual_error bila diisi, selain itu
        mengembalikan dualSidePosition dari atribut dual_side
        (v1.7.5, deteksi Hedge Mode)."""
        self.dual_calls += 1
        if self.dual_error is not None:
            raise self.dual_error
        return {"dualSidePosition": self.dual_side}

    def account(self):
        """Meniru GET /fapi/v2/account: menghitung panggilan, melempar
        account_error bila diisi, selain itu mengembalikan
        account_data (v1.7.2, sinkron saldo live)."""
        self.account_calls += 1
        if self.account_error is not None:
            raise self.account_error
        return self.account_data

    def open_orders(self, symbol=None):
        """Mengembalikan order biasa yang masih berstatus NEW, disaring per simbol bila simbol diberikan."""
        return [o for o in self._orders
                if o.get("status") == "NEW"
                and (symbol is None or o["symbol"] == symbol)]

    def open_algo_orders(self, symbol=None):
        """Mengembalikan order algo yang masih berstatus NEW, disaring per simbol bila simbol diberikan."""
        return [o for o in self._algo_orders
                if o["algoStatus"] == "NEW"
                and (symbol is None or o["symbol"] == symbol)]

    def klines(self, symbol, interval, limit=100):
        """Mengembalikan klines tiruan per interval: 1h turun, 15m dan 1m turun bertahap, 4h datar, interval lain kosong."""
        if interval == "1h":
            return [kline(0.0110, 0.0105), kline(0.0105, 0.0100),
                    kline(0.0100, 0.0100)]
        if interval == "15m":
            cs = [0.0110 - i * 0.00004 for i in range(30)]
            return [kline(c + 0.00002, c) for c in cs]
        if interval == "1m":
            cs = [0.0102 - i * 0.00004 for i in range(12)]
            return [kline(c + 0.00001, c) for c in cs]
        if interval == "4h":
            return [kline(0.0100, 0.0101) for _ in range(10)]
        return []

    def ticker_24h(self, symbol=None):
        """Mengembalikan salinan daftar ticker 24 jam yang sedang disimulasikan."""
        return list(self.tickers)

    def premium_index(self, symbol=None):
        """Mengembalikan daftar kosong sebagai tiruan data premium index tanpa data."""
        return []

    def income(self, income_type=None, start_time=None, limit=100):
        """Mengembalikan daftar kosong sebagai tiruan riwayat income tanpa data."""
        return []

    def user_trades(self, symbol, start_time=None, limit=50):
        """Mengembalikan daftar kosong sebagai tiruan riwayat trade pengguna tanpa data."""
        return []

    def _new_algo_order(self, symbol, otype, side, trigger,
                        position_side=None):
        """Membuat dan menyimpan satu order algo tiruan berstatus NEW dengan id baru (positionSide dicatat bila diberikan, v1.7.5), lalu mengembalikannya."""
        self._next_id += 1
        o = {"symbol": symbol, "algoId": self._next_id, "orderType": otype,
             "side": side, "algoStatus": "NEW",
             "triggerPrice": "%.4f" % trigger,
             "closePosition": True}
        if position_side:
            o["positionSide"] = position_side
        self._algo_orders.append(o)
        return o

    def place_order(self, **p):
        """Merekam order yang dikirim; order MARKET dicatat sebagai close dan dijawab FILLED, order lain disimpan sebagai NEW dengan id baru."""
        self.place_calls.append(p)
        if p.get("type") == "MARKET":
            self.close_calls.append(p)
            return {"orderId": self._next_id + 5000, "status": "FILLED"}
        self._next_id += 1
        o = dict(p)
        o["orderId"] = self._next_id + 9000
        o["status"] = "NEW"
        self._orders.append(o)
        return {"orderId": o["orderId"], "status": "NEW"}

    def set_margin_type(self, symbol, margin_type="ISOLATED"):
        """Merekam panggilan pengaturan jenis margin untuk simbol dan mengembalikan jawaban sukses tiruan."""
        self.margin_calls.append((symbol, margin_type))
        return {"code": 200, "msg": "success"}

    def leverage_bracket(self, symbol):
        """Mengembalikan tangga leverage tiruan: bracket 1 dengan
        initialLeverage = bracket_max (v1.5.47)."""
        self.bracket_calls.append(symbol)
        return [{"symbol": symbol, "brackets": [
            {"bracket": 1, "initialLeverage": self.bracket_max,
             "notionalCap": 50000, "notionalFloor": 0,
             "maintMarginRatio": 0.004, "cum": 0}]}]

    def set_leverage(self, symbol, leverage):
        """Merekam panggilan pengaturan leverage untuk simbol dan
        mengembalikan jawaban sukses tiruan (v1.5.47)."""
        self.leverage_calls.append((symbol, leverage))
        return {"leverage": leverage, "maxNotionalValue": "1000000",
                "symbol": symbol}

    def place_algo_order(self, **p):
        """Merekam order algo yang dikirim lalu membuat order algo tiruan lewat _new_algo_order."""
        self.place_calls.append(p)
        self.algo_calls.append(p)
        return self._new_algo_order(
            p["symbol"], p["type"], p["side"],
            trigger=float(p["triggerPrice"]),
            position_side=p.get("positionSide"))

    def cancel_algo_order(self, symbol, algo_id):
        """Merekam pembatalan order algo dan mengubah status order algo yang cocok menjadi CANCELED."""
        self.cancel_calls.append((symbol, algo_id))
        for o in self._algo_orders:
            if o["algoId"] == algo_id:
                o["algoStatus"] = "CANCELED"
        return {"code": 200, "msg": "success"}

    def place_tp_sl_leg(self, symbol, side, kind, price, hedge=False):
        """Memasang satu kaki TP atau SL sebagai order algo kondisional di sisi berlawanan posisi, dengan closePosition aktif; di hedge (v1.7.5) ditambah positionSide sesuai sisi posisi."""
        close_side = "BUY" if side == "SELL" else "SELL"
        params = dict(
            algoType="CONDITIONAL", symbol=symbol, side=close_side,
            type=("TAKE_PROFIT_MARKET" if kind == "tp" else "STOP_MARKET"),
            triggerPrice=price, closePosition="true")
        if hedge:
            params["positionSide"] = "LONG" if side == "BUY" else "SHORT"
        return self.place_algo_order(**params)

    def place_tp_sl(self, symbol, side, tp_price, sl_price, hedge=False):
        """Memasang sepasang kaki TP dan SL sekaligus, lalu mengembalikan keduanya dalam dict berisi tp dan sl."""
        return {"tp": self.place_tp_sl_leg(symbol, side, "tp", tp_price,
                                           hedge=hedge),
                "sl": self.place_tp_sl_leg(symbol, side, "sl", sl_price,
                                           hedge=hedge)}

    def cancel_order(self, symbol, order_id):
        """Merekam pembatalan order biasa dan mengubah status order yang cocok menjadi CANCELED."""
        self.cancel_calls.append((symbol, order_id))
        for o in self._orders:
            if o["orderId"] == order_id:
                o["status"] = "CANCELED"
        return {"status": "CANCELED"}

    def amend_order(self, symbol, order_id, **p):
        """Merekam perubahan order dan memperbarui stopPrice order yang cocok sesuai parameter baru."""
        self.amend_calls.append((symbol, order_id, p))
        for o in self._orders:
            if o["orderId"] == order_id:
                o["stopPrice"] = "%.4f" % float(p["stopPrice"])
        return {"status": "NEW"}

    def close_market(self, symbol, side, quantity, hedge=False):
        """Menutup posisi lewat order MARKET di sisi berlawanan: reduceOnly di one-way, positionSide tanpa reduceOnly di hedge (v1.7.5)."""
        if hedge:
            return self.place_order(
                symbol=symbol,
                side="BUY" if side == "SELL" else "SELL",
                type="MARKET", quantity=quantity,
                positionSide="LONG" if side == "BUY" else "SHORT")
        return self.place_order(symbol=symbol,
                                side="BUY" if side == "SELL" else "SELL",
                                type="MARKET", quantity=quantity,
                                reduceOnly="true")


def _base_cfg(tmp, read_only):
    """Menyusun konfigurasi monitor untuk tes dari DEFAULTS dengan jalur sementara, mode baca-saja sesuai parameter, dan kredensial tiruan."""
    cfg = {k: v for k, v in M.DEFAULTS.items()}
    cfg.update({
        "base_url": "https://demo-fapi.binance.com",
        "host": "demo-fapi.binance.com",
        "recv_window": 5000, "interval_seconds": 45,
        "read_only": read_only, "max_positions": 2,
        # v1.7.0: kunci live bertipe — default demo, entry aktif,
        # batas rugi harian mati (perilaku lama tidak berubah).
        "live_mode": False, "daily_loss_limit_usdt": 0.0,
        "entries_enabled": True,
        "position_mode": "auto",  # v1.7.5: deteksi Hedge/One-way
        "margin_usdt": 2.5, "harian_margin_min_pct": 0.05,
        "harian_margin_max_pct": 0.10,
        "notional_usdt": 50.0, "leverage": 20,
        "max_leverage": 20,  # v1.5.47: cap leverage efektif
        "sl_max_usdt": 0.8, "tp_pct": 0.025, "sl_pct": 0.02,
        "reentry_cooldown_hours": 7, "close_cooldown_minutes": 30,
        "scalp_mode": False, "scalp_tp_pct": 0.025, "scalp_sl_pct": 0.02,
        "scalp_hold_max_minutes": 10, "scalp_breakeven_profit_usdt": 0.30,
        "scalp_eval_min_net_usdt": 0.50,
        "harian_mode": False, "harian_min_volume_24h_usdt": 50000000.0,
        "harian_max_spike_1h_pct": 0.40, "harian_funding_max_abs": 0.001,
        "harian_risk_pct": 0.02, "harian_sl_atr_mult": 1.5,
        "harian_sl_min_pct": 0.0015,
        "harian_tp2_rr": 2.0, "tp1_partial_pct": 0.40,
        "normal_max_loss_usdt": 0.50,
        "normal_limit_entry_timeout_minutes": 30,
        "normal_universe_top_n": 50,
        "manual_close_pct": 0.60,
        "harian_manual_close_full_loss_usdt": 0.00,
        "harian_potongan_risiko_pct": 0.5,  # v1.5.51: potong setengah risiko
        "harian_universe_top_n": 50,
        "harian_circuit_breaker_losses": 2,
        "harian_limit_entry_timeout_minutes": 10,
        "harian_eval_min_net_usdt": 0.50,
        "harian_lock_green": True,
        "harian_lock_green_threshold_usdt": 5.00,
        "harian_green_score_min": 75,
        "harian_negative_score_min": 75,
        "harian_pullback_max_pct": 0.003,
        "harian_btc_dump_pct": 0.005, "harian_reentry_cooldown_hours": 4,
        "harian_bias_min_sep_pct": 0.003,
        "tiktok_mode": False, "tiktok_universe_top_n": 50,
        "tiktok_min_volume_24h_usdt": 50000000.0,
        "tiktok_max_spike_1h_pct": 0.40, "tiktok_funding_max_abs": 0.001,
        "tiktok_risk_pct": 0.02, "tiktok_sl_min_pct": 0.005,
        "tiktok_sl_max_pct": 0.04, "tiktok_tp1_mult": 0.9,
        "tiktok_tp2_mult": 1.5, "tiktok_margin_min_pct": 0.05,
        "tiktok_margin_max_pct": 0.10, "tiktok_btc_dump_pct": 0.005,
        "tiktok_reentry_cooldown_hours": 4, "tiktok_max_positions": 2,
        "tiktok_circuit_breaker_losses": 2, "tiktok_lock_green": True,
        "tiktok_lock_green_threshold_usdt": 5.00,
        "tiktok_reversal_peak_min_usdt": 0.30,
        "tiktok_reversal_giveback_usdt": 0.30,
        "tiktok_reversal_giveback_pct": 30.0,
        "rsi_period": 14, "rsi_short_min": 60.0, "rsi_long_max": 40.0,
        "funding_max_abs": 0.005,
        "tp_min_usdt": 0.50,
        "normal_min_market_cap_usdt": 50000000.0, "breakeven_profit_usdt": 1.0,
        "hold_min_minutes": 15, "hold_max_minutes": 30,
        "score_min": 75, "score_min_day_green": 80,
        "funding_avoid_minutes": 15, "initial_virtual_balance": 73.36,
        "sim_log": os.path.join(tmp, "sim-50-usdt.md"),
        "state_file": os.path.join(tmp, "state.json"),
        "log_dir": os.path.join(tmp, "logs"),
        "skip_symbols": {"SOXSUSDT"},
        "api_key": "MOCKKEY", "api_secret": "MOCKSECRET",
    })
    return cfg


def _logger():
    """Membuat logger tes yang membuang semua log (NullHandler, level CRITICAL) supaya output tes tetap bersih."""
    import logging
    lg = logging.getLogger("test-monitor")
    lg.handlers = [logging.NullHandler()]
    lg.setLevel(logging.CRITICAL)
    return lg


def _fetch_market_caps_mati(symbols):
    """Stub fetch CoinGecko yang selalu gagal — untuk menguji fail-open
    tanpa jaringan (v1.5.40). Dipakai tes lama yang memanggil scan()
    mode normal supaya tidak ada panggilan HTTP sungguhan."""
    raise Exception("CoinGecko mati (tes)")


def _mock_position(pnl=0.5, mark=0.0099):
    """Membuat satu posisi tiruan TESTUSDT short 5000 unit di entry 0,0100 dengan PnL dan harga mark sesuai parameter."""
    return {"symbol": "TESTUSDT", "positionAmt": "-5000",
            "entryPrice": "0.0100", "markPrice": "%.4f" % mark,
            "unRealizedProfit": "%.2f" % pnl, "leverage": "20"}


def _harian_cfg(tmp):
    """Menyusun konfigurasi mode harian untuk tes dari _base_cfg dengan harian_mode diaktifkan."""
    cfg = _base_cfg(tmp, False)
    cfg["harian_mode"] = True
    return cfg




def _mk_klines_from_closes(first_open, closes, forming_close):
    """Klines 1m dari daftar close candle TUTUP + 1 candle berjalan.
    Open tiap candle = close candle sebelumnya."""
    ks, prev = [], first_open
    for c in closes:
        ks.append(kline(prev, c))
        prev = c
    ks.append(kline(prev, forming_close))
    return ks


def _mk_trend_klines(first_open, start, step, n, confirm_close,
                     forming_close):
    """n candle tutup yang close-nya bergerak `step` tiap menit dari
    `start`, lalu 1 candle konfirmasi (close=confirm_close) + 1
    candle berjalan (close=forming_close)."""
    closes = [start + i * step for i in range(n)]
    return _mk_klines_from_closes(first_open, closes + [confirm_close],
                                  forming_close)


def test_mock_tick():
    """Menguji satu tick penuh dengan client tiruan: mode baca-saja tidak mengirim order, mode trading memasang TP/SL lewat Algo API, TP/SL dari web terbaca, dan breakeven menggeser SL ke entry saat profit >= $1,00; juga menguji scan short lolos dan ditolak bila candle 1h hijau."""
    import logging
    logging.disable(logging.CRITICAL)
    # --- mode baca-saja: tidak ada order yang dikirim -------------------
    tmp = tempfile.mkdtemp()
    mc = MockClient()
    mc.positions = [_mock_position()]
    mon = M.Monitor(_base_cfg(tmp, True), mc, _logger())
    res = mon.tick()
    check("Tick baca-saja jalan (ok)", res == "ok", res)
    check("Baca-saja: 0 order dikirim", len(mc.place_calls) == 0,
          "%d calls" % len(mc.place_calls))
    # --- mode trading: TP/SL dipasang + terverifikasi -------------------
    tmp2 = tempfile.mkdtemp()
    mc2 = MockClient()
    mc2.positions = [_mock_position()]
    mon2 = M.Monitor(_base_cfg(tmp2, False), mc2, _logger())
    res2 = mon2.tick()
    tp, sl = mon2.get_tp_sl("TESTUSDT")
    check("Tick trading jalan (ok)", res2 == "ok", res2)
    check("Trading: TP+SL terpasang & aktif", bool(tp and sl),
          "TP=%s SL=%s" % (bool(tp), bool(sl)))
    algo_ok = [c for c in mc2.place_calls
               if c.get("algoType") == "CONDITIONAL"
               and "triggerPrice" in c and "stopPrice" not in c]
    check("Trading: TP/SL lewat Algo API (CONDITIONAL + triggerPrice)",
          len(algo_ok) >= 2, "%d panggilan algo" % len(algo_ok))
    # --- deteksi TP/SL yang dipasang lewat web (algo order) -------------
    mc5 = MockClient()
    mc5._new_algo_order("TESTUSDT", "TAKE_PROFIT_MARKET", "BUY", 0.0103)
    mc5._new_algo_order("TESTUSDT", "STOP_MARKET", "BUY", 0.0098)
    mon5 = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc5, _logger())
    tp5, sl5 = mon5.get_tp_sl("TESTUSDT")
    check("Deteksi: TP/SL dari web (algo order) terbaca",
          bool(tp5 and sl5)
          and abs(float(tp5["triggerPrice"]) - 0.0103) < 0.0001
          and abs(float(sl5["triggerPrice"]) - 0.0098) < 0.0001,
          "TP=%s SL=%s" % (bool(tp5), bool(sl5)))
    # --- breakeven: profit >= $1,00 -> SL digeser ke entry --------------
    tmp3 = tempfile.mkdtemp()
    mc3 = MockClient()
    mc3.positions = [_mock_position(pnl=1.20, mark=0.0098)]
    mon3 = M.Monitor(_base_cfg(tmp3, False), mc3, _logger())
    mon3.tick()
    _, sl3 = mon3.get_tp_sl("TESTUSDT")
    moved = sl3 and abs(float(sl3["triggerPrice"]) - 0.0100) < 0.0002
    check("Breakeven: SL digeser ke entry saat profit >= $1,00", bool(moved),
          "SL=%s" % (sl3 or {}).get("triggerPrice") if sl3 else "tidak ada SL")
    check("Breakeven: SL lama dibatalkan via Algo API (bukan PUT)",
          any(c[0] == "TESTUSDT" for c in mc3.cancel_calls),
          "%s" % mc3.cancel_calls)
    # --- scan: short 1h merah + di bawah MA7 15m lolos -----------------
    mc4 = MockClient()
    mon4 = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc4, _logger())
    t = {"symbol": "TESTUSDT", "priceChangePercent": "12.5",
         "quoteVolume": "500000000", "lastPrice": "0.0100",
         "highPrice": "0.0110", "lowPrice": "0.0080"}
    # v1.5.30: RSI 1h None kini ditolak — seri 1h mock default hanya
    # 3 candle (RSI tak terhitung); pakai seri naik 30 close (RSI ~80,
    # candle tutup terakhir merah) supaya setup lolos gerbang RSI.
    orig4 = mc4.klines
    # v1.5.57: ekor dicelup di bawah MA7 1 jam supaya tidak kena veto tren 1 jam.
    rise4 = [0.0090 + i * 0.00008 for i in range(28)] + [0.01090, 0.01095]
    mc4.klines = lambda s2, iv, limit=100: (
        _series(rise4) if iv == "1h" else orig4(s2, iv, limit))
    s = mon4._evaluate(t, "SELL")
    check("Scan: setup short A-grade ditemukan", bool(s) and s["score"] >= 70,
          "skor %s" % (s or {}).get("score"))
    # 1h hijau -> short ditolak
    mc4b = MockClient()
    mon4b = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc4b, _logger())
    orig = mc4b.klines

    def klines_green(symbol, interval, limit=100):
        """Pengganti klines untuk tes scan: candle 1h hijau (naik), sedangkan interval lain memakai klines asli mock."""
        if interval == "1h":
            return [kline(0.0100, 0.0105), kline(0.0105, 0.0110),
                    kline(0.0110, 0.0110)]
        return orig(symbol, interval, limit)
    mc4b.klines = klines_green
    check("Scan: short ditolak bila candle 1h hijau",
          mon4b._evaluate(t, "SELL") is None)
    logging.disable(logging.NOTSET)


def _series(closes):
    """Bangun klines 1h/15m/1m dari daftar close (open = close sebelumnya)."""
    out = []
    o = closes[0]
    for c in closes:
        out.append(kline(o, c))
        o = c
    return out


def test_rsi_atr():
    """Menguji RSI dan ATR murni serta gerbang RSI di scan: RSI naik mendekati 100, turun mendekati 0, bolak-balik mendekati 50, data kurang menghasilkan None; ATR tetap 2; TP 2,5% dan SL 2% harga; short ditolak bila RSI 1h < 60 dan long lolos bila RSI 1h <= 40."""
    import logging
    logging.disable(logging.CRITICAL)
    # --- RSI murni ------------------------------------------------------
    up = [100.0 + i for i in range(20)]
    check("RSI: naik terus -> ~100", (M.rsi(up) or 0) > 90,
          "%.1f" % (M.rsi(up) or 0))
    down = [120.0 - i for i in range(20)]
    r_down = M.rsi(down)
    check("RSI: turun terus -> ~0", r_down is not None and r_down < 10,
          "%.1f" % (r_down if r_down is not None else -1))
    alt = [100.0 + (1 if i % 2 == 0 else -1) * 0.5 for i in range(20)]
    r_alt = M.rsi(alt)
    check("RSI: bolak-balik -> ~50",
          r_alt is not None and 40 < r_alt < 60, "%.1f" % (r_alt or -1))
    check("RSI: data kurang -> None", M.rsi([100.0] * 10) is None)
    # --- ATR murni ------------------------------------------------------
    ks = []
    for i in range(20):
        ks.append([1700000000000 + i * 3600000, "100", "101", "99", "100",
                   "1000", 1700000000000 + i * 3600000 + 3599999, "1000",
                   10, "500", "500", "0"])
    check("ATR: TR tetap 2 -> ATR 2", abs((M.atr(ks) or 0) - 2.0) < 1e-9,
          "%s" % M.atr(ks))
    check("ATR: data kurang -> None", M.atr(ks[:10]) is None)
    # --- TP/SL persen tetap -------------------------------------------------
    mc0 = MockClient()
    mon0 = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc0, _logger())
    # Tick mock 0,0001 kasar: pakai tick 0,00001 supaya 2,5% terbaca tepat.
    mon0.filters["TESTUSDT"] = {"tickSize": 0.00001, "stepSize": 1,
                                "minQty": 1, "minNotional": 5}
    pos0 = {"symbol": "TESTUSDT", "side": "SELL", "entry": 0.01, "qty": 5000.0}
    check("TP/SL tetap: SL = 2% harga",
          abs(mon0._sl_price(pos0) - 0.0102) < 1e-9,
          "%s" % mon0._sl_price(pos0))
    check("TP/SL tetap: TP = 2,5% harga",
          abs(mon0._tp_price(pos0) - 0.00975) < 1e-9,
          "%s" % mon0._tp_price(pos0))
    # --- gate RSI di scan -------------------------------------------------
    t = {"symbol": "TESTUSDT", "priceChangePercent": "12.5",
         "quoteVolume": "500000000", "lastPrice": "0.0100",
         "highPrice": "0.0110", "lowPrice": "0.0080"}
    # 1h jatuh terus (RSI ~0): short ditolak walau syarat lain lolos
    mcA = MockClient()
    monA = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mcA, _logger())
    origA = mcA.klines
    fall = [0.0110 - i * 0.0001 for i in range(30)]
    mcA.klines = lambda s, iv, limit=100: (
        _series(fall) if iv == "1h" else origA(s, iv, limit))
    r_fall = M.rsi(fall[:-1])
    check("RSI gate: short ditolak bila RSI 1h < 60",
          monA._evaluate(t, "SELL") is None,
          "RSI 1h %.0f" % (r_fall if r_fall is not None else -1))
    # 1h naik kuat lalu candle terakhir merah (RSI ~98): short lolos
    mcB = MockClient()
    monB = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mcB, _logger())
    origB = mcB.klines
    rise = [0.0090 + i * 0.00008 for i in range(28)] + [0.0110, 0.01105]
    mcB.klines = lambda s, iv, limit=100: (
        _series(rise) if iv == "1h" else origB(s, iv, limit))
    sB = monB._evaluate(t, "SELL")
    check("RSI gate: short lolos bila RSI 1h >= 60", bool(sB),
          "skor %s" % (sB or {}).get("score"))
    if sB:
        sl_d = abs(sB["sl"] - sB["entry"])
        tp_d = abs(sB["entry"] - sB["tp"])
        # Batas longgar: tick mock 0,0001 = ~1% harga, pembulatan tick
        # bisa menggeser jarak sampai 1 tick dari 2% / 2,5%.
        check("TP/SL tetap: SL ~2% harga (+-1 tick)",
              0.015 * sB["entry"] <= sl_d <= 0.03 * sB["entry"],
              "SL %.4f (%.2f%%)" % (sl_d, sl_d / sB["entry"] * 100))
        check("TP/SL tetap: TP ~2,5% harga, R:R ~1,25",
              0.02 * sB["entry"] <= tp_d <= 0.035 * sB["entry"]
              and tp_d >= sl_d,
              "TP %.4f (%.2f%%)" % (tp_d, tp_d / sB["entry"] * 100))
    # Long: 1h jatuh lalu pantul (RSI ~2), 15m/1m naik di atas MA7
    mcC = MockClient()
    monC = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mcC, _logger())
    origC = mcC.klines
    # v1.5.57: ekor dipantul ke atas MA7 1 jam supaya tidak kena veto tren 1 jam.
    fall_long = [0.0110 - i * 0.00008 for i in range(28)] + [0.00940, 0.00945]
    up15 = [0.0090 + i * 0.00005 for i in range(30)]
    up1 = [0.0100 + i * 0.00005 for i in range(12)]

    def klines_long(symbol, interval, limit=100):
        """Pengganti klines untuk sisi long: 1h jatuh lalu pantul, 15m dan 1m naik, interval lain memakai klines asli mock."""
        if interval == "1h":
            return _series(fall_long)
        if interval == "15m":
            return _series(up15)
        if interval == "1m":
            return _series(up1)
        return origC(symbol, interval, limit)
    mcC.klines = klines_long
    sC = monC._evaluate(dict(t, lastPrice="0.0105"), "BUY")
    check("RSI gate: long lolos bila RSI 1h <= 40", bool(sC),
          "skor %s" % (sC or {}).get("score"))
    logging.disable(logging.NOTSET)


def test_near_miss():
    """Menguji pencatatan near-miss: _evaluate yang gugur menyimpan alasan dan skor tertinggi, dan scan kosong tetap menyimpan kandidat terbaik itu."""
    import logging
    logging.disable(logging.CRITICAL)
    t = {"symbol": "TESTUSDT", "priceChangePercent": "12.5",
         "quoteVolume": "500000000", "lastPrice": "0.0100",
         "highPrice": "0.0110", "lowPrice": "0.0080"}
    # 1h jatuh terus: short gugur di gate RSI (skor 35 v1.7.8: MA7 35,
    # tanpa 25 poin candle 1h), long gugur di MA7 15m (0)
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc, _logger())
    orig = mc.klines
    fall = [0.0110 - i * 0.0001 for i in range(30)]
    mc.klines = lambda s, iv, limit=100: (
        _series(fall) if iv == "1h" else orig(s, iv, limit))
    check("Near-miss: _evaluate gugur mencatat alasan",
          mon._evaluate(t, "SELL") is None and mon._near_miss is not None
          and mon._near_miss["score"] == 35
          and "RSI" in mon._near_miss["reason"],
          "%s" % mon._near_miss)
    # scan() penuh: tidak ada setup, near-miss tetap yang tertinggi.
    # v1.5.40: scan mode normal menghangatkan cache market cap —
    # stub fetch supaya tes tidak menyentuh jaringan (fail-open).
    mc.tickers = [dict(t)]
    orig_fetch = M.fetch_market_caps
    M.fetch_market_caps = _fetch_market_caps_mati
    try:
        got_scan = mon.scan(-1.0)
    finally:
        M.fetch_market_caps = orig_fetch
    check("Near-miss: scan kosong menyimpan kandidat terbaik",
          got_scan is None and mon._near_miss is not None
          and mon._near_miss["score"] == 35
          and mon._near_miss["symbol"] == "TESTUSDT",
          "%s" % mon._near_miss)
    logging.disable(logging.NOTSET)


def test_scan_rejects_detail():
    """v1.5.3: scan kosong mengarsipkan SEMUA penolakan (bukan cuma
    near-miss tertinggi) — supaya alasan gugur tiap kandidat terlihat
    di log detail "Tolak: ..."."""
    import logging
    logging.disable(logging.CRITICAL)
    t = {"symbol": "TESTUSDT", "priceChangePercent": "12.5",
         "quoteVolume": "500000000", "lastPrice": "0.0100",
         "highPrice": "0.0110", "lowPrice": "0.0080"}
    t_low = {"symbol": "LOWUSDT", "priceChangePercent": "-12.5",
             "quoteVolume": "100000000", "lastPrice": "0.0100",
             "highPrice": "0.0110", "lowPrice": "0.0080"}
    # 1h jatuh terus: TESTUSDT short gugur di gate RSI (skor 35
    # v1.7.8), LOWUSDT long gugur di MA7 15m (skor 0 — gerbang
    # candle 1h sudah dihapus v1.7.8). v1.5.40: filter
    # volume 1h sudah dihapus — scan mode normal menghangatkan cache
    # market cap, jadi fetch di-stub mati supaya tes tidak menyentuh
    # jaringan (fail-open: kandidat lolos filter market cap).
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc, _logger())
    orig_fetch = M.fetch_market_caps
    M.fetch_market_caps = _fetch_market_caps_mati
    orig = mc.klines
    fall = [0.0110 - i * 0.0001 for i in range(30)]
    mc.klines = lambda s, iv, limit=100: (
        _series(fall) if iv == "1h" else orig(s, iv, limit))
    mc.tickers = [dict(t), dict(t_low)]
    got = mon.scan(-1.0)
    # v1.5.44: tiap ticker dievaluasi SEKALI (sisi dari tanda
    # perubahan: TESTUSDT naik -> SELL, LOWUSDT turun -> BUY) —
    # jadi 2 penolakan. Yang lama 4 penolakan (2x2) adalah artefak
    # daftar per-sisi: pada fixture kecil 2 ticker, keduanya masuk
    # ke daftar gainer DAN loser sekaligus; di produksi dengan 744
    # ticker kedua daftar itu disjoint sehingga tiap simbol memang
    # hanya dievaluasi sekali.
    syms = {r["symbol"] for r in mon._rejects}
    reasons = [r["reason"] for r in mon._rejects]
    check("Detail tolak: scan kosong mengarsipkan 2 penolakan "
          "(1 per ticker)",
          got is None and len(mon._rejects) == 2
          and syms == {"TESTUSDT", "LOWUSDT"},
          "rejects=%s" % (mon._rejects,))
    check("Detail tolak: alasan berbeda-beda (RSI vs MA7 15m)",
          len(set(reasons)) == 2 and any("RSI" in r for r in reasons),
          "reasons=%s" % (reasons,))
    check("Detail tolak: near-miss tetap yang skor tertinggi (TESTUSDT 35)",
          mon._near_miss is not None
          and mon._near_miss["symbol"] == "TESTUSDT"
          and mon._near_miss["score"] == 35,
          "%s" % mon._near_miss)
    # Scan berikutnya me-reset daftar (tidak menumpuk dari scan lama).
    mc.tickers = [dict(t)]
    mon.scan(-1.0)
    check("Detail tolak: scan berikutnya me-reset daftar penolakan",
          len(mon._rejects) == 1
          and {r["symbol"] for r in mon._rejects} == {"TESTUSDT"},
          "rejects=%s" % (mon._rejects,))
    M.fetch_market_caps = orig_fetch
    logging.disable(logging.NOTSET)


def test_funding_filter():
    """Menguji filter funding mode normal: short lolos tanpa data funding, ditolak bila funding < -0,5% dan lolos lagi di -0,2%; long ditolak bila funding > +0,5%."""
    import logging
    logging.disable(logging.CRITICAL)
    t = {"symbol": "TESTUSDT", "priceChangePercent": "12.5",
         "quoteVolume": "500000000", "lastPrice": "0.0100",
         "highPrice": "0.0110", "lowPrice": "0.0080"}
    # Setup short yang lolos semua gate (1h naik lalu merah, RSI tinggi)
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc, _logger())
    orig = mc.klines
    rise = [0.0090 + i * 0.00008 for i in range(28)] + [0.0110, 0.01105]
    mc.klines = lambda s, iv, limit=100: (
        _series(rise) if iv == "1h" else orig(s, iv, limit))
    s0 = mon._evaluate(t, "SELL")
    check("Funding: setup short lolos tanpa data funding", bool(s0),
          "skor %s" % (s0 or {}).get("score"))
    # funding -1,35% -> short ditolak
    mon._funding = {"TESTUSDT": -0.0135}
    check("Funding: short ditolak bila funding < -0,5%",
          mon._evaluate(t, "SELL") is None
          and mon._near_miss is not None
          and "funding" in mon._near_miss["reason"],
          "%s" % mon._near_miss)
    # funding -0,2% (di bawah ambang) -> short lolos lagi
    mon._funding = {"TESTUSDT": -0.002}
    check("Funding: short lolos bila funding -0,2%",
          bool(mon._evaluate(t, "SELL")))
    # Long: funding +1,35% -> long ditolak
    mc2 = MockClient()
    mon2 = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc2, _logger())
    orig2 = mc2.klines
    # v1.5.57: ekor dipantul ke atas MA7 1 jam supaya tidak kena veto tren 1 jam.
    fall_long = [0.0110 - i * 0.00008 for i in range(28)] + [0.00940, 0.00945]
    up15 = [0.0090 + i * 0.00005 for i in range(30)]
    up1 = [0.0100 + i * 0.00005 for i in range(12)]

    def klines_long(symbol, interval, limit=100):
        """Pengganti klines untuk sisi long pada uji funding: 1h jatuh lalu pantul, 15m dan 1m naik, interval lain memakai klines asli mock."""
        if interval == "1h":
            return _series(fall_long)
        if interval == "15m":
            return _series(up15)
        if interval == "1m":
            return _series(up1)
        return orig2(symbol, interval, limit)
    mc2.klines = klines_long
    mon2._funding = {"TESTUSDT": 0.0135}
    check("Funding: long ditolak bila funding > +0,5%",
          mon2._evaluate(dict(t, lastPrice="0.0105"), "BUY") is None
          and mon2._near_miss is not None
          and "funding" in mon2._near_miss["reason"],
          "%s" % mon2._near_miss)
    logging.disable(logging.NOTSET)


def test_trend4h_veto():
    """v1.5.30 (perintah Ayah 26 Nov 2026 14:56 WIB): tren 4 jam adalah
    VETO di mode normal — bukan lagi penalti -15. Dasar data: 9 dari 11
    posisi rugi mode normal 26 Nov masuk melawan tren 4 jam, penalti
    tidak menghentikan satu pun (skor 85 tetap lolos ambang 70)."""
    import logging
    logging.disable(logging.CRITICAL)
    t = {"symbol": "TESTUSDT", "priceChangePercent": "12.5",
         "quoteVolume": "500000000", "lastPrice": "0.0100",
         "highPrice": "0.0110", "lowPrice": "0.0080"}
    # Setup short yang lolos semua gate (1h naik lalu merah, RSI tinggi)
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc, _logger())
    # v1.5.40: isi cache market cap supaya +5 skor ikut terhitung
    # (dulu +5 volume selalu ada karena vol lolos filter keras).
    mon._mc_cache = {"TESTUSDT": 60000000.0}
    orig = mc.klines
    rise = [0.0090 + i * 0.00008 for i in range(28)] + [0.0110, 0.01105]
    strong4h = [0.0100 * (1 + 0.01 * i) for i in range(10)]
    weak4h = [0.0100 * (1 - 0.01 * i) for i in range(10)]

    def klines_strong4h(symbol, interval, limit=100):
        """Pengganti klines dengan tren 4h naik kuat (uptrend) untuk menguji veto short."""
        if interval == "1h":
            return _series(rise)
        if interval == "4h":
            return _series(strong4h)
        return orig(symbol, interval, limit)
    mc.klines = klines_strong4h
    s = mon._evaluate(t, "SELL")
    check("4h veto: SHORT ditolak saat 4h uptrend kuat",
          s is None and mon._near_miss is not None
          and "4h uptrend (veto)" in mon._near_miss["reason"],
          "%s" % mon._near_miss)

    def klines_weak4h(symbol, interval, limit=100):
        """Pengganti klines dengan tren 4h turun kuat (downtrend) untuk menguji short searah tren."""
        if interval == "1h":
            return _series(rise)
        if interval == "4h":
            return _series(weak4h)
        return orig(symbol, interval, limit)
    mc.klines = klines_weak4h
    s2 = mon._evaluate(t, "SELL")
    check("4h veto: SHORT lolos saat 4h downtrend (searah)",
          s2 is not None and s2["score"] == 100,
          "skor %s" % (s2 or {}).get("score"))
    # Tanpa tren 4h kuat (mock default: close == MA7) skor tetap 100
    mc.klines = lambda s2, iv, limit=100: (
        _series(rise) if iv == "1h" else orig(s2, iv, limit))
    s3 = mon._evaluate(t, "SELL")
    check("4h veto: SHORT lolos saat 4h datar skor tetap 100",
          s3 is not None and s3["score"] == 100,
          "skor %s" % (s3 or {}).get("score"))
    # Sisi LONG: setup long + 4h downtrend kuat -> veto; + 4h uptrend -> lolos
    mc2 = MockClient()
    mon2 = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc2, _logger())
    # v1.5.40: isi cache market cap (lihat mon di atas).
    mon2._mc_cache = {"TESTUSDT": 60000000.0}
    orig2 = mc2.klines
    # v1.5.57: ekor dipantul ke atas MA7 1 jam supaya tidak kena veto tren 1 jam.
    fall_long = [0.0110 - i * 0.00008 for i in range(28)] + [0.00940, 0.00945]
    up15 = [0.0090 + i * 0.00005 for i in range(30)]
    up1 = [0.0100 + i * 0.00005 for i in range(12)]

    def klines_long_weak4h(symbol, interval, limit=100):
        """Pengganti klines untuk sisi long dengan tren 4h turun kuat, untuk menguji veto long."""
        if interval == "1h":
            return _series(fall_long)
        if interval == "15m":
            return _series(up15)
        if interval == "1m":
            return _series(up1)
        if interval == "4h":
            return _series(weak4h)
        return orig2(symbol, interval, limit)
    mc2.klines = klines_long_weak4h
    s4 = mon2._evaluate(dict(t, lastPrice="0.0105"), "BUY")
    check("4h veto: LONG ditolak saat 4h downtrend kuat",
          s4 is None and mon2._near_miss is not None
          and "4h downtrend (veto)" in mon2._near_miss["reason"],
          "%s" % mon2._near_miss)

    def klines_long_strong4h(symbol, interval, limit=100):
        """Pengganti klines untuk sisi long dengan tren 4h naik kuat, untuk menguji long searah tren."""
        if interval == "1h":
            return _series(fall_long)
        if interval == "15m":
            return _series(up15)
        if interval == "1m":
            return _series(up1)
        if interval == "4h":
            return _series(strong4h)
        return orig2(symbol, interval, limit)
    mc2.klines = klines_long_strong4h
    s5 = mon2._evaluate(dict(t, lastPrice="0.0105"), "BUY")
    check("4h veto: LONG lolos saat 4h uptrend (searah)",
          s5 is not None and s5["score"] == 100,
          "skor %s" % (s5 or {}).get("score"))
    mc2.klines = lambda s2, iv, limit=100: (
        _series(fall_long) if iv == "1h"
        else _series(up15) if iv == "15m"
        else _series(up1) if iv == "1m"
        else orig2(s2, iv, limit))
    s6 = mon2._evaluate(dict(t, lastPrice="0.0105"), "BUY")
    check("4h veto: LONG lolos saat 4h datar skor tetap 100",
          s6 is not None and s6["score"] == 100,
          "skor %s" % (s6 or {}).get("score"))
    logging.disable(logging.NOTSET)


def test_trend1h_veto():
    """v1.5.57 (perintah Ayah 4 Des 2026 06:58 WIB): tren 1 jam adalah
    VETO di mode normal — short melawan uptrend 1 jam (close di atas
    MA7 1 jam yang naik) dan long melawan downtrend 1 jam (close di
    bawah MA7 1 jam yang turun) ditolak. Tren diukur dari posisi harga
    terhadap MA7 1 jam + kemiringannya, bukan warna candle terakhir
    (desain candle dead code: gerbang konfirmasi memakai candle yang
    sama, SELL butuh merah sementara veto butuh hijau)."""
    import logging
    logging.disable(logging.CRITICAL)
    t = {"symbol": "TESTUSDT", "priceChangePercent": "12.5",
         "quoteVolume": "500000000", "lastPrice": "0.0100",
         "highPrice": "0.0110", "lowPrice": "0.0080"}
    # Setup short yang lolos semua gate lain (1h naik lalu merah, RSI tinggi)
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc, _logger())
    # v1.5.40: isi cache market cap supaya +5 skor ikut terhitung.
    mon._mc_cache = {"TESTUSDT": 60000000.0}
    orig = mc.klines
    # VETO: konfirmasi merah tapi close di atas MA7 1 jam yang naik.
    naik = [0.0090 + i * 0.00008 for i in range(27)] + [0.01116, 0.01110, 0.01112]

    def klines_naik(symbol, interval, limit=100):
        """Pengganti klines untuk veto 1h short: 1h naik, candle tutup terakhir merah tapi close di atas MA7 1 jam yang naik."""
        if interval == "1h":
            return _series(naik)
        return orig(symbol, interval, limit)
    mc.klines = klines_naik
    s = mon._evaluate(t, "SELL")
    check("1h veto: SHORT ditolak saat close di atas MA7 1 jam yang naik",
          s is None and mon._near_miss is not None
          and "1h uptrend (veto)" in mon._near_miss["reason"],
          "%s" % mon._near_miss)
    # TIDAK over-fire: close di bawah MA7 1 jam -> lolos skor 100.
    celup = [0.0090 + i * 0.00008 for i in range(28)] + [0.01090, 0.01095]
    mc.klines = lambda s2, iv, limit=100: (
        _series(celup) if iv == "1h" else orig(s2, iv, limit))
    s2 = mon._evaluate(t, "SELL")
    check("1h veto: SHORT lolos saat close di bawah MA7 1 jam",
          s2 is not None and s2["score"] == 100,
          "skor %s" % (s2 or {}).get("score"))
    # TIDAK over-fire: close di atas MA7 tapi MA7 TURUN -> lolos.
    # Naik besar dulu (RSI ~70), lalu turun, lalu pantul + celup merah.
    naik2 = [0.0090 + i * 0.00020 for i in range(15)]
    turun2 = [naik2[-1] - (i + 1) * 0.00008 for i in range(12)]
    ujung = turun2[-1]
    slope_sell = naik2 + turun2 + [ujung + 0.00060, ujung + 0.00050,
                                   ujung + 0.00055]
    mc.klines = lambda s2, iv, limit=100: (
        _series(slope_sell) if iv == "1h" else orig(s2, iv, limit))
    s3 = mon._evaluate(t, "SELL")
    check("1h veto: SHORT lolos saat MA7 1 jam turun walau close di atas MA7",
          s3 is not None and s3["score"] == 100,
          "skor %s" % (s3 or {}).get("score"))
    # Sisi LONG: setup long + downtrend 1 jam -> veto; + pantul -> lolos.
    mc2 = MockClient()
    mon2 = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc2, _logger())
    # v1.5.40: isi cache market cap (lihat mon di atas).
    mon2._mc_cache = {"TESTUSDT": 60000000.0}
    orig2 = mc2.klines
    jatuh = [0.0110 - i * 0.00008 for i in range(27)] + [0.00884, 0.00890, 0.00888]
    up15 = [0.0090 + i * 0.00005 for i in range(30)]
    up1 = [0.0100 + i * 0.00005 for i in range(12)]

    def klines_jatuh(symbol, interval, limit=100):
        """Pengganti klines untuk veto 1h long: 1h jatuh, candle tutup terakhir hijau tapi close di bawah MA7 1 jam yang turun."""
        if interval == "1h":
            return _series(jatuh)
        if interval == "15m":
            return _series(up15)
        if interval == "1m":
            return _series(up1)
        return orig2(symbol, interval, limit)
    mc2.klines = klines_jatuh
    s4 = mon2._evaluate(dict(t, lastPrice="0.0105"), "BUY")
    check("1h veto: LONG ditolak saat close di bawah MA7 1 jam yang turun",
          s4 is None and mon2._near_miss is not None
          and "1h downtrend (veto)" in mon2._near_miss["reason"],
          "%s" % mon2._near_miss)
    # TIDAK over-fire: close di atas MA7 1 jam -> lolos skor 100.
    pantul = [0.0110 - i * 0.00008 for i in range(28)] + [0.00940, 0.00945]

    def klines_pantul(symbol, interval, limit=100):
        """Pengganti klines untuk long lolos veto 1h: ekor 1h dipantul ke atas MA7 1 jam."""
        if interval == "1h":
            return _series(pantul)
        if interval == "15m":
            return _series(up15)
        if interval == "1m":
            return _series(up1)
        return orig2(symbol, interval, limit)
    mc2.klines = klines_pantul
    s5 = mon2._evaluate(dict(t, lastPrice="0.0105"), "BUY")
    check("1h veto: LONG lolos saat close di atas MA7 1 jam",
          s5 is not None and s5["score"] == 100,
          "skor %s" % (s5 or {}).get("score"))
    # TIDAK over-fire: close di bawah MA7 tapi MA7 NAIK -> lolos.
    # Turun besar dulu (RSI ~30), lalu naik, lalu celup + pantul hijau.
    jatuh2 = [0.0110 - i * 0.00020 for i in range(15)]
    pulih2 = [jatuh2[-1] + (i + 1) * 0.00008 for i in range(12)]
    ujung2 = pulih2[-1]
    slope_buy = jatuh2 + pulih2 + [ujung2 - 0.00060, ujung2 - 0.00050,
                                   ujung2 - 0.00055]

    def klines_slope_buy(symbol, interval, limit=100):
        """Pengganti klines untuk long lolos veto 1h saat MA7 naik: ekor 1h celup di bawah MA7 yang sedang naik."""
        if interval == "1h":
            return _series(slope_buy)
        if interval == "15m":
            return _series(up15)
        if interval == "1m":
            return _series(up1)
        return orig2(symbol, interval, limit)
    mc2.klines = klines_slope_buy
    s6 = mon2._evaluate(dict(t, lastPrice="0.0105"), "BUY")
    check("1h veto: LONG lolos saat MA7 1 jam naik walau close di bawah MA7",
          s6 is not None and s6["score"] == 100,
          "skor %s" % (s6 or {}).get("score"))
    # Harian tidak disentuh: setup LONG harian tetap lolos _evaluate.
    ticker_h = {"symbol": "TESTUSDT", "quoteVolume": "80000000",
                "lastPrice": "0.01445", "priceChangePercent": "5.0",
                "highPrice": "0.0150", "lowPrice": "0.0130"}
    mon_h, _mc_h = _harian_mon(tempfile.mkdtemp(), _harian_klines_long,
                               ticker_h)
    # Batas atas margin dilonggarkan seperti test_harian_evaluate
    # supaya jalur lolos teruji (rentang 5-10% diuji terpisah di
    # test_harian_margin_rentang_5_10_persen).
    mon_h.cfg["harian_margin_max_pct"] = 0.5
    s_h = mon_h._evaluate(dict(ticker_h), None)
    check("1h veto: setup harian tetap lolos _evaluate",
          s_h is not None and s_h["side"] == "BUY",
          "s=%s" % (s_h,))
    logging.disable(logging.NOTSET)


def test_rsi_none_fail_closed():
    """v1.5.30: RSI(14) 1h None (data kurang dari 15 close) harus TOLAK
    di mode normal, kedua sisi — sebelumnya None lolos diam-diam karena
    gerbang memakai `if rsi_1h is not None and ...`."""
    import logging
    logging.disable(logging.CRITICAL)
    t = {"symbol": "TESTUSDT", "priceChangePercent": "12.5",
         "quoteVolume": "500000000", "lastPrice": "0.0100",
         "highPrice": "0.0110", "lowPrice": "0.0080"}
    # SHORT: 1h hanya 10 candle (RSI butuh 15) — candle tutup terakhir merah
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc, _logger())
    orig = mc.klines
    short10 = [0.0090 + i * 0.00008 for i in range(8)] + [0.00940, 0.00945]
    mc.klines = lambda s2, iv, limit=100: (
        _series(short10) if iv == "1h" else orig(s2, iv, limit))
    s = mon._evaluate(t, "SELL")
    check("RSI None: SHORT ditolak bila RSI 1h tidak terhitung",
          s is None and mon._near_miss is not None
          and "RSI 1h tidak tersedia" in mon._near_miss["reason"],
          "%s" % mon._near_miss)
    # LONG: 1h hanya 10 candle — candle tutup terakhir hijau
    mc2 = MockClient()
    mon2 = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc2, _logger())
    orig2 = mc2.klines
    long10 = [0.0110 - i * 0.00008 for i in range(8)] + [0.01060, 0.01055]
    up15 = [0.0090 + i * 0.00005 for i in range(30)]
    up1 = [0.0100 + i * 0.00005 for i in range(12)]
    mc2.klines = lambda s2, iv, limit=100: (
        _series(long10) if iv == "1h"
        else _series(up15) if iv == "15m"
        else _series(up1) if iv == "1m"
        else orig2(s2, iv, limit))
    s2 = mon2._evaluate(dict(t, lastPrice="0.0105"), "BUY")
    check("RSI None: LONG ditolak bila RSI 1h tidak terhitung",
          s2 is None and mon2._near_miss is not None
          and "RSI 1h tidak tersedia" in mon2._near_miss["reason"],
          "%s" % mon2._near_miss)
    logging.disable(logging.NOTSET)


def test_fmt_price():
    """Menguji pemformatan harga sesuai tickSize (4 desimal, 5 desimal, 2 desimal) dan memastikan TP/SL dikirim sebagai string presisi tick."""
    check("fmt_price: float kotor -> string 4 desimal",
          M.fmt_price(0.041100000000000005, 0.0001) == "0.0411",
          M.fmt_price(0.041100000000000005, 0.0001))
    check("fmt_price: tick 5 desimal",
          M.fmt_price(0.043250000000000004, 0.00001) == "0.04325",
          M.fmt_price(0.043250000000000004, 0.00001))
    check("fmt_price: ETH 2 desimal",
          M.fmt_price(1697.9, 0.01) == "1697.90",
          M.fmt_price(1697.9, 0.01))
    # ensure_tp_sl mengirim triggerPrice sebagai string presisi tick
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc, _logger())
    mon.filters["BANUSDT"] = {"tickSize": 0.0001, "stepSize": 1,
                              "minQty": 1, "minNotional": 5}
    # v1.4.1: ensure_tp_sl kini mengecek posisi masih ada — seed posisinya
    mc.positions = [{"symbol": "BANUSDT", "positionAmt": "-1179",
                     "entryPrice": "0.04239", "markPrice": "0.04200",
                     "unRealizedProfit": "-0.20", "leverage": "20"}]
    pos = {"symbol": "BANUSDT", "side": "SELL", "entry": 0.04239,
           "qty": 1179.0, "pnl": -0.20}
    ok = mon.ensure_tp_sl(pos, 0.041100000000000005, 0.043200000000000003)
    calls = mc.algo_calls[-2:]
    check("fmt_price: TP/SL dikirim sebagai string presisi tick",
          ok and len(calls) == 2
          and calls[0]["triggerPrice"] == "0.0411"
          and calls[1]["triggerPrice"] == "0.0432",
          "%s" % [c.get("triggerPrice") for c in calls])
    logging.disable(logging.NOTSET)


def test_fmt_qty():
    """v1.5.25 (insiden TP1 SOXL 24 Nov 2026): quantity harus dikirim
    sebagai string presisi stepSize — float mentah floor_to_step
    (0.30000000000000004) ditolak Binance dengan -1111."""
    check("fmt_qty: float kotor 0.30000000000000004 step 0.1 -> \"0.3\"",
          M.fmt_qty(0.30000000000000004, 0.1) == "0.3",
          M.fmt_qty(0.30000000000000004, 0.1))
    check("fmt_qty: float kotor 1.7000000000000002 step 0.1 -> \"1.7\"",
          M.fmt_qty(1.7000000000000002, 0.1) == "1.7",
          M.fmt_qty(1.7000000000000002, 0.1))
    check("fmt_qty: step 0.001 -> 3 desimal",
          M.fmt_qty(123.456789, 0.001) == "123.456",
          M.fmt_qty(123.456789, 0.001))
    check("fmt_qty: step 1 -> tanpa desimal",
          M.fmt_qty(3000.0, 1) == "3000",
          M.fmt_qty(3000.0, 1))
    check("fmt_qty: step 0 -> str(value) apa adanya",
          M.fmt_qty(2.5, 0) == "2.5",
          M.fmt_qty(2.5, 0))


def test_fmt_qty_tp1_order():
    """v1.5.25: pasang ulang TP1 mengirim quantity sebagai string
    bersih sesuai stepSize (kasus SOXL: tp1_qty float kotor
    0.30000000000000004 harus terkirim sebagai "0.3")."""
    import logging
    logging.disable(logging.CRITICAL)
    mon, mc, pos = _harian_mon_pos(tempfile.mkdtemp(), 10, 0.10,
                                   qty=0.5, qty_open=0.5, entry=0.0100)
    mon.filters["TESTUSDT"] = {"tickSize": 0.0001, "stepSize": 0.1,
                               "minQty": 0.1, "minNotional": 0}
    st = mon.state["positions"]["TESTUSDT"]
    st["tp1_qty"] = 0.30000000000000004  # 0.5 * 0.6, float kotor
    st["tp1_price"] = 0.0101
    got = mon.manage_position(dict(pos))
    tp1 = [o for o in mc._orders if o.get("type") == "LIMIT"
           and o.get("reduceOnly") == "true"]
    check("fmt_qty TP1: pasang ulang TP1 terkirim quantity \"0.3\" (str)",
          got is False and len(tp1) == 1
          and tp1[0].get("quantity") == "0.3"
          and isinstance(tp1[0].get("quantity"), str),
          "%s" % [o.get("quantity") for o in tp1])
    logging.disable(logging.NOTSET)


def test_ensure_tp_sl_position_closed():
    """v1.4.1 (insiden MAGMA 22 Nov 2026 02:18 WIB): posisi sudah tutup di
    exchange saat TP/SL hilang — monitor berhenti tenang, tanpa retry 5x
    dan tanpa KRITIS. Satu percobaan gagal -4509 lalu cek posisi = tutup."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc, _logger())
    mon.filters["TESTUSDT"] = {"tickSize": 0.0001, "stepSize": 1,
                               "minQty": 1, "minNotional": 5}
    mc.positions = [_mock_position(pnl=-0.20)]
    pos = {"symbol": "TESTUSDT", "side": "SELL", "entry": 0.0100,
           "qty": 5000.0, "pnl": -0.20}

    def _fail_4509(symbol, side, kind, price):
        # Simulasi MAGMA: pasang ditolak -4509 karena posisi sudah tutup.
        """Stub place_tp_sl_leg yang meniru insiden MAGMA: memasang ditolak -4509 karena posisi sudah tutup, lalu mengosongkan posisi."""
        mc.positions = []
        raise RuntimeError("API error -4509: No position to close")
    mc.place_tp_sl_leg = _fail_4509
    ok = mon.ensure_tp_sl(pos, 0.0095, 0.0105)
    check("MAGMA: ensure_tp_sl berhenti tenang bila posisi sudah tutup",
          ok is True and len(mc.algo_calls) == 0,
          "ok=%s algo_calls=%d" % (ok, len(mc.algo_calls)))

    # Jalur kedua: posisi hilang SEBELUM percobaan pertama (tanpa -4509).
    mc2 = MockClient()
    mon2 = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc2, _logger())
    mon2.filters["TESTUSDT"] = {"tickSize": 0.0001, "stepSize": 1,
                                "minQty": 1, "minNotional": 5}
    mc2.positions = [_mock_position(pnl=-0.20)]
    mc2.positions = []  # tutup di antara tick dan ensure_tp_sl
    ok2 = mon2.ensure_tp_sl(dict(pos), 0.0095, 0.0105)
    check("MAGMA: tanpa percobaan sama sekali bila posisi sudah hilang",
          ok2 is True and len(mc2.algo_calls) == 0,
          "ok=%s algo_calls=%d" % (ok2, len(mc2.algo_calls)))

    # manage_position tidak bertindak atas data basi setelah posisi tutup.
    mc3 = MockClient()
    mon3 = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc3, _logger())
    mc3.positions = [_mock_position(pnl=0.60, mark=0.0094)]
    mon3._momentum_reversed = lambda p, weak=False: True
    # gagal -4509 + posisi hilang -> manage_position diam, tanpa close
    def _fail3(symbol, side, kind, price):
        """Stub place_tp_sl_leg yang meniru kegagalan -4509 di manage_position: posisi dikosongkan lalu error dilempar, supaya manage_position diam tanpa close."""
        mc3.positions = []
        raise RuntimeError("API error -4509: No position to close")
    mc3.place_tp_sl_leg = _fail3
    got = mon3.manage_position({"symbol": "TESTUSDT", "side": "SELL",
                                "entry": 0.0100, "qty": 5000.0,
                                "mark": 0.0094, "pnl": 0.60, "leverage": 20})
    check("MAGMA: manage_position diam bila posisi sudah tutup",
          got is False and len(mc3.close_calls) == 0,
          "got=%s close_calls=%d" % (got, len(mc3.close_calls)))
    logging.disable(logging.NOTSET)


def test_ensure_tp_sl_race_tp_exists():
    """v1.5.20 (race TP/SL, insiden BR/AERO/AGT 23 Nov 2026): TP sudah
    terpasang tapi SL hilang — ensure_tp_sl HANYA memasang SL, tidak
    memasang ulang TP (yang dulu ditolak -4130 sebelum SL sempat
    jalan, lalu retry 5x gagal dengan cara yang sama)."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc, _logger())
    mon.filters["TESTUSDT"] = {"tickSize": 0.0001, "stepSize": 1,
                               "minQty": 1, "minNotional": 5}
    mc.positions = [_mock_position(pnl=-0.20)]
    # TP sudah aktif (seperti sesudah percobaan pertama yang SL-nya gagal).
    mc._new_algo_order("TESTUSDT", "TAKE_PROFIT_MARKET", "BUY", 0.0095)
    pos = {"symbol": "TESTUSDT", "side": "SELL", "entry": 0.0100,
           "qty": 5000.0, "pnl": -0.20}
    ok = mon.ensure_tp_sl(pos, 0.0095, 0.0105)
    tp, sl = mon.get_tp_sl("TESTUSDT")
    tp_calls = [c for c in mc.algo_calls
                if c.get("type") == "TAKE_PROFIT_MARKET"]
    sl_calls = [c for c in mc.algo_calls
                if c.get("type") == "STOP_MARKET"]
    check("RACE: TP yang sudah ada TIDAK dipasang ulang",
          len(tp_calls) == 0, "%d panggilan TP" % len(tp_calls))
    check("RACE: SL yang hilang dipasang (tepat 1x)",
          len(sl_calls) == 1, "%d panggilan SL" % len(sl_calls))
    check("RACE: ensure_tp_sl berhasil, TP+SL keduanya aktif",
          ok is True and bool(tp and sl),
          "ok=%s TP=%s SL=%s" % (ok, bool(tp), bool(sl)))

    # Level klien: -4130 di satu kaki tidak menggagalkan kaki satunya.
    cfg = {"base_url": "https://demo-fapi.binance.com",
           "api_key": "MOCKKEY", "api_secret": "MOCKSECRET",
           "recv_window": 5000}
    bc = M.BinanceClient(cfg, _logger())
    calls = []

    def _stub_algo(**p):
        """Stub place_algo_order yang meniru -4130 pada kaki TP (sudah terpasang) tetapi tetap memasang kaki SL."""
        calls.append(p)
        if p.get("type") == "TAKE_PROFIT_MARKET":
            raise M.BinanceApiError(400, -4130,
                                    "Order already exists.")
        return {"algoId": 99, "algoStatus": "NEW"}
    bc.place_algo_order = _stub_algo
    out = bc.place_tp_sl("TESTUSDT", "SELL", "0.0095", "0.0105")
    check("RACE: -4130 di TP dianggap sudah terpasang, SL tetap dipasang",
          out["tp"].get("already_placed") is True
          and len([c for c in calls
                   if c.get("type") == "STOP_MARKET"]) == 1,
          "out=%s calls=%d" % (out, len(calls)))
    logging.disable(logging.NOTSET)


def test_no_duplicate_symbol():
    """Menguji larangan duplikat simbol: open_position menolak simbol yang sudah dipegang dan scan melewati simbol itu bila ada di exclude."""
    import logging
    logging.disable(logging.CRITICAL)
    t = {"symbol": "TESTUSDT", "priceChangePercent": "12.5",
         "quoteVolume": "500000000", "lastPrice": "0.0100",
         "highPrice": "0.0110", "lowPrice": "0.0080"}
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc, _logger())
    # Simulasikan posisi TESTUSDT sudah terbuka (format positionRisk mentah)
    mc.positions = [{"symbol": "TESTUSDT", "positionAmt": "-1000",
                     "entryPrice": "0.0100", "markPrice": "0.0098",
                     "unRealizedProfit": "0.20", "leverage": "20"}]
    setup = {"symbol": "TESTUSDT", "side": "SELL", "entry": 0.0100,
             "tp": 0.0095, "sl": 0.0105, "qty": 1000, "score": 85,
             "alasan": "uji"}
    check("Duplikat: open_position menolak simbol yang sudah dipegang",
          mon.open_position(setup) is False
          and len(mc.place_calls) == 0)
    # scan() dengan exclude melewati simbol itu. v1.5.40: scan mode
    # normal menghangatkan cache market cap — stub fetch supaya tes
    # tidak menyentuh jaringan (fail-open).
    mc.tickers = [dict(t)]
    orig_fetch = M.fetch_market_caps
    M.fetch_market_caps = _fetch_market_caps_mati
    try:
        got_scan = mon.scan(-1.0, exclude={"TESTUSDT"})
    finally:
        M.fetch_market_caps = orig_fetch
    check("Duplikat: scan melewati simbol yang sudah dipegang",
          got_scan is None)
    logging.disable(logging.NOTSET)


def test_tp_min_floor():
    """Menguji batas minimum TP fleksibel: close dini ditahan bila profit < $0,50 (termasuk +$0,40) dan baru jalan bila profit >= $0,50."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc, _logger())
    mon._momentum_reversed = lambda pos, weak=False: True
    # v1.4.1: manage_position mengecek posisi masih ada di exchange
    mc.positions = [_mock_position()]
    pos = {"symbol": "TESTUSDT", "side": "SELL", "entry": 0.0100,
           "qty": 1000.0, "mark": 0.0098, "pnl": 0.15, "leverage": 20}
    # profit +0,15 (< $0,50): TP fleksibel TIDAK boleh tutup
    check("TP min: close dini ditahan bila profit < $0,50",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    # profit +0,40 (masih < $0,50 sejak v1.4.0): tetap ditahan
    pos["pnl"] = 0.40
    check("TP min: close dini ditahan bila profit +$0,40 < $0,50",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    # profit +0,50: TP fleksibel menutup
    pos["pnl"] = 0.50
    check("TP min: close dini jalan bila profit >= $0,50",
          mon.manage_position(dict(pos)) is True
          and len(mc.close_calls) == 1)
    logging.disable(logging.NOTSET)


def test_reentry_cooldown():
    """Menguji jeda re-entry 7 jam dan jeda tutup 30 menit: seed dari income rugi, penolakan di _evaluate, scan, dan open_position, kedaluwarsa jeda, serta reconcile_closed yang hanya mencatat tutup rugi ke jeda re-entry."""
    import logging
    logging.disable(logging.CRITICAL)
    t = {"symbol": "TESTUSDT", "priceChangePercent": "12.5",
         "quoteVolume": "500000000", "lastPrice": "0.0100",
         "highPrice": "0.0110", "lowPrice": "0.0080"}
    now = M.ts_ms()
    # Seed dari income: tutup rugi 1 jam lalu -> masih dalam jeda 7 jam
    mc = MockClient()
    mc.income = lambda income_type=None, start_time=None, limit=100: (
        [{"symbol": "TESTUSDT", "income": "-1.50", "time": now - 3600000}]
        if income_type == "REALIZED_PNL" else [])
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc, _logger())
    check("Cooldown: seed dari income rugi",
          mon.state.get("loss_cooldown", {}).get("TESTUSDT") == now - 3600000)
    check("Cooldown: _evaluate menolak simbol dalam jeda",
          mon._evaluate(t, "SELL") is None
          and mon._near_miss is not None
          and "jeda re-entry" in mon._near_miss["reason"])
    mc.tickers = [dict(t)]
    orig_fetch = M.fetch_market_caps
    M.fetch_market_caps = _fetch_market_caps_mati
    try:
        got_scan = mon.scan(-1.0)
    finally:
        M.fetch_market_caps = orig_fetch
    check("Cooldown: scan tidak membuka simbol dalam jeda",
          got_scan is None)
    # open_position menolak walau setup lolos
    mc2 = MockClient()
    mon2 = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc2, _logger())
    # v1.5.30: RSI 1h None kini ditolak — seri 1h mock default hanya
    # 3 candle (RSI tak terhitung); pakai seri naik 30 close (RSI ~80,
    # candle tutup terakhir merah) supaya _evaluate lolos gerbang RSI.
    # v1.5.57: ekor dicelup di bawah MA7 1 jam supaya tidak kena veto tren 1 jam.
    _rise = [0.0090 + i * 0.00008 for i in range(28)] + [0.01090, 0.01095]
    _orig2 = mc2.klines
    mc2.klines = lambda s2, iv, limit=100: (
        _series(_rise) if iv == "1h" else _orig2(s2, iv, limit))
    mon2.state.setdefault("loss_cooldown", {})["TESTUSDT"] = now - 3600000
    setup = {"symbol": "TESTUSDT", "side": "SELL", "entry": 0.0100,
             "tp": 0.0098, "sl": 0.0102, "qty": 1000, "score": 85,
             "alasan": "uji"}
    check("Cooldown: open_position menolak simbol dalam jeda",
          mon2.open_position(setup) is False and len(mc2.place_calls) == 0)
    # Jeda kedaluwarsa (8 jam lalu) -> boleh lagi
    mon2.state["loss_cooldown"]["TESTUSDT"] = now - 8 * 3600000
    check("Cooldown: _evaluate lolos sesudah 7 jam",
          mon2._evaluate(t, "SELL") is not None)
    # reconcile_closed mencatat tutup rugi; tutup profit tidak
    mc3 = MockClient()
    mon3 = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc3, _logger())
    _orig3 = mc3.klines
    mc3.klines = lambda s2, iv, limit=100: (
        _series(_rise) if iv == "1h" else _orig3(s2, iv, limit))
    st3 = {"entry_time": "2026-11-21T16:00:00+07:00", "peak": 0.0,
           "breakeven_done": False, "entry_price": 0.0100, "qty": 1000.0,
           "side": "SELL"}
    mon3.state["positions"]["TESTUSDT"] = dict(st3)
    mc3.user_trades = lambda symbol, start_time=None, limit=50: [
        {"orderId": 1, "time": now, "price": "0.0102",
         "realizedPnl": "-1.20", "commission": "0.05", "buyer": True}]
    mon3.reconcile_closed(set())
    check("Cooldown: tutup rugi masuk jeda",
          mon3.state.get("loss_cooldown", {}).get("TESTUSDT") == now)
    mon3.state["positions"]["TESTUSDT"] = dict(st3)
    mc3.user_trades = lambda symbol, start_time=None, limit=50: [
        {"orderId": 2, "time": now, "price": "0.0098",
         "realizedPnl": "1.00", "commission": "0.05", "buyer": True}]
    mon3.state.setdefault("loss_cooldown", {}).pop("TESTUSDT", None)
    mon3.reconcile_closed(set())
    check("Cooldown: tutup profit TIDAK masuk jeda",
          "TESTUSDT" not in mon3.state.get("loss_cooldown", {}))
    # v1.4.0: tutup apa pun (menang/kalah) masuk jeda tutup 30 mnt
    check("Cooldown: tutup profit masuk jeda tutup 30 mnt",
          mon3.state.get("close_cooldown", {}).get("TESTUSDT") == now)
    check("Cooldown: _evaluate menolak simbol baru saja tutup",
          mon3._evaluate(t, "SELL") is None
          and mon3._near_miss is not None
          and "baru tutup" in mon3._near_miss["reason"])
    check("Cooldown: open_position menolak simbol baru saja tutup",
          _close_cd_open(mon2, setup))
    mon3.state["close_cooldown"]["TESTUSDT"] = now - 31 * 60000
    check("Cooldown: _evaluate lolos sesudah 30 mnt",
          mon3._evaluate(t, "SELL") is not None)
    logging.disable(logging.NOTSET)








def _close_cd_open(mon, setup):
    """open_position menolak simbol dalam jeda tutup 30 mnt (v1.4.0)."""
    mon.state.setdefault("close_cooldown", {})["TESTUSDT"] = M.ts_ms()
    mc_calls = len(mon.client.place_calls)
    ok = mon.open_position(dict(setup)) is False
    return ok and len(mon.client.place_calls) == mc_calls


def test_safety_net():
    """Menguji safety net mode normal (v1.5.38, Opsi A, perintah
    Ayah 29 Nov 2026 13:05 WIB): posisi tidak ditutup bila rugi
    -$0,49 (di atas penjaga rugi -$0,50) dan ditutup market bila
    rugi -$0,51. Ambang lama -$0,80 (v1.4.0) tidak berlaku lagi."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc, _logger())
    # v1.4.1: manage_position mengecek posisi masih ada di exchange
    mc.positions = [_mock_position(pnl=-0.49, mark=0.0102)]
    pos = {"symbol": "TESTUSDT", "side": "SELL", "entry": 0.0100,
           "qty": 1000.0, "mark": 0.0102, "pnl": -0.49, "leverage": 20}
    # minus -0,49 (di atas penjaga rugi -$0,50): belum ditutup
    check("Safety net: tidak tutup bila minus -$0,49 > -$0,50",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    # minus -0,51: safety net menutup market
    pos["pnl"] = -0.51
    check("Safety net: tutup bila minus -$0,51 <= -$0,50",
          mon.manage_position(dict(pos)) is True
          and len(mc.close_calls) == 1)
    logging.disable(logging.NOTSET)


def test_normal_max_loss_050():
    """v1.5.38 (Opsi A, perintah Ayah 29 Nov 2026 13:05 WIB):
    penjaga rugi mode normal -$0,50 — rugi -$0,65 dan -$0,79
    (keduanya masih terbuka di ambang lama -$0,80) kini ditutup
    market; sl_max_usdt tetap 0,80 sebagai fallback safety net
    harian."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc, _logger())
    check("Penjaga rugi normal: sl_max_usdt tetap 0,80",
          mon.cfg["sl_max_usdt"] == 0.80)
    check("Penjaga rugi normal: normal_max_loss_usdt == 0,50",
          mon.cfg["normal_max_loss_usdt"] == 0.50)
    mc.positions = [_mock_position(pnl=-0.65, mark=0.0102)]
    pos = {"symbol": "TESTUSDT", "side": "SELL", "entry": 0.0100,
           "qty": 1000.0, "mark": 0.0102, "pnl": -0.65, "leverage": 20}
    check("Penjaga rugi normal: tutup bila minus -$0,65 <= -$0,50",
          mon.manage_position(dict(pos)) is True
          and len(mc.close_calls) == 1)
    mc.positions = [_mock_position(pnl=-0.79, mark=0.0102)]
    pos["pnl"] = -0.79
    check("Penjaga rugi normal: tutup bila minus -$0,79 "
          "(di ambang lama -$0,80 masih terbuka)",
          mon.manage_position(dict(pos)) is True
          and len(mc.close_calls) == 2)
    logging.disable(logging.NOTSET)


def test_scalp_eval_net():
    """v1.5.24 (perintah Ayah 24 Nov 2026 07:59 WIB): evaluasi hanya
    laporan NETRAL — net vs target +$0,50, tanpa verdict lanjut/
    kembali; aturan KEMBALI dihapus, mode tidak pernah berpindah
    sendiri (fungsi _scalp_verdict/_harian_verdict dihapus)."""
    import logging
    logging.disable(logging.NOTSET)
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc, _logger())
    check("Eval v1.5.24: _scalp_verdict sudah tidak ada",
          not hasattr(mon, "_scalp_verdict"))
    check("Eval v1.5.24: _harian_verdict sudah tidak ada",
          not hasattr(mon, "_harian_verdict"))
    # End-to-end lewat reconcile_closed dengan log ditangkap: 5 tutup
    # menang kecil net +0,10 -> total +0,50, tepat di target.
    _records = []

    class _Cap(logging.Handler):
        def emit(self, record):
            """Menangkap pesan log ke daftar _records supaya baris evaluasi scalp bisa diperiksa isinya."""
            _records.append(record.getMessage())

    lg = logging.getLogger("test-eval-1524-scalp")
    lg.handlers = [_Cap()]
    lg.setLevel(logging.INFO)
    lg.propagate = False
    mc2 = MockClient()
    mon2 = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc2, lg)
    now = M.ts_ms()
    st = {"entry_time": "2026-11-21T16:00:00+07:00", "peak": 0.0,
          "breakeven_done": False, "entry_price": 0.0100, "qty": 1000.0,
          "side": "SELL", "scalp": True}
    for i in range(1, 6):
        mon2.state["positions"]["TESTUSDT"] = dict(st)
        mc2.user_trades = (lambda symbol, start_time=None, limit=50,
                           oid=i: [
            {"orderId": oid, "time": now + oid, "price": "0.0098",
             "realizedPnl": "0.15", "commission": "0.05", "buyer": True}])
        mon2.reconcile_closed(set())
    ev = mon2.state.get("scalp_eval", {})
    check("Eval scalp: 5 tutup net +0,10 -> net total +0,50",
          abs(ev.get("net", 0) - 0.50) < 1e-9 and ev.get("wins") == 5)
    _selesai = [r for r in _records if "Evaluasi scalp SELESAI" in r]
    check("Eval scalp: baris SELESAI netral (tanpa KEMBALI/LANJUT)",
          len(_selesai) == 1 and "KEMBALI" not in _selesai[0]
          and "LANJUT mode" not in _selesai[0]
          and "Mode tetap scalp" in _selesai[0]
          and "target +$0.50" in _selesai[0])
    # Satu tutup rugi -0,60 -> net -0,10; mode tidak berubah.
    # (Catatan: _base_cfg(tmp, True) artinya read_only=True, bukan
    # scalp_mode — cabang evaluasi dipicu flag "scalp" di posisi,
    # jadi yang ditegaskan di sini adalah flag mode TIDAK BERUBAH
    # sesudah evaluasi, apa pun nilainya.)
    _mode_before = mon2.cfg["scalp_mode"]
    mon2.state["positions"]["TESTUSDT"] = dict(st)
    mc2.user_trades = lambda symbol, start_time=None, limit=50: [
        {"orderId": 99, "time": now + 99, "price": "0.0102",
         "realizedPnl": "-0.55", "commission": "0.05", "buyer": True}]
    mon2.reconcile_closed(set())
    ev = mon2.state.get("scalp_eval", {})
    check("Eval scalp: net turun ke -$0,10 tapi mode tidak berubah",
          abs(ev.get("net", 0) + 0.10) < 1e-9
          and mon2.cfg["scalp_mode"] is _mode_before)
    _selesai2 = [r for r in _records if "Evaluasi scalp SELESAI" in r]
    check("Eval scalp: SELESAI ke-2 juga netral (tanpa KEMBALI)",
          len(_selesai2) == 2
          and all("KEMBALI" not in r for r in _selesai2))


def test_scalp_mode():
    """Menguji mode scalp: konfirmasi memakai 15m bukan 1h, TP/SL tetap 2,5%/2%, time exit di umur 12 menit (hold maks 10 menit), dan evaluasi hanya mencatat trade berflag scalp."""
    import datetime as _dt
    import logging
    logging.disable(logging.CRITICAL)
    t = {"symbol": "TESTUSDT", "priceChangePercent": "12.5",
         "quoteVolume": "500000000", "lastPrice": "0.0100",
         "highPrice": "0.0110", "lowPrice": "0.0080"}

    def scalp_cfg(tmp):
        """Pembantu konfigurasi: menyusun config mode trading dengan scalp_mode diaktifkan."""
        cfg = _base_cfg(tmp, False)
        cfg["scalp_mode"] = True
        return cfg

    # --- konfirmasi 15m, bukan 1h -----------------------------------------
    # 1h naik kuat lalu candle terakhir merah (RSI ~98); 15m NAIK (hijau).
    rise = [0.0090 + i * 0.00008 for i in range(28)] + [0.0110, 0.01105]
    up15 = [0.0090 + i * 0.00005 for i in range(30)]
    mcS = MockClient()
    origS = mcS.klines
    mcS.klines = lambda s, iv, limit=100: (
        _series(rise) if iv == "1h" else
        _series(up15) if iv == "15m" else origS(s, iv, limit))
    monS = M.Monitor(scalp_cfg(tempfile.mkdtemp()), mcS, _logger())
    check("Scalp: ditolak bila 15m hijau walau 1h merah (RSI ~98)",
          monS._evaluate(t, "SELL") is None)
    mcN = MockClient()
    mcN.klines = mcS.klines
    monN = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mcN, _logger())
    check("Scalp: mode normal lolos dengan 1h merah yang sama",
          monN._evaluate(t, "SELL") is not None)
    # 1h naik terus (hijau, RSI ~100); 15m TURUN (merah): scalp lolos,
    # mode normal menolak.
    # v1.5.57: ekor turun lalu pantul tipis — candle 1h terakhir tetap
    # hijau tapi close di bawah MA7 1 jam supaya tidak kena veto tren 1 jam.
    rise2 = [0.0090 + i * 0.00008 for i in range(26)] + [0.01108, 0.01070, 0.01080, 0.01090]
    mcS2 = MockClient()
    origS2 = mcS2.klines
    mcS2.klines = lambda s, iv, limit=100: (
        _series(rise2) if iv == "1h" else origS2(s, iv, limit))
    monS2 = M.Monitor(scalp_cfg(tempfile.mkdtemp()), mcS2, _logger())
    s2 = monS2._evaluate(t, "SELL")
    check("Scalp: lolos bila 15m merah walau 1h hijau", bool(s2))
    mcN2 = MockClient()
    mcN2.klines = mcS2.klines
    monN2 = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mcN2, _logger())
    check("Scalp: mode normal LOLOS walau 1h hijau (v1.7.8: gerbang "
          "candle 1h dihapus)",
          monN2._evaluate(t, "SELL") is not None)
    # --- TP/SL 1% -----------------------------------------------------------
    if s2:
        monS2.filters["TESTUSDT"] = {"tickSize": 0.00001, "stepSize": 1,
                                     "minQty": 1, "minNotional": 5}
        s2b = monS2._evaluate(t, "SELL")
        sl_d = abs(s2b["sl"] - s2b["entry"])
        tp_d = abs(s2b["entry"] - s2b["tp"])
        check("Scalp: SL ~2% harga",
              0.018 * s2b["entry"] <= sl_d <= 0.022 * s2b["entry"],
              "SL %.5f (%.2f%%)" % (sl_d, sl_d / s2b["entry"] * 100))
        check("Scalp: TP ~2,5% harga",
              0.023 * s2b["entry"] <= tp_d <= 0.027 * s2b["entry"],
              "TP %.5f (%.2f%%)" % (tp_d, tp_d / s2b["entry"] * 100))
    # --- hold maks 10 menit --------------------------------------------------
    # Momentum berbalik hanya untuk time exit (weak=True), bukan TP fleksibel.
    mcH = MockClient()
    monH = M.Monitor(scalp_cfg(tempfile.mkdtemp()), mcH, _logger())
    monH._momentum_reversed = lambda pos, weak=False: weak
    # v1.4.1: manage_position mengecek posisi masih ada di exchange
    mcH.positions = [_mock_position(pnl=0.60, mark=0.0098)]
    pos = {"symbol": "TESTUSDT", "side": "SELL", "entry": 0.0100,
           "qty": 1000.0, "mark": 0.0098, "pnl": 0.60, "leverage": 20}
    old = (_dt.datetime.now(M.WIB) - _dt.timedelta(minutes=12)).isoformat()
    monH.state["positions"]["TESTUSDT"] = {
        "entry_time": old, "peak": 0.60, "breakeven_done": True}
    check("Scalp: time exit jalan di umur 12 menit (hold maks 10)",
          monH.manage_position(dict(pos)) is True
          and len(mcH.close_calls) == 1)
    mcH2 = MockClient()
    monH2 = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mcH2, _logger())
    monH2._momentum_reversed = lambda pos, weak=False: weak
    # v1.4.1: manage_position mengecek posisi masih ada di exchange
    mcH2.positions = [_mock_position(pnl=0.60, mark=0.0098)]
    monH2.state["positions"]["TESTUSDT"] = {
        "entry_time": old, "peak": 0.60, "breakeven_done": True}
    check("Scalp: mode normal TIDAK time exit di umur 12 menit (hold maks 30)",
          monH2.manage_position(dict(pos)) is False
          and len(mcH2.close_calls) == 0)
    # --- evaluasi 5 trade ----------------------------------------------------
    mcE = MockClient()
    monE = M.Monitor(scalp_cfg(tempfile.mkdtemp()), mcE, _logger())
    now = M.ts_ms()
    stE = {"entry_time": "2026-11-21T16:00:00+07:00", "peak": 0.0,
           "breakeven_done": False, "entry_price": 0.0100, "qty": 1000.0,
           "side": "SELL", "scalp": True}
    mcE.user_trades = lambda symbol, start_time=None, limit=50: [
        {"orderId": 1, "time": now, "price": "0.0098",
         "realizedPnl": "0.50", "commission": "0.02", "buyer": True}]
    monE.state["positions"]["TESTUSDT"] = dict(stE)
    monE.reconcile_closed(set())
    ev = monE.state.get("scalp_eval", {})
    check("Scalp: evaluasi mencatat trade menang",
          ev.get("wins") == 1 and len(ev.get("trades", [])) == 1)
    monE.state["positions"]["TESTUSDT"] = dict(stE, scalp=False)
    mcE.user_trades = lambda symbol, start_time=None, limit=50: [
        {"orderId": 2, "time": now, "price": "0.0098",
         "realizedPnl": "0.50", "commission": "0.02", "buyer": True}]
    monE.reconcile_closed(set())
    check("Scalp: trade non-scalp tidak masuk evaluasi",
          len(monE.state.get("scalp_eval", {}).get("trades", [])) == 1)
    logging.disable(logging.NOTSET)


def test_max_positions_recheck():
    """Menguji batas maksimum posisi: open_position menolak bila sudah 2 posisi terbuka dan lolos bila baru 1 posisi."""
    import logging
    logging.disable(logging.CRITICAL)

    def pos(sym):
        """Pembantu posisi tiruan: membuat satu posisi terbuka untuk simbol yang diberikan."""
        return {"symbol": sym, "positionAmt": "-1000",
                "entryPrice": "0.0100", "markPrice": "0.0098",
                "unRealizedProfit": "0.20", "leverage": "20"}
    setup = {"symbol": "NEWUSDT", "side": "SELL", "entry": 0.0100,
             "tp": 0.0095, "sl": 0.0105, "qty": 1000, "score": 85,
             "alasan": "uji"}
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc, _logger())
    # 2 posisi sudah terbuka (maks 2) -> open_position menolak.
    mc.positions = [pos("TESTUSDT"), pos("OTHERUSDT")]
    check("Maks posisi: open_position menolak bila sudah 2 posisi",
          mon.open_position(setup) is False and len(mc.place_calls) == 0)
    # 1 posisi terbuka -> boleh buka (market order terkirim).
    mc.positions = [pos("TESTUSDT")]
    mc.place_calls = []
    check("Maks posisi: open_position lolos bila masih 1 posisi",
          mon.open_position(setup) is True and len(mc.place_calls) >= 1)
    logging.disable(logging.NOTSET)


def test_flexible_tp_immediate():
    """Menguji TP fleksibel segera: candle 1m hijau saja (harga masih di bawah MA7) langsung menutup, sedangkan candle merah menahan posisi."""
    import datetime as _dt
    import logging
    logging.disable(logging.CRITICAL)
    # Candle 1m terakhir HIJAU (berbalik untuk short) tapi harga masih
    # DI BAWAH MA(7) 1m -> _momentum_reversed False, TP fleksibel tetap jalan.
    closes_up = [0.0100 - i * 0.00002 for i in range(11)] + [0.00985]
    closes_dn = [0.0100 - i * 0.00002 for i in range(11)] + [0.00975]
    pos = {"symbol": "TESTUSDT", "side": "SELL", "entry": 0.0100,
           "qty": 1000.0, "mark": 0.0095, "pnl": 0.50, "leverage": 20}
    st = {"entry_time": _dt.datetime.now(M.WIB).isoformat(), "peak": 0.50,
          "breakeven_done": True}
    for closes, want_close, name in (
            (closes_up, True, "candle hijau saja"),
            (closes_dn, False, "candle merah")):
        mc = MockClient()
        orig = mc.klines
        mc.klines = lambda s, iv, limit=100: (
            _series(closes) if iv == "1m" else orig(s, iv, limit))
        mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc, _logger())
        mon.state["positions"]["TESTUSDT"] = dict(st)
        # v1.4.1: manage_position mengecek posisi masih ada di exchange
        mc.positions = [_mock_position(pnl=0.50, mark=0.0095)]
        got = mon.manage_position(dict(pos))
        check("TP fleksibel segera: %s -> %s" % (
            name, "tutup" if want_close else "tahan"),
            (got is True) == want_close
            and (len(mc.close_calls) == 1) == want_close)
    logging.disable(logging.NOTSET)










def test_harian_indicators():
    """v1.5.7 (mode harian SOP): EMA, MACD, VWAP, rejection candle."""
    import logging
    logging.disable(logging.CRITICAL)
    check("EMA: [1..5] periode 3 = 4,0",
          abs(M.ema([1.0, 2.0, 3.0, 4.0, 5.0], 3) - 4.0) < 1e-9)
    check("EMA: data < periode -> None", M.ema([1.0, 2.0], 3) is None)
    check("MACD: data < 35 -> None", M.macd([1.0] * 20) is None)
    # Seri naik: MACD di atas signal, histogram naik.
    rising = [0.0100 + i * 0.00002 for i in range(40)]
    m, s, h = M.macd(rising)
    check("MACD naik: macd > signal, hist naik",
          m > s and h[-1] > h[-2], "macd=%.8f signal=%.8f" % (m, s))
    falling = [0.0100 - i * 0.00002 for i in range(40)]
    m2, s2, h2 = M.macd(falling)
    check("MACD turun: macd < signal, hist turun",
          m2 < s2 and h2[-1] < h2[-2])
    # VWAP: typ 10 vol 100 + typ 20 vol 300 = 17,5.
    k1 = [0, "9.0", "11.0", "9.0", "10.0", "0", 0, "100", 0, "0", "0", "0"]
    k2 = [0, "19.0", "21.0", "19.0", "20.0", "0", 0, "300", 0, "0", "0", "0"]
    check("VWAP: (10x100 + 20x300)/400 = 17,5",
          abs(M.vwap([k1, k2]) - 17.5) < 1e-9)
    check("VWAP: volume nol -> None", M.vwap([]) is None)
    # Pin bar long: sumbu bawah 0,0010 dari range 0,0011, tutup atas.
    pin_long = [0, "0.0146", "0.0147", "0.0139", "0.0145",
                "1000", 0, "1000", 0, "0", "0", "0"]
    check("Rejection: pin bar long -> True (BUY)",
          M.rejection_candle(pin_long, "BUY") is True)
    check("Rejection: pin bar long -> False (SELL)",
          M.rejection_candle(pin_long, "SELL") is False)
    pin_short = [0, "0.0100", "0.0110", "0.0099", "0.00995",
                 "1000", 0, "1000", 0, "0", "0", "0"]
    check("Rejection: pin bar short -> True (SELL)",
          M.rejection_candle(pin_short, "SELL") is True)
    doji = [0, "0.0100", "0.01005", "0.00995", "0.0100",
            "1000", 0, "1000", 0, "0", "0", "0"]
    check("Rejection: doji -> False",
          M.rejection_candle(doji, "BUY") is False)
    prev_red = [0, "0.0101", "0.0102", "0.0099", "0.0100",
                "1000", 0, "1000", 0, "0", "0", "0"]
    engulf = [0, "0.0099", "0.0103", "0.0098", "0.0102",
              "1000", 0, "1000", 0, "0", "0", "0"]
    check("Rejection: bullish engulfing -> True (BUY)",
          M.rejection_candle(engulf, "BUY", prev_red) is True)
    logging.disable(logging.NOTSET)


def _harian_klines_long():
    """Klines sintetis untuk setup LONG harian: 1h/15m naik stabil,
    5m bentuk V (naik-turun-naik kecil, RSI 65, MACD hist naik),
    1m pin bar long + volume 3x di candle tutup terakhir."""
    c1h = [0.0095 + i * 0.00002 for i in range(250)]
    k1h = [kline(c - 0.00002, c) for c in c1h]
    k1h.append(kline(c1h[-1], c1h[-1] + 0.00001))
    c15 = [0.0120 + i * 0.00001 for i in range(250)]
    k15 = [kline(c - 0.00001, c) for c in c15]
    k15.append(kline(c15[-1], c15[-1] + 0.000005))
    cs5 = []
    p = 0.0140
    for _ in range(30):
        p += 0.00002
        cs5.append(p)
    for _ in range(12):
        p -= 0.00002
        cs5.append(p)
    for _ in range(18):
        p += 0.000005
        cs5.append(p)
    k5m = [kline(c - 0.000005, c) for c in cs5]
    k5m.append(kline(cs5[-1], cs5[-1] + 0.000002))
    k1m = [kline(0.01440 + i * 0.000001, 0.01440 + i * 0.000001)
           for i in range(10)]
    # Candle tutup terakhir (k1m[-2]): pin bar long, vol 3000.
    pin = [0, "0.01455", "0.0146", "0.0139", "0.01445",
           "3000", 0, "30000000", 0, "0", "0", "0"]
    k1m.append(pin)
    k1m.append(kline(0.01445, 0.01445))
    return k1h, k15, k5m, k1m


def _harian_klines_short():
    """Cermin dari _harian_klines_long untuk setup SHORT."""
    c1h = [0.0195 - i * 0.00002 for i in range(250)]
    k1h = [kline(c + 0.00002, c) for c in c1h]
    k1h.append(kline(c1h[-1], c1h[-1] - 0.00001))
    c15 = [0.0170 - i * 0.00001 for i in range(250)]
    k15 = [kline(c + 0.00001, c) for c in c15]
    k15.append(kline(c15[-1], c15[-1] - 0.000005))
    cs5 = []
    p = 0.0149
    for _ in range(30):
        p -= 0.00002
        cs5.append(p)
    for _ in range(12):
        p += 0.00002
        cs5.append(p)
    for _ in range(18):
        p -= 0.000005
        cs5.append(p)
    k5m = [kline(c + 0.000005, c) for c in cs5]
    k5m.append(kline(cs5[-1], cs5[-1] - 0.000002))
    k1m = [kline(0.01450 - i * 0.000001, 0.01450 - i * 0.000001)
           for i in range(10)]
    pin = [0, "0.01435", "0.0150", "0.0143", "0.01445",
           "3000", 0, "30000000", 0, "0", "0", "0"]
    k1m.append(pin)
    k1m.append(kline(0.01445, 0.01445))
    return k1h, k15, k5m, k1m


def _harian_klines_sep04():
    """Klines harian dengan tren 1H naik LAMBAT — pisah EMA50/EMA200
    ~0,40% (di antara ambang baru 0,3% dan ambang lama 0,5%):
    lolos gerbang bias v1.5.49, dulu ditolak v1.5.37-48. Seri
    15m/5m/1m diambil dari _harian_klines_long supaya gerbang lain
    tetap lolos; harga akhir 1h (~0,01445) di atas EMA50."""
    _, k15, k5m, k1m = _harian_klines_long()
    d = 0.00000077
    c1h = [0.01426 + i * d for i in range(250)]
    k1h = [kline(c - d, c) for c in c1h]
    k1h.append(kline(c1h[-1], c1h[-1] + 0.000001))
    return k1h, k15, k5m, k1m


def _harian_klines_sep02():
    """Cermin _harian_klines_sep04 dengan tren lebih lambat — pisah
    EMA50/EMA200 ~0,20% (di bawah ambang 0,3% v1.5.49): tetap
    ditolak 'bias 1H lemah'. Harga tetap di atas EMA50 supaya
    penolakan murni dari pisah, bukan dari arah."""
    _, k15, k5m, k1m = _harian_klines_long()
    d = 0.000000385
    c1h = [0.01426 + i * d for i in range(250)]
    k1h = [kline(c - d, c) for c in c1h]
    k1h.append(kline(c1h[-1], c1h[-1] + 0.000001))
    return k1h, k15, k5m, k1m


def _harian_mon(tmp, klines_fn, ticker, funding=0.0001, btc_flat=True):
    """Monitor harian + mock klines per interval (BTC 15m datar bila
    btc_flat, supaya tidak memblokir LONG)."""
    mc = MockClient()
    mon = M.Monitor(_harian_cfg(tmp), mc, _logger())
    mon.filters["TESTUSDT"] = {"tickSize": 0.0001, "stepSize": 1,
                               "minQty": 1, "minNotional": 5}
    k1h, k15, k5m, k1m = klines_fn()
    flat_btc = [kline(0.0100, 0.0100) for _ in range(5)]

    def _kl(s, iv, limit=100):
        """Pengganti klines untuk monitor harian: mengembalikan klines sintetis per interval (1h/15m/5m/1m) dan klines BTC datar bila btc_flat, supaya BTC tidak memblokir long."""
        if s == "BTCUSDT":
            return list(flat_btc) if btc_flat else \
                MockClient.klines(mc, s, iv, limit)
        if iv == "1h":
            return list(k1h)
        if iv == "15m":
            return list(k15)
        if iv == "5m":
            return list(k5m)
        if iv == "1m":
            return list(k1m)
        return []
    mc.klines = _kl
    mon._funding = {"TESTUSDT": funding}
    return mon, mc


def test_harian_evaluate():
    """v1.5.7 (mode harian SOP): setup LONG lolos semua gerbang, dan
    tiap penolakan (volume, spike, funding, BTC dump, RSI) bekerja."""
    import logging
    logging.disable(logging.CRITICAL)
    ticker = {"symbol": "TESTUSDT", "quoteVolume": "80000000",
              "lastPrice": "0.01445", "priceChangePercent": "5.0",
              "highPrice": "0.0150", "lowPrice": "0.0130"}
    mon, mc = _harian_mon(tempfile.mkdtemp(), _harian_klines_long, ticker)
    # Batas atas margin dilonggarkan supaya jalur lolos teruji;
    # rentang 5-10% diuji terpisah di
    # test_harian_margin_rentang_5_10_persen.
    mon.cfg["harian_margin_max_pct"] = 0.5
    s = mon._evaluate(dict(ticker), "BUY")
    check("Harian LONG: setup lolos (skor 70)",
          s is not None and s["side"] == "BUY" and s["score"] == 70
          and s.get("harian") is True,
          "s=%s" % (s,))
    if s:
        # v1.5.48: TP1 = titik tengah entry-TP2 = 1x jarak SL (bukan
        # lagi target profit tetap $0,80 v1.5.27) — toleransi satu
        # tick (0,0001) karena TP1 dan SL dibulatkan terpisah.
        tick = 0.0001
        check("Harian LONG: TP1 tengah (1x jarak SL), TP2 RR 1:2, SL = ATR",
              s["tp1_price"] > s["entry"] > s["sl"]
              and s["tp2_price"] > s["tp1_price"]
              and s["tp"] == s["tp2_price"]
              and abs((s["tp1_price"] - s["entry"])
                      - (s["entry"] - s["sl"])) <= tick + 1e-9
              and abs((s["tp2_price"] - s["entry"])
                      - 2 * (s["entry"] - s["sl"])) <= tick + 1e-9,
              "entry=%s tp1=%s tp2=%s sl=%s qty=%s"
              % (s["entry"], s["tp1_price"], s["tp2_price"], s["sl"],
                 s["qty"]))
        check("Harian LONG: margin SOP ~$10-25 (bukan $2,50)",
              2.5 < s["margin_usdt"] < 30,
              "margin=%.2f" % s["margin_usdt"])
        check("Harian LONG: risiko = 2%% saldo virtual (%.2f)"
              % (73.36 * 0.02),
              abs(s["risk_usdt"] - 73.36 * 0.02) < 1e-6)
    # SHORT cermin juga lolos.
    mon2, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_short, ticker)
    mon2.cfg["harian_margin_max_pct"] = 0.5
    s2 = mon2._evaluate(dict(ticker), "SELL")
    check("Harian SHORT: setup lolos",
          s2 is not None and s2["side"] == "SELL"
          and s2.get("harian") is True,
          "s2=%s" % (s2,))
    # Penolakan: volume 24j < $50 jt.
    t_low = dict(ticker, quoteVolume="30000000")
    mon3, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_long, t_low)
    check("Harian: vol 24j $30 jt -> tolak",
          mon3._evaluate(dict(t_low), "BUY") is None)
    # Penolakan: lonjakan 1 jam > 40%.
    def _spike():
        """Pembuat klines harian dengan lonjakan 1 jam +50% pada candle 1h untuk menguji penolakan spike."""
        k1h, k15, k5m, k1m = _harian_klines_long()
        k1h[-2] = [0, "0.0100", "0.0151", "0.0099", "0.0150",
                   "1000", 0, "30000000", 0, "0", "0", "0"]
        return k1h, k15, k5m, k1m
    mon4, _ = _harian_mon(tempfile.mkdtemp(), _spike, ticker)
    check("Harian: lonjakan 1 jam +50%% -> tolak",
          mon4._evaluate(dict(ticker), "BUY") is None)
    # Penolakan: funding +0,15% untuk LONG (long bayar; searah v1.5.10,
    # ambang 0,10% sejak v1.5.49 — dulu 0,05% sudah ditolak).
    mon5, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_long, ticker,
                          funding=0.0015)
    check("Harian: funding +0,15%% -> tolak",
          mon5._evaluate(dict(ticker), "BUY") is None)
    # Penolakan: BTC 15m dump -1%.
    mon6, mc6 = _harian_mon(tempfile.mkdtemp(), _harian_klines_long, ticker)
    dump = [kline(0.0110, 0.0109), kline(0.0109, 0.0108),
            kline(0.0108, 0.0107), kline(0.0107, 0.0106),
            kline(0.0106, 0.0105)]
    mc6.klines = (lambda s, iv, limit=100, _old=mc6.klines:
                  dump if s == "BTCUSDT" else _old(s, iv, limit))
    check("Harian: BTC 15m dump -> LONG tolak",
          mon6._evaluate(dict(ticker), "BUY") is None)
    # Penolakan: RSI 5m 100 (seri naik terus, tanpa pullback).
    def _rsi100():
        """Pembuat klines harian dengan seri 5m naik terus (RSI 5m 100, tanpa pullback) untuk menguji penolakan RSI."""
        k1h, k15, _, k1m = _harian_klines_long()
        cs = [0.01433 + i * 0.000002 for i in range(60)]
        k5m = [kline(c - 0.000001, c) for c in cs]
        k5m.append(kline(cs[-1], cs[-1] + 0.000001))
        return k1h, k15, k5m, k1m
    mon7, _ = _harian_mon(tempfile.mkdtemp(), _rsi100, ticker)
    check("Harian: RSI 5m 100 -> tolak",
          mon7._evaluate(dict(ticker), "BUY") is None)
    logging.disable(logging.NOTSET)


def test_harian_tp1_midpoint():
    """v1.5.48 (TP1 titik tengah entry-TP2, perintah Ayah 30 Nov 2026
    15:23 WIB): TP penuh (TP2 RR 1:2) dibuat dulu, TP1 = (entry +
    TP2) / 2 = 1x jarak SL — bukan lagi target profit tetap $0,80
    (v1.5.27). Tutup 40% (v1.5.56, perintah Ayah 2 Des 2026
    23:59 WIB, kedua mode); kunci harian_tp1_profit_usdt
    DIHAPUS (tidak lagi menggerakkan TP1)."""
    import logging
    logging.disable(logging.CRITICAL)
    ticker = {"symbol": "TESTUSDT", "quoteVolume": "80000000",
              "lastPrice": "0.01445", "priceChangePercent": "5.0",
              "highPrice": "0.0150", "lowPrice": "0.0130"}
    tick = 0.0001

    def _sl_dist(s):
        """Menghitung jarak SL sebuah setup harian (selisih entry dan SL)."""
        return abs(s["entry"] - s["sl"])

    # LONG: TP1 tepat 1x jarak SL dari entry, TP2 2x jarak SL.
    mon, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_long, ticker)
    mon.cfg["harian_margin_max_pct"] = 0.5
    s = mon._evaluate(dict(ticker), "BUY")
    check("TP1 tengah: LONG TP1 1x jarak SL dari entry",
          s is not None
          and abs((s["tp1_price"] - s["entry"]) - _sl_dist(s))
          <= tick + 1e-9
          and s["tp1_price"] > s["entry"] > s["sl"],
          "s=%s" % (s,))
    if s:
        check("TP1 tengah: TP2 masih RR 1:2 dari jarak SL",
              abs((s["tp2_price"] - s["entry"])
                  - 2 * _sl_dist(s)) <= tick + 1e-9
              and s["tp2_price"] > s["tp1_price"],
              "entry=%s tp1=%s tp2=%s sl=%s"
              % (s["entry"], s["tp1_price"], s["tp2_price"], s["sl"]))
        check("TP1 tengah: tp1_qty 40% posisi",
              abs(s["tp1_qty"] - 0.4 * s["qty"]) <= 1.0 + 1e-9,
              "tp1_qty=%s qty=%s" % (s["tp1_qty"], s["qty"]))
        check("TP1 tengah: TP1 tepat di tengah entry-TP2",
              abs(s["tp1_price"]
                  - (s["entry"] + s["tp2_price"]) / 2)
              <= 0.5 * tick + 1e-9,
              "tp1=%s tengah=%s"
              % (s["tp1_price"], (s["entry"] + s["tp2_price"]) / 2))
    # SHORT cermin: TP1 1x jarak SL di bawah entry.
    mon3, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_short, ticker)
    mon3.cfg["harian_margin_max_pct"] = 0.5
    s3 = mon3._evaluate(dict(ticker), "SELL")
    check("TP1 tengah: SHORT TP1 1x jarak SL di bawah entry",
          s3 is not None
          and abs((s3["entry"] - s3["tp1_price"]) - _sl_dist(s3))
          <= tick + 1e-9
          and s3["entry"] > s3["tp1_price"],
          "s3=%s" % (s3,))
    # Contoh ETHFI 24 Nov 2026 (entry 0,4666, jarak SL 0,88%):
    # TP1 tengah = entry + 0,004106 -> 0,4707 (dulu RR 1:1),
    # TP2 = entry + 2x0,004106 -> 0,4748.
    sl_d = 0.4666 * 0.0088
    check("TP1 tengah: contoh ETHFI 0,4666 + 1x SL 0,88% -> 0,4707",
          abs(M.round_to_tick(0.4666 + sl_d, 0.0001) - 0.4707) < 1e-9
          and abs(M.round_to_tick(0.4666 + 2 * sl_d, 0.0001) - 0.4748)
          < 1e-9)
    logging.disable(logging.NOTSET)


def test_harian_bias_tanpa_vwap():
    """v1.5.12 (perintah Ayah 22 Nov 2026 18:58 WIB): VWAP dibuang dari
    bias 1H — setup LONG lolos walau VWAP-24j di atas harga (dulu
    ditolak). Kunci: 24 candle 1h terakhir yang tutup berpuncak
    0,0150 dengan volume besar (VWAP ~0,01471 > harga 0,01445), tapi
    EMA50/EMA200 1h tetap di bawah harga karena seri naik panjang."""
    import logging
    logging.disable(logging.CRITICAL)
    ticker = {"symbol": "TESTUSDT", "quoteVolume": "80000000",
              "lastPrice": "0.01445", "priceChangePercent": "5.0",
              "highPrice": "0.0150", "lowPrice": "0.0130"}

    def _vwap_diatas():
        """Pembuat klines harian dengan VWAP-24j di atas harga (puncak 0,0150, volume besar) untuk menguji bahwa VWAP sudah dibuang dari bias 1h."""
        k1h, k15, k5m, k1m = _harian_klines_long()
        closes24 = [0.01455, 0.01465, 0.01475, 0.01485, 0.01495, 0.01500,
                    0.01495, 0.01490, 0.01485, 0.01480, 0.01478, 0.01475,
                    0.01472, 0.01470, 0.01468, 0.01466, 0.01464, 0.01462,
                    0.01460, 0.01458, 0.01455, 0.01452, 0.01450, 0.01448]
        for i, c in enumerate(closes24):
            o = closes24[i - 1] if i > 0 else 0.01450
            k1h[-25 + i] = kline(o, c, qvol=300000000)
        return k1h, k15, k5m, k1m
    k1h, _, _, _ = _vwap_diatas()
    check("Harian v1.5.12: VWAP-24j di atas harga (dulu menolak)",
          M.vwap(k1h[:-1][-24:]) > 0.01445,
          "vwap=%.5f" % M.vwap(k1h[:-1][-24:]))
    mon, _ = _harian_mon(tempfile.mkdtemp(), _vwap_diatas, ticker)
    mon.cfg["harian_margin_max_pct"] = 0.5
    s = mon._evaluate(dict(ticker), "BUY")
    check("Harian v1.5.12: LONG lolos tanpa syarat VWAP",
          s is not None and s["side"] == "BUY"
          and s.get("harian") is True,
          "s=%s" % (s,))
    logging.disable(logging.NOTSET)


def test_harian_15m_lunak():
    """v1.5.13 (perintah Ayah 22 Nov 2026 19:25 WIB): 15m dilunakkan —
    cukup EMA50 vs EMA200 searah; harga boleh di bawah EMA 15m saat
    pullback (dulu ditolak). Kunci: 30 candle 15m terakhir yang tutup
    berpuncak 0,01550 lalu turun ke 0,01440 — EMA50 15m (~0,01465)
    tetap di atas harga 0,01445 dan di atas EMA200, walau harga kini
    di bawah EMA50 15m."""
    import logging
    logging.disable(logging.CRITICAL)
    ticker = {"symbol": "TESTUSDT", "quoteVolume": "80000000",
              "lastPrice": "0.01445", "priceChangePercent": "5.0",
              "highPrice": "0.0150", "lowPrice": "0.0130"}

    def _puncak15():
        """Pembuat klines harian dengan 15m berpuncak lalu turun, sehingga harga di bawah EMA50 15m tetapi EMA50 tetap di atas EMA200, untuk menguji 15m yang dilunakkan."""
        k1h, k15, k5m, k1m = _harian_klines_long()
        naik = [0.01460 + i * 0.00007 for i in range(15)]
        turun = [0.01540, 0.01530, 0.01520, 0.01510, 0.01500, 0.01490,
                 0.01480, 0.01470, 0.01460, 0.01455, 0.01450, 0.01447,
                 0.01445, 0.01442, 0.01440]
        closes30 = naik + turun
        for i, c in enumerate(closes30):
            o = closes30[i - 1] if i > 0 else 0.01455
            k15[-31 + i] = kline(o, c)
        return k1h, k15, k5m, k1m
    _, k15, _, _ = _puncak15()
    cl15 = [float(k[4]) for k in k15[:-1]]
    e50_15, e200_15 = M.ema(cl15, 50), M.ema(cl15, 200)
    check("Harian v1.5.13: harga di bawah EMA50 15m (dulu menolak), "
          "EMA50 > EMA200",
          0.01445 < e50_15 and e50_15 > e200_15,
          "e50_15=%.5f e200_15=%.5f" % (e50_15, e200_15))
    mon, _ = _harian_mon(tempfile.mkdtemp(), _puncak15, ticker)
    mon.cfg["harian_margin_max_pct"] = 0.5
    s = mon._evaluate(dict(ticker), "BUY")
    check("Harian v1.5.13: LONG lolos dengan 15m lunak",
          s is not None and s["side"] == "BUY"
          and s.get("harian") is True,
          "s=%s" % (s,))
    logging.disable(logging.NOTSET)


def test_harian_ikut_tren_bias_lemah():
    """v1.5.46 (perintah Ayah 30 Nov 2026 14:18 WIB — harian IKUT
    TREN): tren 1H lemah/tidak jelas -> tolak 'bias 1H lemah'.
    (1) seri 1h datar — pisah EMA 0% < 0,3% (v1.5.49, dulu 0,5%).
    (2) EMA50 di atas EMA200 tapi harga di bawah EMA50 (fixture
    puncak v1.5.37) — dulu ditolak 'harga di sisi salah EMA50
    1H'; kini tren dan harga tidak searah -> 'bias 1H lemah',
    dan alasan 'sisi salah EMA50' tidak lagi muncul untuk harian
    (pengaman bias hanya lolos oleh konstruksi)."""
    import logging
    logging.disable(logging.CRITICAL)
    ticker = {"symbol": "TESTUSDT", "quoteVolume": "80000000",
              "lastPrice": "0.01445", "priceChangePercent": "5.0",
              "highPrice": "0.0150", "lowPrice": "0.0130"}

    def _datar1h():
        """Pembuat klines harian dengan seri 1h datar (EMA50 sama dengan EMA200) untuk menguji penolakan bias lemah v1.5.46."""
        _, k15, k5m, k1m = _harian_klines_long()
        flat = [kline(0.01445, 0.01445) for _ in range(250)]
        flat.append(kline(0.01445, 0.01445))
        return flat, k15, k5m, k1m

    def _puncak1h():
        """Pembuat klines harian dengan 1h berpuncak lalu turun, sehingga harga di bawah EMA50 1h tetapi EMA50 tetap di atas EMA200, untuk menguji tren tidak searah v1.5.46."""
        k1h, k15, k5m, k1m = _harian_klines_long()
        naik = [0.01460 + i * 0.00011 for i in range(15)]
        turun = [0.01600, 0.01585, 0.01570, 0.01555, 0.01540, 0.01525,
                 0.01510, 0.01495, 0.01480, 0.01470, 0.01460, 0.01452,
                 0.01447, 0.01443, 0.01440]
        closes30 = naik + turun
        for i, c in enumerate(closes30):
            o = closes30[i - 1] if i > 0 else 0.01390
            k1h[-31 + i] = kline(o, c)
        return k1h, k15, k5m, k1m
    # (1) Datar: pisah EMA 0% -> tolak "bias 1H lemah".
    k1h, _, _, _ = _datar1h()
    cl1h = [float(k[4]) for k in k1h[:-1]]
    e50_1h, e200_1h = M.ema(cl1h, 50), M.ema(cl1h, 200)
    check("Harian v1.5.46: seri 1h datar — pisah EMA 0% (< 0,3%)",
          abs(e50_1h - e200_1h) / 0.01445 < 0.003,
          "e50_1h=%.5f e200_1h=%.5f" % (e50_1h, e200_1h))
    mon, _ = _harian_mon(tempfile.mkdtemp(), _datar1h, ticker)
    mon.cfg["harian_margin_max_pct"] = 0.5
    check("Harian v1.5.46: tren datar ditolak — bias 1H lemah",
          mon._evaluate(dict(ticker), None) is None)
    check("Harian v1.5.46: alasan datar menyebut pisah EMA",
          any("bias 1H lemah" in r.get("reason", "")
              and "pisah EMA" in r.get("reason", "")
              for r in mon._rejects))
    # (2) Puncak: EMA50 > EMA200 tapi harga di bawah EMA50.
    k1h2, _, _, _ = _puncak1h()
    cl1h2 = [float(k[4]) for k in k1h2[:-1]]
    e50_2, e200_2 = M.ema(cl1h2, 50), M.ema(cl1h2, 200)
    sep2 = abs(e50_2 - e200_2) / 0.01445
    check("Harian v1.5.46: puncak — harga di bawah EMA50 1h, EMA50 > "
          "EMA200, pisah kuat (>= 0,3%%)",
          0.01445 < e50_2 and e50_2 > e200_2 and sep2 >= 0.003,
          "e50_1h=%.5f e200_1h=%.5f sep=%.2f%%"
          % (e50_2, e200_2, sep2 * 100))
    mon2, _ = _harian_mon(tempfile.mkdtemp(), _puncak1h, ticker)
    mon2.cfg["harian_margin_max_pct"] = 0.5
    check("Harian v1.5.46: tren tidak searah ditolak",
          mon2._evaluate(dict(ticker), None) is None)
    check("Harian v1.5.46: alasan tidak searah menyebut bias 1H lemah",
          any("bias 1H lemah" in r.get("reason", "")
              for r in mon2._rejects))
    check("Harian v1.5.46: alasan 'sisi salah EMA50' tidak lagi muncul",
          not any("sisi salah EMA50" in r.get("reason", "")
                  for r in mon2._rejects))
    logging.disable(logging.NOTSET)


def test_harian_bias_kuat():
    """v1.5.37 (Opsi A, perintah Ayah 29 Nov 2026 12:58 WIB): bias
    1H wajib KUAT — pisah EMA50/EMA200 >= 0,3% dari harga (v1.5.49,
    dulu 0,5%). Seri 1h datar (EMA50 == EMA200, pisah 0%) ditolak
    walau semua gerbang lain lolos; seri naik stabil
    _harian_klines_long (pisah ~10%) tetap lolos dengan harga di
    sisi benar EMA50."""
    import logging
    logging.disable(logging.CRITICAL)
    ticker = {"symbol": "TESTUSDT", "quoteVolume": "80000000",
              "lastPrice": "0.01445", "priceChangePercent": "5.0",
              "highPrice": "0.0150", "lowPrice": "0.0130"}

    def _datar1h():
        """Pembuat klines harian dengan seri 1h datar (EMA50 sama dengan EMA200) untuk menguji penolakan bias lemah v1.5.37."""
        _, k15, k5m, k1m = _harian_klines_long()
        flat = [kline(0.01445, 0.01445) for _ in range(250)]
        flat.append(kline(0.01445, 0.01445))
        return flat, k15, k5m, k1m
    k1h, _, _, _ = _datar1h()
    cl1h = [float(k[4]) for k in k1h[:-1]]
    e50_1h, e200_1h = M.ema(cl1h, 50), M.ema(cl1h, 200)
    check("Harian v1.5.37: seri 1h datar — pisah EMA 0% (< 0,3%)",
          abs(e50_1h - e200_1h) / 0.01445 < 0.003,
          "e50_1h=%.5f e200_1h=%.5f" % (e50_1h, e200_1h))
    mon, _ = _harian_mon(tempfile.mkdtemp(), _datar1h, ticker)
    mon.cfg["harian_margin_max_pct"] = 0.5
    check("Harian v1.5.37: LONG ditolak — bias 1H lemah",
          mon._evaluate(dict(ticker), "BUY") is None)
    check("Harian v1.5.37: alasan penolakan menyebut pisah EMA",
          any("pisah EMA" in r.get("reason", "")
              for r in mon._rejects))
    # Pisah kuat + harga sisi benar -> lolos (seri naik stabil).
    k1h2, _, _, _ = _harian_klines_long()
    cl1h2 = [float(k[4]) for k in k1h2[:-1]]
    e50_2, e200_2 = M.ema(cl1h2, 50), M.ema(cl1h2, 200)
    sep2 = abs(e50_2 - e200_2) / 0.01445
    check("Harian v1.5.37: seri naik — pisah EMA kuat (>= 0,3%), "
          "harga di atas EMA50",
          sep2 >= 0.003 and 0.01445 > e50_2,
          "e50_1h=%.5f e200_1h=%.5f sep=%.2f%%"
          % (e50_2, e200_2, sep2 * 100))
    mon2, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_long, ticker)
    mon2.cfg["harian_margin_max_pct"] = 0.5
    s = mon2._evaluate(dict(ticker), "BUY")
    check("Harian v1.5.37: LONG lolos — bias kuat + harga sisi benar",
          s is not None and s["side"] == "BUY"
          and s.get("harian") is True,
          "s=%s" % (s,))
    logging.disable(logging.NOTSET)


def test_harian_ikut_tren_gainer_naik_jadi_buy():
    """v1.5.46 (perintah Ayah 30 Nov 2026 14:18 WIB — harian IKUT
    TREN): gainer (+25% 24 jam) dengan tren 1H naik jadi kandidat
    BUY — dulu (fade v1.5.44 ke bawah) hipotesisnya SELL dan gugur
    di 'harga di sisi salah EMA50 1H'. Arah diturunkan dari tren 1H
    di _evaluate_harian; sisi yang diteruskan scan() adalah None,
    dan sisi usang dari tanda perubahan diabaikan."""
    import logging
    logging.disable(logging.CRITICAL)
    ticker = {"symbol": "TESTUSDT", "quoteVolume": "80000000",
              "lastPrice": "0.01445", "priceChangePercent": "25.0",
              "highPrice": "0.0150", "lowPrice": "0.0130"}
    mon, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_long, ticker)
    mon.cfg["harian_margin_max_pct"] = 0.5
    s = mon._evaluate(dict(ticker), None)
    check("Harian v1.5.46: gainer + tren 1H naik -> BUY (bukan SELL)",
          s is not None and s["side"] == "BUY" and s.get("harian") is True,
          "s=%s" % (s,))
    check("Harian v1.5.46: alasan BUY menyebut bias 1H long",
          s is not None and "bias 1H long" in s.get("alasan", ""),
          "alasan=%s" % (s or {}).get("alasan"))
    # Sisi usang dari tanda perubahan (SELL) diabaikan — derivasi menang.
    mon2, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_long, ticker)
    mon2.cfg["harian_margin_max_pct"] = 0.5
    s2 = mon2._evaluate(dict(ticker), "SELL")
    check("Harian v1.5.46: sisi SELL usang diabaikan -> tetap BUY",
          s2 is not None and s2["side"] == "BUY",
          "s2=%s" % (s2,))
    # Gerbang funding memakai sisi turunan: funding +0,15% (long
    # bayar) tetap menolak BUY turunan ini (ambang 0,10% v1.5.49).
    mon3, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_long, ticker,
                          funding=0.0015)
    mon3.cfg["harian_margin_max_pct"] = 0.5
    check("Harian v1.5.46: funding +0,15% menolak BUY turunan tren",
          mon3._evaluate(dict(ticker), None) is None
          and any("funding" in r.get("reason", "")
                  for r in mon3._rejects))
    logging.disable(logging.NOTSET)


def test_harian_ikut_tren_loser_turun_jadi_sell():
    """v1.5.46 (perintah Ayah 30 Nov 2026 14:18 WIB — harian IKUT
    TREN): loser (-25% 24 jam) dengan tren 1H turun jadi kandidat
    SELL — dulu (fade) hipotesisnya BUY dan gugur di 'harga di sisi
    salah EMA50 1H'. Gerbang lain tetap berlaku: pullback jauh dari
    EMA21 5m tetap menolak SELL turunan ini."""
    import logging
    logging.disable(logging.CRITICAL)
    ticker = {"symbol": "TESTUSDT", "quoteVolume": "80000000",
              "lastPrice": "0.01445", "priceChangePercent": "-25.0",
              "highPrice": "0.0150", "lowPrice": "0.0130"}
    mon, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_short, ticker)
    mon.cfg["harian_margin_max_pct"] = 0.5
    s = mon._evaluate(dict(ticker), None)
    check("Harian v1.5.46: loser + tren 1H turun -> SELL (bukan BUY)",
          s is not None and s["side"] == "SELL" and s.get("harian") is True,
          "s=%s" % (s,))
    check("Harian v1.5.46: alasan SELL menyebut bias 1H short",
          s is not None and "bias 1H short" in s.get("alasan", ""),
          "alasan=%s" % (s or {}).get("alasan"))
    # Sisi usang dari tanda perubahan (BUY) diabaikan — derivasi menang.
    mon2, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_short, ticker)
    mon2.cfg["harian_margin_max_pct"] = 0.5
    s2 = mon2._evaluate(dict(ticker), "BUY")
    check("Harian v1.5.46: sisi BUY usang diabaikan -> tetap SELL",
          s2 is not None and s2["side"] == "SELL",
          "s2=%s" % (s2,))
    # Gerbang pullback tetap berlaku untuk sisi turunan: seri 5m
    # datar di 0,0130 (harga 0,01445) -> jarak ~10% dari EMA21 5m.
    def _jauh5m():
        """Pembuat klines harian SHORT dengan seri 5m datar jauh dari harga, untuk menguji gerbang pullback pada sisi turunan v1.5.46."""
        k1h, k15, _, k1m = _harian_klines_short()
        k5m = [kline(0.0130, 0.0130) for _ in range(60)]
        k5m.append(kline(0.0130, 0.0130))
        return k1h, k15, k5m, k1m
    mon3, _ = _harian_mon(tempfile.mkdtemp(), _jauh5m, ticker)
    mon3.cfg["harian_margin_max_pct"] = 0.5
    check("Harian v1.5.46: pullback jauh tetap menolak SELL turunan",
          mon3._evaluate(dict(ticker), None) is None
          and any("jauh dari EMA21 5m" in r.get("reason", "")
                  for r in mon3._rejects))
    logging.disable(logging.NOTSET)


def test_btc_1h_ranging_scan_jalan_v1555():
    """v1.5.55 (perintah Ayah 2 Des 2026 12:45 WIB — HAPUS FILTER
    REZIM BTC): BTC 1H ranging (pisah EMA 0%) TIDAK LAGI melewati
    scan harian — kandidat valid tetap dievaluasi dan setup
    dikembalikan; helper _btc_1h_ranging sudah tidak ada. Menggantikan
    test_btc_1h_ranging_scan_dilewati (v1.5.37) yang menegaskan
    perilaku lama yang kini dihapus."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_harian_cfg(tempfile.mkdtemp()), mc, _logger())
    mon.cfg["funding_avoid_minutes"] = 0
    mon.state["harian_consec_sl"] = 0
    check("v1.5.55: helper _btc_1h_ranging sudah dihapus",
          not hasattr(mon, "_btc_1h_ranging"))
    # BTC datar total (pisah EMA 0%) — dulu scan dilewati di sini.
    flat = [kline(90000.0, 90000.0) for _ in range(250)]
    flat.append(kline(90000.0, 90000.0))
    mc.klines = lambda s, iv, limit=100: (
        list(flat) if s == "BTCUSDT"
        else MockClient.klines(mc, s, iv, limit))
    calls = []
    orig_ticker = mc.ticker_24h

    def counting_ticker(symbol=None):
        """Pembungkus ticker_24h yang menghitung pemanggilan ticker, untuk membuktikan scan berjalan saat BTC ranging."""
        calls.append(1)
        return orig_ticker(symbol)

    mc.ticker_24h = counting_ticker
    mc.tickers = [{"symbol": "TESTUSDT", "quoteVolume": "80000000",
                   "lastPrice": "0.01445", "priceChangePercent": "5.0",
                   "highPrice": "0.0150", "lowPrice": "0.0130"}]
    mc.premium_index = lambda: []

    def _eval85(t, side):
        """Stub _evaluate yang selalu mengembalikan setup berskor 85, untuk menguji scan tetap jalan saat BTC ranging."""
        calls.append((t["symbol"], side))
        return {"symbol": "TESTUSDT", "side": side, "entry": 0.01445,
                "tp": 0.0146, "sl": 0.0143, "qty": 1000, "score": 85,
                "alasan": "stub skor 85"}

    mon._evaluate = _eval85
    got = mon.scan(0.05)
    check("v1.5.55: BTC ranging 0% -> scan jalan, ticker dipanggil",
          got is not None and len([c for c in calls if c == 1]) >= 1,
          "calls=%s" % (calls,))
    check("v1.5.55: BTC ranging 0% -> _evaluate dipanggil, setup "
          "skor 85 dikembalikan",
          got is not None and got.get("score") == 85
          and any(isinstance(c, tuple) for c in calls),
          "got=%s calls=%s" % (got, calls))
    logging.disable(logging.NOTSET)


def test_btc_1h_trending_scan_jalan():
    """v1.5.37 (Opsi C) + v1.5.55: BTC 1H tren naik (pisah EMA ~3%)
    -> scan harian jalan. Sejak v1.5.55 helper _btc_1h_ranging
    dihapus (filter rezim BTC dihapus), jadi tes ini hanya memastikan
    scan tetap jalan saat BTC tren — tanpa pemeriksaan helper dan
    tanpa fail-open (keduanya milik filter yang sudah dihapus)."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_harian_cfg(tempfile.mkdtemp()), mc, _logger())
    mon.cfg["funding_avoid_minutes"] = 0
    mon.state["harian_consec_sl"] = 0
    naik = [85000.0 + i * 40.0 for i in range(250)]
    kb = [kline(c - 40.0, c) for c in naik]
    kb.append(kline(naik[-1], naik[-1] + 40.0))
    mc.klines = lambda s, iv, limit=100: (
        list(kb) if s == "BTCUSDT"
        else MockClient.klines(mc, s, iv, limit))
    cl = [float(k[4]) for k in kb[:-1]]
    e50, e200 = M.ema(cl, 50), M.ema(cl, 200)
    sep = abs(e50 - e200) / float(kb[-1][4])
    check("BTC 1H trending: data uji memang tren (pisah EMA > 0,3%)",
          sep >= 0.003, "sep=%.2f%%" % (sep * 100))
    mc.tickers = [{"symbol": "TESTUSDT", "quoteVolume": "80000000",
                   "lastPrice": "0.01445", "priceChangePercent": "5.0",
                   "highPrice": "0.0150", "lowPrice": "0.0130"}]
    mc.premium_index = lambda: []

    def _eval85(t, side):
        """Stub _evaluate yang selalu mengembalikan setup berskor 85, untuk menguji scan tetap jalan saat BTC trending."""
        return {"symbol": "TESTUSDT", "side": side, "entry": 0.01445,
                "tp": 0.0146, "sl": 0.0143, "qty": 1000, "score": 85,
                "alasan": "stub skor 85"}

    mon._evaluate = _eval85
    check("BTC 1H trending: scan jalan dan kembalikan setup",
          mon.scan(0.05) is not None)
    logging.disable(logging.NOTSET)


def test_btc_15m_dan_anomali_tetap_jalan_v1555():
    """v1.5.55 (perintah Ayah 2 Des 2026 12:45 WIB — HAPUS FILTER
    REZIM BTC): yang dihapus HANYA filter rezim 1 jam — pemeriksaan
    BTC lainnya TIDAK disentuh dan harus tetap berfungsi: (a) blok
    LONG bila candle 15m BTC turun > 0,5% (harian_btc_dump_pct);
    (b) tutup manual anomali BTC (BTC 15m bergerak > 0,5% melawan
    posisi); (c) kontrol: BTC 15m datar -> anomali tidak memicu."""
    import logging
    logging.disable(logging.CRITICAL)
    ticker = {"symbol": "TESTUSDT", "quoteVolume": "80000000",
              "lastPrice": "0.01445", "priceChangePercent": "5.0",
              "highPrice": "0.0150", "lowPrice": "0.0130"}
    # (a) BTC 15m dump -0,93% (candle tutup terakhir) -> LONG tolak.
    mon, mc = _harian_mon(tempfile.mkdtemp(), _harian_klines_long, ticker)
    dump = [kline(0.0110, 0.0109), kline(0.0109, 0.0108),
            kline(0.0108, 0.0107), kline(0.0107, 0.0106),
            kline(0.0106, 0.0105)]
    mc.klines = (lambda s, iv, limit=100, _old=mc.klines:
                 dump if s == "BTCUSDT" else _old(s, iv, limit))
    check("v1.5.55: BTC 15m dump -> LONG tetap tolak",
          mon._evaluate(dict(ticker), "BUY") is None)
    # (b) Anomali BTC: posisi BUY profit, BTC 15m turun -0,6% ->
    # tutup manual 60% parsial (v1.5.35: profit -> parsial).
    mon2, mc2, pos2 = _harian_mon_pos(tempfile.mkdtemp(), 10, 0.10)
    btc_drop = [kline(0.0100, 0.0100) for _ in range(4)]
    btc_drop.append(kline(0.0100, 0.0094))
    btc_drop.append(kline(0.0094, 0.0094))
    mc2.klines = lambda s, iv, limit=100: (
        list(btc_drop) if s == "BTCUSDT" and iv == "15m"
        else MockClient.klines(mc2, s, iv, limit))
    got2 = mon2.manage_position(dict(pos2))
    check("v1.5.55: anomali BTC 15m -0,6% vs BUY profit -> tutup "
          "manual 60% (qty 3000)",
          got2 is True and len(mc2.close_calls) == 1
          and mc2.close_calls[0].get("quantity") == "3000",
          "close=%s" % (mc2.close_calls,))
    # (c) Kontrol: BTC 15m datar -> anomali tidak memicu.
    mon3, mc3, pos3 = _harian_mon_pos(tempfile.mkdtemp(), 10, 0.10)
    btc_flat = [kline(0.0100, 0.0100) for _ in range(6)]
    mc3.klines = lambda s, iv, limit=100: (
        list(btc_flat) if s == "BTCUSDT" and iv == "15m"
        else MockClient.klines(mc3, s, iv, limit))
    got3 = mon3.manage_position(dict(pos3))
    check("v1.5.55: BTC 15m datar -> anomali tidak memicu, posisi "
          "tetap jalan",
          got3 is False and len(mc3.close_calls) == 0,
          "close=%s" % (mc3.close_calls,))
    logging.disable(logging.NOTSET)


def test_harian_scan_universe():
    """v1.5.44 (koreksi Ayah 29 Nov 2026 23:56 WIB): universe scan
    harian = top 50 koin dengan |perubahan 24 jam| terbesar, satu
    daftar campur naik+turun (BUKAN 50+50 per sisi seperti v1.5.43)
    — 50 kandidat dievaluasi tiap scan. v1.5.46 (perintah Ayah
    30 Nov 2026 14:18 WIB — IKUT TREN): sisi TIDAK LAGI dari tanda
    perubahan — scan() meneruskan None dan _evaluate_harian
    menurunkannya dari tren 1H."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_harian_cfg(tempfile.mkdtemp()), mc, _logger())
    mon._near_funding = lambda: False
    tickers = []
    for i in range(55):
        tickers.append({"symbol": "G%02dUSDT" % i,
                        "quoteVolume": "80000000", "lastPrice": "0.0100",
                        "priceChangePercent": str(10 - i * 0.1),
                        "highPrice": "0.0110", "lowPrice": "0.0090"})
    for i in range(55):
        tickers.append({"symbol": "L%02dUSDT" % i,
                        "quoteVolume": "80000000", "lastPrice": "0.0100",
                        "priceChangePercent": str(-10 + i * 0.1),
                        "highPrice": "0.0110", "lowPrice": "0.0090"})
    mc.ticker_24h = lambda: list(tickers)
    mc.premium_index = lambda: []
    calls = []
    mon._evaluate = lambda t, s: calls.append((t["symbol"], s)) or None
    mon.scan(0.0)
    check("Harian v1.5.44: universe top 50 |24 jam| = 50 evaluasi",
          len(calls) == 50, "n=%d" % len(calls))
    sides = [s for _, s in calls]
    check("Harian v1.5.46: scan meneruskan None untuk harian (arah "
          "dari tren 1H di _evaluate_harian, bukan dari tanda "
          "perubahan)",
          all(s is None for s in sides),
          "sides=%s" % (set(sides),))
    syms = [s for s, _ in calls]
    check("Harian v1.5.44: urutan |perubahan| menurun — G00/L00 dulu, "
          "gainer kecil G54 (+4,6%) tidak masuk",
          syms[0] == "G00USDT" and syms[1] == "L00USDT"
          and "G54USDT" not in syms and "L54USDT" not in syms,
          "awal=%s" % (syms[:3],))
    logging.disable(logging.NOTSET)


def test_normal_scan_universe_top50_abs():
    """v1.5.44 (koreksi Ayah 29 Nov 2026 23:56 WIB): universe scan
    mode normal = top 50 koin dengan |perubahan 24 jam| terbesar,
    satu daftar campur naik+turun (BUKAN 50+50 per sisi seperti
    v1.5.43) — 50 kandidat dievaluasi tiap scan, diranking
    perubahan 24 jam (kunci normal_universe_top_n)."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc, _logger())
    mon._near_funding = lambda: False
    mon._warm_market_cap_cache = lambda syms: None
    tickers = []
    for i in range(55):
        tickers.append({"symbol": "G%02dUSDT" % i,
                        "quoteVolume": "80000000", "lastPrice": "0.0100",
                        "priceChangePercent": str(10 - i * 0.1),
                        "highPrice": "0.0110", "lowPrice": "0.0090"})
    for i in range(55):
        tickers.append({"symbol": "L%02dUSDT" % i,
                        "quoteVolume": "80000000", "lastPrice": "0.0100",
                        "priceChangePercent": str(-10 + i * 0.1),
                        "highPrice": "0.0110", "lowPrice": "0.0090"})
    mc.ticker_24h = lambda: list(tickers)
    mc.premium_index = lambda: []
    calls = []
    mon._evaluate = lambda t, s: calls.append((t["symbol"], s)) or None
    mon.scan(0.0)
    check("Normal v1.5.44: universe top 50 |24 jam| = 50 evaluasi",
          len(calls) == 50, "n=%d" % len(calls))
    sides = [s for _, s in calls]
    check("Normal v1.5.44: 25 SELL (naik) + 25 BUY (turun) — campur",
          sides.count("SELL") == 25 and sides.count("BUY") == 25,
          "SELL=%d BUY=%d" % (sides.count("SELL"), sides.count("BUY")))
    syms = [s for s, _ in calls]
    check("Normal v1.5.44: urutan |perubahan| menurun — G00/L00 dulu, "
          "gainer kecil G54 (+4,6%) tidak masuk",
          syms[0] == "G00USDT" and syms[1] == "L00USDT"
          and "G54USDT" not in syms and "L54USDT" not in syms,
          "awal=%s" % (syms[:3],))
    logging.disable(logging.NOTSET)


def test_normal_hipotesis_tanda_perubahan_tetap():
    """v1.5.46 (harian IKUT TREN — mode NORMAL TIDAK DIUBAH):
    hipotesis sisi normal TETAP dari tanda perubahan 24 jam
    (naik -> SELL, turun -> BUY, mean-reversion). Scan normal
    dengan 2 ticker meneruskan sisi itu ke _evaluate."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc, _logger())
    mon._near_funding = lambda: False
    mon._warm_market_cap_cache = lambda syms: None
    mc.ticker_24h = lambda: [
        {"symbol": "NAIKUSDT", "quoteVolume": "80000000",
         "lastPrice": "0.0100", "priceChangePercent": "12.5",
         "highPrice": "0.0110", "lowPrice": "0.0090"},
        {"symbol": "TURUNUSDT", "quoteVolume": "80000000",
         "lastPrice": "0.0100", "priceChangePercent": "-12.5",
         "highPrice": "0.0110", "lowPrice": "0.0090"}]
    mc.premium_index = lambda: []
    calls = []
    mon._evaluate = lambda t, s: calls.append((t["symbol"], s)) or None
    mon.scan(0.0)
    check("Normal v1.5.46: gainer -> SELL, loser -> BUY (tidak berubah)",
          dict(calls) == {"NAIKUSDT": "SELL", "TURUNUSDT": "BUY"},
          "calls=%s" % (calls,))
    logging.disable(logging.NOTSET)


















def test_harian_universe_top50_abs():
    """v1.5.44 (koreksi Ayah 29 Nov 2026 23:56 WIB): universe harian
    = top 50 koin dengan |perubahan 24 jam| terbesar, satu daftar
    campur naik+turun (BUKAN 50+50 per sisi seperti v1.5.43) —
    diranking perubahan harga 24 jam dari ticker, TANPA fetch
    klines. Jumlah dari kunci harian_universe_top_n. Contoh Ayah:
    loser -30% mengalahkan gainer +5%."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_harian_cfg(tempfile.mkdtemp()), mc, _logger())
    tickers = []
    for i in range(30):
        tickers.append({"symbol": "L%02dUSDT" % i,
                        "quoteVolume": "80000000", "lastPrice": "1.0000",
                        "priceChangePercent": str(-31 - i),
                        "highPrice": "1.1000", "lowPrice": "0.9000"})
    for i in range(30):
        tickers.append({"symbol": "G%02dUSDT" % i,
                        "quoteVolume": "80000000", "lastPrice": "1.0000",
                        "priceChangePercent": str(1 + i),
                        "highPrice": "1.1000", "lowPrice": "0.9000"})

    def _kl_harus_tidak_dipanggil(s, iv, limit=100):
        """Klines tidak boleh dipanggil lagi untuk ranking universe 24 jam."""
        raise AssertionError("klines dipanggil untuk ranking universe")
    mc.klines = _kl_harus_tidak_dipanggil
    uni = mon._universe_harian(tickers)
    check("v1.5.44: universe tepat 50 kandidat",
          len(uni) == 50, "n=%d" % len(uni))
    abs_pct = [abs(float(t["priceChangePercent"])) for t in uni]
    check("v1.5.44: terurut |perubahan| menurun",
          abs_pct == sorted(abs_pct, reverse=True),
          "awal=%s" % (abs_pct[:5],))
    check("v1.5.44: #1 = loser -60% (bukan gainer)",
          uni and uni[0]["symbol"] == "L29USDT",
          "uni[0]=%s" % (uni[0]["symbol"] if uni else None,))
    check("v1.5.44: loser kecil -31% MASUK, gainer kecil +5% TIDAK "
          "masuk (contoh Ayah: -30% mengalahkan +5%)",
          "L00USDT" in [t["symbol"] for t in uni]
          and "G04USDT" not in [t["symbol"] for t in uni],
          "ada L00=%s ada G04=%s"
          % ("L00USDT" in [t["symbol"] for t in uni],
             "G04USDT" in [t["symbol"] for t in uni]))
    check("v1.5.44: daftar campur — 30 loser + 20 gainer",
          sum(1 for t in uni if float(t["priceChangePercent"]) < 0) == 30
          and sum(1 for t in uni
                  if float(t["priceChangePercent"]) > 0) == 20)
    mon.cfg["harian_universe_top_n"] = 3
    uni = mon._universe_harian(tickers)
    check("v1.5.44: top_n=3 — hanya 3 |perubahan| terbesar",
          [t["symbol"] for t in uni]
          == ["L29USDT", "L28USDT", "L27USDT"],
          "uni=%s" % ([t["symbol"] for t in uni],))
    logging.disable(logging.NOTSET)


def test_load_config_v1544_keys():
    """v1.5.44 (pelajaran v1.5.7): kunci harian_universe_top_n
    dan normal_universe_top_n (baru, 50) WAJIB dinormalisasi di
    load_config — tanpa ini nilai string dari DEFAULTS/config.ini/
    env membuat slicing ranking universe melempar TypeError tiap
    tick. Kunci per-sisi v1.5.43 (harian_universe_per_side,
    normal_universe_per_side) DIHAPUS (tidak lagi dibaca)."""
    import logging
    import configparser
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    ini_path = os.path.join(tmp, "config.ini")
    cp = configparser.ConfigParser()
    cp["binance"] = {"api_key": "K", "api_secret": "S",
                     "base_url": "https://demo-fapi.binance.com",
                     "recv_window": "5000"}
    mon_sec = {}
    for k, v in M.DEFAULTS.items():
        if k in ("base_url", "recv_window", "log_dir", "state_file",
                 "sim_log"):
            continue
        mon_sec[k] = str(v)
    cp["monitor"] = mon_sec
    cp["paths"] = {"log_dir": "logs", "state_file": "state.json",
                   "sim_log": "sim-50-usdt.md"}
    with open(ini_path, "w", encoding="utf-8") as f:
        cp.write(f)
    cfg = M.load_config(ini_path)
    check("load_config v1.5.44: harian_universe_top_n int == 50",
          isinstance(cfg["harian_universe_top_n"], int)
          and cfg["harian_universe_top_n"] == 50)
    check("load_config v1.5.44: normal_universe_top_n int == 50",
          isinstance(cfg["normal_universe_top_n"], int)
          and cfg["normal_universe_top_n"] == 50)
    check("load_config v1.5.44: kunci per-sisi v1.5.43 DIHAPUS",
          "harian_universe_per_side" not in cfg
          and "normal_universe_per_side" not in cfg)
    os.environ["MONITOR_HARIAN_UNIVERSE_TOP_N"] = "25"
    os.environ["MONITOR_NORMAL_UNIVERSE_TOP_N"] = "40"
    try:
        cfg2 = M.load_config(ini_path)
    finally:
        del os.environ["MONITOR_HARIAN_UNIVERSE_TOP_N"]
        del os.environ["MONITOR_NORMAL_UNIVERSE_TOP_N"]
    check("load_config v1.5.44: ENV universe_top_n menang",
          cfg2["harian_universe_top_n"] == 25
          and cfg2["normal_universe_top_n"] == 40)
    logging.disable(logging.NOTSET)


def test_load_config_v1547_keys():
    """v1.5.47 (pelajaran v1.5.7): kunci max_leverage (baru, 20)
    WAJIB dinormalisasi di load_config — tanpa ini nilai string
    dari DEFAULTS/config.ini/env membuat min() dengan int
    leverage maks simbol melempar TypeError tiap kali setup
    lolos gerbang."""
    import logging
    import configparser
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    ini_path = os.path.join(tmp, "config.ini")
    cp = configparser.ConfigParser()
    cp["binance"] = {"api_key": "K", "api_secret": "S",
                     "base_url": "https://demo-fapi.binance.com",
                     "recv_window": "5000"}
    mon_sec = {}
    for k, v in M.DEFAULTS.items():
        if k in ("base_url", "recv_window", "log_dir", "state_file",
                 "sim_log"):
            continue
        mon_sec[k] = str(v)
    cp["monitor"] = mon_sec
    cp["paths"] = {"log_dir": "logs", "state_file": "state.json",
                   "sim_log": "sim-50-usdt.md"}
    with open(ini_path, "w", encoding="utf-8") as f:
        cp.write(f)
    cfg = M.load_config(ini_path)
    check("load_config v1.5.47: max_leverage int == 20",
          isinstance(cfg["max_leverage"], int)
          and cfg["max_leverage"] == 20)
    os.environ["MONITOR_MAX_LEVERAGE"] = "5"
    try:
        cfg2 = M.load_config(ini_path)
    finally:
        del os.environ["MONITOR_MAX_LEVERAGE"]
    check("load_config v1.5.47: ENV max_leverage menang",
          cfg2["max_leverage"] == 5)
    logging.disable(logging.NOTSET)


def test_load_config_v1549_keys():
    """v1.5.49 (pelajaran v1.5.7): kunci harian_funding_max_abs
    (0,001) dan harian_bias_min_sep_pct (0,003) WAJIB dinormalisasi
    di load_config — tanpa ini nilai string dari DEFAULTS/config.ini/
    env membuat perbandingan funding dan pisah EMA melempar TypeError
    tiap tick. Nilai default baru ikut teruji di sini."""
    import logging
    import configparser
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    ini_path = os.path.join(tmp, "config.ini")
    cp = configparser.ConfigParser()
    cp["binance"] = {"api_key": "K", "api_secret": "S",
                     "base_url": "https://demo-fapi.binance.com",
                     "recv_window": "5000"}
    mon_sec = {}
    for k, v in M.DEFAULTS.items():
        if k in ("base_url", "recv_window", "log_dir", "state_file",
                 "sim_log"):
            continue
        mon_sec[k] = str(v)
    cp["monitor"] = mon_sec
    cp["paths"] = {"log_dir": "logs", "state_file": "state.json",
                   "sim_log": "sim-50-usdt.md"}
    with open(ini_path, "w", encoding="utf-8") as f:
        cp.write(f)
    cfg = M.load_config(ini_path)
    check("load_config v1.5.49: harian_funding_max_abs float == 0.001",
          isinstance(cfg["harian_funding_max_abs"], float)
          and cfg["harian_funding_max_abs"] == 0.001)
    check("load_config v1.5.49: harian_bias_min_sep_pct float == 0.003",
          isinstance(cfg["harian_bias_min_sep_pct"], float)
          and cfg["harian_bias_min_sep_pct"] == 0.003)
    os.environ["MONITOR_HARIAN_FUNDING_MAX_ABS"] = "0.002"
    os.environ["MONITOR_HARIAN_BIAS_MIN_SEP_PCT"] = "0.004"
    try:
        cfg2 = M.load_config(ini_path)
    finally:
        del os.environ["MONITOR_HARIAN_FUNDING_MAX_ABS"]
        del os.environ["MONITOR_HARIAN_BIAS_MIN_SEP_PCT"]
    check("load_config v1.5.49: ENV kedua kunci menang",
          cfg2["harian_funding_max_abs"] == 0.002
          and cfg2["harian_bias_min_sep_pct"] == 0.004)
    logging.disable(logging.NOTSET)


def test_effective_leverage_bracket():
    """v1.5.47 (perintah Ayah 30 Nov 2026 ~14:49 WIB — leverage
    otomatis ikut batas simbol, maks x20): (a) simbol maks 5x ->
    efektif 5; (b) simbol maks 50x -> cap 20; (c) simbol maks 20x
    -> 20; (d) fetch bracket gagal -> fail-open 20x; (g) cache:
    bracket simbol yang sama hanya di-fetch sekali."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc, _logger())
    mc.bracket_max = 5
    check("Leverage efektif: simbol maks 5x -> 5",
          mon._effective_leverage("TESTUSDT") == 5)
    mc.bracket_max = 50
    check("Leverage efektif: simbol maks 50x -> cap 20",
          mon._effective_leverage("LOWUSDT") == 20)
    mc.bracket_max = 20
    check("Leverage efektif: simbol maks 20x -> 20",
          mon._effective_leverage("MIDUSDT") == 20)
    n_fetch = len(mc.bracket_calls)
    check("Leverage efektif: cache — panggil ulang simbol sama "
          "tanpa fetch baru",
          mon._effective_leverage("TESTUSDT") == 5
          and len(mc.bracket_calls) == n_fetch,
          "fetch=%s" % (mc.bracket_calls,))
    calls = []

    def _gagal(symbol):
        """Stub leverage_bracket yang selalu gagal, untuk menguji fail-open v1.5.47."""
        calls.append(symbol)
        raise Exception("bracket mati (tes)")
    mc.leverage_bracket = _gagal
    check("Leverage efektif: fetch gagal -> fail-open 20x",
          mon._effective_leverage("BARUSDT") == 20
          and calls == ["BARUSDT"])
    logging.disable(logging.NOTSET)


def test_harian_leverage_margin_cap():
    """v1.5.47 (perintah Ayah 30 Nov 2026 ~14:49 WIB): harian —
    leverage 5x membuat margin 4x lipat; setup fixture LONG
    (margin ~$18,26 di 20x) lolos batas atas 50% saldo di 20x,
    tapi di 5x margin ~$73,02 > batas -> ditolak dengan alasan
    jelas (margin + leverage 5x), tanpa order ke Binance. Dengan
    rentang default 5-10% saldo (v1.5.58) juga ditolak — kasus
    METUSDT (~$23,60 > 10% saldo)."""
    import logging
    logging.disable(logging.CRITICAL)
    ticker = {"symbol": "TESTUSDT", "quoteVolume": "80000000",
              "lastPrice": "0.01445", "priceChangePercent": "5.0",
              "highPrice": "0.0150", "lowPrice": "0.0130"}
    # (1) Bracket 125x -> efektif 20, margin ~18,26 <= cap 50: lolos.
    mon, mc = _harian_mon(tempfile.mkdtemp(), _harian_klines_long, ticker)
    mon.cfg["harian_margin_max_pct"] = 0.5
    mc.bracket_max = 125
    s = mon._evaluate(dict(ticker), None)
    check("Harian v1.5.47: bracket 125x -> leverage 20, setup lolos",
          s is not None and s.get("leverage") == 20
          and abs(s["margin_usdt"] - 18.26) < 0.5,
          "s=%s" % (s,))
    check("Harian v1.5.47: bracket di-fetch sekali (malas)",
          len(mc.bracket_calls) == 1, "fetch=%s" % (mc.bracket_calls,))
    # (2) Bracket 5x -> efektif 5, margin ~73,02 > cap 50: ditolak.
    mon2, mc2 = _harian_mon(tempfile.mkdtemp(), _harian_klines_long, ticker)
    mon2.cfg["harian_margin_max_pct"] = 0.5
    mc2.bracket_max = 5
    s2 = mon2._evaluate(dict(ticker), None)
    check("Harian v1.5.47: bracket 5x -> setup ditolak (margin)",
          s2 is None)
    check("Harian v1.5.47: alasan menyebut margin + leverage 5x",
          any("margin" in r.get("reason", "")
              and "5x" in r.get("reason", "")
              for r in mon2._rejects),
          "rejects=%s" % (mon2._rejects,))
    check("Harian v1.5.47: ditolak sebelum order ke Binance",
          len(mc2.place_calls) == 0)
    # (3) Rentang default 5-10% saldo (v1.5.58): margin 5x ~73,02 >
    # 10% saldo ($7,34) -> ditolak juga.
    mon3, mc3 = _harian_mon(tempfile.mkdtemp(), _harian_klines_long, ticker)
    mc3.bracket_max = 5
    s3 = mon3._evaluate(dict(ticker), None)
    check("Harian v1.5.47: rentang 5-10% — leverage 5x ditolak "
          "(kasus MET)",
          s3 is None
          and any("margin $73.02" in r.get("reason", "")
                  and "di atas 10% saldo" in r.get("reason", "")
                  for r in mon3._rejects),
          "rejects=%s" % (mon3._rejects,))
    logging.disable(logging.NOTSET)


def test_normal_leverage_margin_cap():
    """v1.5.47 (perintah Ayah 30 Nov 2026 ~14:49 WIB): normal —
    notional $50 di 20x butuh margin $2,50 (pas di batas) jadi
    lolos; di 5x butuh margin $10,00 > $2,50 -> ditolak dengan
    alasan jelas, tanpa order ke Binance. Fixture SELL lolos dari
    test_mock_tick (1h naik 30 close, RSI ~80, candle tutup
    terakhir merah)."""
    import logging
    logging.disable(logging.CRITICAL)
    t = {"symbol": "TESTUSDT", "priceChangePercent": "12.5",
         "quoteVolume": "500000000", "lastPrice": "0.0100",
         "highPrice": "0.0110", "lowPrice": "0.0080"}
    # v1.5.57: ekor dicelup di bawah MA7 1 jam supaya tidak kena veto tren 1 jam.
    rise = [0.0090 + i * 0.00008 for i in range(28)] + [0.01090, 0.01095]
    # (1) Bracket 125x -> efektif 20, margin ~2,50: lolos.
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc, _logger())
    orig = mc.klines
    mc.klines = lambda s2, iv, limit=100: (
        _series(rise) if iv == "1h" else orig(s2, iv, limit))
    mc.bracket_max = 125
    s = mon._evaluate(dict(t), "SELL")
    check("Normal v1.5.47: bracket 125x -> leverage 20, setup lolos",
          s is not None and s.get("leverage") == 20
          and abs(s["margin_usdt"] - 2.5) < 0.05,
          "s=%s" % (s,))
    # (2) Bracket 5x -> efektif 5, margin ~10,00 > 2,50: ditolak.
    mc2 = MockClient()
    mon2 = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc2, _logger())
    orig2 = mc2.klines
    mc2.klines = lambda s2, iv, limit=100: (
        _series(rise) if iv == "1h" else orig2(s2, iv, limit))
    mc2.bracket_max = 5
    s2 = mon2._evaluate(dict(t), "SELL")
    check("Normal v1.5.47: bracket 5x -> setup ditolak (margin)",
          s2 is None)
    check("Normal v1.5.47: alasan menyebut margin + leverage 5x",
          any("margin" in r.get("reason", "")
              and "5x" in r.get("reason", "")
              for r in mon2._rejects),
          "rejects=%s" % (mon2._rejects,))
    check("Normal v1.5.47: ditolak sebelum order ke Binance",
          len(mc2.place_calls) == 0)
    logging.disable(logging.NOTSET)


def _setup_normal_1547():
    """Satu setup normal tiruan untuk tes open_position v1.5.47."""
    return {"symbol": "TESTUSDT", "side": "SELL", "entry": 0.0100,
            "tp": 0.00975, "sl": 0.0102, "qty": 5000, "score": 80,
            "alasan": "tes", "leverage": 5}


def test_open_position_sets_effective_leverage():
    """v1.5.47: open_position menyetel leverage efektif dari setup
    sebelum entry (harian Isolated + normal Cross); -4028
    'already exist' = sukses (seperti -4046 pada set_margin_type);
    gagal lain = batal buka, order tidak dikirim."""
    import logging
    logging.disable(logging.CRITICAL)
    # (1) Normal: set_leverage(5) dipanggil sebelum order LIMIT
    # (v1.7.7: mode Normal tidak lagi MARKET).
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc, _logger())
    check("Open v1.5.47: set_leverage(5) sebelum LIMIT (v1.7.7)",
          mon.open_position(_setup_normal_1547()) is True
          and mc.leverage_calls == [("TESTUSDT", 5)]
          and any(c.get("type") == "LIMIT" for c in mc.place_calls)
          and "TESTUSDT" in mon.state.get("pending_entries", {}),
          "lev=%s place=%s" % (mc.leverage_calls, mc.place_calls))
    # (2) -4028 'already exist' -> tetap buka.
    mc2 = MockClient()

    def _sudah_ada(symbol, leverage):
        """Stub set_leverage yang menjawab -4028 'already exist', untuk menguji perlakuan sukses v1.5.47."""
        raise M.BinanceApiError(
            400, -4028, "Leverage 5 already exist with 5")
    mc2.set_leverage = _sudah_ada
    mon2 = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc2, _logger())
    check("Open v1.5.47: -4028 'already exist' tetap buka",
          mon2.open_position(_setup_normal_1547()) is True)
    # (3) set_leverage gagal lain -> batal, order tidak dikirim.
    mc3 = MockClient()

    def _gagal(symbol, leverage):
        """Stub set_leverage yang menjawab -4028 'not valid', untuk menguji batal buka v1.5.47."""
        raise M.BinanceApiError(400, -4028, "Leverage 99 is not valid")
    mc3.set_leverage = _gagal
    mon3 = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc3, _logger())
    check("Open v1.5.47: set_leverage gagal -> batal, tanpa order",
          mon3.open_position(_setup_normal_1547()) is False
          and len(mc3.place_calls) == 0)
    logging.disable(logging.NOTSET)


def test_skip_2027_entry_gagal_dilewati():
    """v1.5.47 (tambahan Ayah 30 Nov 2026 ~14:50 WIB — 'jika tetap
    gagal, lewati simbol tersebut'): entry gagal -2027 -> simbol
    masuk daftar lewati sampai ganti hari WIB; scan berikutnya
    mengecualikannya seperti skip_symbols."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()

    def _gagal2027(**p):
        """Stub place_order yang selalu gagal -2027, untuk menguji lewati v1.5.47."""
        raise M.BinanceApiError(
            400, -2027, "Exceeded the maximum allowable position at "
            "current leverage.")
    mc.place_order = _gagal2027
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc, _logger())
    check("Lewati -2027: entry gagal -> open False",
          mon.open_position(_setup_normal_1547()) is False)
    check("Lewati -2027: simbol masuk daftar lewati",
          "TESTUSDT" in mon._active_skip_2027())
    # Scan berikutnya mengecualikan simbol: _evaluate tidak dipanggil.
    calls = []
    mon._evaluate = lambda t, s: calls.append(t["symbol"]) or None
    mon.cfg["funding_avoid_minutes"] = 0
    mc.tickers = [{"symbol": "TESTUSDT", "priceChangePercent": "12.5",
                   "quoteVolume": "500000000", "lastPrice": "0.0100",
                   "highPrice": "0.0110", "lowPrice": "0.0080"}]
    orig_fetch = M.fetch_market_caps
    M.fetch_market_caps = _fetch_market_caps_mati
    try:
        got = mon.scan(0.0)
    finally:
        M.fetch_market_caps = orig_fetch
    check("Lewati -2027: scan mengecualikan simbol",
          got is None and calls == [], "calls=%s" % (calls,))
    logging.disable(logging.NOTSET)


def test_skip_2027_error_lain_tidak_dilewati():
    """v1.5.47: hanya -2027 yang memicu lewati — error lain
    (-2019 margin, timeout jaringan) TIDAK memasukkan simbol ke
    daftar lewati."""
    import logging
    logging.disable(logging.CRITICAL)
    # -2019 margin tidak cukup.
    mc = MockClient()

    def _gagal2019(**p):
        """Stub place_order yang selalu gagal -2019, untuk menguji bukan -2027 tidak dilewati."""
        raise M.BinanceApiError(400, -2019, "Margin is insufficient.")
    mc.place_order = _gagal2019
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc, _logger())
    check("Lewati -2027: error -2019 -> open False",
          mon.open_position(_setup_normal_1547()) is False)
    check("Lewati -2027: -2019 TIDAK masuk daftar lewati",
          mon._active_skip_2027() == set())
    # Timeout jaringan (tanpa kode Binance) juga tidak.
    mc2 = MockClient()

    def _timeout(**p):
        """Stub place_order yang selalu timeout, untuk menguji error transient tidak dilewati."""
        raise Exception("Koneksi timeout (tes)")
    mc2.place_order = _timeout
    mon2 = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc2, _logger())
    check("Lewati -2027: timeout -> open False",
          mon2.open_position(_setup_normal_1547()) is False)
    check("Lewati -2027: timeout TIDAK masuk daftar lewati",
          mon2._active_skip_2027() == set())
    logging.disable(logging.NOTSET)


def test_skip_2027_kedaluwarsa_ganti_hari():
    """v1.5.47: lewati -2027 kedaluwarsa di pergantian hari WIB —
    entri yang kedaluwarsanya sudah lewat dibuang dan simbol boleh
    dicoba lagi (scan mengevaluasinya lagi); entri yang belum
    lewat ganti hari tetap aktif."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc, _logger())
    # Kedaluwarsa = awal hari WIB ini (sudah lewat) -> dibuang.
    mon._skip_2027["TESTUSDT"] = M.wib_day_start_ms()
    check("Lewati -2027: kedaluwarsa dibuang",
          mon._active_skip_2027() == set()
          and "TESTUSDT" not in mon._skip_2027)
    # Belum kedaluwarsa (ganti hari besok) -> tetap aktif.
    mon._skip_2027["TESTUSDT"] = M.wib_day_start_ms() + 24 * 3600 * 1000
    check("Lewati -2027: belum kedaluwarsa tetap aktif",
          mon._active_skip_2027() == {"TESTUSDT"})
    # Sesudah kedaluwarsa, scan mengevaluasi lagi simbol itu.
    mon._skip_2027["TESTUSDT"] = M.wib_day_start_ms()
    calls = []
    mon._evaluate = lambda t, s: calls.append(t["symbol"]) or None
    mon.cfg["funding_avoid_minutes"] = 0
    mc.tickers = [{"symbol": "TESTUSDT", "priceChangePercent": "12.5",
                   "quoteVolume": "500000000", "lastPrice": "0.0100",
                   "highPrice": "0.0110", "lowPrice": "0.0080"}]
    orig_fetch = M.fetch_market_caps
    M.fetch_market_caps = _fetch_market_caps_mati
    try:
        got = mon.scan(0.0)
    finally:
        M.fetch_market_caps = orig_fetch
    check("Lewati -2027: sesudah kedaluwarsa scan evaluasi lagi",
          got is None and calls == ["TESTUSDT"], "calls=%s" % (calls,))
    logging.disable(logging.NOTSET)


def test_harian_tanpa_15m():
    """v1.5.16 (perintah Ayah 22 Nov 2026 20:41 WIB): gerbang 15m
    DIBUANG dari bias — setup LONG lolos walau tren 15m berlawanan
    (EMA50 < EMA200 di 15m, dulu ditolak). Kunci: seri 15m turun
    0,0160 -> 0,0110, EMA50 15m ~0,01151 < EMA200 ~0,01299."""
    import logging
    logging.disable(logging.CRITICAL)
    ticker = {"symbol": "TESTUSDT", "quoteVolume": "80000000",
              "lastPrice": "0.01445", "priceChangePercent": "5.0",
              "highPrice": "0.0150", "lowPrice": "0.0130"}

    def _turun15():
        """Pembuat klines harian dengan seri 15m turun terus (EMA50 < EMA200) untuk menguji bahwa gerbang 15m sudah dibuang dari bias."""
        k1h, _, k5m, k1m = _harian_klines_long()
        c15 = [0.0160 - i * 0.00002 for i in range(250)]
        k15 = [kline(c + 0.00002, c) for c in c15]
        k15.append(kline(c15[-1], c15[-1] - 0.00001))
        return k1h, k15, k5m, k1m
    _, k15, _, _ = _turun15()
    cl15 = [float(k[4]) for k in k15[:-1]]
    e50_15, e200_15 = M.ema(cl15, 50), M.ema(cl15, 200)
    check("Harian v1.5.16: EMA50 15m < EMA200 (dulu menolak LONG)",
          e50_15 < e200_15,
          "e50_15=%.5f e200_15=%.5f" % (e50_15, e200_15))
    mon, _ = _harian_mon(tempfile.mkdtemp(), _turun15, ticker)
    mon.cfg["harian_margin_max_pct"] = 0.5
    s = mon._evaluate(dict(ticker), "BUY")
    check("Harian v1.5.16: LONG lolos tanpa gerbang 15m",
          s is not None and s["side"] == "BUY"
          and s.get("harian") is True,
          "s=%s" % (s,))
    logging.disable(logging.NOTSET)


def test_harian_funding_directional():
    """v1.5.10 (perintah Ayah 22 Nov 2026 15:54 WIB): filter funding
    harian SEARAH — tolak hanya bila funding melawan arah posisi
    (kita yang bayar); funding yang menguntungkan posisi diterima.
    Aturan lama |funding| > 0,03% dua arah menolak 9 dari 16
    kandidat di scan 22 Nov 14:43 WIB. Ambang 0,10% sejak v1.5.49
    (perintah Ayah 30 Nov 2026 23:41 WIB) — dulu 0,03%."""
    import logging
    logging.disable(logging.CRITICAL)
    ticker = {"symbol": "TESTUSDT", "quoteVolume": "80000000",
              "lastPrice": "0.01445", "priceChangePercent": "5.0",
              "highPrice": "0.0150", "lowPrice": "0.0130"}
    # LONG + funding -0,05% (long MENERIMA) -> lolos.
    mon, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_long, ticker,
                         funding=-0.0005)
    mon.cfg["harian_margin_max_pct"] = 0.5
    check("Harian funding searah: LONG + funding -0,05%% -> lolos",
          mon._evaluate(dict(ticker), "BUY") is not None)
    # SHORT + funding +0,05% (short MENERIMA) -> lolos.
    mon2, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_short, ticker,
                          funding=0.0005)
    mon2.cfg["harian_margin_max_pct"] = 0.5
    check("Harian funding searah: SHORT + funding +0,05%% -> lolos",
          mon2._evaluate(dict(ticker), "SELL") is not None)
    # SHORT + funding -0,15% (short BAYAR) -> tolak.
    mon3, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_short, ticker,
                          funding=-0.0015)
    check("Harian funding searah: SHORT + funding -0,15%% -> tolak",
          mon3._evaluate(dict(ticker), "SELL") is None)
    # LONG + funding +0,15% (long BAYAR) -> tolak (sudah ada di
    # test_harian_evaluate; diulang di sini supaya aturan searah
    # lengkap dua arah).
    mon4, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_long, ticker,
                          funding=0.0015)
    check("Harian funding searah: LONG + funding +0,15%% -> tolak",
          mon4._evaluate(dict(ticker), "BUY") is None)
    logging.disable(logging.NOTSET)


def test_harian_funding_v1549_longgar():
    """v1.5.49 (perintah Ayah 30 Nov 2026 23:41 WIB): gerbang funding
    harian dilonggarkan 0,03% -> 0,10% (kunci harian_funding_max_abs
    0,0003 -> 0,001) — HARIAN SAJA. BUY funding +0,05% yang dulu
    ditolak kini lolos; +0,15% tetap ditolak; SELL cerminan (-0,05%
    lolos, -0,15% ditolak)."""
    import logging
    logging.disable(logging.CRITICAL)
    ticker = {"symbol": "TESTUSDT", "quoteVolume": "80000000",
              "lastPrice": "0.01445", "priceChangePercent": "5.0",
              "highPrice": "0.0150", "lowPrice": "0.0130"}
    mon0, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_long, ticker)
    check("Harian v1.5.49: default harian_funding_max_abs == 0,001",
          mon0.cfg["harian_funding_max_abs"] == 0.001)
    # BUY + funding +0,05% (long bayar, dulu tolak) -> kini lolos.
    mon, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_long, ticker,
                         funding=0.0005)
    mon.cfg["harian_margin_max_pct"] = 0.5
    check("Harian v1.5.49: BUY + funding +0,05% -> lolos",
          mon._evaluate(dict(ticker), "BUY") is not None)
    # BUY + funding +0,15% -> tetap tolak, alasan funding.
    mon2, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_long, ticker,
                          funding=0.0015)
    check("Harian v1.5.49: BUY + funding +0,15% -> tolak",
          mon2._evaluate(dict(ticker), "BUY") is None
          and any("funding" in r.get("reason", "")
                  for r in mon2._rejects))
    # SELL + funding -0,05% (short bayar, dulu tolak) -> kini lolos.
    mon3, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_short, ticker,
                          funding=-0.0005)
    mon3.cfg["harian_margin_max_pct"] = 0.5
    check("Harian v1.5.49: SELL + funding -0,05% -> lolos",
          mon3._evaluate(dict(ticker), "SELL") is not None)
    # SELL + funding -0,15% -> tetap tolak, alasan funding.
    mon4, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_short, ticker,
                          funding=-0.0015)
    check("Harian v1.5.49: SELL + funding -0,15% -> tolak",
          mon4._evaluate(dict(ticker), "SELL") is None
          and any("funding" in r.get("reason", "")
                  for r in mon4._rejects))
    logging.disable(logging.NOTSET)


def test_harian_bias_v1549_sep_03():
    """v1.5.49 (perintah Ayah 30 Nov 2026 23:41 WIB): pemisah bias
    1H harian 0,5% -> 0,3% (kunci harian_bias_min_sep_pct 0,005 ->
    0,003). Tren naik lambat pisah ~0,40% kini lolos (dulu ditolak);
    tren pisah ~0,20% tetap ditolak 'bias 1H lemah'."""
    import logging
    logging.disable(logging.CRITICAL)
    ticker = {"symbol": "TESTUSDT", "quoteVolume": "80000000",
              "lastPrice": "0.01445", "priceChangePercent": "5.0",
              "highPrice": "0.0150", "lowPrice": "0.0130"}
    mon0, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_sep04, ticker)
    check("Harian v1.5.49: default harian_bias_min_sep_pct == 0,003",
          mon0.cfg["harian_bias_min_sep_pct"] == 0.003)
    # Pisah ~0,40%: hitung dulu, pastikan di [0,3%, 0,5%).
    k1h, _, _, _ = _harian_klines_sep04()
    cl1h = [float(k[4]) for k in k1h[:-1]]
    e50_1h, e200_1h = M.ema(cl1h, 50), M.ema(cl1h, 200)
    sep = abs(e50_1h - e200_1h) / 0.01445
    check("Harian v1.5.49: fixture lambat — pisah EMA ~0,40%",
          0.003 <= sep < 0.005,
          "sep=%.2f%%" % (sep * 100))
    mon, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_sep04, ticker)
    mon.cfg["harian_margin_max_pct"] = 0.5
    s = mon._evaluate(dict(ticker), None)
    check("Harian v1.5.49: pisah 0,40% lolos — BUY",
          s is not None and s["side"] == "BUY" and s.get("harian") is True,
          "s=%s" % (s,))
    # Pisah ~0,20%: tetap di bawah ambang 0,3% -> ditolak.
    k1h2, _, _, _ = _harian_klines_sep02()
    cl1h2 = [float(k[4]) for k in k1h2[:-1]]
    e50_2, e200_2 = M.ema(cl1h2, 50), M.ema(cl1h2, 200)
    sep2 = abs(e50_2 - e200_2) / 0.01445
    check("Harian v1.5.49: fixture lebih lambat — pisah EMA ~0,20%",
          0.0015 <= sep2 < 0.003,
          "sep=%.2f%%" % (sep2 * 100))
    mon2, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_sep02, ticker)
    mon2.cfg["harian_margin_max_pct"] = 0.5
    check("Harian v1.5.49: pisah 0,20% ditolak — bias 1H lemah",
          mon2._evaluate(dict(ticker), None) is None
          and any("bias 1H lemah" in r.get("reason", "")
                  for r in mon2._rejects))
    logging.disable(logging.NOTSET)


def test_normal_funding_tetap_05():
    """v1.5.49 (perintah Ayah 30 Nov 2026 23:41 WIB): gerbang funding
    NORMAL TIDAK berubah — tetap 0,5% (funding_max_abs = 0,005).
    BUY normal funding +0,2% tetap lolos; pelonggaran harian
    (0,10%) tidak bocor ke normal."""
    import logging
    logging.disable(logging.CRITICAL)
    t = {"symbol": "TESTUSDT", "priceChangePercent": "12.5",
         "quoteVolume": "500000000", "lastPrice": "0.0100",
         "highPrice": "0.0110", "lowPrice": "0.0080"}
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc, _logger())
    check("Normal v1.5.49: funding_max_abs tetap 0,005",
          mon.cfg["funding_max_abs"] == 0.005)
    orig = mc.klines
    # v1.5.57: ekor dipantul ke atas MA7 1 jam supaya tidak kena veto tren 1 jam.
    fall_long = [0.0110 - i * 0.00008 for i in range(28)] + [0.00940, 0.00945]
    up15 = [0.0090 + i * 0.00005 for i in range(30)]
    up1 = [0.0100 + i * 0.00005 for i in range(12)]

    def klines_long(symbol, interval, limit=100):
        """Pengganti klines untuk sisi long pada uji funding normal: 1h jatuh lalu pantul, 15m dan 1m naik (salinan fixture test_funding_filter)."""
        if interval == "1h":
            return _series(fall_long)
        if interval == "15m":
            return _series(up15)
        if interval == "1m":
            return _series(up1)
        return orig(symbol, interval, limit)
    mc.klines = klines_long
    # Tanpa data funding setup long lolos (dasar, seperti short di
    # test_funding_filter).
    check("Normal v1.5.49: BUY lolos tanpa data funding",
          bool(mon._evaluate(dict(t, lastPrice="0.0105"), "BUY")))
    # Funding +0,2% (di bawah ambang normal 0,5%, di atas ambang
    # harian baru 0,10%) -> tetap lolos.
    mon._funding = {"TESTUSDT": 0.002}
    check("Normal v1.5.49: BUY + funding +0,2% -> tetap lolos",
          bool(mon._evaluate(dict(t, lastPrice="0.0105"), "BUY")))
    logging.disable(logging.NOTSET)


# ---------------------------------------------------------------------------
# v1.5.50: rincian income harian (diagnostik selisih TUTUP vs penghitung)
# ---------------------------------------------------------------------------
def _income_v1550_rows():
    """Membuat baris income tiruan 1 Des 2026 08:05 WIB untuk tes
    rincian income harian v1.5.50 (mirip data asli: RP -0,61, komisi
    -0,15, dan funding yang tidak masuk total)."""
    from datetime import datetime, timezone
    t = int(datetime(2026, 12, 1, 1, 5, tzinfo=timezone.utc).timestamp()
            * 1000)
    rp = [{"symbol": "INXUSDT", "income": "-1.27", "time": t},
          {"symbol": "HAEDALUSDT", "income": "1.26", "time": t},
          {"symbol": "POWERUSDT", "income": "-0.84", "time": t},
          {"symbol": "INITUSDT", "income": "0.66", "time": t},
          {"symbol": "BTRUSDT", "income": "-0.41", "time": t},
          {"symbol": "JSTUSDT", "income": "-0.03", "time": t},
          {"symbol": "SWARMSUSDT", "income": "0.02", "time": t}]
    com = [{"symbol": "INXUSDT", "income": "-0.0853", "time": t},
           {"symbol": "HAEDALUSDT", "income": "-0.0691", "time": t}]
    fund = [{"symbol": "HAEDALUSDT", "income": "-0.12", "time": t}]
    return rp, com, fund


def _income_v1550_mon(rows):
    """Membuat monitor tes dengan client tiruan yang mengembalikan baris
    income dari dict rows per jenis, plus penangkap log INFO."""
    import logging
    records = []

    class _Cap(logging.Handler):
        def emit(self, record):
            """Menangkap pesan log ke daftar records supaya baris rincian income bisa diperiksa isinya."""
            records.append(record.getMessage())

    lg = logging.getLogger("test-income-1550")
    lg.handlers = [_Cap()]
    lg.setLevel(logging.INFO)
    lg.propagate = False
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc, lg)
    mc.income = (lambda income_type=None, start_time=None, limit=100:
                 list(rows.get(income_type, [])))
    return mon, mc, records


def test_income_harian_v1550_rincian():
    """v1.5.50 (perintah Ayah 1 Des 2026 10:10 WIB): rincian income
    harian — total = REALIZED_PNL + COMMISSION, FUNDING_FEE tidak masuk
    total; baris log memuat jumlah tiap jenis dan 5 terbesar."""
    rp, com, fund = _income_v1550_rows()
    total, baris = M._ringkas_income_harian(rp, com, fund)
    rp_sum = -1.27 + 1.26 - 0.84 + 0.66 - 0.41 - 0.03 + 0.02
    com_sum = -0.0853 - 0.0691
    check("Income v1.5.50: total = RP + COMMISSION (funding tidak masuk)",
          abs(total - (rp_sum + com_sum)) < 1e-9, "total=%.4f" % total)
    check("Income v1.5.50: baris memuat jumlah tiap jenis",
          "REALIZED_PNL 7: -0.61" in baris
          and "COMMISSION 2: -0.15" in baris
          and "FUNDING_FEE 1: -0.12" in baris, baris)
    check("Income v1.5.50: baris memuat total dan jam WIB",
          "total -0.76" in baris and "@08:05" in baris, baris)
    mon, _, records = _income_v1550_mon({"REALIZED_PNL": rp,
                                         "COMMISSION": com,
                                         "FUNDING_FEE": fund})
    got = mon.refresh_daily_pnl()
    check("Income v1.5.50: refresh_daily_pnl memakai total yang sama",
          abs(got - total) < 1e-9
          and abs(mon.state["daily_realized_net"] - total) < 1e-9,
          "got=%.4f" % got)
    check("Income v1.5.50: satu baris rincian tercatat di log",
          len([r for r in records
               if r.startswith("Rincian income")]) == 1)


def test_income_harian_v1550_hanya_saat_berubah():
    """v1.5.50: baris rincian hanya muncul saat total berubah >= 0,01 —
    panggilan kedua dengan total sama tidak menambah baris; perubahan
    kecil (< 0,01) juga tidak; perubahan >= 0,01 menambah satu baris."""
    rp, com, fund = _income_v1550_rows()
    rows = {"REALIZED_PNL": list(rp), "COMMISSION": list(com),
            "FUNDING_FEE": list(fund)}
    mon, _, records = _income_v1550_mon(rows)

    def _n_rincian():
        """Menghitung baris rincian income yang sudah tercatat di log."""
        return len([r for r in records if r.startswith("Rincian income")])

    mon.refresh_daily_pnl()
    mon.refresh_daily_pnl()
    check("Income v1.5.50: total sama -> tidak ada baris baru",
          _n_rincian() == 1, "n=%d" % _n_rincian())
    rows["COMMISSION"] = list(com) + [{"symbol": "X", "income": "-0.005",
                                       "time": 0}]
    mon.refresh_daily_pnl()
    check("Income v1.5.50: perubahan 0,005 < 0,01 -> tidak ada baris baru",
          _n_rincian() == 1, "n=%d" % _n_rincian())
    rows["COMMISSION"] = list(com) + [{"symbol": "X", "income": "-0.05",
                                       "time": 0}]
    mon.refresh_daily_pnl()
    check("Income v1.5.50: perubahan 0,05 >= 0,01 -> baris baru muncul",
          _n_rincian() == 2, "n=%d" % _n_rincian())


def test_income_harian_v1550_lima_terbesar():
    """v1.5.50: 5 baris REALIZED_PNL terbesar magnitudenya dipilih
    benar dan berurutan — dari 7 baris, yang 2 terkecil tidak muncul."""
    from datetime import datetime, timezone
    t = int(datetime(2026, 12, 1, 1, 5, tzinfo=timezone.utc).timestamp()
            * 1000)
    rp = [{"symbol": "A", "income": "0.10", "time": t},
          {"symbol": "B", "income": "-0.50", "time": t},
          {"symbol": "C", "income": "-1.27", "time": t},
          {"symbol": "D", "income": "0.05", "time": t},
          {"symbol": "E", "income": "-0.84", "time": t},
          {"symbol": "F", "income": "2.00", "time": t},
          {"symbol": "G", "income": "0.30", "time": t}]
    _, baris = M._ringkas_income_harian(rp, [], [])
    pos = [baris.find(s) for s in ("F +2.00", "C -1.27", "E -0.84",
                                   "B -0.50", "G +0.30")]
    check("Income v1.5.50: 5 terbesar berurutan 2,00 > 1,27 > 0,84 > "
          "0,50 > 0,30",
          all(p >= 0 for p in pos) and pos == sorted(pos),
          "pos=%s" % (pos,))
    check("Income v1.5.50: 2 terkecil (0,10 dan 0,05) tidak muncul",
          "A +0.10" not in baris and "D +0.05" not in baris, baris)


def test_income_harian_v1550_gagal_endpoint():
    """v1.5.50: bila endpoint income gagal, refresh_daily_pnl tetap
    berperilaku lama — mengembalikan nilai lama tanpa exception."""
    mon, mc, _ = _income_v1550_mon({"REALIZED_PNL": [],
                                    "COMMISSION": [],
                                    "FUNDING_FEE": []})
    mon.state["daily_realized_net"] = 1.23

    def _gagal(income_type=None, start_time=None, limit=100):
        """Pengganti income yang selalu gagal — meniru endpoint mati."""
        raise RuntimeError("jaringan mati")

    mc.income = _gagal
    got = mon.refresh_daily_pnl()
    check("Income v1.5.50: endpoint gagal -> nilai lama dipakai",
          got == 1.23 and mon.state["daily_realized_net"] == 1.23,
          "got=%s" % (got,))


def _income_v1552_mon(rows):
    """Membuat monitor tes dengan client tiruan yang mencatat limit
    tiap panggilan income, untuk tes v1.5.52 (limit 1000 + baris
    rincian REALIZED_PNL)."""
    import logging
    records = []
    limits = []

    class _Cap(logging.Handler):
        def emit(self, record):
            """Menangkap pesan log ke daftar records dan limits."""
            records.append(record.getMessage())

    lg = logging.getLogger("test-income-1552")
    lg.handlers = [_Cap()]
    lg.setLevel(logging.INFO)
    lg.propagate = False
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc, lg)

    def _income(income_type=None, start_time=None, limit=100):
        """Tiruan income: mencatat limit, mengembalikan baris per jenis."""
        limits.append((income_type, limit))
        return list(rows.get(income_type, []))

    mc.income = _income
    return mon, mc, records, limits


def test_income_harian_v1552_limit_1000():
    """v1.5.52 (perintah Ayah 1 Des 2026 22:31 WIB): refresh_daily_pnl
    memakai limit 1000 per jenis — 150 baris COMMISSION (lebih dari
    batas lama 100) semuanya masuk total, bukan hanya 100 pertama."""
    from datetime import datetime, timezone
    t = int(datetime(2026, 12, 1, 1, 5, tzinfo=timezone.utc).timestamp()
            * 1000)
    rp = [{"symbol": "AUSDT", "income": "1.00", "time": t}]
    com = [{"symbol": "AUSDT", "income": "-0.01", "time": t + i * 1000}
           for i in range(150)]
    mon, _, _, limits = _income_v1552_mon({"REALIZED_PNL": rp,
                                           "COMMISSION": com,
                                           "FUNDING_FEE": []})
    got = mon.refresh_daily_pnl()
    check("Income v1.5.52: limit 1000 dipakai untuk ketiga jenis",
          len(limits) == 3
          and all(lim == 1000 for _, lim in limits), "limits=%s" % (limits,))
    check("Income v1.5.52: 150 baris komisi masuk total semua",
          abs(got - (1.00 - 1.50)) < 1e-9, "got=%.4f" % got)


def test_income_harian_v1552_rincian_baris():
    """v1.5.52: baris rincian REALIZED_PNL memuat agregat per simbol
    (jumlah baris + jumlah income) dan daftar lengkap tiap baris urut
    waktu WIB; format baris Rincian v1.5.50 tidak berubah."""
    from datetime import datetime, timezone
    t0 = int(datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc).timestamp()
             * 1000)
    rp = [{"symbol": "INXUSDT", "income": "-1.27", "time": t0},
          {"symbol": "SKYUSDT", "income": "1.06", "time": t0 + 3600000},
          {"symbol": "INXUSDT", "income": "-0.32", "time": t0 + 60000},
          {"symbol": "SKYUSDT", "income": "0.81", "time": t0 + 1800000}]
    rinci = M._rincian_baris_income_harian(rp)
    check("Income v1.5.52: agregat per simbol benar",
          "INXUSDT 2 baris -1.59" in rinci
          and "SKYUSDT 2 baris +1.87" in rinci, rinci)
    pos = [rinci.find(s) for s in ("INXUSDT -1.27 @07:00",
                                   "INXUSDT -0.32 @07:01",
                                   "SKYUSDT +0.81 @07:30",
                                   "SKYUSDT +1.06 @08:00")]
    check("Income v1.5.52: daftar lengkap urut waktu WIB",
          all(p >= 0 for p in pos) and pos == sorted(pos),
          "pos=%s" % (pos,))
    check("Income v1.5.52: kepala baris menyebut jumlah baris",
          rinci.startswith("Rincian baris REALIZED_PNL (4 baris):"), rinci)
    total, baris = M._ringkas_income_harian(rp, [], [])
    check("Income v1.5.52: format baris Rincian v1.5.50 tidak berubah",
          baris.startswith("Rincian income harian: 4 baris")
          and "REALIZED_PNL 4: +0.28" in baris
          and "terbesar: " in baris, baris)


def test_income_harian_v1552_rincian_kosong():
    """v1.5.52: tanpa baris REALIZED_PNL, helper rincian mengembalikan
    "" dan refresh_daily_pnl hanya mencatat baris Rincian biasa."""
    check("Income v1.5.52: rincian kosong -> string kosong",
          M._rincian_baris_income_harian([]) == ""
          and M._rincian_baris_income_harian(None) == "")
    mon, _, records, _ = _income_v1552_mon({"REALIZED_PNL": [],
                                            "COMMISSION": [],
                                            "FUNDING_FEE": []})
    mon.refresh_daily_pnl()
    check("Income v1.5.52: tanpa baris RP, hanya baris Rincian tercatat",
          len([r for r in records if r.startswith("Rincian income")]) == 1
          and not any(r.startswith("Rincian baris") for r in records),
          "records=%s" % (records,))


def test_income_harian_v1552_rincian_hanya_saat_berubah():
    """v1.5.52: baris rincian REALIZED_PNL ikut pemicu yang sama dengan
    baris Rincian (>= 0,01) — tidak membanjiri log tiap tick."""
    rp, com, fund = _income_v1550_rows()
    rows = {"REALIZED_PNL": list(rp), "COMMISSION": list(com),
            "FUNDING_FEE": list(fund)}
    mon, _, records, _ = _income_v1552_mon(rows)

    def _n_rinci():
        """Menghitung baris rincian REALIZED_PNL yang tercatat."""
        return len([r for r in records
                    if r.startswith("Rincian baris")])

    mon.refresh_daily_pnl()
    check("Income v1.5.52: panggilan pertama -> satu baris rincian",
          _n_rinci() == 1, "n=%d" % _n_rinci())
    mon.refresh_daily_pnl()
    check("Income v1.5.52: total sama -> tidak ada baris rincian baru",
          _n_rinci() == 1, "n=%d" % _n_rinci())
    rows["COMMISSION"] = list(com) + [{"symbol": "X", "income": "-0.05",
                                       "time": 0}]
    mon.refresh_daily_pnl()
    check("Income v1.5.52: perubahan >= 0,01 -> baris rincian baru",
          _n_rinci() == 2, "n=%d" % _n_rinci())


def test_harian_margin_rentang_5_10_persen():
    """v1.5.58 (perintah Ayah 6 Des 2026 13:34 WIB): margin harian
    jadi rentang 5-10% saldo virtual (dulu batas tetap $10/posisi,
    v1.5.11) — setup yang margin-nya di bawah 5% saldo atau di
    atas 10% saldo dilewati dengan log alasan; di dalam rentang
    lolos; tepat di batas (inklusif) lolos. Batas diuji pada rasio
    margin fixture ±0,1% karena qty dibulatkan ke bawah ke
    stepSize sehingga margin persis 5,00%/10,00% saldo tidak bisa
    dibangun secara deterministik; nilai 5%/10% sendiri diuji
    kasus (1)-(3) dengan config default + tes load_config."""
    import logging
    logging.disable(logging.CRITICAL)
    ticker = {"symbol": "TESTUSDT", "quoteVolume": "80000000",
              "lastPrice": "0.01445", "priceChangePercent": "5.0",
              "highPrice": "0.0150", "lowPrice": "0.0130"}
    # (1) Di atas maksimum: fixture LONG default (margin ~$18,26 =
    # ~24,9% saldo 73,36) > 10% saldo ($7,34) -> tolak.
    mon, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_long, ticker)
    check("Harian margin 5-10%: margin ~$18,26 > 10% saldo -> tolak",
          mon._evaluate(dict(ticker), "BUY") is None)
    check("Harian margin 5-10%: alasan menyebut 'di atas 10% saldo'",
          any("di atas 10% saldo" in r.get("reason", "")
              for r in mon._rejects),
          "rejects=%s" % (mon._rejects,))
    # (2) Di dalam rentang: risiko 0,6% -> margin ~$5,48 (~7,5%
    # saldo), tetap lolos gerbang SL rapat (risiko $0,44 >= $0,30).
    mon2, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_long, ticker)
    mon2.cfg["harian_risk_pct"] = 0.006
    saldo2 = mon2.state["virtual_balance"]
    s = mon2._evaluate(dict(ticker), "BUY")
    check("Harian margin 5-10%: margin ~$5,48 (7,5% saldo) -> lolos",
          s is not None
          and 0.05 * saldo2 <= s["margin_usdt"] <= 0.10 * saldo2,
          "s=%s" % (s,))
    # (3) Di bawah minimum: saldo 200 + risiko 0,2% -> margin
    # ~$4,98 < 5% saldo ($10,00) -> tolak. Saldo besar diperlukan
    # supaya gerbang SL rapat ($0,30) tidak menolak duluan: di
    # saldo 73,36 risiko sekecil itu membuat SL x qty < $0,30.
    mon3, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_long, ticker)
    mon3.state["virtual_balance"] = 200.0
    mon3.cfg["harian_risk_pct"] = 0.002
    check("Harian margin 5-10%: margin ~$4,98 < 5% saldo $10 -> tolak",
          mon3._evaluate(dict(ticker), "BUY") is None)
    check("Harian margin 5-10%: alasan menyebut 'di bawah 5% saldo'",
          any("di bawah 5% saldo" in r.get("reason", "")
              for r in mon3._rejects),
          "rejects=%s" % (mon3._rejects,))
    # (4) Batas tepat (inklusif): ukur margin fixture dengan rentang
    # dilonggarkan, lalu pasang batas tepat di rasio itu — lolos;
    # geser batas 0,1% ke luar — ditolak.
    mon4, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_long, ticker)
    mon4.cfg["harian_margin_min_pct"] = 0.0
    mon4.cfg["harian_margin_max_pct"] = 1.0
    s4 = mon4._evaluate(dict(ticker), "BUY")
    check("Harian margin 5-10%: probe margin fixture",
          s4 is not None, "s4=%s" % (s4,))
    if s4:
        rasio = s4["margin_usdt"] / mon4.state["virtual_balance"]
        mon5, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_long,
                              ticker)
        mon5.cfg["harian_margin_min_pct"] = rasio * 0.999
        mon5.cfg["harian_margin_max_pct"] = rasio * 1.001
        check("Harian margin 5-10%: margin tepat di batas -> lolos",
              mon5._evaluate(dict(ticker), "BUY") is not None)
        mon6, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_long,
                              ticker)
        mon6.cfg["harian_margin_min_pct"] = rasio * 1.001
        check("Harian margin 5-10%: min 0,1% di atas margin -> tolak",
              mon6._evaluate(dict(ticker), "BUY") is None)
        mon7, _ = _harian_mon(tempfile.mkdtemp(), _harian_klines_long,
                              ticker)
        mon7.cfg["harian_margin_max_pct"] = rasio * 0.999
        check("Harian margin 5-10%: maks 0,1% di bawah margin -> tolak",
              mon7._evaluate(dict(ticker), "BUY") is None)
    logging.disable(logging.NOTSET)


def test_harian_limit_entry():
    """v1.5.7: entry LIMIT (maker) + Isolated + pending; fill -> TP2/SL
    algo + TP1 limit; limit kedaluwarsa 10 mnt dibatalkan."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_harian_cfg(tempfile.mkdtemp()), mc, _logger())
    mon.filters["TESTUSDT"] = {"tickSize": 0.0001, "stepSize": 1,
                               "minQty": 1, "minNotional": 5}
    setup = {"symbol": "TESTUSDT", "side": "BUY", "entry": 0.0100,
             "tp": 0.0102, "sl": 0.0099, "qty": 5000.0, "score": 80,
             "alasan": "tes", "harian": True, "tp1_price": 0.0101,
             "tp2_price": 0.0102, "tp1_qty": 2000.0, "risk_usdt": 1.0,
             "margin_usdt": 10.0, "sl_dist": 0.0001}
    check("Harian entry: open_position LIMIT berhasil",
          mon.open_position(dict(setup)) is True)
    check("Harian entry: margin di-set Isolated",
          ("TESTUSDT", "ISOLATED") in mc.margin_calls)
    pend = mon.state.get("pending_entries", {}).get("TESTUSDT")
    check("Harian entry: pending tercatat, belum ada posisi",
          pend is not None and "TESTUSDT" not in mon.state["positions"]
          and pend["order_id"] is not None)
    lim = [o for o in mc._orders if o.get("type") == "LIMIT"]
    check("Harian entry: 1 limit order NEW di openOrders",
          len(lim) == 1 and lim[0].get("status") == "NEW"
          and lim[0].get("reduceOnly") is None)
    # Limit masih menunggu (umur 1 mnt) -> tetap pending.
    mon._check_pending_entries()
    check("Harian entry: umur 1 mnt -> tetap pending",
          "TESTUSDT" in mon.state.get("pending_entries", {}))
    # Simulasi fill: posisi muncul, order limit hilang.
    mc.positions = [{"symbol": "TESTUSDT", "positionAmt": "5000",
                     "entryPrice": "0.0100", "markPrice": "0.0100",
                     "unRealizedProfit": "0.00", "leverage": "20"}]
    mc._orders = []
    mon._check_pending_entries()
    st = mon.state["positions"].get("TESTUSDT")
    check("Harian fill: pending hilang, posisi berflag harian",
          "TESTUSDT" not in mon.state.get("pending_entries", {})
          and st is not None and st.get("harian") is True)
    check("Harian fill: TP1 40%% qty, TP2 = tp, SL tercatat",
          st is not None and st.get("tp1_qty") == 2000.0
          and st.get("tp_price") == 0.0102 and st.get("sl_price") == 0.0099
          and st.get("risk_usdt") == 1.0)
    check("Harian fill: TP2+SL algo terpasang",
          len([o for o in mc._algo_orders
               if o.get("algoStatus") == "NEW"]) == 2)
    tp1 = [o for o in mc._orders if o.get("type") == "LIMIT"
           and o.get("reduceOnly") == "true"]
    check("Harian fill: TP1 limit reduce-only 2000 @0.0101",
          len(tp1) == 1 and tp1[0].get("quantity") == "2000"
          and isinstance(tp1[0].get("quantity"), str)
          and abs(float(tp1[0].get("price")) - 0.0101) < 1e-9)
    check("Harian fill: trade harian hari ini = 1",
          mon.state.get("harian_trades_today") == 1)
    # Limit kedua: kedaluwarsa 11 mnt -> dibatalkan.
    mon.state["pending_entries"]["TESTUSDT"] = {
        "side": "BUY", "qty": 5000.0, "price": 0.0100,
        "order_id": 999001, "placed_ms": M.ts_ms() - 11 * 60000,
        "tp1_price": 0.0101, "tp2_price": 0.0102, "tp1_qty": 2000.0,
        "sl_price": 0.0099, "risk_usdt": 1.0, "margin_usdt": 10.0,
        "sl_dist": 0.0001}
    mc.positions = []
    mon._check_pending_entries()
    check("Harian entry: limit 11 mnt tidak terisi -> dibatalkan",
          "TESTUSDT" not in mon.state.get("pending_entries", {})
          and ("TESTUSDT", 999001) in mc.cancel_calls)
    logging.disable(logging.NOTSET)


def _harian_mon_pos(tmp, age_min, pnl, qty=5000.0, qty_open=5000.0,
                    entry=0.0100, side="BUY", mark=0.0099):
    """Monitor + posisi harian untuk uji exit. TP/SL algo sudah aktif."""
    import datetime as _dt
    mc = MockClient()
    mon = M.Monitor(_harian_cfg(tmp), mc, _logger())
    mon.filters["TESTUSDT"] = {"tickSize": 0.0001, "stepSize": 1,
                               "minQty": 1, "minNotional": 5}
    st = {"entry_time": (_dt.datetime.now(M.WIB)
                        - _dt.timedelta(minutes=age_min)).isoformat(),
          "peak": 0.0, "breakeven_done": False,
          "tp_price": entry + 0.0002, "sl_price": entry - 0.0001,
          "tp1_price": entry + 0.0001, "tp1_qty": qty_open * 0.4,
          "tp2_price": entry + 0.0002, "risk_usdt": 1.0,
          "margin_usdt": 10.0, "qty_open": qty_open, "harian": True,
          "scalp": False,
          "entry_price": entry, "qty": qty_open, "side": side}
    mon.state["positions"]["TESTUSDT"] = dict(st)
    amt = qty if side == "BUY" else -qty
    mc.positions = [{"symbol": "TESTUSDT", "positionAmt": "%.0f" % amt,
                     "entryPrice": "%.4f" % entry,
                     "markPrice": "%.4f" % mark,
                     "unRealizedProfit": "%.2f" % pnl, "leverage": "20"}]
    mc.place_tp_sl("TESTUSDT", side, entry + 0.0002, entry - 0.0001)
    pos = {"symbol": "TESTUSDT", "side": side, "entry": entry,
           "qty": qty, "pnl": pnl, "mark": mark}
    return mon, mc, pos


def test_harian_exits():
    """v1.5.7: BEP sesudah TP1, manual close SOP (VWAP/wick), safety
    net 1,2x risiko, tutup akhir hari, dan TIDAK ada TP fleksibel
    generik untuk posisi harian."""
    import logging
    logging.disable(logging.CRITICAL)
    # BEP: qty tinggal 60% (TP1 40% kena) -> SL ke entry +0,1%.
    mon, mc, pos = _harian_mon_pos(tempfile.mkdtemp(), 10, 0.60,
                                   qty=300.0, qty_open=500.0, entry=0.1000,
                                   mark=0.1005)
    got = mon.manage_position(dict(pos))
    be = [o for o in mc._algo_orders if o.get("orderType") == "STOP_MARKET"
          and o.get("algoStatus") == "NEW"]
    check("Harian BEP: TP1 kena -> SL digeser ke entry +0,1%% (0.1001)",
          got is False and any(
              abs(float(o["triggerPrice"]) - 0.1001) < 1e-9 for o in be)
          and mon.state["positions"]["TESTUSDT"].get("breakeven_done")
          is True,
          "be=%s" % [o.get("triggerPrice") for o in be])
    # VWAP: candle 5m tutup di bawah VWAP -> tutup HANYA bila harga
    # pernah di atas VWAP sejak entry (v1.5.17, perintah Ayah 22 Nov
    # 2026 22:35 WIB — kasus KERNEL: masuk di bawah VWAP, candle
    # pertama langsung menutup posisi -0,81 dalam 4 menit).
    mon, mc, pos = _harian_mon_pos(tempfile.mkdtemp(), 10, 0.10)
    mc.klines = lambda s, iv, limit=100: (
        [kline(0.0105, 0.0105) for _ in range(60)] if iv == "5m" else
        ([kline(0.0100, 0.0100) for _ in range(30)] if iv == "1h" else
         MockClient.klines(mc, s, iv, limit)))
    check("Harian VWAP v1.5.17: 5m di atas VWAP -> tahan + tandai",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0
          and mon.state["positions"]["TESTUSDT"].get("vwap_ok") is True)
    mc.klines = lambda s, iv, limit=100: (
        [kline(0.0090, 0.0090) for _ in range(60)] if iv == "5m" else
        ([kline(0.0100, 0.0100) for _ in range(30)] if iv == "1h" else
         MockClient.klines(mc, s, iv, limit)))
    check("Harian VWAP v1.5.17: pernah di atas lalu tutup di bawah "
          "-> tutup",
          mon.manage_position(dict(pos)) is True
          and len(mc.close_calls) == 1)
    # KERNEL: masuk di bawah VWAP (entry 0,0099 < VWAP 0,0100),
    # candle pertama di bawah VWAP -> DITAHAN.
    mon, mc, pos = _harian_mon_pos(tempfile.mkdtemp(), 10, 0.10,
                                   entry=0.0099, mark=0.0099)
    mc.klines = lambda s, iv, limit=100: (
        [kline(0.0090, 0.0090) for _ in range(60)] if iv == "5m" else
        ([kline(0.0100, 0.0100) for _ in range(30)] if iv == "1h" else
         MockClient.klines(mc, s, iv, limit)))
    check("Harian VWAP v1.5.17: masuk di bawah VWAP, belum pernah "
          "di atas -> DITAHAN (kasus KERNEL)",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    # Entry di atas VWAP lalu candle tutup di bawah -> tutup (tanda
    # dari harga entry, tanpa menunggu candle di atas).
    mon, mc, pos = _harian_mon_pos(tempfile.mkdtemp(), 10, 0.10,
                                   entry=0.0105, mark=0.0105)
    mc.klines = lambda s, iv, limit=100: (
        [kline(0.0090, 0.0090) for _ in range(60)] if iv == "5m" else
        ([kline(0.0100, 0.0100) for _ in range(30)] if iv == "1h" else
         MockClient.klines(mc, s, iv, limit)))
    check("Harian VWAP v1.5.17: entry di atas VWAP lalu tutup di "
          "bawah -> tutup",
          mon.manage_position(dict(pos)) is True
          and len(mc.close_calls) == 1)
    # Wick: candle 1m merah sumbu atas panjang + vol 4x -> tutup.
    mon, mc, pos = _harian_mon_pos(tempfile.mkdtemp(), 10, 0.10)
    k1m = [kline(0.0100, 0.0100) for _ in range(10)]
    k1m.append([0, "0.0100", "0.0110", "0.0095", "0.0096",
                "4000", 0, "40000000", 0, "0", "0", "0"])
    k1m.append(kline(0.0096, 0.0096))
    mc.klines = lambda s, iv, limit=100: (
        list(k1m) if iv == "1m" else MockClient.klines(mc, s, iv, limit))
    check("Harian wick: rejection vol 4x -> tutup",
          mon.manage_position(dict(pos)) is True
          and len(mc.close_calls) == 1)
    # Safety net harian: -1,30 (1,2x risiko $1,00) -> tutup; -1,00 -> tahan.
    mon, mc, pos = _harian_mon_pos(tempfile.mkdtemp(), 10, -1.30)
    check("Harian safety net: -1,30 > 1,2x risiko -> tutup",
          mon.manage_position(dict(pos)) is True
          and len(mc.close_calls) == 1)
    mon, mc, pos = _harian_mon_pos(tempfile.mkdtemp(), 10, -0.40)
    check("Harian safety net: -0,40 di atas potong -0,5x risiko dan "
          "di bawah 1,2x risiko -> ditahan (v1.5.51: dulu -1,00 yang "
          "ditahan, kini -1,00 kepotong setengah risiko)",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    # Tutup akhir hari: entry kemarin (UTC) -> tutup.
    mon, mc, pos = _harian_mon_pos(tempfile.mkdtemp(), 60 * 26, 0.10)
    check("Harian akhir hari: ganti hari UTC -> tutup",
          mon.manage_position(dict(pos)) is True
          and len(mc.close_calls) == 1)
    # TIDAK ada TP fleksibel generik: profit +0,60 + candle merah -> tahan.
    mon, mc, pos = _harian_mon_pos(tempfile.mkdtemp(), 10, 0.60)
    check("Harian: profit +0,60 & reversal 1m -> DITAHAN (bukan TP "
          "fleksibel $0,50)",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    logging.disable(logging.NOTSET)


def test_harian_limits():
    """v1.5.18: cap harian DIHAPUS + circuit breaker 2 SL beruntun +
    reset ganti hari."""
    import logging
    import datetime as _dt
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_harian_cfg(tempfile.mkdtemp()), mc, _logger())
    mon.cfg["funding_avoid_minutes"] = 0
    # Cap dihapus: 10 trade hari ini pun scan tetap jalan sampai
    # ticker (ticker kosong -> scan None karena tidak ada kandidat,
    # bukan karena cap). Bukti gate dilewati: ticker_24h dipanggil.
    calls = []
    orig_ticker = mc.ticker_24h

    def counting_ticker(symbol=None):
        """Pembungkus ticker_24h yang menghitung berapa kali ticker dipanggil, untuk membuktikan scan tetap jalan sesudah cap harian dihapus."""
        calls.append(1)
        return orig_ticker(symbol)

    mc.ticker_24h = counting_ticker
    mon.state["harian_trades_today"] = 10
    mon.state["harian_consec_sl"] = 0
    check("Harian v1.5.18: cap dihapus — 10 trade hari ini, scan tetap jalan",
          mon.scan(0.0) is None and len(calls) >= 1)
    mon.state["harian_trades_today"] = 0
    mon.state["harian_consec_sl"] = 2
    check("Harian breaker: 2 SL beruntun -> scan None",
          mon.scan(0.0) is None)
    mon.state["harian_day"] = (
        _dt.datetime.now(M.WIB) - _dt.timedelta(days=1)
    ).strftime("%Y-%m-%d")
    mon.state["harian_trades_today"] = 5
    mon.state["harian_consec_sl"] = 2
    mon._reset_harian_day()
    check("Harian reset: ganti hari WIB -> penghitung nol",
          mon.state.get("harian_trades_today") == 0
          and mon.state.get("harian_consec_sl") == 0)
    logging.disable(logging.NOTSET)


def test_harian_lock_green():
    """v1.5.19 (perintah Ayah 23 Nov 2026 — tetap mode harian + kunci
    hijau): PnL >= +$5,00 stop buka baru. v1.5.22 (perintah Ayah 23 Nov
    2026 23:07 WIB): hijau (PnL > 0 di bawah +$5,00) skor minimal 75
    untuk semua zona hijau — menggantikan 80 (hijau 0-0,10) dan 90
    (hijau tipis 0,10-5,00). v1.5.26 (perintah Ayah 24 Nov 2026
    17:24 WIB, opsi a usulan BR): MINUS (PnL < 0) skor minimal 75
    juga. v1.5.59 (perintah Ayah 8 Des 2026 22:00 WIB — skor minimal
    mode NORMAL 70 -> 75): PnL tepat 0 ikut 75 karena cabang else
    di scan() dipakai bersama mode normal."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_harian_cfg(tempfile.mkdtemp()), mc, _logger())
    mon.cfg["funding_avoid_minutes"] = 0
    mon.state["harian_consec_sl"] = 0
    # Kunci: PnL +5,60 (dan tepat +5,00) -> scan tidak sampai ticker.
    calls = []
    orig_ticker = mc.ticker_24h

    def counting_ticker(symbol=None):
        """Pembungkus ticker_24h yang menghitung pemanggilan ticker, untuk membuktikan scan terkunci (tidak memanggil ticker) saat PnL hijau mencapai ambang."""
        calls.append(1)
        return orig_ticker(symbol)

    mc.ticker_24h = counting_ticker
    check("Kunci hijau: PnL +5,60 -> scan None, ticker tidak dipanggil",
          mon.scan(5.60) is None and len(calls) == 0)
    check("Kunci hijau: PnL tepat +5,00 -> terkunci juga",
          mon.scan(5.00) is None and len(calls) == 0)
    # Hijau v1.5.22: stub _evaluate skor 85 — lolos di PnL +0,05,
    # +0,30, +4,00 (ambang 75 di semua zona hijau).
    mc.tickers = [{"symbol": "TESTUSDT", "quoteVolume": "80000000",
                   "lastPrice": "0.01445", "priceChangePercent": "5.0",
                   "highPrice": "0.0150", "lowPrice": "0.0130"}]

    def _eval85(t, side):
        """Stub _evaluate yang selalu mengembalikan setup berskor 85, untuk menguji ambang skor di hari hijau."""
        return {"symbol": "TESTUSDT", "side": side, "entry": 0.01445,
                "tp": 0.0146, "sl": 0.0143, "qty": 1000, "score": 85,
                "alasan": "stub skor 85"}

    mon._evaluate = _eval85
    check("Hijau v1.5.22: skor 85 lolos di PnL +0,05 (ambang 75)",
          mon.scan(0.05) is not None)
    check("Hijau v1.5.22: skor 85 lolos di PnL +0,30 (ambang 75)",
          mon.scan(0.30) is not None)
    check("Hijau v1.5.22: skor 85 lolos di PnL +4,00 (ambang 75)",
          mon.scan(4.00) is not None)

    def _eval70(t, side):
        """Stub _evaluate yang selalu mengembalikan setup berskor 70, untuk menguji penolakan di ambang skor 75."""
        d = _eval85(t, side)
        d["score"] = 70
        return d

    mon._evaluate = _eval70
    check("Hijau v1.5.22: skor 70 ditolak di PnL +0,30 (ambang 75)",
          mon.scan(0.30) is None)
    # Minus v1.5.26: skor 70 ditolak di PnL -1,00 (ambang baru 75).
    # v1.5.59: skor 70 JUGA ditolak di PnL tepat 0,00 (ambang 75 —
    # cabang else dipakai bersama mode normal).
    check("Minus v1.5.26: skor 70 ditolak di PnL -1,00 (ambang 75)",
          mon.scan(-1.00) is None)
    check("Nol v1.5.59: skor 70 ditolak di PnL 0,00 (ambang 75)",
          mon.scan(0.00) is None)

    def _eval75(t, side):
        """Stub _evaluate yang selalu mengembalikan setup berskor 75, untuk menguji kelolosan tepat di ambang skor 75."""
        d = _eval85(t, side)
        d["score"] = 75
        return d

    mon._evaluate = _eval75
    check("Hijau v1.5.22: skor 75 lolos di PnL +0,30 (ambang 75)",
          mon.scan(0.30) is not None)
    check("Minus v1.5.26: skor 75 lolos di PnL -1,00 (ambang 75)",
          mon.scan(-1.00) is not None)
    check("Nol v1.5.59: skor 75 lolos di PnL 0,00 (ambang 75)",
          mon.scan(0.00) is not None)
    # Flag mati: kunci tidak berlaku, scan jalan walau PnL +0,60.
    # (Stub dikembalikan ke skor 85: ambang tanpa kunci di hari hijau
    # adalah 80, jadi skor 75 tidak lolos — bukan karena kunci.)
    mon._evaluate = _eval85
    mon.cfg["harian_lock_green"] = False
    check("Kunci hijau mati: PnL +5,60 -> scan jalan (ticker dipanggil)",
          mon.scan(5.60) is not None and len(calls) >= 1)
    logging.disable(logging.NOTSET)


def test_harian_eval_net():
    """v1.5.7: evaluasi harian 5 trade + hitung SL beruntun di
    reconcile. v1.5.24 (perintah Ayah 24 Nov 2026 07:59 WIB):
    evaluasi hanya laporan NETRAL — net vs target +$0,50, tanpa
    verdict lanjut/kembali; mode tidak pernah berpindah sendiri."""
    import logging
    logging.disable(logging.NOTSET)
    mc = MockClient()
    mon = M.Monitor(_harian_cfg(tempfile.mkdtemp()), mc, _logger())
    check("Eval v1.5.24: _harian_verdict sudah tidak ada",
          not hasattr(mon, "_harian_verdict"))
    # End-to-end dengan log ditangkap: 5 tutup net +0,10 -> +0,50.
    _records = []

    class _Cap(logging.Handler):
        def emit(self, record):
            """Menangkap pesan log ke daftar _records supaya baris evaluasi harian bisa diperiksa isinya."""
            _records.append(record.getMessage())

    lg = logging.getLogger("test-eval-1524-harian")
    lg.handlers = [_Cap()]
    lg.setLevel(logging.INFO)
    lg.propagate = False
    mc2 = MockClient()
    mon2 = M.Monitor(_harian_cfg(tempfile.mkdtemp()), mc2, lg)
    now = M.ts_ms()
    st = {"entry_time": "2026-11-22T06:00:00+07:00", "peak": 0.0,
          "breakeven_done": False, "entry_price": 0.0100, "qty": 1000.0,
          "side": "BUY", "scalp": False, "harian": True,
          "tp_price": 0.0102, "sl_price": 0.0098}
    for i in range(1, 6):
        mon2.state["positions"]["TESTUSDT"] = dict(st)
        mc2.user_trades = (lambda symbol, start_time=None, limit=50,
                           oid=i: [
            {"orderId": oid, "time": now + oid, "price": "0.0102",
             "realizedPnl": "0.15", "commission": "0.05", "buyer": True}])
        mon2.reconcile_closed(set())
    ev = mon2.state.get("harian_eval", {})
    check("Eval harian: 5 tutup net +0,10 -> net total +0,50",
          abs(ev.get("net", 0) - 0.50) < 1e-9 and ev.get("wins") == 5)
    _selesai = [r for r in _records if "Evaluasi harian SELESAI" in r]
    check("Eval harian: baris SELESAI netral (tanpa KEMBALI/LANJUT)",
          len(_selesai) == 1 and "KEMBALI" not in _selesai[0]
          and "LANJUT mode" not in _selesai[0]
          and "Mode tetap harian" in _selesai[0]
          and "target +$0.50" in _selesai[0]
          and "rata-rata menang" in _selesai[0])
    check("Eval harian: mode tetap harian sesudah evaluasi",
          mon2.cfg["harian_mode"] is True)
    # SL beruntun: 2 tutup di harga SL -> counter 2; menang -> reset.
    mc3 = MockClient()
    mon3 = M.Monitor(_harian_cfg(tempfile.mkdtemp()), mc3, _logger())
    for i in (1, 2):
        mon3.state["positions"]["TESTUSDT"] = dict(st)
        mc3.user_trades = (lambda symbol, start_time=None, limit=50,
                           oid=i: [
            {"orderId": oid, "time": now + oid, "price": "0.0098",
             "realizedPnl": "-1.00", "commission": "0.05",
             "buyer": True}])
        mon3.reconcile_closed(set())
    check("Harian breaker: 2 tutup di harga SL -> counter 2",
          mon3.state.get("harian_consec_sl") == 2)
    mon3.state["positions"]["TESTUSDT"] = dict(st)
    mc3.user_trades = (lambda symbol, start_time=None, limit=50: [
        {"orderId": 99, "time": now + 99, "price": "0.0102",
         "realizedPnl": "0.15", "commission": "0.05", "buyer": True}])
    mon3.reconcile_closed(set())
    check("Harian breaker: menang -> counter reset 0",
          mon3.state.get("harian_consec_sl") == 0)
    logging.disable(logging.NOTSET)


def test_harian_reentry_cooldown_4h():
    """v1.5.9 (perintah Ayah 22 Nov 2026 12:53 WIB): jeda re-entry
    sesudah tutup rugi di mode harian = 4 jam (bukan 7 jam). Mode lain
    tetap 7 jam."""
    import logging
    logging.disable(logging.CRITICAL)
    # Harian: rugi 5 jam lalu -> jeda sudah habis (4 jam).
    mon = M.Monitor(_harian_cfg(tempfile.mkdtemp()), MockClient(),
                    _logger())
    check("harian: _reentry_hours() == 4", mon._reentry_hours() == 4)
    mon.state["loss_cooldown"]["TESTUSDT"] = M.ts_ms() - 5 * 3600 * 1000
    check("harian: rugi 5 jam lalu -> TIDAK dalam jeda (4 jam)",
          not mon._in_loss_cooldown("TESTUSDT"))
    # Harian: rugi 3 jam lalu -> masih dalam jeda.
    mon.state["loss_cooldown"]["TESTUSDT"] = M.ts_ms() - 3 * 3600 * 1000
    check("harian: rugi 3 jam lalu -> masih dalam jeda",
          mon._in_loss_cooldown("TESTUSDT"))
    # Mode normal: rugi 5 jam lalu -> MASIH dalam jeda (7 jam).
    mon2 = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), MockClient(),
                     _logger())
    check("normal: _reentry_hours() == 7", mon2._reentry_hours() == 7)
    mon2.state["loss_cooldown"]["TESTUSDT"] = M.ts_ms() - 5 * 3600 * 1000
    check("normal: rugi 5 jam lalu -> masih dalam jeda (7 jam)",
          mon2._in_loss_cooldown("TESTUSDT"))
    logging.disable(logging.NOTSET)


def test_load_config_harian_types():
    """v1.5.8 (regresi insiden 22 Nov 2026 11:33 WIB): kunci config
    harian TIDAK dinormalisasi tipenya di load_config, jadi di produksi
    (Railway, nilai dari DEFAULTS/env = string) scan() crash tiap tick
    dengan TypeError (0 >= "5"). Uji ini memuat config.ini yang
    semua nilainya string — seperti file asli — lalu memastikan tipe
    hasil load_config benar DAN scan() berjalan tanpa TypeError."""
    import logging
    import configparser
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    ini_path = os.path.join(tmp, "config.ini")
    cp = configparser.ConfigParser()
    cp["binance"] = {"api_key": "K", "api_secret": "S",
                     "base_url": "https://demo-fapi.binance.com",
                     "recv_window": "5000"}
    mon_sec = {}
    for k, v in M.DEFAULTS.items():
        if k in ("base_url", "recv_window", "log_dir", "state_file",
                 "sim_log"):
            continue
        mon_sec[k] = str(v)
    cp["monitor"] = mon_sec
    cp["paths"] = {"log_dir": "logs", "state_file": "state.json",
                   "sim_log": "sim-50-usdt.md"}
    with open(ini_path, "w", encoding="utf-8") as f:
        cp.write(f)
    cfg = M.load_config(ini_path)
    check("load_config: harian_mode bool True",
          isinstance(cfg["harian_mode"], bool) and cfg["harian_mode"] is True)
    check("load_config: harian_min_volume_24h_usdt float",
          isinstance(cfg["harian_min_volume_24h_usdt"], float))
    check("load_config v1.5.18: harian_max_trades_per_day DIHAPUS",
          "harian_max_trades_per_day" not in cfg)
    check("load_config v1.5.23: kunci take5/long_hold DIHAPUS",
          "take5_mode" not in cfg and "take5_hold_max_minutes" not in cfg
          and "take5_eval_min_net_usdt" not in cfg
          and "take5_min_move_pct" not in cfg
          and "long_hold_mode" not in cfg
          and "long_hold_tp_min_usdt" not in cfg
          and "long_hold_hold_max_minutes" not in cfg
          and "long_hold_eval_min_net_usdt" not in cfg)
    check("load_config: harian_lock_green bool True",
          isinstance(cfg["harian_lock_green"], bool)
          and cfg["harian_lock_green"] is True)
    check("load_config: harian_lock_green_threshold_usdt float == 5.00",
          isinstance(cfg["harian_lock_green_threshold_usdt"], float)
          and cfg["harian_lock_green_threshold_usdt"] == 5.00)
    check("load_config: harian_green_score_min int == 75",
          isinstance(cfg["harian_green_score_min"], int)
          and cfg["harian_green_score_min"] == 75)
    check("load_config: harian_negative_score_min int == 75",
          isinstance(cfg["harian_negative_score_min"], int)
          and cfg["harian_negative_score_min"] == 75)
    check("load_config v1.5.48: kunci TP1 dolar-tetap DIHAPUS "
          "(harian_tp1_profit_usdt, normal_tp1_profit_usdt), "
          "harian_tp1_rr tetap DIHAPUS",
          "harian_tp1_profit_usdt" not in cfg
          and "normal_tp1_profit_usdt" not in cfg
          and "harian_tp1_rr" not in cfg)
    check("load_config v1.5.44: harian_universe_top_n int == 50, "
          "normal_universe_top_n int == 50, kunci lama DIHAPUS",
          isinstance(cfg["harian_universe_top_n"], int)
          and cfg["harian_universe_top_n"] == 50
          and isinstance(cfg["normal_universe_top_n"], int)
          and cfg["normal_universe_top_n"] == 50
          and "harian_universe_per_side" not in cfg
          and "normal_universe_per_side" not in cfg)
    check("load_config: harian_circuit_breaker_losses int",
          isinstance(cfg["harian_circuit_breaker_losses"], int))
    check("load_config: harian_limit_entry_timeout_minutes int",
          isinstance(cfg["harian_limit_entry_timeout_minutes"], int))
    check("load_config: harian_eval_min_net_usdt float",
          isinstance(cfg["harian_eval_min_net_usdt"], float))
    check("load_config: harian_reentry_cooldown_hours int == 4",
          isinstance(cfg["harian_reentry_cooldown_hours"], int)
          and cfg["harian_reentry_cooldown_hours"] == 4)
    check("load_config v1.5.58: harian_margin_min_pct float == 0.05, "
          "harian_margin_max_pct float == 0.10",
          isinstance(cfg["harian_margin_min_pct"], float)
          and cfg["harian_margin_min_pct"] == 0.05
          and isinstance(cfg["harian_margin_max_pct"], float)
          and cfg["harian_margin_max_pct"] == 0.10)
    check("load_config: harian_risk_pct / sl_atr_mult float",
          isinstance(cfg["harian_risk_pct"], float)
          and isinstance(cfg["harian_sl_atr_mult"], float))
    # Monitor dari config hasil load_config: scan() tidak boleh
    # melempar TypeError (jalur yang crash di produksi v1.5.7).
    cfg["state_file"] = os.path.join(tmp, "state.json")
    cfg["sim_log"] = os.path.join(tmp, "sim-50-usdt.md")
    cfg["log_dir"] = os.path.join(tmp, "logs")
    mc = MockClient()
    mon = M.Monitor(cfg, mc, _logger())
    try:
        got = mon.scan(0.0)
        check("load_config: scan() dengan cfg string-asal -> tanpa "
              "TypeError, kembalikan None (tidak ada ticker)",
              got is None)
    except TypeError as e:
        check("load_config: scan() dengan cfg string-asal -> tanpa "
              "TypeError, kembalikan None (tidak ada ticker)",
              False, "TypeError: %s" % e)
    logging.disable(logging.NOTSET)


# ---------------------------------------------------------------------------
# Diagnostik env key (v1.5.28)
# ---------------------------------------------------------------------------
def test_env_key_diag():
    """v1.5.28: env_key_diag() hanya melaporkan ada/tidak + panjang key —
    nilai key/secret TIDAK PERNAH bocor ke hasil. Dipakai main() untuk
    mencetak baris DIAG ke stderr sebelum cek key kosong (kasus
    demo-monitor-normal 25 Nov 2026: "API_KEY kosong" padahal Variables
    tampil terisi)."""
    tmp = tempfile.mkdtemp()
    ini_tidak_ada = os.path.join(tmp, "config-tidak-ada.ini")
    ini_ada = os.path.join(tmp, "config.ini")
    with open(ini_ada, "w", encoding="utf-8") as f:
        f.write("[binance]\napi_key = K\n")
    saved = {k: os.environ.get(k) for k in
             ("BINANCE_API_KEY", "BINANCE_API_SECRET",
              "MONITOR_HARIAN_MODE")}
    try:
        # Env terisi: hadir True + panjang benar, tanpa nilai key.
        os.environ["BINANCE_API_KEY"] = "K" * 64
        os.environ["BINANCE_API_SECRET"] = "S" * 64
        os.environ["MONITOR_HARIAN_MODE"] = "false"
        d = M.env_key_diag(ini_ada)
        check("env_key_diag: key terisi -> hadir True + panjang 64",
              d["api_key_in_env"] is True and d["api_key_len"] == 64)
        check("env_key_diag: secret terisi -> hadir True + panjang 64",
              d["api_secret_in_env"] is True and d["api_secret_len"] == 64)
        check("env_key_diag: config.ini ada -> True",
              d["config_ini_exists"] is True)
        check("env_key_diag: MONITOR_HARIAN_MODE env dibaca mentah",
              d["harian_mode_env"] == "false")
        # Env kosong: hadir False + panjang 0.
        os.environ["BINANCE_API_KEY"] = ""
        os.environ["BINANCE_API_SECRET"] = ""
        d = M.env_key_diag(ini_ada)
        check("env_key_diag: key kosong -> hadir False + panjang 0",
              d["api_key_in_env"] is False and d["api_key_len"] == 0)
        check("env_key_diag: secret kosong -> hadir False + panjang 0",
              d["api_secret_in_env"] is False
              and d["api_secret_len"] == 0)
        # Env tidak ada sama sekali + config.ini tidak ada.
        for k in ("BINANCE_API_KEY", "BINANCE_API_SECRET",
                  "MONITOR_HARIAN_MODE"):
            os.environ.pop(k, None)
        d = M.env_key_diag(ini_tidak_ada)
        check("env_key_diag: key tidak ada -> hadir False + panjang 0",
              d["api_key_in_env"] is False and d["api_key_len"] == 0)
        check("env_key_diag: config.ini tidak ada -> False",
              d["config_ini_exists"] is False)
        check("env_key_diag: MONITOR_HARIAN_MODE tidak ada -> ''",
              d["harian_mode_env"] == "")
        # TIDAK ADA nilai key yang bocor ke hasil (hanya bool/int/str
        # mode — tidak ada string 64 karakter berisi key di mana pun).
        os.environ["BINANCE_API_KEY"] = "K" * 64
        os.environ["BINANCE_API_SECRET"] = "S" * 64
        d = M.env_key_diag(ini_ada)
        bocor = any(isinstance(v, str) and ("K" * 8 in v or "S" * 8 in v)
                    for v in d.values())
        check("env_key_diag: tidak ada nilai key yang bocor ke hasil",
              not bocor)
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# ---------------------------------------------------------------------------
# v1.5.29: TP1 mode normal + tutup manual 60% (kedua mode)
# ---------------------------------------------------------------------------
def test_load_config_v1529_keys():
    """v1.5.29 (pelajaran v1.5.8): kunci manual_close_pct WAJIB
    dinormalisasi di load_config — tanpa ini nilai string dari
    DEFAULTS/config.ini/env membuat perbandingan qty melempar
    TypeError tiap tick. v1.5.48: kunci normal_tp1_profit_usdt
    (target profit tetap $0,50) DIHAPUS — TP1 kini titik tengah
    entry-TP2, jadi kunci itu tidak boleh ada lagi di cfg."""
    import logging
    import configparser
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    ini_path = os.path.join(tmp, "config.ini")
    cp = configparser.ConfigParser()
    cp["binance"] = {"api_key": "K", "api_secret": "S",
                     "base_url": "https://demo-fapi.binance.com",
                     "recv_window": "5000"}
    mon_sec = {}
    for k, v in M.DEFAULTS.items():
        if k in ("base_url", "recv_window", "log_dir", "state_file",
                 "sim_log"):
            continue
        mon_sec[k] = str(v)
    cp["monitor"] = mon_sec
    cp["paths"] = {"log_dir": "logs", "state_file": "state.json",
                   "sim_log": "sim-50-usdt.md"}
    with open(ini_path, "w", encoding="utf-8") as f:
        cp.write(f)
    cfg = M.load_config(ini_path)
    check("load_config v1.5.48: normal_tp1_profit_usdt DIHAPUS",
          "normal_tp1_profit_usdt" not in cfg)
    check("load_config v1.5.29: manual_close_pct float == 0.60",
          isinstance(cfg["manual_close_pct"], float)
          and cfg["manual_close_pct"] == 0.60)
    check("load_config v1.5.48: harian_tp1_profit_usdt DIHAPUS",
          "harian_tp1_profit_usdt" not in cfg)
    logging.disable(logging.NOTSET)


def test_load_config_v1535_keys():
    """v1.5.35 (pelajaran v1.5.8): kunci
    harian_manual_close_full_loss_usdt WAJIB dinormalisasi di
    load_config — tanpa ini nilai string dari DEFAULTS/config.ini/
    env membuat perbandingan PnL melempar TypeError tiap tick."""
    import logging
    import configparser
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    ini_path = os.path.join(tmp, "config.ini")
    cp = configparser.ConfigParser()
    cp["binance"] = {"api_key": "K", "api_secret": "S",
                     "base_url": "https://demo-fapi.binance.com",
                     "recv_window": "5000"}
    mon_sec = {}
    for k, v in M.DEFAULTS.items():
        if k in ("base_url", "recv_window", "log_dir", "state_file",
                 "sim_log"):
            continue
        mon_sec[k] = str(v)
    cp["monitor"] = mon_sec
    cp["paths"] = {"log_dir": "logs", "state_file": "state.json",
                   "sim_log": "sim-50-usdt.md"}
    with open(ini_path, "w", encoding="utf-8") as f:
        cp.write(f)
    cfg = M.load_config(ini_path)
    check("load_config v1.5.35: harian_manual_close_full_loss_usdt "
          "float == 0.00",
          isinstance(cfg["harian_manual_close_full_loss_usdt"], float)
          and cfg["harian_manual_close_full_loss_usdt"] == 0.00)
    check("load_config v1.5.35: manual_close_pct tetap float 0.60",
          isinstance(cfg["manual_close_pct"], float)
          and cfg["manual_close_pct"] == 0.60)
    logging.disable(logging.NOTSET)


def test_load_config_v1537_keys():
    """v1.5.37 (pelajaran v1.5.8): kunci harian_bias_min_sep_pct
    WAJIB dinormalisasi di load_config — tanpa ini nilai string dari
    DEFAULTS/config.ini/env membuat perbandingan pisah EMA melempar
    TypeError tiap tick. v1.5.55: kunci harian_btc_chop_max_sep_pct
    DIHAPUS (filter rezim BTC dihapus) — tidak boleh ada lagi di
    DEFAULTS, ENV_OVERRIDES, maupun hasil load_config."""
    import logging
    import configparser
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    ini_path = os.path.join(tmp, "config.ini")
    cp = configparser.ConfigParser()
    cp["binance"] = {"api_key": "K", "api_secret": "S",
                     "base_url": "https://demo-fapi.binance.com",
                     "recv_window": "5000"}
    mon_sec = {}
    for k, v in M.DEFAULTS.items():
        if k in ("base_url", "recv_window", "log_dir", "state_file",
                 "sim_log"):
            continue
        mon_sec[k] = str(v)
    cp["monitor"] = mon_sec
    cp["paths"] = {"log_dir": "logs", "state_file": "state.json",
                   "sim_log": "sim-50-usdt.md"}
    with open(ini_path, "w", encoding="utf-8") as f:
        cp.write(f)
    cfg = M.load_config(ini_path)
    check("load_config v1.5.37: harian_bias_min_sep_pct float == 0.003 "
          "(v1.5.49: 0,005 -> 0,003)",
          isinstance(cfg["harian_bias_min_sep_pct"], float)
          and cfg["harian_bias_min_sep_pct"] == 0.003)
    check("load_config v1.5.55: harian_btc_chop_max_sep_pct TIDAK "
          "ADA di DEFAULTS maupun hasil load_config",
          "harian_btc_chop_max_sep_pct" not in M.DEFAULTS
          and "harian_btc_chop_max_sep_pct" not in cfg)
    check("load_config v1.5.55: ENV "
          "MONITOR_HARIAN_BTC_CHOP_MAX_SEP_PCT TIDAK ADA di "
          "ENV_OVERRIDES",
          "MONITOR_HARIAN_BTC_CHOP_MAX_SEP_PCT" not in M.ENV_OVERRIDES)
    logging.disable(logging.NOTSET)


def test_tp1_partial_pct_load_config_v1556():
    """v1.5.56 (pelajaran v1.5.7 + v1.5.8): kunci baru tp1_partial_pct
    (TP1 40% kedua mode, perintah Ayah 2 Des 2026 23:59 WIB) WAJIB
    dinormalisasi di load_config + ENV override bekerja; kunci lama
    harian_tp1_pct DIHAPUS dari DEFAULTS, ENV_OVERRIDES, dan hasil
    load_config; manual_close_pct (tutup manual parsial 60%) tetap
    0.60 dan TIDAK ikut berubah."""
    import logging
    import configparser
    import os
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    ini_path = os.path.join(tmp, "config.ini")
    cp = configparser.ConfigParser()
    cp["binance"] = {"api_key": "K", "api_secret": "S",
                     "base_url": "https://demo-fapi.binance.com",
                     "recv_window": "5000"}
    mon_sec = {}
    for k, v in M.DEFAULTS.items():
        if k in ("base_url", "recv_window", "log_dir", "state_file",
                 "sim_log"):
            continue
        mon_sec[k] = str(v)
    cp["monitor"] = mon_sec
    cp["paths"] = {"log_dir": "logs", "state_file": "state.json",
                   "sim_log": "sim-50-usdt.md"}
    with open(ini_path, "w", encoding="utf-8") as f:
        cp.write(f)
    cfg = M.load_config(ini_path)
    check("load_config v1.5.56: tp1_partial_pct float == 0.40",
          isinstance(cfg["tp1_partial_pct"], float)
          and cfg["tp1_partial_pct"] == 0.40)
    check("load_config v1.5.56: harian_tp1_pct TIDAK ADA di DEFAULTS "
          "maupun hasil load_config",
          "harian_tp1_pct" not in M.DEFAULTS
          and "harian_tp1_pct" not in cfg)
    check("load_config v1.5.56: ENV MONITOR_HARIAN_TP1_PCT TIDAK ADA "
          "di ENV_OVERRIDES, MONITOR_TP1_PARTIAL_PCT ADA",
          "MONITOR_HARIAN_TP1_PCT" not in M.ENV_OVERRIDES
          and "MONITOR_TP1_PARTIAL_PCT" in M.ENV_OVERRIDES)
    check("load_config v1.5.56: manual_close_pct tetap float 0.60",
          isinstance(cfg["manual_close_pct"], float)
          and cfg["manual_close_pct"] == 0.60)
    try:
        os.environ["MONITOR_TP1_PARTIAL_PCT"] = "0.35"
        cfg2 = M.load_config(ini_path)
        check("load_config v1.5.56: ENV MONITOR_TP1_PARTIAL_PCT=0.35 "
              "menang atas config.ini",
              cfg2["tp1_partial_pct"] == 0.35)
    finally:
        del os.environ["MONITOR_TP1_PARTIAL_PCT"]
    logging.disable(logging.NOTSET)


def test_load_config_v1558_margin_rentang():
    """v1.5.58 (pelajaran v1.5.7 + v1.5.8): kunci baru
    harian_margin_min_pct (0.05) dan harian_margin_max_pct (0.10)
    — rentang margin harian 5-10% saldo, perintah Ayah 6 Des 2026
    13:34 WIB — WAJIB dinormalisasi di load_config + ENV override
    bekerja; kunci lama max_margin_usdt DIHAPUS dari DEFAULTS,
    ENV_OVERRIDES, dan hasil load_config."""
    import logging
    import configparser
    import os
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    ini_path = os.path.join(tmp, "config.ini")
    cp = configparser.ConfigParser()
    cp["binance"] = {"api_key": "K", "api_secret": "S",
                     "base_url": "https://demo-fapi.binance.com",
                     "recv_window": "5000"}
    mon_sec = {}
    for k, v in M.DEFAULTS.items():
        if k in ("base_url", "recv_window", "log_dir", "state_file",
                 "sim_log"):
            continue
        mon_sec[k] = str(v)
    cp["monitor"] = mon_sec
    cp["paths"] = {"log_dir": "logs", "state_file": "state.json",
                   "sim_log": "sim-50-usdt.md"}
    with open(ini_path, "w", encoding="utf-8") as f:
        cp.write(f)
    cfg = M.load_config(ini_path)
    check("load_config v1.5.58: harian_margin_min_pct float == 0.05",
          isinstance(cfg["harian_margin_min_pct"], float)
          and cfg["harian_margin_min_pct"] == 0.05)
    check("load_config v1.5.58: harian_margin_max_pct float == 0.10",
          isinstance(cfg["harian_margin_max_pct"], float)
          and cfg["harian_margin_max_pct"] == 0.10)
    check("load_config v1.5.58: max_margin_usdt TIDAK ADA di DEFAULTS "
          "maupun hasil load_config",
          "max_margin_usdt" not in M.DEFAULTS
          and "max_margin_usdt" not in cfg)
    check("load_config v1.5.58: ENV MONITOR_MAX_MARGIN_USDT TIDAK ADA "
          "di ENV_OVERRIDES, MONITOR_HARIAN_MARGIN_MIN_PCT dan "
          "MONITOR_HARIAN_MARGIN_MAX_PCT ADA",
          "MONITOR_MAX_MARGIN_USDT" not in M.ENV_OVERRIDES
          and "MONITOR_HARIAN_MARGIN_MIN_PCT" in M.ENV_OVERRIDES
          and "MONITOR_HARIAN_MARGIN_MAX_PCT" in M.ENV_OVERRIDES)
    try:
        os.environ["MONITOR_HARIAN_MARGIN_MIN_PCT"] = "0.04"
        os.environ["MONITOR_HARIAN_MARGIN_MAX_PCT"] = "0.12"
        cfg2 = M.load_config(ini_path)
        check("load_config v1.5.58: ENV margin min/max menang atas "
              "config.ini",
              cfg2["harian_margin_min_pct"] == 0.04
              and cfg2["harian_margin_max_pct"] == 0.12)
    finally:
        del os.environ["MONITOR_HARIAN_MARGIN_MIN_PCT"]
        del os.environ["MONITOR_HARIAN_MARGIN_MAX_PCT"]
    logging.disable(logging.NOTSET)


def test_load_config_v1559_score_min_normal():
    """v1.5.59 (perintah Ayah 8 Des 2026 22:00 WIB — naikkan skor
    minimal mode NORMAL saja): score_min 70 -> 75 (hari merah/nol),
    score_min_day_green TETAP 80 (hari hijau); kunci harian
    (harian_green_score_min / harian_negative_score_min = 75)
    TIDAK disentuh. Diuji lewat load_config dari config.ini yang
    semua nilainya string — seperti file asli — plus ENV override
    MONITOR_SCORE_MIN (jalur kembali ke 70 bila Ayah minta revert).
    Perubahan BERSYARAT: bila win rate normal tidak lebih baik dari
    baseline 7 hari (52%), kembali ke aturan lama (score_min 70)."""
    import logging
    import configparser
    import os
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    ini_path = os.path.join(tmp, "config.ini")
    cp = configparser.ConfigParser()
    cp["binance"] = {"api_key": "K", "api_secret": "S",
                     "base_url": "https://demo-fapi.binance.com",
                     "recv_window": "5000"}
    mon_sec = {}
    for k, v in M.DEFAULTS.items():
        if k in ("base_url", "recv_window", "log_dir", "state_file",
                 "sim_log"):
            continue
        mon_sec[k] = str(v)
    cp["monitor"] = mon_sec
    cp["paths"] = {"log_dir": "logs", "state_file": "state.json",
                   "sim_log": "sim-50-usdt.md"}
    with open(ini_path, "w", encoding="utf-8") as f:
        cp.write(f)
    cfg = M.load_config(ini_path)
    check("load_config v1.5.59: score_min int == 75 (normal "
          "hari merah/nol)",
          isinstance(cfg["score_min"], int) and cfg["score_min"] == 75)
    check("load_config v1.5.59: score_min_day_green int == 80 "
          "(normal hari hijau, TETAP)",
          isinstance(cfg["score_min_day_green"], int)
          and cfg["score_min_day_green"] == 80)
    check("load_config v1.5.59: kunci harian TIDAK disentuh "
          "(green/negative == 75)",
          cfg["harian_green_score_min"] == 75
          and cfg["harian_negative_score_min"] == 75)
    check("load_config v1.5.59: ENV MONITOR_SCORE_MIN dan "
          "MONITOR_SCORE_MIN_DAY_GREEN ADA di ENV_OVERRIDES",
          "MONITOR_SCORE_MIN" in M.ENV_OVERRIDES
          and "MONITOR_SCORE_MIN_DAY_GREEN" in M.ENV_OVERRIDES)
    try:
        os.environ["MONITOR_SCORE_MIN"] = "70"
        cfg2 = M.load_config(ini_path)
        check("load_config v1.5.59: ENV MONITOR_SCORE_MIN menang "
              "atas config.ini (jalur revert ke 70)",
              cfg2["score_min"] == 70
              and cfg2["score_min_day_green"] == 80)
    finally:
        del os.environ["MONITOR_SCORE_MIN"]
    logging.disable(logging.NOTSET)


def test_load_config_v1538_keys():
    """v1.5.38 (pelajaran v1.5.8): kunci normal_max_loss_usdt
    WAJIB dinormalisasi di load_config — tanpa ini nilai string
    dari DEFAULTS/config.ini/env membuat perbandingan penjaga rugi
    melempar TypeError tiap tick; sl_max_usdt tetap 0,80."""
    import logging
    import configparser
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    ini_path = os.path.join(tmp, "config.ini")
    cp = configparser.ConfigParser()
    cp["binance"] = {"api_key": "K", "api_secret": "S",
                     "base_url": "https://demo-fapi.binance.com",
                     "recv_window": "5000"}
    mon_sec = {}
    for k, v in M.DEFAULTS.items():
        if k in ("base_url", "recv_window", "log_dir", "state_file",
                 "sim_log"):
            continue
        mon_sec[k] = str(v)
    cp["monitor"] = mon_sec
    cp["paths"] = {"log_dir": "logs", "state_file": "state.json",
                   "sim_log": "sim-50-usdt.md"}
    with open(ini_path, "w", encoding="utf-8") as f:
        cp.write(f)
    cfg = M.load_config(ini_path)
    check("load_config v1.5.38: normal_max_loss_usdt float == 0.50",
          isinstance(cfg["normal_max_loss_usdt"], float)
          and cfg["normal_max_loss_usdt"] == 0.50)
    check("load_config v1.5.38: sl_max_usdt tetap float == 0.80",
          isinstance(cfg["sl_max_usdt"], float)
          and cfg["sl_max_usdt"] == 0.80)
    logging.disable(logging.NOTSET)


# ---------------------------------------------------------------------------
# 7. Market cap CoinGecko mode normal (v1.5.40, perintah Ayah 29 Nov 2026
#    19:48 WIB — filter volume 1 jam dihapus, ganti market cap >= $50 jt)
# ---------------------------------------------------------------------------
def test_coingecko_symbol():
    """v1.5.40: pemetaan simbol Binance -> CoinGecko: buang akhiran USDT + huruf kecil; awalan pengali denominasi (1000, 10000, 1000000) dibuang, angka awal nama koin asli (1INCH) dipertahankan."""
    check("CoinGecko: BTCUSDT -> btc",
          M.coingecko_symbol("BTCUSDT") == "btc")
    check("CoinGecko: ETHUSDT -> eth",
          M.coingecko_symbol("ETHUSDT") == "eth")
    check("CoinGecko: 1000PEPEUSDT -> pepe",
          M.coingecko_symbol("1000PEPEUSDT") == "pepe")
    check("CoinGecko: 1000BONKUSDT -> bonk",
          M.coingecko_symbol("1000BONKUSDT") == "bonk")
    check("CoinGecko: 1000000MOGUSDT -> mog",
          M.coingecko_symbol("1000000MOGUSDT") == "mog")
    check("CoinGecko: 10000SATSUSDT -> sats",
          M.coingecko_symbol("10000SATSUSDT") == "sats")
    check("CoinGecko: 1INCHUSDT -> 1inch (angka nama dipertahankan)",
          M.coingecko_symbol("1INCHUSDT") == "1inch")


def test_fetch_market_caps():
    """v1.5.40: fetch_market_caps memanggil CoinGecko sekali (batch) dan memetakan hasilnya: market cap terbesar bila satu simbol cocok beberapa koin, None bila simbol tidak ditemukan, {} tanpa panggilan bila daftar kosong."""
    import logging
    logging.disable(logging.CRITICAL)
    rows = [{"symbol": "btc", "market_cap": 1700000000000},
            {"symbol": "pepe", "market_cap": 3000000000},
            {"symbol": "pepe", "market_cap": 5000000},
            {"symbol": "1inch", "market_cap": 400000000}]
    calls = []

    def fake_urlopen(req, timeout=15):
        """Stub urlopen untuk uji CoinGecko: mencatat URL, menjawab daftar koin tiruan."""
        calls.append(req.full_url)
        return _FakeHTTPResponse(json.dumps(rows).encode())

    orig = M.urllib.request.urlopen
    M.urllib.request.urlopen = fake_urlopen
    try:
        got = M.fetch_market_caps(
            ["BTCUSDT", "1000PEPEUSDT", "1INCHUSDT", "XXXUSDT"])
    finally:
        M.urllib.request.urlopen = orig
    check("CoinGecko: satu panggilan batch",
          len(calls) == 1 and "vs_currency=usd" in calls[0]
          and "symbols=" in calls[0] and "pepe" in calls[0],
          calls)
    check("CoinGecko: BTCUSDT market cap terbaca",
          got.get("BTCUSDT") == 1700000000000.0, got)
    check("CoinGecko: tabrakan simbol -> market cap TERBESAR",
          got.get("1000PEPEUSDT") == 3000000000.0, got)
    check("CoinGecko: 1INCHUSDT -> 1inch terbaca",
          got.get("1INCHUSDT") == 400000000.0, got)
    check("CoinGecko: simbol tidak ditemukan -> None",
          "XXXUSDT" in got and got["XXXUSDT"] is None, got)
    check("CoinGecko: daftar kosong -> {} tanpa panggilan",
          M.fetch_market_caps([]) == {} and len(calls) == 1)
    logging.disable(logging.NOTSET)


def test_market_cap_filter():
    """v1.5.40: filter market cap di _evaluate mode normal — >= $50 jt lolos (+5 skor, alasan "market cap $.. jt"), < $50 jt ditolak, tidak ada di CoinGecko ditolak, cache kosong (fetch gagal) fail-open: lolos tanpa +5."""
    import logging
    logging.disable(logging.CRITICAL)
    t = {"symbol": "TESTUSDT", "priceChangePercent": "12.5",
         "quoteVolume": "500000000", "lastPrice": "0.0100",
         "highPrice": "0.0110", "lowPrice": "0.0080"}
    rise = [0.0090 + i * 0.00008 for i in range(28)] + [0.0110, 0.01105]

    def mon_cache(nilai, isi=True):
        """Monitor mode normal dengan klines short-lolos + cache market cap sesuai parameter (float / None / kosong bila isi=False)."""
        mc = MockClient()
        mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc, _logger())
        orig = mc.klines
        mc.klines = lambda s, iv, limit=100: (
            _series(rise) if iv == "1h" else orig(s, iv, limit))
        if isi:
            mon._mc_cache = {"TESTUSDT": nilai}
        return mon

    s = mon_cache(60000000.0)._evaluate(dict(t), "SELL")
    check("Market cap: >= $50 jt lolos, skor 100 (+5 market cap)",
          s is not None and s["score"] == 100, s)
    check("Market cap: alasan memuat market cap $60 jt",
          s is not None and "market cap $60 jt" in s["alasan"], s)
    mon_kecil = mon_cache(40000000.0)
    check("Market cap: < $50 jt ditolak",
          mon_kecil._evaluate(dict(t), "SELL") is None
          and mon_kecil._near_miss is not None
          and "market cap $40 jt (< $50 jt)"
          in mon_kecil._near_miss["reason"],
          "%s" % mon_kecil._near_miss)
    mon_tidak_ada = mon_cache(None)
    check("Market cap: tidak ada di CoinGecko ditolak",
          mon_tidak_ada._evaluate(dict(t), "SELL") is None
          and mon_tidak_ada._near_miss is not None
          and "tidak ada di CoinGecko"
          in mon_tidak_ada._near_miss["reason"],
          "%s" % mon_tidak_ada._near_miss)
    s_fo = mon_cache(0, isi=False)._evaluate(dict(t), "SELL")
    check("Market cap: cache kosong fail-open, skor 95 (tanpa +5)",
          s_fo is not None and s_fo["score"] == 95, s_fo)
    check("Market cap: fail-open alasan " "market cap tidak diketahui",
          s_fo is not None
          and "market cap tidak diketahui (fail-open)" in s_fo["alasan"],
          s_fo)
    logging.disable(logging.NOTSET)


def test_market_cap_cache_ttl():
    """v1.5.40: cache market cap TTL 1 jam — fetch batch sekali untuk semua simbol, pemanasan kedua dalam TTL tidak fetch ulang, sesudah TTL fetch lagi; fetch gagal mempertahankan cache basi dan simbol di luar cache fail-open."""
    import logging
    logging.disable(logging.CRITICAL)
    calls = []

    def fetch_ok(symbols):
        """Stub fetch CoinGecko: mencatat simbol yang diminta, menjawab $60 jt untuk semua."""
        calls.append(list(symbols))
        return {s: 60000000.0 for s in symbols}

    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), MockClient(),
                    _logger())
    orig = M.fetch_market_caps
    M.fetch_market_caps = fetch_ok
    try:
        mon._warm_market_cap_cache(["BTCUSDT", "1000PEPEUSDT"])
        check("Cache: fetch batch sekali untuk semua simbol",
              len(calls) == 1
              and calls[0] == ["BTCUSDT", "1000PEPEUSDT"], calls)
        check("Cache: market cap terbaca dari cache",
              mon._market_cap("BTCUSDT") == 60000000.0)
        mon._warm_market_cap_cache(["BTCUSDT", "ETHUSDT"])
        check("Cache: pemanasan kedua dalam TTL tidak fetch ulang",
              len(calls) == 1, calls)
        mon._mc_cache_ts -= M.MARKET_CAP_CACHE_TTL_SECONDS + 1
        mon._warm_market_cap_cache(["ETHUSDT"])
        check("Cache: sesudah TTL fetch lagi",
              len(calls) == 2 and calls[1] == ["ETHUSDT"], calls)
        M.fetch_market_caps = _fetch_market_caps_mati
        mon._mc_cache_ts -= M.MARKET_CAP_CACHE_TTL_SECONDS + 1
        mon._warm_market_cap_cache(["ETHUSDT"])
        check("Cache: fetch gagal mempertahankan cache basi",
              len(calls) == 2
              and mon._market_cap("ETHUSDT") == 60000000.0)
        check("Cache: simbol di luar cache fail-open (_MC_UNKNOWN)",
              mon._market_cap("XXXUSDT") is M._MC_UNKNOWN)
    finally:
        M.fetch_market_caps = orig
    logging.disable(logging.NOTSET)


def test_load_config_v1540_keys():
    """v1.5.40 (pelajaran v1.5.8): kunci normal_min_market_cap_usdt
    WAJIB dinormalisasi di load_config — tanpa ini nilai string dari
    DEFAULTS/config.ini/env membuat perbandingan market cap melempar
    TypeError tiap tick; kunci lama min_volume_1h_usdt DIHAPUS."""
    import logging
    import configparser
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    ini_path = os.path.join(tmp, "config.ini")
    cp = configparser.ConfigParser()
    cp["binance"] = {"api_key": "K", "api_secret": "S",
                     "base_url": "https://demo-fapi.binance.com",
                     "recv_window": "5000"}
    mon_sec = {}
    for k, v in M.DEFAULTS.items():
        if k in ("base_url", "recv_window", "log_dir", "state_file",
                 "sim_log"):
            continue
        mon_sec[k] = str(v)
    cp["monitor"] = mon_sec
    cp["paths"] = {"log_dir": "logs", "state_file": "state.json",
                   "sim_log": "sim-50-usdt.md"}
    with open(ini_path, "w", encoding="utf-8") as f:
        cp.write(f)
    cfg = M.load_config(ini_path)
    check("load_config v1.5.40: normal_min_market_cap_usdt float == 50000000",
          isinstance(cfg["normal_min_market_cap_usdt"], float)
          and cfg["normal_min_market_cap_usdt"] == 50000000.0)
    check("load_config v1.5.40: min_volume_1h_usdt DIHAPUS",
          "min_volume_1h_usdt" not in cfg
          and "MONITOR_MIN_VOLUME_1H_USDT" not in M.ENV_OVERRIDES)
    os.environ["MONITOR_NORMAL_MIN_MARKET_CAP_USDT"] = "75000000"
    try:
        cfg2 = M.load_config(ini_path)
    finally:
        del os.environ["MONITOR_NORMAL_MIN_MARKET_CAP_USDT"]
    check("load_config v1.5.40: ENV MONITOR_NORMAL_MIN_MARKET_CAP_USDT menang",
          cfg2["normal_min_market_cap_usdt"] == 75000000.0)
    logging.disable(logging.NOTSET)


def _normal_mon_pos(tmp, age_min, pnl, qty=1000.0, qty_open=1000.0,
                    entry=0.0100, side="SELL", mark=0.0095,
                    breakeven_done=False, with_tp1=True):
    """Monitor + posisi mode normal untuk uji exit/TP1 v1.5.29.
    TP/SL algo sudah aktif."""
    import datetime as _dt
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tmp, False), mc, _logger())
    mon.filters["TESTUSDT"] = {"tickSize": 0.0001, "stepSize": 1,
                               "minQty": 1, "minNotional": 5}
    st = {"entry_time": (_dt.datetime.now(M.WIB)
                        - _dt.timedelta(minutes=age_min)).isoformat(),
          "peak": max(pnl, 0.0), "breakeven_done": breakeven_done,
          # v1.5.48: TP2 aktif SELALU kelipatan tick (di produksi
          # dibulatkan saat setup: 0,00975 -> 0,0098) — jangan pakai
          # 0,00975 mentah, kaki algo exchange membulatkannya juga.
          "tp_price": M.round_to_tick(
              entry - 0.00025 if side == "SELL"
              else entry + 0.00025, 0.0001),
          "sl_price": entry + 0.0002 if side == "SELL"
          else entry - 0.0002,
          "scalp": False,
          "entry_price": entry, "qty": qty_open, "side": side}
    if with_tp1:
        # v1.5.48: TP1 tersimpan = titik tengah entry-TP2 aktif.
        st["tp1_price"] = M.round_to_tick(
            (entry + st["tp_price"]) / 2, 0.0001)
        st["tp1_qty"] = qty_open * 0.4
        st["qty_open"] = qty_open
    mon.state["positions"]["TESTUSDT"] = dict(st)
    amt = qty if side == "BUY" else -qty
    mc.positions = [{"symbol": "TESTUSDT", "positionAmt": "%.0f" % amt,
                     "entryPrice": "%.4f" % entry,
                     "markPrice": "%.4f" % mark,
                     "unRealizedProfit": "%.2f" % pnl, "leverage": "20"}]
    mc.place_tp_sl("TESTUSDT", side, st["tp_price"], st["sl_price"])
    pos = {"symbol": "TESTUSDT", "side": side, "entry": entry,
           "qty": qty, "pnl": pnl, "mark": mark}
    return mon, mc, pos


def test_normal_tp1():
    """v1.5.48 (perintah Ayah 30 Nov 2026 15:23 WIB): struktur 2 TP
    mode normal — TP1 = titik tengah entry-TP2 (1,25%), tutup 40%
    (v1.5.56, kedua mode), dipasang saat entry, dipasang ulang bila
    hilang, BEP sesudah TP1 kena; posisi warisan ikut dapat TP1 dari
    TP2 aktif di state; TP2 tidak valid = fail-closed (tanpa TP1)."""
    import logging
    logging.disable(logging.CRITICAL)
    # (a) open_position mode normal -> TP1 limit reduce-only 40%
    # di titik tengah entry-TP2 (SELL 0,0100, TP2 0,00975 ->
    # 0,009875 dibulatkan tick 0,0001 -> 0,0099, qty 2000).
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc, _logger())
    mon.filters["TESTUSDT"] = {"tickSize": 0.0001, "stepSize": 1,
                               "minQty": 1, "minNotional": 5}
    setup = {"symbol": "TESTUSDT", "side": "SELL", "entry": 0.0100,
             "tp": 0.00975, "sl": 0.0102, "qty": 5000, "score": 85,
             "alasan": "uji"}
    check("TP1 normal: open_position berhasil",
          mon.open_position(dict(setup)) is True)
    # v1.7.7: entry Normal kini LIMIT — simulasikan fill, baru TP1
    # limit 40% dipasang oleh _check_pending_entries.
    mc.positions = [_mock_position()]
    mon._check_pending_entries()
    tp1 = [o for o in mc._orders if o.get("type") == "LIMIT"
           and o.get("reduceOnly") in ("true", True)]
    check("TP1 normal: limit reduce-only 40% terpasang @0,0099 qty 2000",
          len(tp1) == 1 and tp1[0].get("price") == "0.0099"
          and tp1[0].get("quantity") == "2000",
          "tp1=%s" % (tp1,))
    st = mon.state["positions"]["TESTUSDT"]
    check("TP1 normal: state simpan tp1_price/tp1_qty/qty_open",
          st.get("tp1_price") == 0.0099 and st.get("tp1_qty") == 2000.0
          and st.get("qty_open") == 5000)
    # (b) TP1 limit hilang tapi posisi utuh -> dipasang ulang, ditahan.
    mon2, mc2, pos2 = _normal_mon_pos(tempfile.mkdtemp(), 10, 0.10)
    got2 = mon2.manage_position(dict(pos2))
    tp1b = [o for o in mc2._orders if o.get("type") == "LIMIT"
            and o.get("reduceOnly") in ("true", True)]
    check("TP1 normal: limit hilang -> dipasang ulang @0,0099, ditahan",
          got2 is False and len(tp1b) == 1
          and tp1b[0].get("price") == "0.0099"
          and tp1b[0].get("quantity") == "400",
          "tp1b=%s" % (tp1b,))
    # (c) BEP sesudah TP1 kena: qty tinggal 60% (mark di sisi aman
    # entry untuk SELL) -> SL digeser ke breakeven (entry 0,0100).
    mon3, mc3, pos3 = _normal_mon_pos(tempfile.mkdtemp(), 10, 0.60,
                                      qty=600.0, mark=0.0095)
    got3 = mon3.manage_position(dict(pos3))
    sl3 = [o for o in mc3._algo_orders
           if o.get("orderType") == "STOP_MARKET"
           and o.get("algoStatus") == "NEW"]
    check("TP1 normal: qty 60% -> SL digeser ke breakeven (entry 0,0100)",
          got3 is False and any(
              abs(float(o["triggerPrice"]) - 0.0100) < 1e-9 for o in sl3)
          and mon3.state["positions"]["TESTUSDT"].get("breakeven_done")
          is True,
          "sl=%s" % [o.get("triggerPrice") for o in sl3])
    # (d) Posisi warisan (state tanpa tp1_price/qty_open) -> TP1
    # dihitung dari TP2 aktif di state (0,00975), lalu limit terpasang.
    mon4, mc4, pos4 = _normal_mon_pos(tempfile.mkdtemp(), 10, 0.10,
                                      with_tp1=False)
    got4 = mon4.manage_position(dict(pos4))
    st4 = mon4.state["positions"]["TESTUSDT"]
    tp1d = [o for o in mc4._orders if o.get("type") == "LIMIT"
            and o.get("reduceOnly") in ("true", True)]
    check("TP1 normal: posisi warisan -> tp1 tengah (0,0099/400) "
          "dan limit terpasang",
          got4 is False and st4.get("tp1_price") == 0.0099
          and st4.get("tp1_qty") == 400.0 and st4.get("qty_open") == 1000.0
          and len(tp1d) == 1,
          "st4=%s tp1d=%s" % (st4, tp1d))
    # (e) TP2 tidak valid -> fail-closed: open tetap jalan, tanpa TP1.
    mc5 = MockClient()
    mon5 = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc5, _logger())
    mon5.filters["TESTUSDT"] = {"tickSize": 0.0001, "stepSize": 1,
                                "minQty": 1, "minNotional": 5}
    setup_tak_valid = dict(setup, tp=0.0100)  # TP2 = entry (salah sisi)
    check("TP1 normal: TP2 = entry -> open LIMIT jalan tanpa TP1",
          mon5.open_position(setup_tak_valid) is True
          and not [o for o in mc5._orders
                   if o.get("type") == "LIMIT"
                   and o.get("reduceOnly") in ("true", True)])
    # v1.7.7: simulasikan fill — posisi tetap tanpa TP1.
    mc5.positions = [_mock_position()]
    mon5._check_pending_entries()
    check("TP1 normal: TP2 = entry -> sesudah fill tetap tanpa TP1",
          mon5.state["positions"]["TESTUSDT"].get("tp1_price") is None
          and not [o for o in mc5._orders
                   if o.get("type") == "LIMIT"
                   and o.get("reduceOnly") in ("true", True)])
    logging.disable(logging.NOTSET)


def test_tp1_midpoint_normal():
    """v1.5.48 (TP1 titik tengah entry-TP2, perintah Ayah 30 Nov 2026
    15:23 WIB): mode normal — TP2 2,5% -> TP1 tepat 1,25% dari
    entry, qty 40% (v1.5.56). BUY dan SELL cermin; harga TP1 dihitung dari
    TP2 aktual (setup tp), bukan dari target dolar."""
    import logging
    logging.disable(logging.CRITICAL)
    # (a) BUY langsung via _tp1_for (tick halus supaya 1,25% tepat):
    # entry 0,0200, TP2 0,0205 -> TP1 0,02025, qty 40% dari 2500.
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc, _logger())
    mon.filters["TESTUSDT"] = {"tickSize": 0.00001, "stepSize": 1,
                               "minQty": 1, "minNotional": 5}
    price, qty = mon._tp1_for("TESTUSDT", "BUY", 0.0200, 2500, 0.0205)
    check("TP1 tengah normal: BUY TP1 1,25% (0,02025), qty 40%",
          price == 0.02025 and qty == 1000.0,
          "price=%s qty=%s" % (price, qty))
    # Realisasi TP1: 40% x 1,25% x $50 = $0,25 (dulu $0,375).
    check("TP1 tengah normal: BUY realisasi $0,25",
          abs((price - 0.0200) * qty - 0.25) < 1e-9,
          "realisasi=%.4f" % ((price - 0.0200) * qty))
    # (b) SELL cermin: entry 0,0200, TP2 0,0195 -> TP1 0,01975.
    price2, qty2 = mon._tp1_for("TESTUSDT", "SELL", 0.0200, 2500, 0.0195)
    check("TP1 tengah normal: SELL TP1 1,25% (0,01975), qty 40%",
          price2 == 0.01975 and qty2 == 1000.0,
          "price=%s qty=%s" % (price2, qty2))
    check("TP1 tengah normal: SELL realisasi $0,25",
          abs((0.0200 - price2) * qty2 - 0.25) < 1e-9,
          "realisasi=%.4f" % ((0.0200 - price2) * qty2))
    # (c) open_position BUY (tick standar 0,0001): TP1 dibulatkan ke
    # 0,0101 (tengah 0,010125), limit reduce-only 40% terpasang.
    mc2 = MockClient()
    mon2 = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc2, _logger())
    mon2.filters["TESTUSDT"] = {"tickSize": 0.0001, "stepSize": 1,
                                "minQty": 1, "minNotional": 5}
    setup = {"symbol": "TESTUSDT", "side": "BUY", "entry": 0.0100,
             "tp": 0.01025, "sl": 0.0098, "qty": 5000, "score": 85,
             "alasan": "uji"}
    check("TP1 tengah normal: open_position BUY berhasil",
          mon2.open_position(dict(setup)) is True)
    # v1.7.7: entry Normal kini LIMIT — simulasikan fill (posisi BUY).
    mc2.positions = [{"symbol": "TESTUSDT", "positionAmt": "5000",
                      "entryPrice": "0.0100", "markPrice": "0.0100",
                      "unRealizedProfit": "0.00", "leverage": "20"}]
    mon2._check_pending_entries()
    tp1 = [o for o in mc2._orders if o.get("type") == "LIMIT"
           and o.get("reduceOnly") in ("true", True)]
    check("TP1 tengah normal: BUY limit @0,0101 qty 2000",
          len(tp1) == 1 and tp1[0].get("price") == "0.0101"
          and tp1[0].get("quantity") == "2000",
          "tp1=%s" % (tp1,))
    st = mon2.state["positions"]["TESTUSDT"]
    check("TP1 tengah normal: BUY state simpan tp1 ~0,0101",
          abs(st.get("tp1_price", 0) - 0.0101) < 1e-9
          and st.get("tp1_qty") == 2000.0,
          "st=%s" % (st,))
    logging.disable(logging.NOTSET)


def test_tp1_midpoint_dari_tp_state():
    """v1.5.48 (TP1 titik tengah, perintah Ayah 30 Nov 2026 15:23 WIB):
    TP1 dihitung dari harga TP2 yang AKTUAL di state (tp_price) —
    bukan dari rumus turunan lain: ubah tp_price state, TP1 ikut
    berubah. Posisi warisan dengan TP2 0,0098 -> TP1 0,0099;
    TP2 0,0095 -> TP1 0,0098."""
    import logging
    logging.disable(logging.CRITICAL)
    # TP2 0,0098 (default helper, sudah kelipatan tick) -> TP1 0,0099.
    mon, mc, pos = _normal_mon_pos(tempfile.mkdtemp(), 10, 0.10,
                                   with_tp1=False)
    got = mon.manage_position(dict(pos))
    st = mon.state["positions"]["TESTUSDT"]
    check("TP1 dari state: TP2 0,0098 -> TP1 0,0099",
          got is False and st.get("tp1_price") == 0.0099
          and st.get("tp1_qty") == 400.0,
          "st=%s" % (st,))
    # TP2 diubah ke 0,0095 (state + kaki TP exchange) -> TP1 0,0098.
    mon2, mc2, pos2 = _normal_mon_pos(tempfile.mkdtemp(), 10, 0.10,
                                      with_tp1=False)
    mon2.state["positions"]["TESTUSDT"]["tp_price"] = 0.0095
    for o in mc2._algo_orders:
        if o.get("orderType") in ("TAKE_PROFIT_MARKET", "TAKE_PROFIT"):
            o["triggerPrice"] = 0.0095
    got2 = mon2.manage_position(dict(pos2))
    st2 = mon2.state["positions"]["TESTUSDT"]
    tp1b = [o for o in mc2._orders if o.get("type") == "LIMIT"
            and o.get("reduceOnly") in ("true", True)]
    check("TP1 dari state: TP2 diubah 0,0095 -> TP1 ikut 0,0098",
          got2 is False and st2.get("tp1_price") == 0.0098
          and len(tp1b) == 1 and tp1b[0].get("price") == "0.0098",
          "st2=%s tp1b=%s" % (st2, tp1b))
    logging.disable(logging.NOTSET)


def test_tp1_midpoint_tick_dan_fail_closed():
    """v1.5.48 (TP1 titik tengah, perintah Ayah 30 Nov 2026 15:23 WIB):
    pembulatan tick + fail-closed — TP2 terlalu dekat (tengah
    membulat ke entry) atau tidak di sisi benar entry -> TP1
    TIDAK dipasang (None, 0); posisi warisan dengan TP2 tidak
    valid tidak dapat TP1 (log warning, dicoba lagi tick berikut)."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc, _logger())
    mon.filters["TESTUSDT"] = {"tickSize": 0.0001, "stepSize": 1,
                               "minQty": 1, "minNotional": 5}
    # (a) TP2 None / = entry / sisi salah -> (None, 0).
    check("TP1 tengah fail-closed: TP2 None -> (None, 0)",
          mon._tp1_for("TESTUSDT", "BUY", 0.0100, 5000, None)
          == (None, 0.0))
    check("TP1 tengah fail-closed: TP2 = entry -> (None, 0)",
          mon._tp1_for("TESTUSDT", "SELL", 0.0100, 5000, 0.0100)
          == (None, 0.0))
    check("TP1 tengah fail-closed: TP2 sisi salah -> (None, 0)",
          mon._tp1_for("TESTUSDT", "BUY", 0.0100, 5000, 0.00975)
          == (None, 0.0))
    # (b) Pembulatan tick: TP2 hanya setengah tick dari entry ->
    # tengah membulat ke entry -> (None, 0).
    check("TP1 tengah fail-closed: TP2 0,00005 dari entry -> (None, 0)",
          mon._tp1_for("TESTUSDT", "BUY", 0.0100, 5000, 0.01005)
          == (None, 0.0))
    # (c) Qty 0 -> (None, 0).
    check("TP1 tengah fail-closed: qty 0 -> (None, 0)",
          mon._tp1_for("TESTUSDT", "BUY", 0.0100, 0, 0.01025)
          == (None, 0.0))
    # (d) Posisi warisan dengan TP2 = entry (tidak valid): manage
    # tidak memasang TP1, tp1_price tetap kosong, warning tercatat.
    records = []

    class _Cap(logging.Handler):
        """Handler penangkap log untuk membuktikan warning TP2 tidak valid tercatat."""

        def emit(self, record):
            """Mencatat pesan log ke daftar records."""
            records.append(record.getMessage())

    lg = logging.getLogger("test-monitor-tp1-fail")
    lg.handlers = [_Cap()]
    lg.setLevel(logging.WARNING)
    lg.propagate = False
    mon2, mc2, pos2 = _normal_mon_pos(tempfile.mkdtemp(), 10, 0.10,
                                      with_tp1=False)
    mon2.log = lg
    mon2.state["positions"]["TESTUSDT"]["tp_price"] = 0.0100  # = entry
    for o in mc2._algo_orders:
        if o.get("orderType") in ("TAKE_PROFIT_MARKET", "TAKE_PROFIT"):
            o["triggerPrice"] = 0.0100
    # logging.disable(CRITICAL) di awal tes mematikan SEMUA log di
    # bawah CRITICAL — nyalakan lagi supaya warning tertangkap.
    logging.disable(logging.NOTSET)
    got = mon2.manage_position(dict(pos2))
    logging.disable(logging.CRITICAL)
    tp1d = [o for o in mc2._orders if o.get("type") == "LIMIT"
            and o.get("reduceOnly") in ("true", True)]
    check("TP1 tengah fail-closed: warisan TP2 = entry -> tanpa TP1",
          got is False and len(tp1d) == 0
          and mon2.state["positions"]["TESTUSDT"].get("tp1_price") is None,
          "tp1d=%s st=%s"
          % (tp1d, mon2.state["positions"]["TESTUSDT"]))
    check("TP1 tengah fail-closed: warning TP2 tidak valid tercatat",
          any("TP1 tidak dipasang" in r and "TP2 tidak valid" in r
              for r in records),
          "records=%s" % (records,))
    logging.disable(logging.NOTSET)


def test_manual_close_partial_normal():
    """v1.5.29 (perintah Ayah 25 Nov 2026 12:24 WIB): TP fleksibel
    mode normal hanya tutup 60% — sisa 40% jalan ke TP2/SL, limit
    TP1 dibatalkan, tidak ada re-trigger pada sisa; safety net +
    time exit tetap tutup penuh; jeda tutup/re-entry TIDAK dimulai
    oleh tutup parsial."""
    import logging
    logging.disable(logging.CRITICAL)
    closes_up = [0.0100 - i * 0.00002 for i in range(11)] + [0.00985]
    # (a) TP fleksibel -> tutup 60% saja (qty 1000 -> 600).
    mon, mc, pos = _normal_mon_pos(tempfile.mkdtemp(), 10, 0.50,
                                   breakeven_done=True)
    mc.place_order(symbol="TESTUSDT", side="BUY", type="LIMIT",
                   quantity="400", price="0.0095", timeInForce="GTC",
                   reduceOnly="true")
    tp1_oid = mc._orders[-1]["orderId"]
    orig = mc.klines
    mc.klines = lambda s, iv, limit=100: (
        _series(closes_up) if iv == "1m" else orig(s, iv, limit))
    got = mon.manage_position(dict(pos))
    check("TP fleksibel v1.5.29: tutup 60% saja (qty 600 dari 1000)",
          got is True and len(mc.close_calls) == 1
          and mc.close_calls[0].get("quantity") == "600",
          "close=%s" % (mc.close_calls,))
    check("TP fleksibel v1.5.29: limit TP1 dibatalkan sesudah parsial",
          ("TESTUSDT", tp1_oid) in mc.cancel_calls,
          "cancel=%s" % (mc.cancel_calls,))
    check("TP fleksibel v1.5.29: jeda tutup/re-entry TIDAK dimulai "
          "oleh tutup parsial",
          "TESTUSDT" not in mon.state.get("close_cooldown", {})
          and "TESTUSDT" not in mon.state.get("loss_cooldown", {}))
    # (b) Sisa 40% (qty 400): TP fleksibel tidak picu lagi.
    mon2, mc2, pos2 = _normal_mon_pos(tempfile.mkdtemp(), 10, 0.50,
                                      qty=400.0, breakeven_done=True)
    mc2.klines = lambda s, iv, limit=100: (
        _series(closes_up) if iv == "1m" else orig(s, iv, limit))
    got2 = mon2.manage_position(dict(pos2))
    check("TP fleksibel v1.5.29: sisa 40% tidak dipicu lagi",
          got2 is False and len(mc2.close_calls) == 0)
    # (c) Time exit tetap tutup PENUH: umur 40 mnt, profit +0,50,
    # candle 1m doji (bukan hijau -> TP fleksibel tidak jalan) +
    # mark di atas MA7 (weak reversal True).
    closes_doj = [0.0100 - i * 0.00005 for i in range(11)] + [0.00950]
    mon3, mc3, pos3 = _normal_mon_pos(tempfile.mkdtemp(), 40, 0.50,
                                      mark=0.0099, breakeven_done=True)
    mc3.klines = lambda s, iv, limit=100: (
        _series(closes_doj) if iv == "1m" else orig(s, iv, limit))
    got3 = mon3.manage_position(dict(pos3))
    check("Time exit v1.5.29: tetap tutup PENUH (qty 1000)",
          got3 is True and len(mc3.close_calls) == 1
          and mc3.close_calls[0].get("quantity") == "1000",
          "close=%s" % (mc3.close_calls,))
    # (d) Safety net normal tetap tutup PENUH.
    mon4, mc4, pos4 = _normal_mon_pos(tempfile.mkdtemp(), 10, -0.85)
    got4 = mon4.manage_position(dict(pos4))
    check("Safety net normal v1.5.29: tetap tutup PENUH (qty 1000)",
          got4 is True and len(mc4.close_calls) == 1
          and mc4.close_calls[0].get("quantity") == "1000",
          "close=%s" % (mc4.close_calls,))
    logging.disable(logging.NOTSET)


def test_manual_close_partial_harian():
    """v1.5.29 (perintah Ayah 25 Nov 2026 12:24 WIB): tutup manual
    harian (divergensi MACD / rejection wick) hanya 60% — sisa 40%
    jalan ke TP2/SL, limit TP1 dibatalkan, tidak ada re-trigger pada
    sisa; BEP sesudah parsial hanya bila mark di sisi aman entry;
    safety net + tutup akhir hari tetap tutup penuh."""
    import logging
    logging.disable(logging.CRITICAL)
    # (a) Divergensi MACD (SELL, histogram naik 3 candle) -> 60%.
    # Closes naik dipercepat (konveks) -> histogram MACD naik ketat.
    mon, mc, pos = _harian_mon_pos(tempfile.mkdtemp(), 10, 0.10,
                                   entry=0.0100, side="SELL", mark=0.0099)
    convex = [0.0090 + 0.00001 * i * i for i in range(40)]
    k5m = _mk_klines_from_closes(0.0090, convex, convex[-1])
    mc.klines = lambda s, iv, limit=100: (
        list(k5m) if iv == "5m" else MockClient.klines(mc, s, iv, limit))
    got = mon.manage_position(dict(pos))
    check("Manual harian v1.5.29: divergensi MACD -> tutup 60% "
          "(qty 3000 dari 5000)",
          got is True and len(mc.close_calls) == 1
          and mc.close_calls[0].get("quantity") == "3000",
          "close=%s" % (mc.close_calls,))
    check("Manual harian v1.5.29: limit TP1 (pasang ulang) dibatalkan "
          "sesudah parsial",
          any(c[0] == "TESTUSDT" for c in mc.cancel_calls
              if isinstance(c, tuple) and len(c) == 2),
          "cancel=%s" % (mc.cancel_calls,))
    # (b) Sisa 40% (qty 2000): divergensi MACD tidak picu lagi.
    mon2, mc2, pos2 = _harian_mon_pos(tempfile.mkdtemp(), 10, 0.10,
                                      qty=2000.0, qty_open=5000.0,
                                      entry=0.0100, side="SELL", mark=0.0099)
    mc2.klines = lambda s, iv, limit=100: (
        list(k5m) if iv == "5m" else MockClient.klines(mc2, s, iv, limit))
    got2 = mon2.manage_position(dict(pos2))
    check("Manual harian v1.5.29: sisa 40% tidak dipicu lagi",
          got2 is False and len(mc2.close_calls) == 0)
    # (c) BEP sesudah parsial pada posisi RUGI: BUY, mark di bawah
    # entry -> SL TIDAK digeser (SL lama dipertahankan, coba lagi
    # tick berikut bila mark pulih). Entry 0,1000 supaya buffer
    # +0,1% (0,0001) tidak hilang oleh pembulatan tick 0,0001
    # (seperti uji BEP di test_harian_exits).
    mon3, mc3, pos3 = _harian_mon_pos(tempfile.mkdtemp(), 10, -0.50,
                                      qty=2000.0, qty_open=5000.0,
                                      entry=0.1000, side="BUY", mark=0.0995)
    got3 = mon3.manage_position(dict(pos3))
    be3 = [o for o in mc3._algo_orders
           if o.get("orderType") == "STOP_MARKET"
           and o.get("algoStatus") == "NEW"]
    check("BEP v1.5.29: sisa 40% sedang rugi (mark di bawah entry) -> "
          "SL TIDAK digeser",
          got3 is False
          and not any(abs(float(o["triggerPrice"]) - 0.1001) < 1e-9
                      for o in be3)
          and mon3.state["positions"]["TESTUSDT"].get("breakeven_done")
          is not True,
          "be=%s" % [o.get("triggerPrice") for o in be3])
    # (d) Mark pulih ke sisi benar entry -> BEP jalan ke entry +0,1%.
    pos3b = dict(pos3)
    pos3b["mark"] = 0.1002
    got3b = mon3.manage_position(pos3b)
    be3b = [o for o in mc3._algo_orders
            if o.get("orderType") == "STOP_MARKET"
            and o.get("algoStatus") == "NEW"]
    check("BEP v1.5.29: mark pulih di atas entry -> SL digeser ke "
          "entry +0,1% (0,1001)",
          got3b is False and any(
              abs(float(o["triggerPrice"]) - 0.1001) < 1e-9 for o in be3b)
          and mon3.state["positions"]["TESTUSDT"].get("breakeven_done")
          is True,
          "be=%s" % [o.get("triggerPrice") for o in be3b])
    # (e) Rejection wick (BUY, pola dari test_harian_exits) -> 60%.
    mon5, mc5, pos5 = _harian_mon_pos(tempfile.mkdtemp(), 10, 0.10)
    k1m = [kline(0.0100, 0.0100) for _ in range(10)]
    k1m.append([0, "0.0100", "0.0110", "0.0095", "0.0096",
                "4000", 0, "40000000", 0, "0", "0", "0"])
    k1m.append(kline(0.0096, 0.0096))
    mc5.klines = lambda s, iv, limit=100: (
        list(k1m) if iv == "1m" else MockClient.klines(mc5, s, iv, limit))
    got5 = mon5.manage_position(dict(pos5))
    check("Manual harian v1.5.29: rejection wick -> tutup 60%",
          got5 is True and len(mc5.close_calls) == 1
          and mc5.close_calls[0].get("quantity") == "3000",
          "close=%s" % (mc5.close_calls,))
    # (f) Safety net harian tetap tutup PENUH.
    mon6, mc6, pos6 = _harian_mon_pos(tempfile.mkdtemp(), 10, -1.30)
    got6 = mon6.manage_position(dict(pos6))
    check("Safety net harian v1.5.29: tetap tutup PENUH (qty 5000)",
          got6 is True and len(mc6.close_calls) == 1
          and mc6.close_calls[0].get("quantity") == "5000",
          "close=%s" % (mc6.close_calls,))
    # (g) Tutup akhir hari tetap tutup PENUH (klines 15m datar supaya
    # anomali BTC tidak memicu dulu — pemicu itu kini parsial).
    mon7, mc7, pos7 = _harian_mon_pos(tempfile.mkdtemp(), 60 * 26, 0.10)
    mc7.klines = lambda s, iv, limit=100: (
        [kline(0.0100, 0.0100) for _ in range(30)] if iv == "15m" else
        MockClient.klines(mc7, s, iv, limit))
    got7 = mon7.manage_position(dict(pos7))
    check("Tutup akhir hari v1.5.29: tetap tutup PENUH (qty 5000)",
          got7 is True and len(mc7.close_calls) == 1
          and mc7.close_calls[0].get("quantity") == "5000",
          "close=%s" % (mc7.close_calls,))
    logging.disable(logging.NOTSET)


def test_manual_close_full_when_any_loss_harian():
    """v1.5.35 (perintah Ayah 28 Nov 2026 12:44 WIB): tutup manual
    harian jadi PENUH bila posisi sedang RUGI (floating PnL <= $0,00)
    saat pemicu terpicu — berlaku untuk SEMUA pemicu manual harian,
    berapa pun ruginya; bila posisi sedang PROFIT, tetap 60%
    parsial, sisa 40% jalan ke TP2 dengan SL breakeven."""
    import logging
    logging.disable(logging.CRITICAL)
    convex = [0.0090 + 0.00001 * i * i for i in range(40)]
    k5m = _mk_klines_from_closes(0.0090, convex, convex[-1])

    def _macd_div(mon, mc):
        """Pembantu yang memasang klines 5m divergensi MACD (seri konveks naik) pada mock, untuk memicu tutup manual harian."""
        mc.klines = lambda s, iv, limit=100: (
            list(k5m) if iv == "5m" else MockClient.klines(mc, s, iv, limit))

    # (a) Rugi dangkal (-$0,30) -> PENUH (v1.5.34 masih 60% parsial).
    mon, mc, pos = _harian_mon_pos(tempfile.mkdtemp(), 10, -0.30,
                                   entry=0.0100, side="SELL", mark=0.0099)
    _macd_div(mon, mc)
    got = mon.manage_position(dict(pos))
    check("Manual harian v1.5.35: divergensi MACD rugi -$0,30 -> tutup "
          "PENUH (qty 5000)",
          got is True and len(mc.close_calls) == 1
          and mc.close_calls[0].get("quantity") == "5000",
          "close=%s" % (mc.close_calls,))
    # (b) Tepat di ambang ($0,00) -> tutup PENUH + TP1 dibatalkan.
    mon, mc, pos = _harian_mon_pos(tempfile.mkdtemp(), 10, 0.00,
                                   entry=0.0100, side="SELL", mark=0.0099)
    _macd_div(mon, mc)
    got = mon.manage_position(dict(pos))
    check("Manual harian v1.5.35: divergensi MACD PnL $0,00 (ambang) "
          "-> tutup PENUH (qty 5000)",
          got is True and len(mc.close_calls) == 1
          and mc.close_calls[0].get("quantity") == "5000",
          "close=%s" % (mc.close_calls,))
    check("Manual harian v1.5.35: limit TP1 dibatalkan sesudah tutup "
          "penuh posisi rugi",
          any(c[0] == "TESTUSDT" for c in mc.cancel_calls
              if isinstance(c, tuple) and len(c) == 2),
          "cancel=%s" % (mc.cancel_calls,))
    # (c) Rugi dalam (-$0,80) -> tutup PENUH + reconcile mencatat
    # tutup penuh biasa (posisi hilang dari state, jeda re-entry
    # rugi di-seed).
    mon, mc, pos = _harian_mon_pos(tempfile.mkdtemp(), 10, -0.80,
                                   entry=0.0100, side="SELL", mark=0.0099)
    _macd_div(mon, mc)
    got = mon.manage_position(dict(pos))
    check("Manual harian v1.5.35: divergensi MACD rugi -$0,80 -> tutup "
          "PENUH (qty 5000)",
          got is True and len(mc.close_calls) == 1
          and mc.close_calls[0].get("quantity") == "5000",
          "close=%s" % (mc.close_calls,))
    mc.positions = []
    now = M.ts_ms()
    mc.user_trades = lambda symbol, start_time=None, limit=50: [
        {"orderId": 1, "time": now - 9 * 60000, "price": "0.0100",
         "realizedPnl": "0", "commission": "0.01", "buyer": True},
        {"orderId": 2, "time": now, "price": "0.0095",
         "realizedPnl": "-0.80", "commission": "0.01", "buyer": False}]
    mon.reconcile_closed(set())
    check("Manual harian v1.5.35: posisi hilang dari state sesudah "
          "tutup penuh posisi rugi",
          "TESTUSDT" not in mon.state["positions"])
    check("Manual harian v1.5.35: jeda re-entry rugi di-seed dari "
          "tutup penuh posisi rugi",
          mon._in_loss_cooldown("TESTUSDT"))
    # (d) Pemicu lain (rejection wick) dengan rugi dalam -> PENUH juga.
    mon, mc, pos = _harian_mon_pos(tempfile.mkdtemp(), 10, -0.80)
    k1m = [kline(0.0100, 0.0100) for _ in range(10)]
    k1m.append([0, "0.0100", "0.0110", "0.0095", "0.0096",
                "4000", 0, "40000000", 0, "0", "0", "0"])
    k1m.append(kline(0.0096, 0.0096))
    mc.klines = lambda s, iv, limit=100: (
        list(k1m) if iv == "1m" else MockClient.klines(mc, s, iv, limit))
    got = mon.manage_position(dict(pos))
    check("Manual harian v1.5.35: rejection wick rugi -$0,80 -> tutup "
          "PENUH (qty 5000)",
          got is True and len(mc.close_calls) == 1
          and mc.close_calls[0].get("quantity") == "5000",
          "close=%s" % (mc.close_calls,))
    # (e) PROFIT (+$0,10) -> tetap 60% parsial, bukan penuh.
    mon, mc, pos = _harian_mon_pos(tempfile.mkdtemp(), 10, +0.10,
                                   entry=0.0100, side="SELL", mark=0.0099)
    _macd_div(mon, mc)
    got = mon.manage_position(dict(pos))
    check("Manual harian v1.5.35: divergensi MACD profit +$0,10 -> "
          "tetap tutup 60% (qty 3000 dari 5000)",
          got is True and len(mc.close_calls) == 1
          and mc.close_calls[0].get("quantity") == "3000",
          "close=%s" % (mc.close_calls,))
    logging.disable(logging.NOTSET)


def test_harian_potong_setengah_risiko():
    """v1.5.51 (perintah Ayah 1 Des 2026 11:06 WIB — kasus INXUSDT
    1 Des 2026: rugi merayap tanpa sinyal tutup manual): posisi
    harian berumur >= 3 mnt, qty masih >= 90% qty_open dan floating
    PnL <= -0,5x risiko (kunci harian_potongan_risiko_pct = 0,5)
    ditutup PENUH via market; di atas ambang, sebelum 3 mnt, atau
    qty sudah < 90% -> ditahan; mode normal tidak memakai aturan
    ini (sudah punya penjaga rugi -$0,50)."""
    import logging
    logging.disable(logging.CRITICAL)
    # Kunci baru terketik di _base_cfg (pelajaran v1.5.7).
    mon0, mc0, pos0 = _harian_mon_pos(tempfile.mkdtemp(), 10, 0.10)
    check("Potong v1.5.51: harian_potongan_risiko_pct float == 0,5",
          isinstance(mon0.cfg["harian_potongan_risiko_pct"], float)
          and mon0.cfg["harian_potongan_risiko_pct"] == 0.5)
    # (a) Rugi -$0,70 (di bawah -0,5x risiko $1,00) -> tutup PENUH.
    mon, mc, pos = _harian_mon_pos(tempfile.mkdtemp(), 10, -0.70)
    got = mon.manage_position(dict(pos))
    check("Potong v1.5.51: rugi -$0,70 <= -0,5x risiko -> tutup PENUH "
          "(qty 5000)",
          got is True and len(mc.close_calls) == 1
          and mc.close_calls[0].get("quantity") == "5000",
          "close=%s" % (mc.close_calls,))
    # (b) Tepat di ambang (-$0,50) -> tutup juga (<=).
    mon, mc, pos = _harian_mon_pos(tempfile.mkdtemp(), 10, -0.50)
    got = mon.manage_position(dict(pos))
    check("Potong v1.5.51: rugi tepat -$0,50 (ambang) -> tutup PENUH",
          got is True and len(mc.close_calls) == 1
          and mc.close_calls[0].get("quantity") == "5000",
          "close=%s" % (mc.close_calls,))
    # (c) Di atas ambang (-$0,49) -> ditahan (safety net 1,2x juga
    # tidak kena; klines mock datar, jadi tidak ada pemicu manual).
    mon, mc, pos = _harian_mon_pos(tempfile.mkdtemp(), 10, -0.49)
    check("Potong v1.5.51: rugi -$0,49 di atas ambang -> ditahan",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    # (d) Umur 2 mnt (< 3) -> ditahan walau rugi -$0,70.
    mon, mc, pos = _harian_mon_pos(tempfile.mkdtemp(), 2, -0.70)
    check("Potong v1.5.51: umur 2 mnt -> ditahan walau rugi -$0,70",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    # (e) Qty tinggal 40% (TP1/parsial sudah kena) -> ditahan.
    mon, mc, pos = _harian_mon_pos(tempfile.mkdtemp(), 10, -0.70,
                                   qty=2000.0, qty_open=5000.0)
    check("Potong v1.5.51: qty 40% < 90% qty_open -> ditahan",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    # (f) Mode NORMAL tidak memakai aturan ini: risiko $0,40 ->
    # ambang harian -$0,20 akan memotong rugi -$0,30, tapi posisi
    # normal ditahan (penjaga rugi normal -$0,50 juga tidak kena).
    import datetime as _dt
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc, _logger())
    mon.state["positions"]["TESTUSDT"] = {
        "entry_time": _dt.datetime.now(M.WIB).isoformat(),
        "peak": -0.30, "breakeven_done": False, "risk_usdt": 0.40}
    mc.positions = [_mock_position(pnl=-0.30, mark=0.0102)]
    pos = {"symbol": "TESTUSDT", "side": "SELL", "entry": 0.0100,
           "qty": 1000.0, "mark": 0.0102, "pnl": -0.30, "leverage": 20}
    check("Potong v1.5.51: mode normal rugi -$0,30 (ambang harian "
          "-$0,20) -> ditahan",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    logging.disable(logging.NOTSET)


def test_load_config_v1551_keys():
    """v1.5.51 (pelajaran v1.5.8): kunci harian_potongan_risiko_pct
    WAJIB dinormalisasi di load_config — tanpa ini nilai string
    dari DEFAULTS/config.ini/env membuat perbandingan PnL melempar
    TypeError tiap tick."""
    import logging
    import configparser
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    ini_path = os.path.join(tmp, "config.ini")
    cp = configparser.ConfigParser()
    cp["binance"] = {"api_key": "K", "api_secret": "S",
                     "base_url": "https://demo-fapi.binance.com",
                     "recv_window": "5000"}
    mon_sec = {}
    for k, v in M.DEFAULTS.items():
        if k in ("base_url", "recv_window", "log_dir", "state_file",
                 "sim_log"):
            continue
        mon_sec[k] = str(v)
    cp["monitor"] = mon_sec
    cp["paths"] = {"log_dir": "logs", "state_file": "state.json",
                   "sim_log": "sim-50-usdt.md"}
    with open(ini_path, "w", encoding="utf-8") as f:
        cp.write(f)
    cfg = M.load_config(ini_path)
    check("load_config v1.5.51: harian_potongan_risiko_pct float == 0,5",
          isinstance(cfg["harian_potongan_risiko_pct"], float)
          and cfg["harian_potongan_risiko_pct"] == 0.5)
    check("load_config v1.5.51: harian_manual_close_full_loss_usdt "
          "tetap float 0,00",
          isinstance(cfg["harian_manual_close_full_loss_usdt"], float)
          and cfg["harian_manual_close_full_loss_usdt"] == 0.00)
    logging.disable(logging.NOTSET)


def test_inherited_entry_time_from_api():
    """v1.5.36 (perintah Ayah 28 Nov 2026 13:06 WIB): entry_time
    posisi warisan diambil dari riwayat fill API — transisi
    kuantitas 0 -> positif TERAKHIR; reconcile sesudahnya
    menjumlah SEMUA fill posisi itu termasuk parsial pra-redeploy
    (kasus SKYAI 28 Nov 2026: TUTUP monitor +0,03 padahal total
    -0,44 karena jendela mulai sesudah parsial)."""
    import datetime as _dt
    import logging
    logging.disable(logging.CRITICAL)
    mon, mc, pos = _harian_mon_pos(tempfile.mkdtemp(), 10, 0.10)
    t0 = M.ts_ms() - 60 * 60000
    t1 = M.ts_ms() - 30 * 60000
    # (a) Helper menemukan entry dari urutan fill.
    mc.user_trades = lambda symbol, start_time=None, limit=50: [
        {"orderId": 1, "time": t0, "price": "0.0100",
         "realizedPnl": "0", "commission": "0.03", "buyer": True,
         "side": "SELL", "qty": "5000"},
        {"orderId": 2, "time": t1, "price": "0.0102",
         "realizedPnl": "-0.44", "commission": "0.03", "buyer": False,
         "side": "BUY", "qty": "3000"}]
    got = mon._entry_time_from_api("TESTUSDT", "SELL")
    check("Warisan v1.5.36: entry_time dari API = waktu fill entry",
          got == t0, "got=%s t0=%s" % (got, t0))
    # (b) Dua posisi berurutan simbol sama -> entry posisi TERAKHIR.
    t2 = M.ts_ms() - 20 * 60000
    t3 = M.ts_ms() - 10 * 60000
    mc.user_trades = lambda symbol, start_time=None, limit=50: [
        {"orderId": 1, "time": t0, "price": "0.0100",
         "realizedPnl": "0", "commission": "0.03", "buyer": True,
         "side": "SELL", "qty": "5000"},
        {"orderId": 2, "time": t1, "price": "0.0098",
         "realizedPnl": "0.50", "commission": "0.03", "buyer": False,
         "side": "BUY", "qty": "5000"},
        {"orderId": 3, "time": t2, "price": "0.0100",
         "realizedPnl": "0", "commission": "0.03", "buyer": True,
         "side": "SELL", "qty": "4000"},
        {"orderId": 4, "time": t3, "price": "0.0102",
         "realizedPnl": "-0.10", "commission": "0.03", "buyer": False,
         "side": "BUY", "qty": "1000"}]
    got = mon._entry_time_from_api("TESTUSDT", "SELL")
    check("Warisan v1.5.36: dua posisi berurutan -> entry posisi "
          "terakhir, bukan yang pertama",
          got == t2, "got=%s t2=%s" % (got, t2))
    # (c) Kasus SKYAI end-to-end: state kosong (sesudah redeploy),
    # entry_time dipulihkan dari API, reconcile menjumlah entry +
    # parsial + akhir (net -0,38 gross - 0,08 fee = -0,46).
    tmp = tempfile.mkdtemp()
    mon2 = M.Monitor(_harian_cfg(tmp), MockClient(), _logger())
    mc2 = mon2.client
    t4 = M.ts_ms() - 5 * 60000
    fills = [
        {"orderId": 1, "time": t0, "price": "0.0100",
         "realizedPnl": "0", "commission": "0.03", "buyer": True,
         "side": "SELL", "qty": "5000"},
        {"orderId": 2, "time": t1, "price": "0.0102",
         "realizedPnl": "-0.44", "commission": "0.03", "buyer": False,
         "side": "BUY", "qty": "3000"},
        {"orderId": 3, "time": t4, "price": "0.0095",
         "realizedPnl": "0.06", "commission": "0.02", "buyer": False,
         "side": "BUY", "qty": "2000"}]

    def _trades_win(symbol, start_time=None, limit=50):
        """Tiruan userTrades yang menghormati start_time seperti API."""
        out = list(fills)
        if start_time:
            out = [t for t in out if int(t["time"]) >= start_time]
        return out

    mc2.user_trades = _trades_win
    entry_ms = mon2._entry_time_from_api("TESTUSDT", "SELL")
    check("Warisan v1.5.36: entry dipulihkan dari API sebelum reconcile",
          entry_ms == t0, "entry_ms=%s t0=%s" % (entry_ms, t0))
    st = {"entry_time": _dt.datetime.fromtimestamp(
              entry_ms / 1000, tz=M.WIB).isoformat(),
          "peak": 0.0, "breakeven_done": False, "harian": True,
          "sl_price": 0.0099, "entry_price": 0.0100,
          "qty": 2000.0, "side": "SELL"}
    mon2.state["positions"]["TESTUSDT"] = dict(st)
    mc2.positions = []
    bal_before = mon2.state["virtual_balance"]
    mon2.reconcile_closed(set())
    check("Warisan v1.5.36: reconcile menjumlah parsial pra-redeploy "
          "(net -0,46, bukan hanya kaki akhir +0,04)",
          "TESTUSDT" not in mon2.state["positions"]
          and round(mon2.state["virtual_balance"] - bal_before, 2) == -0.46,
          "delta=%s" % (mon2.state["virtual_balance"] - bal_before,))
    # (d) API gagal / kosong -> None, tanpa raise (fallback ke waktu
    # pertama terlihat di tick).
    mc.user_trades = lambda symbol, start_time=None, limit=50: (
        (_ for _ in ()).throw(Exception("boom")))
    check("Warisan v1.5.36: userTrades gagal -> None, tidak raise",
          mon._entry_time_from_api("TESTUSDT", "SELL") is None)
    mc.user_trades = lambda symbol, start_time=None, limit=50: []
    check("Warisan v1.5.36: tanpa fill -> None",
          mon._entry_time_from_api("TESTUSDT", "SELL") is None)
    logging.disable(logging.NOTSET)


def test_reconcile_partial_plus_final():
    """v1.5.29 (akuntansi): net TUTUP akhir = total realised — fill
    TP1 parsial + fill tutup akhir dijumlah dalam SATU baris TUTUP
    (reconcile_closed menjumlah semua fill penutup yang belum
    tercatat sejak entry, termasuk fill parsial)."""
    import logging
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tmp, False), mc, _logger())
    now = M.ts_ms()
    st = {"entry_time": "2026-11-25T10:00:00+07:00", "peak": 0.0,
          "breakeven_done": False, "entry_price": 0.0100, "qty": 1000.0,
          "side": "SELL"}
    mon.state["positions"]["TESTUSDT"] = dict(st)
    mc.user_trades = lambda symbol, start_time=None, limit=50: [
        {"orderId": 1, "time": now, "price": "0.0100",
         "realizedPnl": "0", "commission": "0.02", "buyer": True},
        {"orderId": 2, "time": now + 1, "price": "0.0095",
         "realizedPnl": "0.48", "commission": "0.01", "buyer": False},
        {"orderId": 3, "time": now + 2, "price": "0.0098",
         "realizedPnl": "-0.20", "commission": "0.01", "buyer": True}]
    bal0 = mon.state["virtual_balance"]
    mon.reconcile_closed(set())
    # gross +0,28 (0,48 - 0,20) - fee 0,04 (entry 0,02 + 2 tutup)
    # = bersih +0,24 dalam satu TUTUP.
    check("Reconcile v1.5.29: TUTUP = parsial +0,48 + akhir -0,20 - fee "
          "0,04 = +0,24",
          abs(mon.state["virtual_balance"] - (bal0 + 0.24)) < 1e-9,
          "saldo=%s" % mon.state["virtual_balance"])
    check("Reconcile v1.5.29: posisi hilang dari state sesudah tutup penuh",
          "TESTUSDT" not in mon.state["positions"])
    with open(os.path.join(tmp, "sim-50-usdt.md"), encoding="utf-8") as f:
        # _append_sim_row menulis 2 baris per tutup (baris tabel + baris
        # prosa) — hitung hanya baris tabel (diawali "| ").
        rows = [ln for ln in f if ln.startswith("| ")
                and "TESTUSDT" in ln]
    check("Reconcile v1.5.29: tepat SATU baris tabel sim log untuk tutup ini",
          len(rows) == 1, "rows=%d" % len(rows))
    logging.disable(logging.NOTSET)


def test_stale_close_reconciled_before_open():
    """v1.5.31 (lubang 1, kasus AVAAI 26 Nov 2026): posisi tutup
    sesudah bacaan posisi terakhir tapi sebelum open — open_position
    merekonsiliasi dulu tutup lamanya; entry_time lama TIDAK ditimpa
    sebelum TUTUP tercatat."""
    import logging
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tmp, False), mc, _logger())
    mon.filters["TESTUSDT"] = {"tickSize": 0.0001, "stepSize": 1,
                               "minQty": 1, "minNotional": 5}
    now = M.ts_ms()
    setup = {"symbol": "TESTUSDT", "side": "SELL", "entry": 0.0095,
             "tp": 0.0090, "sl": 0.0100, "qty": 1000, "score": 85,
             "alasan": "uji"}
    # Tutup lama rugi barusan -> TUTUP tercatat, lalu open DITOLAK
    # jeda 30 mnt (bukan dibuka lagi dalam tick yang sama).
    st = {"entry_time": "2026-11-26T01:55:00+07:00", "peak": 0.0,
          "breakeven_done": False, "entry_price": 0.0100, "qty": 1000.0,
          "side": "BUY"}
    mon.state["positions"]["TESTUSDT"] = dict(st)
    mc.user_trades = lambda symbol, start_time=None, limit=50: [
        {"orderId": 1, "time": now - 60000, "price": "0.0100",
         "realizedPnl": "0", "commission": "0.01", "buyer": True},
        {"orderId": 2, "time": now, "price": "0.0095",
         "realizedPnl": "-0.80", "commission": "0.01", "buyer": False}]
    bal0 = mon.state["virtual_balance"]
    check("Lubang 1: open ditolak sesudah tutup lama (jeda 30 mnt)",
          mon.open_position(dict(setup)) is False
          and len([c for c in mc.place_calls
                   if c.get("type") == "MARKET"]) == 0)
    check("Lubang 1: TUTUP lama tercatat (-0,80 - fee 0,02 = -0,82)",
          abs(mon.state["virtual_balance"] - (bal0 - 0.82)) < 1e-9,
          "saldo=%s" % mon.state["virtual_balance"])
    check("Lubang 1: jeda re-entry rugi di-seed dari tutup lama",
          mon._in_loss_cooldown("TESTUSDT"))
    with open(os.path.join(tmp, "sim-50-usdt.md"), encoding="utf-8") as f:
        rows = [ln for ln in f if ln.startswith("| ")
                and "TESTUSDT" in ln]
    check("Lubang 1: tepat SATU baris sim log untuk tutup lama",
          len(rows) == 1, "rows=%d" % len(rows))
    # Tutup lama yang SUDAH lama (menang, 2 jam lalu) -> open jalan.
    mc2 = MockClient()
    mon2 = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc2, _logger())
    mon2.filters["TESTUSDT"] = {"tickSize": 0.0001, "stepSize": 1,
                                "minQty": 1, "minNotional": 5}
    mon2.state["positions"]["TESTUSDT"] = dict(st)
    mc2.user_trades = lambda symbol, start_time=None, limit=50: [
        {"orderId": 2, "time": now - 2 * 3600 * 1000, "price": "0.0105",
         "realizedPnl": "0.50", "commission": "0.01", "buyer": False}]
    bal2 = mon2.state["virtual_balance"]
    check("Lubang 1: tutup lama (menang 2 jam lalu) tidak menghalangi open",
          mon2.open_position(dict(setup)) is True
          and len([c for c in mc2.place_calls
                   if c.get("type") == "LIMIT"]) == 1)
    check("Lubang 1: TUTUP lama (+0,49) tercatat, saldo naik",
          abs(mon2.state["virtual_balance"] - (bal2 + 0.49)) < 1e-9,
          "saldo=%s" % mon2.state["virtual_balance"])
    # v1.7.7: entry Normal kini LIMIT — simulasikan fill, baru posisi
    # tercatat dengan entry_time baru (bukan yang lama).
    mc2.positions = [{"symbol": "TESTUSDT", "positionAmt": "-1000",
                      "entryPrice": "0.0095", "markPrice": "0.0095",
                      "unRealizedProfit": "0.00", "leverage": "20"}]
    mon2._check_pending_entries()
    check("Lubang 1: entry_time baru menimpa yang lama sesudah tercatat",
          mon2.state["positions"]["TESTUSDT"]["entry_time"]
          != "2026-11-26T01:55:00+07:00")
    logging.disable(logging.NOTSET)


def test_pending_close_retry_then_recorded():
    """v1.5.31 (lubang 2): tutup tanpa fill terbaca TIDAK dibuang —
    masuk pending_close, re-entry ditahan 30 mnt, lalu tercatat
    begitu fill terbaca di tick berikut."""
    import logging
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tmp, False), mc, _logger())
    now = M.ts_ms()
    st = {"entry_time": "2026-11-26T01:55:00+07:00", "peak": 0.0,
          "breakeven_done": False, "entry_price": 0.0100, "qty": 1000.0,
          "side": "BUY"}
    mon.state["positions"]["TESTUSDT"] = dict(st)
    mc.user_trades = lambda symbol, start_time=None, limit=50: []
    bal0 = mon.state["virtual_balance"]
    mon.reconcile_closed(set())
    check("Pending: posisi masuk pending_close, bukan hilang diam-diam",
          "TESTUSDT" in mon.state.get("pending_close", {})
          and "TESTUSDT" not in mon.state["positions"])
    check("Pending: jeda 30 mnt di-seed segera",
          mon._in_close_cooldown("TESTUSDT"))
    check("Pending: saldo BELUM berubah (belum tercatat)",
          abs(mon.state["virtual_balance"] - bal0) < 1e-9)
    check("Pending: open ditolak selama menunggu fill",
          mon.open_position({"symbol": "TESTUSDT", "side": "SELL",
                             "entry": 0.0095, "tp": 0.0090, "sl": 0.0100,
                             "qty": 1000, "score": 85, "alasan": "uji"})
          is False)
    mc.user_trades = lambda symbol, start_time=None, limit=50: [
        {"orderId": 2, "time": now, "price": "0.0095",
         "realizedPnl": "-0.80", "commission": "0.01", "buyer": False}]
    mon.reconcile_closed(set())
    check("Pending: TUTUP tercatat begitu fill terbaca (-0,81)",
          abs(mon.state["virtual_balance"] - (bal0 - 0.81)) < 1e-9,
          "saldo=%s" % mon.state["virtual_balance"])
    check("Pending: catatan pending hilang sesudah tercatat",
          "TESTUSDT" not in mon.state.get("pending_close", {}))
    with open(os.path.join(tmp, "sim-50-usdt.md"), encoding="utf-8") as f:
        rows = [ln for ln in f if ln.startswith("| ")
                and "TESTUSDT" in ln]
    check("Pending: tepat SATU baris sim log untuk tutup ini",
          len(rows) == 1, "rows=%d" % len(rows))
    logging.disable(logging.NOTSET)


def test_pending_close_exhaustion_seeds_cooldowns():
    """v1.5.31 (lubang 2): sesudah 5 percobaan tanpa fill, tutup
    ditutup sebagai 'tanpa fill terbaca' + KEDUA cooldown di-seed
    (fail-safe) — simbol tidak langsung bisa dibuka lagi."""
    import logging
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tmp, False), mc, _logger())
    st = {"entry_time": "2026-11-26T01:55:00+07:00", "peak": 0.0,
          "breakeven_done": False, "entry_price": 0.0100, "qty": 1000.0,
          "side": "BUY"}
    mon.state["positions"]["TESTUSDT"] = dict(st)
    mc.user_trades = lambda symbol, start_time=None, limit=50: []
    bal0 = mon.state["virtual_balance"]
    for _ in range(5):
        mon.reconcile_closed(set())
    check("Exhaust: pending hilang sesudah 5 percobaan",
          "TESTUSDT" not in mon.state.get("pending_close", {})
          and "TESTUSDT" not in mon.state["positions"])
    check("Exhaust: jeda 30 mnt di-seed",
          mon._in_close_cooldown("TESTUSDT"))
    check("Exhaust: jeda re-entry rugi di-seed (fail-safe)",
          mon._in_loss_cooldown("TESTUSDT"))
    check("Exhaust: open ditolak",
          mon.open_position({"symbol": "TESTUSDT", "side": "SELL",
                             "entry": 0.0095, "tp": 0.0090, "sl": 0.0100,
                             "qty": 1000, "score": 85, "alasan": "uji"})
          is False)
    check("Exhaust: saldo tidak berubah (tidak ada TUTUP)",
          abs(mon.state["virtual_balance"] - bal0) < 1e-9)
    logging.disable(logging.NOTSET)


def test_open_position_fail_closed_on_positions_error():
    """v1.5.31 (lubang 3): positionRisk gagal -> open_position MENOLAK
    (fail-closed). Dulu fail-open: held = set() kosong."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()

    def _boom(symbol=None):
        """Stub position_risk yang selalu melempar BinanceApiError, untuk menguji open_position fail-closed saat posisi tidak bisa dibaca."""
        raise M.BinanceApiError(500, -1001, "positionRisk boom")
    mc.position_risk = _boom
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc, _logger())
    mon.filters["TESTUSDT"] = {"tickSize": 0.0001, "stepSize": 1,
                               "minQty": 1, "minNotional": 5}
    setup = {"symbol": "TESTUSDT", "side": "SELL", "entry": 0.0100,
             "tp": 0.0095, "sl": 0.0105, "qty": 1000, "score": 85,
             "alasan": "uji"}
    check("Fail-closed: open ditolak bila posisi tidak bisa dibaca",
          mon.open_position(dict(setup)) is False
          and len(mc.place_calls) == 0)
    logging.disable(logging.NOTSET)


def test_pending_fill_keeps_earliest_entry_time():
    """v1.5.31 (lubang 1, jalur fill harian): limit terisi saat state
    masih punya entry lama — entry_time terawal dipertahankan supaya
    tutup lama ikut tercatat saat posisi ini tutup."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_harian_cfg(tempfile.mkdtemp()), mc, _logger())
    mon.filters["TESTUSDT"] = {"tickSize": 0.0001, "stepSize": 1,
                               "minQty": 1, "minNotional": 5}
    old_entry = "2026-11-26T01:55:00+07:00"
    mon.state["positions"]["TESTUSDT"] = {
        "entry_time": old_entry, "peak": 0.0, "breakeven_done": False,
        "entry_price": 0.0100, "qty": 1000.0, "side": "BUY"}
    mon.state.setdefault("pending_entries", {})["TESTUSDT"] = {
        "side": "BUY", "qty": 5000.0, "price": 0.0100,
        "order_id": 999001, "placed_ms": M.ts_ms() - 60000,
        "tp1_price": 0.0101, "tp2_price": 0.0102, "tp1_qty": 2000.0,
        "sl_price": 0.0099, "risk_usdt": 1.0, "margin_usdt": 10.0,
        "sl_dist": 0.0001}
    mc.positions = [{"symbol": "TESTUSDT", "positionAmt": "5000",
                     "entryPrice": "0.0100", "markPrice": "0.0100",
                     "unRealizedProfit": "0.00", "leverage": "20"}]
    mon._check_pending_entries()
    st = mon.state["positions"].get("TESTUSDT")
    check("Fill: entry_time terawal dipertahankan",
          st is not None and st.get("entry_time") == old_entry)
    check("Fill: posisi baru tetap berflag harian + TP2/SL terpasang",
          st is not None and st.get("harian") is True
          and len([o for o in mc._algo_orders
                   if o.get("algoStatus") == "NEW"]) == 2)
    logging.disable(logging.NOTSET)


def test_pending_close_retry_while_reopened():
    """v1.5.31 (lubang 2): retry pending saat simbol sudah terbuka
    lagi (posisi baru) — hanya fill SEBELUM first_seen_ms yang
    dihitung; fill posisi baru tidak tercampur dan tidak ditandai
    seen."""
    import logging
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tmp, False), mc, _logger())
    now = M.ts_ms()
    t0 = now - 60000
    st = {"entry_time": "2026-11-26T01:55:00+07:00", "peak": 0.0,
          "breakeven_done": False, "entry_price": 0.0100, "qty": 1000.0,
          "side": "BUY"}
    mon.state.setdefault("pending_close", {})["TESTUSDT"] = {
        "st": dict(st), "attempts": 1, "first_seen_ms": t0}
    mc.user_trades = lambda symbol, start_time=None, limit=50: [
        {"orderId": 2, "time": t0 - 1000, "price": "0.0095",
         "realizedPnl": "-0.80", "commission": "0.01", "buyer": False},
        {"orderId": 9, "time": t0 + 1000, "price": "0.0100",
         "realizedPnl": "0", "commission": "0.05", "buyer": True}]
    bal0 = mon.state["virtual_balance"]
    mon.reconcile_closed({"TESTUSDT"})
    check("Retry-while-open: hanya fill tutup lama dihitung (-0,81)",
          abs(mon.state["virtual_balance"] - (bal0 - 0.81)) < 1e-9,
          "saldo=%s" % mon.state["virtual_balance"])
    check("Retry-while-open: catatan pending hilang sesudah tercatat",
          "TESTUSDT" not in mon.state.get("pending_close", {}))
    check("Retry-while-open: fill entry posisi baru TIDAK ditandai seen",
          ("TESTUSDT|9|%d|tanpa-id" % (t0 + 1000))
          not in mon.state["seen_trades"])
    check("Retry-while-open: fill tutup lama ditandai seen",
          ("TESTUSDT|2|%d|tanpa-id" % (t0 - 1000))
          in mon.state["seen_trades"])
    logging.disable(logging.NOTSET)


def test_reconcile_dedup_husdt_16_fills():
    """v1.5.53 (dedup, kasus HUSDT 1 Des 2026): satu order tutup
    terisi 16 bagian di milidetik yang sama (id trade berbeda) —
    ke-16 fill masuk jumlah TUTUP; dulu kunci symbol|orderId|time
    melipatnya jadi satu fill (-1,38 jadi -0,13)."""
    import logging
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tmp, False), mc, _logger())
    now = M.ts_ms()
    st = {"entry_time": "2026-12-01T05:00:00+07:00", "peak": 0.0,
          "breakeven_done": False, "entry_price": 0.0100, "qty": 1000.0,
          "side": "BUY"}
    mon.state["positions"]["HUSDTUSDT"] = dict(st)
    fills = [{"orderId": 1, "id": 1000, "time": now - 60000,
              "price": "0.0100", "realizedPnl": "0",
              "commission": "0.02", "buyer": True}]
    for i in range(15):
        fills.append({"orderId": 7, "id": 1001 + i, "time": now,
                      "price": "0.0095", "realizedPnl": "-0.09",
                      "commission": "0.01", "buyer": False})
    fills.append({"orderId": 7, "id": 1016, "time": now,
                  "price": "0.0095", "realizedPnl": "-0.03",
                  "commission": "0.01", "buyer": False})
    mc.user_trades = lambda symbol, start_time=None, limit=50: fills
    bal0 = mon.state["virtual_balance"]
    mon.reconcile_closed(set())
    # gross -1,38 (15x -0,09 + -0,03) - fee 0,18 (entry 0,02 + 16x 0,01)
    # = bersih -1,56 dalam satu TUTUP.
    check("Dedup v1.5.53: 16 fill satu order di ms sama SEMUA dihitung "
          "(-1,38 - fee 0,18 = -1,56)",
          abs(mon.state["virtual_balance"] - (bal0 - 1.56)) < 1e-9,
          "saldo=%s" % mon.state["virtual_balance"])
    check("Dedup v1.5.53: ke-16 fill tutup ditandai seen (id berbeda)",
          len([k for k in mon.state["seen_trades"]
               if k.startswith("HUSDTUSDT|7|")]) == 16,
          "seen=%s" % mon.state["seen_trades"])
    with open(os.path.join(tmp, "sim-50-usdt.md"), encoding="utf-8") as f:
        rows = [ln for ln in f if ln.startswith("| ")
                and "HUSDTUSDT" in ln]
    check("Dedup v1.5.53: tepat SATU baris tabel sim log untuk tutup ini",
          len(rows) == 1, "rows=%d" % len(rows))
    logging.disable(logging.NOTSET)


def test_reconcile_dedup_duplicate_id_once():
    """v1.5.53 (dedup): fill yang sama (id trade sama) — baik
    dikembalikan dua kali oleh userTrades maupun sudah ditandai seen
    sebelumnya — tetap dihitung sekali."""
    import logging
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tmp, False), mc, _logger())
    now = M.ts_ms()
    st = {"entry_time": "2026-12-01T05:00:00+07:00", "peak": 0.0,
          "breakeven_done": False, "entry_price": 0.0100, "qty": 1000.0,
          "side": "BUY"}
    mon.state["positions"]["TESTUSDT"] = dict(st)
    fill = {"orderId": 7, "id": 2001, "time": now, "price": "0.0095",
            "realizedPnl": "-0.50", "commission": "0.01", "buyer": False}
    other = {"orderId": 7, "id": 2002, "time": now, "price": "0.0095",
             "realizedPnl": "-0.20", "commission": "0.01", "buyer": False}
    # userTrades mengembalikan fill yang sama dua kali (tumpang tindih
    # halaman) + satu fill lain di ms yang sama.
    mc.user_trades = lambda symbol, start_time=None, limit=50: [
        dict(fill), dict(fill), dict(other)]
    bal0 = mon.state["virtual_balance"]
    mon.reconcile_closed(set())
    # gross -0,70 (-0,50 + -0,20, duplikat tidak dihitung) - fee 0,02.
    check("Dedup v1.5.53: fill duplikat (id sama) dihitung sekali "
          "(-0,70 - fee 0,02 = -0,72)",
          abs(mon.state["virtual_balance"] - (bal0 - 0.72)) < 1e-9,
          "saldo=%s" % mon.state["virtual_balance"])
    # Fill yang sudah ditandai seen sebelum reconcile dilewati.
    mc2 = MockClient()
    mon2 = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc2, _logger())
    mon2.state["positions"]["TESTUSDT"] = dict(st)
    mon2.state["seen_trades"] = ["TESTUSDT|7|%d|2001" % now]
    mc2.user_trades = lambda symbol, start_time=None, limit=50: [
        dict(fill), dict(other)]
    bal2 = mon2.state["virtual_balance"]
    mon2.reconcile_closed(set())
    check("Dedup v1.5.53: fill yang sudah seen dilewati (hanya -0,20 "
          "- fee 0,01 = -0,21)",
          abs(mon2.state["virtual_balance"] - (bal2 - 0.21)) < 1e-9,
          "saldo=%s" % mon2.state["virtual_balance"])
    logging.disable(logging.NOTSET)


def test_reconcile_dedup_different_orders_same_ms():
    """v1.5.53 (dedup, kasus DEXE 1 Des 2026): dua fill order BERBEDA
    di milidetik yang sama tetap dihitung keduanya — dulu yang kedua
    (-0,69) terbuang karena orderId+time-nya sama dengan yang pertama
    bila orderId-nya sama; di sini order berbeda, ms sama."""
    import logging
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tmp, False), mc, _logger())
    now = M.ts_ms()
    st = {"entry_time": "2026-12-01T05:00:00+07:00", "peak": 0.0,
          "breakeven_done": False, "entry_price": 0.0100, "qty": 1000.0,
          "side": "BUY"}
    mon.state["positions"]["TESTUSDT"] = dict(st)
    mc.user_trades = lambda symbol, start_time=None, limit=50: [
        {"orderId": 1, "id": 3001, "time": now - 60000, "price": "0.0100",
         "realizedPnl": "0", "commission": "0.02", "buyer": True},
        {"orderId": 5, "id": 3002, "time": now, "price": "0.0095",
         "realizedPnl": "-0.03", "commission": "0.01", "buyer": False},
        {"orderId": 6, "id": 3003, "time": now, "price": "0.0095",
         "realizedPnl": "-0.69", "commission": "0.01", "buyer": False}]
    bal0 = mon.state["virtual_balance"]
    mon.reconcile_closed(set())
    # gross -0,72 (-0,03 + -0,69) - fee 0,04 = bersih -0,76.
    check("Dedup v1.5.53: dua order berbeda di ms sama dihitung keduanya "
          "(-0,72 - fee 0,04 = -0,76)",
          abs(mon.state["virtual_balance"] - (bal0 - 0.76)) < 1e-9,
          "saldo=%s" % mon.state["virtual_balance"])
    logging.disable(logging.NOTSET)


def test_reconcile_dedup_tp1_plus_final():
    """v1.5.53 (regresi v1.5.29): TUTUP satu trade utuh = TP1 parsial
    + tutup sisa dalam SATU baris, kini dengan id trade dan kedua
    fill penutup di milidetik yang sama — perilaku lama tetap benar."""
    import logging
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tmp, False), mc, _logger())
    now = M.ts_ms()
    st = {"entry_time": "2026-11-25T10:00:00+07:00", "peak": 0.0,
          "breakeven_done": False, "entry_price": 0.0100, "qty": 1000.0,
          "side": "SELL"}
    mon.state["positions"]["TESTUSDT"] = dict(st)
    mc.user_trades = lambda symbol, start_time=None, limit=50: [
        {"orderId": 1, "id": 4001, "time": now, "price": "0.0100",
         "realizedPnl": "0", "commission": "0.02", "buyer": True},
        {"orderId": 2, "id": 4002, "time": now + 1, "price": "0.0095",
         "realizedPnl": "0.48", "commission": "0.01", "buyer": False},
        {"orderId": 3, "id": 4003, "time": now + 1, "price": "0.0098",
         "realizedPnl": "-0.20", "commission": "0.01", "buyer": True}]
    bal0 = mon.state["virtual_balance"]
    mon.reconcile_closed(set())
    # gross +0,28 (0,48 - 0,20) - fee 0,04 = bersih +0,24.
    check("Dedup v1.5.53: TP1 + tutup akhir di ms sama = +0,24",
          abs(mon.state["virtual_balance"] - (bal0 + 0.24)) < 1e-9,
          "saldo=%s" % mon.state["virtual_balance"])
    with open(os.path.join(tmp, "sim-50-usdt.md"), encoding="utf-8") as f:
        rows = [ln for ln in f if ln.startswith("| ")
                and "TESTUSDT" in ln]
    check("Dedup v1.5.53: tepat SATU baris tabel sim log untuk tutup ini",
          len(rows) == 1, "rows=%d" % len(rows))
    logging.disable(logging.NOTSET)


def test_reconcile_dedup_tanpa_id_fallback():
    """v1.5.53 (fallback): fill tanpa field id memakai penanda
    "tanpa-id" — perilakunya sama seperti kunci lama: dua fill satu
    order di ms sama terlipat, fill di ms berbeda dihitung."""
    import logging
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tmp, False), mc, _logger())
    now = M.ts_ms()
    st = {"entry_time": "2026-12-01T05:00:00+07:00", "peak": 0.0,
          "breakeven_done": False, "entry_price": 0.0100, "qty": 1000.0,
          "side": "BUY"}
    mon.state["positions"]["TESTUSDT"] = dict(st)
    mc.user_trades = lambda symbol, start_time=None, limit=50: [
        {"orderId": 1, "time": now - 60000, "price": "0.0100",
         "realizedPnl": "0", "commission": "0.02", "buyer": True},
        {"orderId": 7, "time": now, "price": "0.0095",
         "realizedPnl": "-0.50", "commission": "0.01", "buyer": False},
        {"orderId": 7, "time": now, "price": "0.0095",
         "realizedPnl": "-0.20", "commission": "0.01", "buyer": False},
        {"orderId": 7, "time": now + 1, "price": "0.0095",
         "realizedPnl": "-0.10", "commission": "0.01", "buyer": False}]
    bal0 = mon.state["virtual_balance"]
    mon.reconcile_closed(set())
    # gross -0,60 (-0,50 + -0,10; -0,20 terlipat) - fee 0,04.
    check("Dedup v1.5.53: tanpa id, fill satu order di ms sama terlipat "
          "(-0,60 - fee 0,04 = -0,64)",
          abs(mon.state["virtual_balance"] - (bal0 - 0.64)) < 1e-9,
          "saldo=%s" % mon.state["virtual_balance"])
    check("Dedup v1.5.53: kunci fallback memakai penanda tanpa-id",
          ("TESTUSDT|7|%d|tanpa-id" % now) in mon.state["seen_trades"]
          and ("TESTUSDT|7|%d|tanpa-id" % (now + 1))
          in mon.state["seen_trades"],
          "seen=%s" % mon.state["seen_trades"])
    logging.disable(logging.NOTSET)


def _iso_wib(ms):
    """Mengubah epoch ms menjadi string ISO zona WIB (untuk entry_time
    state posisi di tes)."""
    return M.datetime.fromtimestamp(ms / 1000, tz=M.WIB).isoformat()


def _user_trades_mulai(fills):
    """Mock userTrades yang meniru Binance: hanya kembalikan fill
    dengan time >= start_time (inklusif) bila start_time diisi.
    Mock lama mengabaikan start_time, sehingga bug jendela entry
    (v1.5.54) tidak tertangkap tes — mock ini yang membuktikannya.
    Daftar start_time yang diterima tersimpan di atribut terpanggil.
    """
    def _q(symbol, start_time=None, limit=50):
        """Kembalikan fill yang waktunya >= start_time (inklusif)."""
        _q.terpanggil.append(start_time)
        if start_time is None:
            return list(fills)
        return [t for t in fills if int(t.get("time", 0)) >= start_time]
    _q.terpanggil = []
    return _q


def test_reconcile_entry_fee_baru():
    """v1.5.54 (komisi entry): posisi buka-baru — fill entry
    (realizedPnl 0, commission 0,02) terjadi SEBELUM entry_time
    dicatat (now_wib saat posisi direkam), jadi jendela lama
    (start_time=entry_ms) melewatkannya. Dengan entry_order_id,
    TUTUP harus memotong komisi entry itu."""
    import logging
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tmp, False), mc, _logger())
    now = M.ts_ms()
    st = {"entry_time": _iso_wib(now - 30000), "entry_order_id": 5,
          "peak": 0.0, "breakeven_done": False, "entry_price": 0.0100,
          "qty": 1000.0, "side": "BUY"}
    mon.state["positions"]["TESTUSDT"] = dict(st)
    fills = [
        {"orderId": 5, "id": 5001, "time": now - 120000,
         "price": "0.0100", "realizedPnl": "0", "commission": "0.02",
         "buyer": True},
        {"orderId": 7, "id": 5002, "time": now, "price": "0.0105",
         "realizedPnl": "0.50", "commission": "0.01", "buyer": False}]
    q = _user_trades_mulai(fills)
    mc.user_trades = q
    bal0 = mon.state["virtual_balance"]
    mon.reconcile_closed(set())
    # gross +0,50 - fee 0,03 (entry 0,02 + tutup 0,01) = +0,47.
    # Perilaku lama (jendela mulai entry_ms): +0,49.
    check("Entry fee v1.5.54: komisi entry 0,02 terpotong (+0,50 - 0,03 "
          "= +0,47)",
          abs(mon.state["virtual_balance"] - (bal0 + 0.47)) < 1e-9,
          "saldo=%s" % mon.state["virtual_balance"])
    check("Entry fee v1.5.54: fill entry ditandai seen (orderId entry)",
          ("TESTUSDT|5|%d|5001" % (now - 120000))
          in mon.state["seen_trades"],
          "seen=%s" % mon.state["seen_trades"])
    entry_ms = int(M.datetime.fromisoformat(
        st["entry_time"]).timestamp() * 1000)
    check("Entry fee v1.5.54: jendela dimundurkan 15 mnt dari entry_ms",
          len(q.terpanggil) == 1
          and q.terpanggil[0] == entry_ms - M.ENTRY_FILL_LOOKBACK_MS,
          "start_time=%s" % (q.terpanggil,))
    logging.disable(logging.NOTSET)


def test_reconcile_entry_fee_tidak_bocor_posisi_lama():
    """v1.5.54 (anti-bocor): simbol yang sama pernah ditutup 10 menit
    lalu — fill entry + tutup posisi LAMA ada di dalam jendela mundur
    15 menit, tapi orderId-nya berbeda dari entry_order_id posisi
    baru, jadi TIDAK masuk TUTUP posisi baru."""
    import logging
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tmp, False), mc, _logger())
    now = M.ts_ms()
    st = {"entry_time": _iso_wib(now - 30000), "entry_order_id": 5,
          "peak": 0.0, "breakeven_done": False, "entry_price": 0.0100,
          "qty": 1000.0, "side": "BUY"}
    mon.state["positions"]["TESTUSDT"] = dict(st)
    fills = [
        {"orderId": 90, "id": 9001, "time": now - 660000,
         "price": "0.0100", "realizedPnl": "0", "commission": "0.01",
         "buyer": True},
        {"orderId": 91, "id": 9002, "time": now - 600000,
         "price": "0.0095", "realizedPnl": "-0.50", "commission": "0.01",
         "buyer": False},
        {"orderId": 5, "id": 5001, "time": now - 120000,
         "price": "0.0100", "realizedPnl": "0", "commission": "0.02",
         "buyer": True},
        {"orderId": 7, "id": 5002, "time": now, "price": "0.0103",
         "realizedPnl": "0.30", "commission": "0.01", "buyer": False}]
    mc.user_trades = _user_trades_mulai(fills)
    bal0 = mon.state["virtual_balance"]
    mon.reconcile_closed(set())
    # Hanya posisi baru: +0,30 - fee 0,03 = +0,27. Posisi lama
    # (-0,50 - fee 0,02 = -0,52) tidak boleh masuk.
    check("Entry fee v1.5.54: fill posisi lama TIDAK bocor (+0,30 - 0,03 "
          "= +0,27)",
          abs(mon.state["virtual_balance"] - (bal0 + 0.27)) < 1e-9,
          "saldo=%s" % mon.state["virtual_balance"])
    check("Entry fee v1.5.54: tidak ada fill orderId lama yang ditandai "
          "seen",
          not [k for k in mon.state["seen_trades"]
               if k.startswith("TESTUSDT|90|")
               or k.startswith("TESTUSDT|91|")],
          "seen=%s" % mon.state["seen_trades"])
    logging.disable(logging.NOTSET)


def test_reconcile_entry_fee_warisan():
    """v1.5.54 (warisan): entry_time = waktu fill entry itu sendiri
    (v1.5.36, tanpa entry_order_id) — fill entry sudah masuk jendela
    karena startTime Binance inklusif; perilaku lama dipertahankan
    dan komisi entry tetap terpotong."""
    import logging
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tmp, False), mc, _logger())
    now = M.ts_ms()
    st = {"entry_time": _iso_wib(now - 120000),
          "peak": 0.0, "breakeven_done": False, "entry_price": 0.0100,
          "qty": 1000.0, "side": "BUY"}
    mon.state["positions"]["TESTUSDT"] = dict(st)
    fills = [
        {"orderId": 5, "id": 5001, "time": now - 120000,
         "price": "0.0100", "realizedPnl": "0", "commission": "0.02",
         "buyer": True},
        {"orderId": 7, "id": 5002, "time": now, "price": "0.0096",
         "realizedPnl": "-0.40", "commission": "0.01", "buyer": False}]
    mc.user_trades = _user_trades_mulai(fills)
    q = mc.user_trades
    bal0 = mon.state["virtual_balance"]
    mon.reconcile_closed(set())
    # gross -0,40 - fee 0,03 (entry 0,02 + tutup 0,01) = -0,43.
    check("Entry fee v1.5.54: warisan tetap potong komisi entry "
          "(-0,40 - 0,03 = -0,43)",
          abs(mon.state["virtual_balance"] - (bal0 - 0.43)) < 1e-9,
          "saldo=%s" % mon.state["virtual_balance"])
    entry_ms = int(M.datetime.fromisoformat(
        st["entry_time"]).timestamp() * 1000)
    check("Entry fee v1.5.54: warisan tidak pakai lookback (jendela "
          "mulai entry_ms)",
          len(q.terpanggil) == 1 and q.terpanggil[0] == entry_ms,
          "start_time=%s" % (q.terpanggil,))
    logging.disable(logging.NOTSET)


def test_reconcile_entry_fee_tp1_plus_final():
    """v1.5.54 (regresi v1.5.29): TP1 parsial + tutup sisa dalam SATU
    baris TUTUP, kini termasuk komisi entry — dulu tes v1.5.29 lolos
    karena mock mengabaikan start_time, padahal produksi melewatkan
    fill entry."""
    import logging
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tmp, False), mc, _logger())
    now = M.ts_ms()
    st = {"entry_time": _iso_wib(now - 30000), "entry_order_id": 1,
          "peak": 0.0, "breakeven_done": False, "entry_price": 0.0100,
          "qty": 1000.0, "side": "SELL"}
    mon.state["positions"]["TESTUSDT"] = dict(st)
    fills = [
        {"orderId": 1, "id": 4001, "time": now - 120000,
         "price": "0.0100", "realizedPnl": "0", "commission": "0.02",
         "buyer": True},
        {"orderId": 2, "id": 4002, "time": now, "price": "0.0095",
         "realizedPnl": "0.48", "commission": "0.01", "buyer": False},
        {"orderId": 3, "id": 4003, "time": now + 1, "price": "0.0098",
         "realizedPnl": "-0.20", "commission": "0.01", "buyer": True}]
    mc.user_trades = _user_trades_mulai(fills)
    bal0 = mon.state["virtual_balance"]
    mon.reconcile_closed(set())
    # gross +0,28 (0,48 - 0,20) - fee 0,04 (entry 0,02 + 2 tutup)
    # = bersih +0,24 dalam satu TUTUP.
    check("Entry fee v1.5.54: TP1 + tutup akhir + komisi entry = +0,24",
          abs(mon.state["virtual_balance"] - (bal0 + 0.24)) < 1e-9,
          "saldo=%s" % mon.state["virtual_balance"])
    with open(os.path.join(tmp, "sim-50-usdt.md"), encoding="utf-8") as f:
        rows = [ln for ln in f if ln.startswith("| ")
                and "TESTUSDT" in ln]
    check("Entry fee v1.5.54: tepat SATU baris tabel sim log untuk "
          "tutup ini",
          len(rows) == 1, "rows=%d" % len(rows))
    logging.disable(logging.NOTSET)


def test_reconcile_entry_fee_duplikat_sekali():
    """v1.5.54 (dedup): fill entry yang sama (id sama) dikembalikan
    dua kali oleh userTrades — komisi entry dihitung sekali (dedup
    v1.5.53 tetap berlaku untuk fill entry)."""
    import logging
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tmp, False), mc, _logger())
    now = M.ts_ms()
    st = {"entry_time": _iso_wib(now - 30000), "entry_order_id": 5,
          "peak": 0.0, "breakeven_done": False, "entry_price": 0.0100,
          "qty": 1000.0, "side": "BUY"}
    mon.state["positions"]["TESTUSDT"] = dict(st)
    entry = {"orderId": 5, "id": 5001, "time": now - 120000,
             "price": "0.0100", "realizedPnl": "0", "commission": "0.02",
             "buyer": True}
    fills = [dict(entry), dict(entry),
             {"orderId": 7, "id": 5002, "time": now, "price": "0.0095",
              "realizedPnl": "-0.50", "commission": "0.01",
              "buyer": False}]
    mc.user_trades = _user_trades_mulai(fills)
    bal0 = mon.state["virtual_balance"]
    mon.reconcile_closed(set())
    # gross -0,50 - fee 0,03 (entry 0,02 sekali + tutup 0,01) = -0,53.
    check("Entry fee v1.5.54: fill entry duplikat dihitung sekali "
          "(-0,50 - 0,03 = -0,53)",
          abs(mon.state["virtual_balance"] - (bal0 - 0.53)) < 1e-9,
          "saldo=%s" % mon.state["virtual_balance"])
    check("Entry fee v1.5.54: kunci fill entry muncul tepat sekali di "
          "seen",
          len([k for k in mon.state["seen_trades"]
               if k == "TESTUSDT|5|%d|5001" % (now - 120000)]) == 1,
          "seen=%s" % mon.state["seen_trades"])
    logging.disable(logging.NOTSET)


def test_harian_fill_race_no_normal_tp_sl():
    """v1.5.32 (race TP/SL, insiden USELESS 26 Nov 2026): limit harian
    terisi tapi _check_pending_entries belum jalan — manage_position
    TIDAK boleh memasang TP/SL persen normal (2,5%/2%) dan TIDAK boleh
    memasang TP1 $0,50 mode normal. Fill handler yang memasang TP2/SL
    + TP1 yang benar sesudahnya."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_harian_cfg(tempfile.mkdtemp()), mc, _logger())
    mon.filters["TESTUSDT"] = {"tickSize": 0.0001, "stepSize": 1,
                               "minQty": 1, "minNotional": 5}
    setup = {"symbol": "TESTUSDT", "side": "BUY", "entry": 0.0100,
             "tp": 0.0102, "sl": 0.0099, "qty": 5000.0, "score": 80,
             "alasan": "tes", "harian": True, "tp1_price": 0.0101,
             "tp2_price": 0.0102, "tp1_qty": 2000.0, "risk_usdt": 1.0,
             "margin_usdt": 10.0, "sl_dist": 0.0001}
    assert mon.open_position(dict(setup)) is True
    # Limit terisi (posisi muncul) SEBELUM fill handler jalan.
    mc.positions = [{"symbol": "TESTUSDT", "positionAmt": "5000",
                     "entryPrice": "0.0100", "markPrice": "0.0100",
                     "unRealizedProfit": "0.00", "leverage": "20"}]
    pos = {"symbol": "TESTUSDT", "side": "BUY", "entry": 0.0100,
           "qty": 5000.0, "pnl": 0.0, "mark": 0.0100}
    got = mon.manage_position(dict(pos))
    check("RACE 1.5.32: manage dilewati bila simbol masih pending entry",
          got is False and "TESTUSDT" not in mon.state["positions"],
          "got=%s" % got)
    check("RACE 1.5.32: TIDAK ada kaki TP/SL terpasang (persen normal)",
          len(mc._algo_orders) == 0, "%d algo" % len(mc._algo_orders))
    check("RACE 1.5.32: TIDAK ada limit TP1 $0,50 mode normal",
          len([o for o in mc._orders if o.get("reduceOnly") == "true"]) == 0)
    # Fill handler jalan: TP2/SL + TP1 yang benar terpasang.
    mon._check_pending_entries()
    st = mon.state["positions"].get("TESTUSDT")
    check("RACE 1.5.32: fill handler simpan tp/sl harian di state",
          st is not None and st.get("tp_price") == 0.0102
          and st.get("sl_price") == 0.0099
          and st.get("harian") is True)
    legs = {o["orderType"]: o["triggerPrice"] for o in mc._algo_orders
            if o.get("algoStatus") == "NEW"}
    check("RACE 1.5.32: fill handler pasang TP2 0.0102 / SL 0.0099",
          legs.get("TAKE_PROFIT_MARKET") == "0.0102"
          and legs.get("STOP_MARKET") == "0.0099", "%s" % legs)
    tp1 = [o for o in mc._orders if o.get("type") == "LIMIT"
           and o.get("reduceOnly") == "true"
           and o.get("status") == "NEW"]
    check("RACE 1.5.32: fill handler pasang tepat 1 TP1 limit @0.0101",
          len(tp1) == 1 and abs(float(tp1[0].get("price")) - 0.0101) < 1e-9,
          "%d tp1" % len(tp1))
    logging.disable(logging.NOTSET)


def test_move_sl_breakeven_cancel_first():
    """v1.5.45 (perintah Ayah 30 Nov 2026 12:04 WIB — kembali ke urutan
    BATAL dulu, baru PASANG): urutan pasang-dulu v1.5.39 ternyata GAGAL
    TERUS di live dengan -4130 (Binance menolak SL baru closePosition
    selagi SL lama masih aktif; LAYERUSDT 30 Nov 2026 00:57-06:07 WIB).
    Memeriksa: (1) pasang berhasil -> urutan batal dulu, baru pasang,
    kaki baru aktif di entry, SL lama CANCELED; (2) batal gagal ->
    place TIDAK dipanggil, SL lama tetap aktif, return False; (3)
    batal 'berhasil' tapi SL lama masih aktif -> place TIDAK dipanggil,
    return False; (4) pasang gagal sesudah batal -> return False + log
    KRITIS 'TANPA SL', SL lama sudah hilang; (5) verifikasi kaki baru
    gagal -> return False + log KRITIS, SL lama sudah hilang."""
    import logging

    class _Cap(logging.Handler):
        """Menyiapkan penangkap log dengan daftar pesan kosong."""
        def __init__(self):
            """Mengisi daftar pesan kosong untuk penangkap log."""
            super().__init__()
            self.msgs = []

        def emit(self, record):
            """Menangkap satu pesan log ke daftar msgs supaya isi log BEP bisa diperiksa."""
            self.msgs.append(record.getMessage())

    cap = _Cap()
    lg = logging.getLogger("test-bep-1545")
    lg.handlers = [cap]
    lg.setLevel(logging.DEBUG)
    lg.propagate = False

    def _mon_with_old_sl(logger=None):
        """Membuat MockClient + Monitor dengan satu kaki SL lama aktif (STOP_MARKET di 0,0095, bawah entry 0,0100) untuk posisi BUY."""
        mc = MockClient()
        mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc,
                        logger or _logger())
        mon.filters["TESTUSDT"] = {"tickSize": 0.0001, "stepSize": 1,
                                   "minQty": 1, "minNotional": 5}
        old = mc._new_algo_order("TESTUSDT", "STOP_MARKET", "SELL", 0.0095)
        return mc, mon, old

    pos = {"symbol": "TESTUSDT", "side": "BUY", "entry": 0.0100}
    # --- (1) pasang berhasil: urutan batal dulu, baru pasang -----------
    mc, mon, old = _mon_with_old_sl()
    seq = []
    orig_place, orig_cancel = mc.place_algo_order, mc.cancel_algo_order

    def _place_seq(**p):
        """Merekam urutan pasang lalu meneruskan ke place_algo_order asli."""
        seq.append("place")
        return orig_place(**p)

    def _cancel_seq(symbol, algo_id):
        """Merekam urutan batal lalu meneruskan ke cancel_algo_order asli."""
        seq.append("cancel")
        return orig_cancel(symbol, algo_id)

    mc.place_algo_order = _place_seq
    mc.cancel_algo_order = _cancel_seq
    ok = mon.move_sl_to_breakeven(pos)
    _, sl_new = mon.get_tp_sl("TESTUSDT")
    check("BEP v1.5.45: pasang berhasil -> return True", ok is True, ok)
    check("BEP v1.5.45: urutan batal dulu, baru pasang",
          seq == ["cancel", "place"], seq)
    check("BEP v1.5.45: SL lama dibatalkan dengan algoId lama",
          ("TESTUSDT", old["algoId"]) in mc.cancel_calls, mc.cancel_calls)
    check("BEP v1.5.45: kaki baru aktif di entry 0,0100",
          bool(sl_new) and abs(float(sl_new["triggerPrice"]) - 0.0100) < 0.0002,
          (sl_new or {}).get("triggerPrice"))
    check("BEP v1.5.45: SL lama berstatus CANCELED",
          old["algoStatus"] == "CANCELED", old["algoStatus"])
    # --- (2) batal gagal: place TIDAK dipanggil, SL lama tetap ---------
    mc2, mon2, old2 = _mon_with_old_sl()
    place_attempts2 = []

    def _cancel_fail2(symbol, algo_id):
        """Merekam batal lalu meniru kegagalan pembatalan."""
        mc2.cancel_calls.append((symbol, algo_id))
        raise RuntimeError("batal algo gagal")

    def _place_rec2(**p):
        """Merekam percobaan pasang yang tidak boleh terjadi."""
        place_attempts2.append(p)
        return orig_place(**p)

    mc2.cancel_algo_order = _cancel_fail2
    mc2.place_algo_order = _place_rec2
    ok2 = mon2.move_sl_to_breakeven(pos)
    check("BEP v1.5.45: batal gagal -> return False", ok2 is False, ok2)
    check("BEP v1.5.45: batal gagal -> place TIDAK dipanggil",
          len(place_attempts2) == 0, place_attempts2)
    _, sl2 = mon2.get_tp_sl("TESTUSDT")
    check("BEP v1.5.45: batal gagal -> SL lama tetap aktif",
          bool(sl2) and sl2["algoId"] == old2["algoId"]
          and sl2["algoStatus"] == "NEW", sl2)
    # --- (3) batal 'berhasil' tapi SL lama masih aktif ------------------
    mc3, mon3, old3 = _mon_with_old_sl()
    place_attempts3 = []

    def _cancel_noop3(symbol, algo_id):
        """Merekam batal tanpa mengubah status (batal 'berhasil' palsu)."""
        mc3.cancel_calls.append((symbol, algo_id))
        return {"code": 200, "msg": "success"}

    def _place_rec3(**p):
        """Merekam percobaan pasang yang tidak boleh terjadi."""
        place_attempts3.append(p)
        return orig_place(**p)

    mc3.cancel_algo_order = _cancel_noop3
    mc3.place_algo_order = _place_rec3
    ok3 = mon3.move_sl_to_breakeven(pos)
    check("BEP v1.5.45: SL lama masih aktif -> return False",
          ok3 is False, ok3)
    check("BEP v1.5.45: SL lama masih aktif -> place TIDAK dipanggil",
          len(place_attempts3) == 0, place_attempts3)
    check("BEP v1.5.45: SL lama masih aktif -> SL lama tetap NEW",
          old3["algoStatus"] == "NEW", old3["algoStatus"])
    # --- (4) pasang gagal sesudah batal: KRITIS, SL lama hilang --------
    mc4, mon4, old4 = _mon_with_old_sl(lg)
    cap.msgs = []

    def _place_fail4(**p):
        """Meniru penolakan Binance -2021 (trigger sudah terlewati)."""
        raise RuntimeError(
            "APIError code=-2021 msg=Order would immediately trigger.")

    mc4.place_algo_order = _place_fail4
    ok4 = mon4.move_sl_to_breakeven(pos)
    _, sl4 = mon4.get_tp_sl("TESTUSDT")
    check("BEP v1.5.45: pasang gagal sesudah batal -> return False",
          ok4 is False, ok4)
    check("BEP v1.5.45: pasang gagal -> batal lama sudah dipanggil",
          ("TESTUSDT", old4["algoId"]) in mc4.cancel_calls,
          mc4.cancel_calls)
    check("BEP v1.5.45: pasang gagal -> SL lama sudah hilang",
          old4["algoStatus"] == "CANCELED" and sl4 is None,
          "old=%s sl=%s" % (old4["algoStatus"], sl4))
    check("BEP v1.5.45: pasang gagal -> log KRITIS 'TANPA SL'",
          any("TANPA SL" in m for m in cap.msgs),
          "%s" % [m for m in cap.msgs if "TANPA" in m])
    # --- (5) verifikasi kaki baru gagal: KRITIS, SL lama hilang --------
    mc5, mon5, old5 = _mon_with_old_sl(lg)
    cap.msgs = []

    def _place_noop5(**p):
        """Merekam pasang tanpa membuat kaki algo (verifikasi gagal)."""
        mc5.algo_calls.append(p)
        return {"algoId": 9999, "algoStatus": "NEW"}

    mc5.place_algo_order = _place_noop5
    ok5 = mon5.move_sl_to_breakeven(pos)
    _, sl5 = mon5.get_tp_sl("TESTUSDT")
    check("BEP v1.5.45: verifikasi gagal -> return False", ok5 is False, ok5)
    check("BEP v1.5.45: verifikasi gagal -> SL lama sudah hilang",
          old5["algoStatus"] == "CANCELED" and sl5 is None,
          "old=%s sl=%s" % (old5["algoStatus"], sl5))
    check("BEP v1.5.45: verifikasi gagal -> log KRITIS 'TANPA SL'",
          any("TANPA SL" in m for m in cap.msgs),
          "%s" % [m for m in cap.msgs if "TANPA" in m])


def test_ensure_tp_sl_wrong_price_replaced():
    """v1.5.32 (insiden USELESS 26 Nov 2026): kaki TP/SL yang ada di
    harga SALAH dibatalkan lalu dipasang ulang yang benar; kaki yang
    sudah benar tidak disentuh; log mencetak harga exchange."""
    import logging

    class _Cap(logging.Handler):
        def __init__(self):
            """Menyiapkan penangkap log dengan daftar pesan kosong."""
            super().__init__()
            self.msgs = []

        def emit(self, record):
            """Menangkap satu pesan log ke daftar msgs supaya isi log TP/SL bisa diperiksa."""
            self.msgs.append(record.getMessage())

    cap = _Cap()
    lg = logging.getLogger("test-tpsl-1532")
    lg.handlers = [cap]
    lg.setLevel(logging.DEBUG)
    lg.propagate = False

    def _mon():
        """Pembantu yang membuat pasangan MockClient dan Monitor baru dengan logger penangkap, filter TESTUSDT, dan posisi tiruan aktif."""
        mc = MockClient()
        mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc, lg)
        mon.filters["TESTUSDT"] = {"tickSize": 0.0001, "stepSize": 1,
                                   "minQty": 1, "minNotional": 5}
        mc.positions = [_mock_position(pnl=-0.20)]
        return mc, mon

    pos = {"symbol": "TESTUSDT", "side": "SELL", "entry": 0.0100,
           "qty": 5000.0, "pnl": -0.20}
    # Kedua kaki salah harga (TP 0,0098 / SL 0,0102; minta 0,0095/0,0105).
    mc, mon = _mon()
    legs0 = mc.place_tp_sl("TESTUSDT", "SELL", 0.0098, 0.0102)
    wrong_tp, wrong_sl = legs0["tp"], legs0["sl"]
    ok = mon.ensure_tp_sl(dict(pos), 0.0095, 0.0105)
    check("HARGA SALAH: kedua kaki salah dibatalkan",
          wrong_tp["algoStatus"] == "CANCELED"
          and wrong_sl["algoStatus"] == "CANCELED",
          "tp=%s sl=%s" % (wrong_tp["algoStatus"],
                            wrong_sl["algoStatus"]))
    legs = {o["orderType"]: o["triggerPrice"] for o in mc._algo_orders
            if o.get("algoStatus") == "NEW"}
    check("HARGA SALAH: kaki benar terpasang (TP 0,0095 / SL 0,0105)",
          legs.get("TAKE_PROFIT_MARKET") == "0.0095"
          and legs.get("STOP_MARKET") == "0.0105" and ok is True,
          "ok=%s legs=%s" % (ok, legs))
    check("HARGA SALAH: log 'terpasang & aktif' pakai harga exchange",
          any("TP/SL terpasang & aktif (TP 0.0095 / SL 0.0105)" in m
              for m in cap.msgs),
          "%s" % [m for m in cap.msgs if "TP/SL" in m])
    # Hanya SL salah: TP yang benar tidak disentuh.
    mc, mon = _mon()
    good_tp = mc.place_tp_sl_leg("TESTUSDT", "SELL", "tp", 0.0095)
    bad_sl = mc.place_tp_sl_leg("TESTUSDT", "SELL", "sl", 0.0102)
    n_tp_before = len([c for c in mc.algo_calls
                       if c.get("type") == "TAKE_PROFIT_MARKET"])
    ok = mon.ensure_tp_sl(dict(pos), 0.0095, 0.0105)
    tp_calls = [c for c in mc.algo_calls
                if c.get("type") == "TAKE_PROFIT_MARKET"][n_tp_before:]
    check("HARGA SALAH: TP yang sudah benar TIDAK dipasang ulang",
          len(tp_calls) == 0 and good_tp["algoStatus"] == "NEW",
          "%d panggilan TP" % len(tp_calls))
    legs = {o["orderType"]: o["triggerPrice"] for o in mc._algo_orders
            if o.get("algoStatus") == "NEW"}
    check("HARGA SALAH: hanya SL diganti (0,0102 -> 0,0105)",
          bad_sl["algoStatus"] == "CANCELED"
          and legs.get("STOP_MARKET") == "0.0105" and ok is True,
          "ok=%s legs=%s" % (ok, legs))
    # Kedua kaki sudah benar: tidak ada batal/pasang, log harga exchange.
    mc, mon = _mon()
    cap.msgs = []
    mc.place_tp_sl("TESTUSDT", "SELL", 0.0095, 0.0105)
    n_algo = len(mc.algo_calls)
    ok = mon.ensure_tp_sl(dict(pos), 0.0095, 0.0105)
    check("HARGA BENAR: kaki benar tidak dibatalkan/dipasang ulang",
          ok is True and len(mc.algo_calls) == n_algo
          and len(mc.cancel_calls) == 0,
          "ok=%s algo=%d cancel=%d" % (ok, len(mc.algo_calls),
                                       len(mc.cancel_calls)))
    check("HARGA BENAR: log 'sudah aktif' pakai harga exchange",
          any("TP/SL sudah aktif (TP 0.0095 / SL 0.0105)" in m
              for m in cap.msgs),
          "%s" % [m for m in cap.msgs if "TP/SL" in m])
    logging.disable(logging.NOTSET)


def test_tp1_limit_cancel_first():
    """v1.5.32 (insiden USELESS 26 Nov 2026): _place_tp1_limit
    membatalkan dulu limit TP1 harga salah sebelum pasang yang benar;
    fill handler kini lewat jalur yang sama."""
    import logging
    logging.disable(logging.CRITICAL)
    # Langsung: limit lama @0,0105 dibatalkan, yang baru @0,0101 terpasang.
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc, _logger())
    mon.filters["TESTUSDT"] = {"tickSize": 0.0001, "stepSize": 1,
                               "minQty": 1, "minNotional": 5}
    old = mc.place_order(symbol="TESTUSDT", side="BUY", type="LIMIT",
                         quantity="3000", price="0.0105",
                         timeInForce="GTC", reduceOnly="true")
    ok = mon._place_tp1_limit("TESTUSDT", "BUY", 0.0101, 3000.0)
    live = [o for o in mc._orders if o.get("type") == "LIMIT"
            and o.get("reduceOnly") == "true"
            and o.get("status") == "NEW"]
    check("TP1 CANCEL-FIRST: limit lama dibatalkan, 1 limit baru @0,0101",
          ok is True
          and mc._orders[0].get("status") == "CANCELED"
          and len(live) == 1 and live[0].get("price") == "0.0101",
          "old=%s live=%d" % (mc._orders[0].get("status"), len(live)))
    # Jalur fill: limit $0,50 dari race ikut dibatalkan saat fill.
    mc = MockClient()
    mon = M.Monitor(_harian_cfg(tempfile.mkdtemp()), mc, _logger())
    mon.filters["TESTUSDT"] = {"tickSize": 0.0001, "stepSize": 1,
                               "minQty": 1, "minNotional": 5}
    setup = {"symbol": "TESTUSDT", "side": "BUY", "entry": 0.0100,
             "tp": 0.0102, "sl": 0.0099, "qty": 5000.0, "score": 80,
             "alasan": "tes", "harian": True, "tp1_price": 0.0101,
             "tp2_price": 0.0102, "tp1_qty": 2000.0, "risk_usdt": 1.0,
             "margin_usdt": 10.0, "sl_dist": 0.0001}
    assert mon.open_position(dict(setup)) is True
    mc.place_order(symbol="TESTUSDT", side="SELL", type="LIMIT",
                   quantity="3000", price="0.0105",
                   timeInForce="GTC", reduceOnly="true")
    mc.positions = [{"symbol": "TESTUSDT", "positionAmt": "5000",
                     "entryPrice": "0.0100", "markPrice": "0.0100",
                     "unRealizedProfit": "0.00", "leverage": "20"}]
    mon._check_pending_entries()
    live = [o for o in mc._orders if o.get("type") == "LIMIT"
            and o.get("reduceOnly") == "true"
            and o.get("status") == "NEW"]
    check("TP1 CANCEL-FIRST (fill): tepat 1 limit TP1 hidup @0,0101",
          len(live) == 1 and live[0].get("price") == "0.0101",
          "%d live: %s" % (len(live),
                            [(o.get("price"), o.get("status"))
                             for o in mc._orders
                             if o.get("reduceOnly") == "true"]))
    logging.disable(logging.NOTSET)


def test_tp1_limit_open_detects_existing():
    """v1.5.32 (selidik pasang-ulang 16:24/16:25, insiden USELESS):
    _tp1_limit_open mendeteksi limit yang sudah ada di harga tersimpan
    — termasuk debu float round_to_tick — jadi tidak ada duplikat.
    Angka USELESS dipakai apa adanya (entry 0,0738, qty 1431)."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_harian_cfg(tempfile.mkdtemp()), mc, _logger())
    mon.filters["TESTUSDT"] = {"tickSize": 0.0001, "stepSize": 1,
                               "minQty": 1, "minNotional": 5}
    # Kasus USELESS: SELL 0,0738 qty 1431, TP2 0,0726 -> TP1 tengah 0,0732.
    tp1, _q = mon._tp1_for("TESTUSDT", "SELL", 0.0738, 1431.0, 0.0726)
    check("TP1 DETEKSI: harga USELESS dihitung 0,0732",
          tp1 is not None and abs(tp1 - 0.0732) < 1e-9, "tp1=%s" % tp1)
    mc.place_order(symbol="TESTUSDT", side="BUY", type="LIMIT",
                   quantity="572", price=M.fmt_price(tp1, 0.0001),
                   timeInForce="GTC", reduceOnly="true")
    check("TP1 DETEKSI: limit @0,0732 yang sudah ada terdeteksi",
          mon._tp1_limit_open("TESTUSDT", tp1) is True)
    # Limit di harga jauh (> 2 tick) tidak dianggap TP1 yang dicari.
    mc2 = MockClient()
    mon2 = M.Monitor(_harian_cfg(tempfile.mkdtemp()), mc2, _logger())
    mon2.filters["TESTUSDT"] = {"tickSize": 0.0001, "stepSize": 1,
                                "minQty": 1, "minNotional": 5}
    mc2.place_order(symbol="TESTUSDT", side="BUY", type="LIMIT",
                    quantity="572", price="0.0700",
                    timeInForce="GTC", reduceOnly="true")
    check("TP1 DETEKSI: limit harga lain tidak dianggap TP1",
          mon2._tp1_limit_open("TESTUSDT", tp1) is False)
    logging.disable(logging.NOTSET)


# ---------------------------------------------------------------------------
# 6. Sinkron jam ke server Binance (v1.5.33, outage -1021 27 Nov 2026)
# ---------------------------------------------------------------------------
class _FakeHTTPResponse:
    """Respons tiruan untuk urllib.request.urlopen (tanpa jaringan)."""

    def __init__(self, body=b"{}"):
        """Menyiapkan respons HTTP tiruan dengan badan bytes yang diberikan dan header kosong."""
        self.headers = {}
        self._body = body

    def read(self):
        """Mengembalikan badan respons tiruan yang disimpan saat pembuatan."""
        return self._body

    def __enter__(self):
        """Mengembalikan diri sendiri sebagai context manager untuk pemakaian dengan pernyataan with."""
        return self

    def __exit__(self, *a):
        """Menutup context manager tanpa menelan exception (mengembalikan False)."""
        return False


def _client_1533(fake_urlopen):
    """BinanceClient asli dengan urlopen diganti stub (tanpa jaringan)."""
    import logging
    lg = logging.getLogger("test-timesync")
    lg.handlers = [logging.NullHandler()]
    lg.setLevel(logging.CRITICAL)
    c = M.BinanceClient(_base_cfg(tempfile.mkdtemp(), False), lg)
    M.urllib.request.urlopen = fake_urlopen
    return c


def test_time_sync_offset_applied():
    """v1.5.33: offset server diterapkan ke timestamp signed request."""
    import urllib.parse
    server_ms = M.ts_ms() + 5000
    seen_ts = []

    def fake_urlopen(req, timeout=15):
        """Stub urlopen untuk uji sinkron jam: menjawab /fapi/v1/time dengan jam server +5000 ms dan mencatat timestamp pada request signed lain."""
        url = req.full_url
        if "/fapi/v1/time" in url:
            return _FakeHTTPResponse(
                json.dumps({"serverTime": server_ms}).encode())
        seen_ts.append(int(urllib.parse.parse_qs(
            urllib.parse.urlparse(url).query)["timestamp"][0]))
        return _FakeHTTPResponse(b"[]")

    orig = M.urllib.request.urlopen
    try:
        c = _client_1533(fake_urlopen)
        c.sync_time()
        check("SINKRON: offset terhitung ~+5000 ms",
              4500 <= c.time_offset_ms <= 5500,
              "offset=%d" % c.time_offset_ms)
        c.position_risk()
        check("SINKRON: timestamp signed = jam lokal + offset",
              bool(seen_ts) and 4000 <= seen_ts[0] - M.ts_ms() <= 6000,
              "ts-now=%s" % (seen_ts[0] - M.ts_ms() if seen_ts else None))
    finally:
        M.urllib.request.urlopen = orig


def test_time_sync_1021_retry_once():
    """v1.5.33: -1021 -> sinkron ulang + retry sekali, lalu sukses."""
    import io
    import urllib.error
    import urllib.parse
    server_ms = M.ts_ms() + 5000
    attempts = []
    time_calls = []

    def fake_urlopen(req, timeout=15):
        """Stub urlopen yang meniru error -1021 pada percobaan signed pertama lalu sukses pada retry, sambil mencatat waktu dan timestamp tiap percobaan."""
        url = req.full_url
        if "/fapi/v1/time" in url:
            time_calls.append(1)
            return _FakeHTTPResponse(
                json.dumps({"serverTime": server_ms}).encode())
        attempts.append(int(urllib.parse.parse_qs(
            urllib.parse.urlparse(url).query)["timestamp"][0]))
        if len(attempts) == 1:
            raise urllib.error.HTTPError(
                url, 400, "Bad Request", {},
                io.BytesIO(b'{"code": -1021, "msg": "Timestamp for this '
                           b'request was 1000ms ahead of the server\'s '
                           b'time."}'))
        return _FakeHTTPResponse(b"[]")

    orig = M.urllib.request.urlopen
    try:
        c = _client_1533(fake_urlopen)
        out = c.position_risk()
        check("1021: retry sekali lalu sukses", out == [],
              "attempts=%d" % len(attempts))
        check("1021: sinkron ulang dipanggil saat retry",
              len(time_calls) == 1, "time_calls=%d" % len(time_calls))
        check("1021: timestamp retry terkoreksi (+~5000 ms)",
              len(attempts) == 2
              and 4000 <= attempts[1] - attempts[0] <= 6000,
              "delta=%s" % (attempts[1] - attempts[0]
                            if len(attempts) == 2 else None))
    finally:
        M.urllib.request.urlopen = orig


def test_time_sync_1021_twice_raises():
    """v1.5.33: -1021 kedua kali tetap raise (tidak retry selamanya)."""
    import io
    import urllib.error
    attempts = []
    time_calls = []

    def fake_urlopen(req, timeout=15):
        """Stub urlopen yang selalu menjawab error -1021 pada request signed, untuk menguji bahwa retry hanya dilakukan sekali lalu error dilempar."""
        url = req.full_url
        if "/fapi/v1/time" in url:
            time_calls.append(1)
            return _FakeHTTPResponse(
                json.dumps({"serverTime": M.ts_ms()}).encode())
        attempts.append(1)
        raise urllib.error.HTTPError(
            url, 400, "Bad Request", {},
            io.BytesIO(b'{"code": -1021, "msg": "Timestamp for this request '
                       b'was 1000ms ahead of the server\'s time."}'))

    orig = M.urllib.request.urlopen
    try:
        c = _client_1533(fake_urlopen)
        try:
            c.position_risk()
            raised = None
        except M.BinanceApiError as e:
            raised = e
        check("1021x2: tetap raise BinanceApiError -1021",
              raised is not None and raised.code == -1021,
              "raised=%s" % raised)
        check("1021x2: hanya 2 percobaan signed (awal + 1 retry)",
              len(attempts) == 2, "attempts=%d" % len(attempts))
        check("1021x2: sinkron ulang hanya sekali",
              len(time_calls) == 1, "time_calls=%d" % len(time_calls))
    finally:
        M.urllib.request.urlopen = orig


def test_time_sync_failure_keeps_running():
    """v1.5.33: sync_time() gagal -> offset tetap 0, monitor tetap jalan."""
    import logging
    logging.disable(logging.CRITICAL)
    c = M.BinanceClient(_base_cfg(tempfile.mkdtemp(), False), _logger())
    c.server_time = lambda: (_ for _ in ()).throw(
        M.BinanceApiError(0, 0, "Koneksi gagal"))
    c.sync_time()  # tidak boleh raise
    check("SINKRON GAGAL: offset tetap 0", c.time_offset_ms == 0,
          "offset=%d" % c.time_offset_ms)
    # Monitor tetap jalan meski sync_time client melempar (defensif).
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc, _logger())
    mon.client.sync_time = lambda: (_ for _ in ()).throw(RuntimeError("boom"))
    mon._last_time_sync = 0.0
    mon._maybe_sync_time()  # tidak boleh raise
    check("SINKRON GAGAL: _maybe_sync_time tidak raise", True)
    logging.disable(logging.NOTSET)


def test_time_sync_periodic():
    """v1.5.33: sinkron berkala — tidak tiap tick, hanya sesudah interval."""
    import logging
    import time as _time
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc, _logger())
    # Baru saja sinkron -> tidak dipanggil lagi.
    mon._last_time_sync = _time.time()
    mon._maybe_sync_time()
    check("SINKRON BERKALA: tidak dipanggil tiap tick",
          mc.sync_calls == 0, "sync_calls=%d" % mc.sync_calls)
    # Interval lewat -> dipanggil sekali.
    mon._last_time_sync = _time.time() - M.TIME_SYNC_INTERVAL_SECONDS - 1
    mon._maybe_sync_time()
    check("SINKRON BERKALA: dipanggil sesudah interval lewat",
          mc.sync_calls == 1, "sync_calls=%d" % mc.sync_calls)
    # Langsung sesudahnya -> tidak dipanggil lagi.
    mon._maybe_sync_time()
    check("SINKRON BERKALA: interval dihitung dari sinkron terakhir",
          mc.sync_calls == 1, "sync_calls=%d" % mc.sync_calls)
    # tick() memicu sinkron bila interval sudah lewat.
    mc2 = MockClient()
    mon2 = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc2, _logger())
    mon2._last_time_sync = _time.time() - M.TIME_SYNC_INTERVAL_SECONDS - 1
    mon2.tick()
    check("SINKRON BERKALA: tick() memicu sinkron saat interval lewat",
          mc2.sync_calls == 1, "sync_calls=%d" % mc2.sync_calls)
    logging.disable(logging.NOTSET)


# ---------------------------------------------------------------------------
# Mode tiktok (v1.6.0)
# ---------------------------------------------------------------------------
def _tiktok_cfg(tmp):
    """Menyusun konfigurasi mode tiktok untuk tes dari _base_cfg dengan tiktok_mode diaktifkan (harian tetap mati — precedence tiktok > harian)."""
    cfg = _base_cfg(tmp, False)
    cfg["tiktok_mode"] = True
    return cfg


def _tiktok_klines_long(step=0.002, pb_close=0.9990):
    """Klines sintetis untuk setup LONG tiktok: 1h naik stabil
    (step per candle, EMA 8 > EMA 21 > EMA 125), candle 1h terakhir
    yang tutup pullback ke zona EMA 8-21 (low di tengah zona,
    dihitung dari EMA seri itu sendiri), 30m pin bar bullish di
    candle tutup terakhir. Seri naik berakhir di 0,994; candle
    pullback tutup di pb_close."""
    last_rising = 0.994
    start = last_rising - 147 * step
    closes_1h = [start + i * step for i in range(148)]
    k1h = [kline(c - 0.0005, c) for c in closes_1h]
    e8 = M.ema(closes_1h + [pb_close], 8)
    e21 = M.ema(closes_1h + [pb_close], 21)
    pb_low = (e8 + e21) / 2
    pb = [0, "%.8f" % last_rising, "%.8f" % (pb_close + 0.001),
          "%.8f" % pb_low, "%.8f" % pb_close,
          "1000", 0, "30000000", 0, "0", "0", "0"]
    k1h.append(pb)
    k1h.append(kline(pb_close, pb_close + 0.0005))
    # 30m: datar, candle merah, lalu pin bar bullish di candle tutup
    # terakhir (sumbu bawah ~63% range, >= 2x sumbu atas, tutup di
    # separuh atas) + 1 candle berjalan.
    k30m = [kline(pb_close - 0.001, pb_close - 0.001) for _ in range(8)]
    prev30 = [0, "%.8f" % (pb_close + 0.0005), "%.8f" % (pb_close + 0.0007),
              "%.8f" % (pb_close - 0.0001), "%.8f" % (pb_close - 0.0001),
              "1000", 0, "30000000", 0, "0", "0", "0"]
    pin30 = [0, "%.8f" % (pb_close - 0.0005), "%.8f" % (pb_close + 0.0008),
             "%.8f" % (pb_close - 0.0027), "%.8f" % pb_close,
             "1000", 0, "30000000", 0, "0", "0", "0"]
    k30m.append(prev30)
    k30m.append(pin30)
    k30m.append(kline(pb_close, pb_close))
    return k1h, k30m


def _tiktok_klines_short():
    """Cermin dari _tiktok_klines_long untuk setup SHORT: 1h turun
    stabil, pullback ke zona EMA 8-21, 30m pin bar bearish."""
    closes_1h = [1.30 - i * 0.002 for i in range(148)]
    k1h = [kline(c + 0.0005, c) for c in closes_1h]
    pb_close = 1.0010
    e8 = M.ema(closes_1h + [pb_close], 8)
    e21 = M.ema(closes_1h + [pb_close], 21)
    pb_high = (e8 + e21) / 2
    pb = [0, "%.8f" % 1.006, "%.8f" % pb_high, "%.8f" % 1.0000,
          "%.8f" % pb_close, "1000", 0, "30000000", 0, "0", "0", "0"]
    k1h.append(pb)
    k1h.append(kline(pb_close, pb_close - 0.0005))
    k30m = [kline(pb_close + 0.001, pb_close + 0.001) for _ in range(8)]
    prev30 = [0, "%.8f" % (pb_close - 0.0005), "%.8f" % (pb_close + 0.0002),
              "%.8f" % (pb_close - 0.0007), "%.8f" % (pb_close + 0.0001),
              "1000", 0, "30000000", 0, "0", "0", "0"]
    pin30 = [0, "%.8f" % (pb_close + 0.0005), "%.8f" % (pb_close + 0.0027),
             "%.8f" % (pb_close - 0.0008), "%.8f" % pb_close,
             "1000", 0, "30000000", 0, "0", "0", "0"]
    k30m.append(prev30)
    k30m.append(pin30)
    k30m.append(kline(pb_close, pb_close))
    return k1h, k30m


def _tiktok_klines_campur():
    """Klines tiktok dengan tren campuran: naik 140 candle lalu turun
    tajam 9 candle — harga masih di atas EMA 125 tapi EMA 8 sudah di
    bawah EMA 21 (arah tidak searah, bukan setup tiktok)."""
    closes_1h = [0.70 + i * 0.002 for i in range(140)]
    closes_1h += [0.978 - j * 0.004 for j in range(1, 10)]
    k1h = [kline(c - 0.0005, c) for c in closes_1h]
    k1h.append(kline(closes_1h[-1], closes_1h[-1] - 0.0005))
    k30m = [kline(0.9420, 0.9420) for _ in range(8)]
    prev30 = [0, "0.9420", "0.9422", "0.9418", "0.9419",
              "1000", 0, "30000000", 0, "0", "0", "0"]
    pin30 = [0, "0.9415", "0.9428", "0.9393", "0.9420",
             "1000", 0, "30000000", 0, "0", "0", "0"]
    k30m.append(prev30)
    k30m.append(pin30)
    k30m.append(kline(0.9420, 0.9420))
    return k1h, k30m


def _tiktok_mon(tmp, klines_fn, ticker, funding=0.0001, btc_flat=True,
                market_cap=100000000):
    """Monitor tiktok + mock klines per interval (BTC 15m datar bila
    btc_flat, supaya tidak memblokir LONG; market cap di-cache
    langsung supaya tidak ada panggilan CoinGecko)."""
    mc = MockClient()
    mon = M.Monitor(_tiktok_cfg(tmp), mc, _logger())
    mon.filters["TESTUSDT"] = {"tickSize": 0.0001, "stepSize": 0.01,
                               "minQty": 0.01, "minNotional": 5}
    k1h, k30m = klines_fn()
    flat_btc = [kline(0.0100, 0.0100) for _ in range(5)]

    def _kl(s, iv, limit=100):
        """Pengganti klines untuk monitor tiktok: mengembalikan klines sintetis per interval (1h/30m) dan klines BTC datar bila btc_flat."""
        if s == "BTCUSDT":
            return list(flat_btc) if btc_flat else \
                MockClient.klines(mc, s, iv, limit)
        if iv == "1h":
            return list(k1h)
        if iv == "30m":
            return list(k30m)
        return []
    mc.klines = _kl
    mon._funding = {"TESTUSDT": funding}
    mon._mc_cache = {"TESTUSDT": market_cap}
    return mon, mc


def _tiktok_ticker(last_price="0.9990", quote_volume="80000000"):
    """Ticker 24 jam tiruan untuk tes tiktok."""
    return {"symbol": "TESTUSDT", "quoteVolume": quote_volume,
            "lastPrice": last_price, "priceChangePercent": "5.0",
            "highPrice": "1.01", "lowPrice": "0.98"}


def test_tiktok_load_config_keys():
    """v1.6.0 (pelajaran v1.5.7): semua kunci tiktok WAJIB
    dinormalisasi di load_config — tanpa ini nilai string dari
    DEFAULTS/config.ini/env membuat perbandingan dan slicing
    melempar TypeError tiap tick. Nilai default baru ikut teruji
    di sini, plus ENV yang menang atas file."""
    import logging
    import configparser
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    ini_path = os.path.join(tmp, "config.ini")
    cp = configparser.ConfigParser()
    cp["binance"] = {"api_key": "K", "api_secret": "S",
                     "base_url": "https://demo-fapi.binance.com",
                     "recv_window": "5000"}
    mon_sec = {}
    for k, v in M.DEFAULTS.items():
        if k in ("base_url", "recv_window", "log_dir", "state_file",
                 "sim_log"):
            continue
        mon_sec[k] = str(v)
    cp["monitor"] = mon_sec
    cp["paths"] = {"log_dir": "logs", "state_file": "state.json",
                   "sim_log": "sim-50-usdt.md"}
    with open(ini_path, "w", encoding="utf-8") as f:
        cp.write(f)
    cfg = M.load_config(ini_path)
    check("load_config v1.6.0: tiktok_mode bool == False",
          isinstance(cfg["tiktok_mode"], bool) and cfg["tiktok_mode"] is False)
    check("load_config v1.6.0: tiktok_universe_top_n int == 50",
          isinstance(cfg["tiktok_universe_top_n"], int)
          and cfg["tiktok_universe_top_n"] == 50)
    check("load_config v1.6.0: tiktok_risk_pct float == 0.02",
          isinstance(cfg["tiktok_risk_pct"], float)
          and cfg["tiktok_risk_pct"] == 0.02)
    check("load_config v1.6.0: tiktok_sl_min/max_pct float == 0.005/0.04",
          isinstance(cfg["tiktok_sl_min_pct"], float)
          and cfg["tiktok_sl_min_pct"] == 0.005
          and isinstance(cfg["tiktok_sl_max_pct"], float)
          and cfg["tiktok_sl_max_pct"] == 0.04)
    check("load_config v1.6.0: tiktok_tp1/tp2_mult float == 0.9/1.5",
          cfg["tiktok_tp1_mult"] == 0.9 and cfg["tiktok_tp2_mult"] == 1.5)
    check("load_config v1.6.0: tiktok_margin_min/max_pct == 0.05/0.10",
          cfg["tiktok_margin_min_pct"] == 0.05
          and cfg["tiktok_margin_max_pct"] == 0.10)
    check("load_config v1.6.0: tiktok_funding_max_abs == 0.001, "
          "tiktok_btc_dump_pct == 0.005",
          cfg["tiktok_funding_max_abs"] == 0.001
          and cfg["tiktok_btc_dump_pct"] == 0.005)
    check("load_config v1.6.0: tiktok_reentry_cooldown_hours int == 4, "
          "tiktok_max_positions int == 2",
          isinstance(cfg["tiktok_reentry_cooldown_hours"], int)
          and cfg["tiktok_reentry_cooldown_hours"] == 4
          and isinstance(cfg["tiktok_max_positions"], int)
          and cfg["tiktok_max_positions"] == 2)
    check("load_config v1.6.0: tiktok_circuit_breaker_losses int == 2, "
          "tiktok_lock_green bool True, ambang 5.00",
          cfg["tiktok_circuit_breaker_losses"] == 2
          and cfg["tiktok_lock_green"] is True
          and cfg["tiktok_lock_green_threshold_usdt"] == 5.00)
    check("load_config v1.6.0: tiktok_min_volume_24h == 50 jt, "
          "tiktok_max_spike_1h_pct == 0.40",
          cfg["tiktok_min_volume_24h_usdt"] == 50000000.0
          and cfg["tiktok_max_spike_1h_pct"] == 0.40)
    check("load_config v1.6.1: tiktok_reversal_peak_min/giveback float "
          "== 0.30/0.30",
          isinstance(cfg["tiktok_reversal_peak_min_usdt"], float)
          and cfg["tiktok_reversal_peak_min_usdt"] == 0.30
          and isinstance(cfg["tiktok_reversal_giveback_usdt"], float)
          and cfg["tiktok_reversal_giveback_usdt"] == 0.30)
    check("load_config v1.6.2: tiktok_reversal_giveback_pct float "
          "== 30.0",
          isinstance(cfg["tiktok_reversal_giveback_pct"], float)
          and cfg["tiktok_reversal_giveback_pct"] == 30.0)
    os.environ["MONITOR_TIKTOK_MODE"] = "true"
    os.environ["MONITOR_TIKTOK_TP1_MULT"] = "0.8"
    os.environ["MONITOR_TIKTOK_REVERSAL_GIVEBACK_USDT"] = "0.25"
    os.environ["MONITOR_TIKTOK_REVERSAL_GIVEBACK_PCT"] = "20"
    try:
        cfg2 = M.load_config(ini_path)
    finally:
        del os.environ["MONITOR_TIKTOK_MODE"]
        del os.environ["MONITOR_TIKTOK_TP1_MULT"]
        del os.environ["MONITOR_TIKTOK_REVERSAL_GIVEBACK_USDT"]
        del os.environ["MONITOR_TIKTOK_REVERSAL_GIVEBACK_PCT"]
    check("load_config v1.6.0: ENV MONITOR_TIKTOK_MODE + TP1_MULT menang",
          cfg2["tiktok_mode"] is True and cfg2["tiktok_tp1_mult"] == 0.8)
    check("load_config v1.6.1: ENV MONITOR_TIKTOK_REVERSAL_GIVEBACK_USDT "
          "menang (0.25)",
          cfg2["tiktok_reversal_giveback_usdt"] == 0.25)
    check("load_config v1.6.2: ENV MONITOR_TIKTOK_REVERSAL_GIVEBACK_PCT "
          "menang (20)",
          cfg2["tiktok_reversal_giveback_pct"] == 20.0)
    logging.disable(logging.NOTSET)


def test_tiktok_universe_top50_volume():
    """v1.6.0 (perintah Ayah 9 Des 2026 22:19 WIB): universe tiktok
    = top 50 koin dari VOLUME trading 24 jam (quoteVolume menurun),
    bukan |perubahan 24 jam| seperti normal/harian."""
    import logging
    logging.disable(logging.CRITICAL)
    mon = M.Monitor(_tiktok_cfg(tempfile.mkdtemp()), MockClient(),
                    _logger())
    tickers = [{"symbol": "AAAUSDT", "quoteVolume": "10000000",
                "priceChangePercent": "50.0"},
               {"symbol": "BBBUSDT", "quoteVolume": "900000000",
                "priceChangePercent": "1.0"},
               {"symbol": "CCCUSDT", "quoteVolume": "500000000",
                "priceChangePercent": "-30.0"}]
    got = mon._universe_tiktok(tickers)
    check("Tiktok universe: urut quoteVolume menurun (BBB > CCC > AAA)",
          [t["symbol"] for t in got] == ["BBBUSDT", "CCCUSDT", "AAAUSDT"],
          "got=%s" % ([t["symbol"] for t in got],))
    mon.cfg["tiktok_universe_top_n"] = 2
    got2 = mon._universe_tiktok(tickers)
    check("Tiktok universe: top_n=2 memotong ke 2 teratas",
          [t["symbol"] for t in got2] == ["BBBUSDT", "CCCUSDT"])
    logging.disable(logging.NOTSET)


def test_tiktok_evaluate_long_lolos():
    """v1.6.0: setup LONG tiktok lolos semua gerbang — tren EMA
    8/21/125 searah, pullback zona EMA 8-21, konfirmasi pin bar
    30m; TP1 = 0,9x jarak SL, TP2 = 1,5x jarak SL, margin dalam
    rentang 5-10% saldo, risiko 2% saldo, skor 100 (tanpa tangga
    skor)."""
    import logging
    logging.disable(logging.CRITICAL)
    ticker = _tiktok_ticker()
    mon, mc = _tiktok_mon(tempfile.mkdtemp(), _tiktok_klines_long, ticker)
    s = mon._evaluate(dict(ticker), None)
    check("Tiktok LONG: setup lolos (skor 100, flag tiktok)",
          s is not None and s["side"] == "BUY" and s["score"] == 100
          and s.get("tiktok") is True,
          "s=%s" % (s,))
    if s:
        tick = 0.0001
        sl_dist = s["entry"] - s["sl"]
        check("Tiktok LONG: TP1 = 0,9x jarak SL, TP2 = 1,5x jarak SL",
              abs((s["tp1_price"] - s["entry"]) - 0.9 * sl_dist) <= tick
              and abs((s["tp2_price"] - s["entry"]) - 1.5 * sl_dist) <= tick
              and s["tp"] == s["tp2_price"]
              and s["entry"] < s["tp1_price"] < s["tp2_price"],
              "entry=%s tp1=%s tp2=%s sl=%s" % (s["entry"], s["tp1_price"],
                                                s["tp2_price"], s["sl"]))
        check("Tiktok LONG: TP1 tutup 40% (tp1_qty == 40% qty)",
              abs(s["tp1_qty"] - 0.4 * s["qty"]) <= 0.01 + 1e-9,
              "tp1_qty=%s qty=%s" % (s["tp1_qty"], s["qty"]))
        saldo = mon.state["virtual_balance"]
        check("Tiktok LONG: margin 5-10% saldo virtual",
              0.05 * saldo <= s["margin_usdt"] <= 0.10 * saldo,
              "margin=%.2f saldo=%.2f" % (s["margin_usdt"], saldo))
        check("Tiktok LONG: risiko = 2% saldo virtual",
              abs(s["risk_usdt"] - 0.02 * saldo) < 1e-6,
              "risk=%s" % (s["risk_usdt"],))
        check("Tiktok LONG: jarak SL 0,5-4% harga",
              0.005 <= sl_dist / s["entry"] <= 0.04,
              "sl_pct=%.4f" % (sl_dist / s["entry"],))
    logging.disable(logging.NOTSET)


def test_tiktok_evaluate_short_lolos():
    """v1.6.0: setup SHORT tiktok lolos semua gerbang (cermin LONG)
    — TP1/TP2 di bawah entry dengan kelipatan yang sama."""
    import logging
    logging.disable(logging.CRITICAL)
    ticker = _tiktok_ticker(last_price="1.0010")
    mon, mc = _tiktok_mon(tempfile.mkdtemp(), _tiktok_klines_short, ticker)
    s = mon._evaluate(dict(ticker), None)
    check("Tiktok SHORT: setup lolos (skor 100, flag tiktok)",
          s is not None and s["side"] == "SELL" and s["score"] == 100
          and s.get("tiktok") is True,
          "s=%s" % (s,))
    if s:
        tick = 0.0001
        sl_dist = s["sl"] - s["entry"]
        check("Tiktok SHORT: TP1 = 0,9x jarak SL, TP2 = 1,5x jarak SL",
              abs((s["entry"] - s["tp1_price"]) - 0.9 * sl_dist) <= tick
              and abs((s["entry"] - s["tp2_price"]) - 1.5 * sl_dist) <= tick
              and s["entry"] > s["tp1_price"] > s["tp2_price"],
              "entry=%s tp1=%s tp2=%s sl=%s" % (s["entry"], s["tp1_price"],
                                                s["tp2_price"], s["sl"]))
    logging.disable(logging.NOTSET)


def test_tiktok_evaluate_tolak():
    """v1.6.0: tiap penolakan tiktok bekerja — volume, tren tidak
    searah, EMA tidak sejajar, pullback, konfirmasi 30m, funding,
    lonjakan 1 jam, BTC dump, market cap."""
    import logging
    logging.disable(logging.CRITICAL)
    ticker = _tiktok_ticker()
    # Penolakan: volume 24j < $50 jt.
    t_low = _tiktok_ticker(quote_volume="30000000")
    mon, _ = _tiktok_mon(tempfile.mkdtemp(), _tiktok_klines_long, t_low)
    check("Tiktok: vol 24j $30 jt -> tolak",
          mon._evaluate(dict(t_low), None) is None)
    # Penolakan: tren campuran (harga di atas EMA 125 tapi EMA 8 di
    # bawah EMA 21) -> bukan setup tiktok.
    t_campur = _tiktok_ticker(last_price="0.9420")
    mon2, _ = _tiktok_mon(tempfile.mkdtemp(), _tiktok_klines_campur,
                          t_campur)
    k1h_c, _ = _tiktok_klines_campur()
    cl_c = M.closes(k1h_c[:-1])
    check("Tiktok fixture campur: harga > EMA125 tapi EMA8 < EMA21",
          0.9420 > M.ema(cl_c, 125) and M.ema(cl_c, 8) < M.ema(cl_c, 21),
          "e8=%.4f e21=%.4f e125=%.4f"
          % (M.ema(cl_c, 8), M.ema(cl_c, 21), M.ema(cl_c, 125)))
    check("Tiktok: tren campuran -> tolak",
          mon2._evaluate(dict(t_campur), None) is None)
    # Penolakan: EMA tidak sejajar — harga di atas EMA 125, EMA 8 di
    # atas EMA 21, tapi EMA 21 masih di bawah EMA 125 (V-shape).
    def _vshape():
        """Pembuat klines V-shape: turun panjang lalu naik tajam, untuk menguji gerbang keselarasan EMA."""
        closes_1h = [1.30 - i * 0.004 for i in range(130)]
        closes_1h += [0.784 + j * 0.012 for j in range(1, 20)]
        k1h = [kline(c - 0.0005, c) for c in closes_1h]
        k1h.append(kline(closes_1h[-1], closes_1h[-1] + 0.0005))
        return k1h, _tiktok_klines_long()[1]
    k1h_v, _ = _vshape()
    cl_v = M.closes(k1h_v[:-1])
    e8_v, e21_v, e125_v = (M.ema(cl_v, 8), M.ema(cl_v, 21),
                          M.ema(cl_v, 125))
    check("Tiktok fixture V-shape: harga > EMA125, EMA8 > EMA21, "
          "tapi EMA21 < EMA125",
          1.012 > e125_v and e8_v > e21_v and e21_v < e125_v,
          "e8=%.4f e21=%.4f e125=%.4f" % (e8_v, e21_v, e125_v))
    t_v = _tiktok_ticker(last_price="1.0120")
    mon3, _ = _tiktok_mon(tempfile.mkdtemp(), _vshape, t_v)
    check("Tiktok: EMA tidak sejajar -> tolak",
          mon3._evaluate(dict(t_v), None) is None)
    # Penolakan: pullback — low candle 1h terakhir di atas EMA 8
    # (tidak masuk zona).
    def _tanpa_pullback():
        """Pembuat klines tiktok tanpa pullback: low candle 1h terakhir di atas EMA 8, untuk menguji penolakan pullback."""
        k1h, k30m = _tiktok_klines_long()
        cl = M.closes(k1h[:-1])
        e8 = M.ema(cl, 8)
        k1h[-2] = [0, "0.994", "%.8f" % (e8 + 0.006), "%.8f" % (e8 + 0.005),
                   "0.9990", "1000", 0, "30000000", 0, "0", "0", "0"]
        return k1h, k30m
    mon4, _ = _tiktok_mon(tempfile.mkdtemp(), _tanpa_pullback, ticker)
    check("Tiktok: low 1h di atas EMA 8 (tanpa pullback) -> tolak",
          mon4._evaluate(dict(ticker), None) is None)
    # Penolakan: konfirmasi 30m — candle biasa (bukan engulfing/pin).
    def _tanpa_konfirmasi():
        """Pembuat klines tiktok tanpa candle konfirmasi 30m: candle hijau biasa, untuk menguji penolakan konfirmasi."""
        k1h, k30m = _tiktok_klines_long()
        k30m[-2] = [0, "0.9990", "0.9995", "0.9988", "0.9992",
                    "1000", 0, "30000000", 0, "0", "0", "0"]
        return k1h, k30m
    mon5, _ = _tiktok_mon(tempfile.mkdtemp(), _tanpa_konfirmasi, ticker)
    check("Tiktok: candle 30m biasa (bukan engulfing/pin) -> tolak",
          mon5._evaluate(dict(ticker), None) is None)
    # Penolakan: funding +0,15% untuk LONG (long bayar).
    mon6, _ = _tiktok_mon(tempfile.mkdtemp(), _tiktok_klines_long, ticker,
                          funding=0.0015)
    check("Tiktok: funding +0,15% -> LONG tolak",
          mon6._evaluate(dict(ticker), None) is None)
    # Penolakan: funding -0,15% untuk SHORT (short bayar).
    t_short = _tiktok_ticker(last_price="1.0010")
    mon7, _ = _tiktok_mon(tempfile.mkdtemp(), _tiktok_klines_short, t_short,
                          funding=-0.0015)
    check("Tiktok: funding -0,15% -> SHORT tolak",
          mon7._evaluate(dict(t_short), None) is None)
    # Penolakan: lonjakan 1 jam +50%.
    def _spike():
        """Pembuat klines tiktok dengan lonjakan 1 jam +50% pada candle 1h, untuk menguji penolakan spike."""
        k1h, k30m = _tiktok_klines_long()
        k1h[-2] = [0, "0.0100", "0.0151", "0.0099", "0.0150",
                   "1000", 0, "30000000", 0, "0", "0", "0"]
        return k1h, k30m
    mon8, _ = _tiktok_mon(tempfile.mkdtemp(), _spike, ticker)
    check("Tiktok: lonjakan 1 jam +50% -> tolak",
          mon8._evaluate(dict(ticker), None) is None)
    # Penolakan: BTC 15m dump -1% -> LONG tolak.
    mon9, mc9 = _tiktok_mon(tempfile.mkdtemp(), _tiktok_klines_long, ticker)
    dump = [kline(0.0110, 0.0109), kline(0.0109, 0.0108),
            kline(0.0108, 0.0107), kline(0.0107, 0.0106),
            kline(0.0106, 0.0105)]
    mc9.klines = (lambda s, iv, limit=100, _old=mc9.klines:
                  dump if s == "BTCUSDT" else _old(s, iv, limit))
    check("Tiktok: BTC 15m dump -> LONG tolak",
          mon9._evaluate(dict(ticker), None) is None)
    # Penolakan: market cap < $50 jt dan tidak ada di CoinGecko.
    mon10, _ = _tiktok_mon(tempfile.mkdtemp(), _tiktok_klines_long, ticker,
                           market_cap=10000000)
    check("Tiktok: market cap $10 jt -> tolak",
          mon10._evaluate(dict(ticker), None) is None)
    mon11, _ = _tiktok_mon(tempfile.mkdtemp(), _tiktok_klines_long, ticker,
                           market_cap=None)
    check("Tiktok: tidak ada di CoinGecko -> tolak",
          mon11._evaluate(dict(ticker), None) is None)
    logging.disable(logging.NOTSET)


def test_tiktok_structural_sl():
    """v1.6.0: SL struktural = swing 6 candle 1H terakhir yang
    sudah tutup (BUY: low terendah - 0,1%; SELL: high tertinggi
    + 0,1%); data kurang dari 6 candle -> None."""
    import logging
    logging.disable(logging.CRITICAL)
    mon = M.Monitor(_tiktok_cfg(tempfile.mkdtemp()), MockClient(),
                    _logger())
    ks = [kline(1.0000 + i * 0.001, 1.0000 + i * 0.001)
          for i in range(10)]
    sl_buy = mon._tiktok_structural_sl(ks, "BUY")
    low6 = min(float(k[3]) for k in ks[-6:])
    check("Tiktok SL struktural BUY: low 6 candle x 0,999",
          sl_buy is not None and abs(sl_buy - low6 * 0.999) < 1e-9,
          "sl=%s low6=%s" % (sl_buy, low6))
    sl_sell = mon._tiktok_structural_sl(ks, "SELL")
    high6 = max(float(k[2]) for k in ks[-6:])
    check("Tiktok SL struktural SELL: high 6 candle x 1,001",
          sl_sell is not None and abs(sl_sell - high6 * 1.001) < 1e-9,
          "sl=%s high6=%s" % (sl_sell, high6))
    check("Tiktok SL struktural: < 6 candle -> None",
          mon._tiktok_structural_sl(ks[:5], "BUY") is None)
    logging.disable(logging.NOTSET)


def test_tiktok_sl_batas():
    """v1.6.0: jarak SL di luar 0,5-4% harga ditolak — terlalu
    dekat (tren lambat, swing rapat) dan terlalu jauh (tren
    kencang, swing lebar)."""
    import logging
    logging.disable(logging.CRITICAL)
    # Terlalu dekat: step 0,0003 + pullback tutup 0,9945 (tanpa
    # lompatan) -> jarak SL ~0,42% < 0,5%.
    t_dekat = _tiktok_ticker(last_price="0.9945")
    mon, _ = _tiktok_mon(
        tempfile.mkdtemp(),
        lambda: _tiktok_klines_long(step=0.0003, pb_close=0.9945),
        t_dekat)
    check("Tiktok: jarak SL < 0,5% (terlalu dekat) -> tolak",
          mon._evaluate(dict(t_dekat), None) is None)
    check("Tiktok: alasan menyebut 'terlalu dekat'",
          any("terlalu dekat" in r.get("reason", "")
              for r in mon._rejects),
          "rejects=%s" % (mon._rejects,))
    # Terlalu jauh: step 0,009 (tren kencang) -> jarak SL ~4,4% > 4%.
    ticker = _tiktok_ticker()
    mon2, _ = _tiktok_mon(
        tempfile.mkdtemp(),
        lambda: _tiktok_klines_long(step=0.009),
        ticker)
    check("Tiktok: jarak SL > 4% (terlalu jauh) -> tolak",
          mon2._evaluate(dict(ticker), None) is None)
    check("Tiktok: alasan menyebut 'terlalu jauh'",
          any("terlalu jauh" in r.get("reason", "")
              for r in mon2._rejects),
          "rejects=%s" % (mon2._rejects,))
    logging.disable(logging.NOTSET)


def test_tiktok_margin_band():
    """v1.6.0: margin tiktok rentang 5-10% saldo virtual (seperti
    harian v1.5.58) — di bawah 5% atau di atas 10% ditolak; di
    dalam rentang lolos; tepat di batas (inklusif) lolos."""
    import logging
    logging.disable(logging.CRITICAL)
    ticker = _tiktok_ticker()
    # (1) Di atas maksimum: leverage maks simbol 5x -> margin ~5x
    # lipat (~$24) > 10% saldo ($7,34) -> tolak.
    mon, mc = _tiktok_mon(tempfile.mkdtemp(), _tiktok_klines_long, ticker)
    mc.bracket_max = 5
    check("Tiktok margin 5-10%: leverage 5x -> margin > 10% saldo "
          "-> tolak",
          mon._evaluate(dict(ticker), None) is None)
    check("Tiktok margin 5-10%: alasan menyebut 'di atas 10% saldo'",
          any("di atas 10% saldo" in r.get("reason", "")
              for r in mon._rejects),
          "rejects=%s" % (mon._rejects,))
    # (2) Di dalam rentang: fixture LONG default lolos.
    mon2, _ = _tiktok_mon(tempfile.mkdtemp(), _tiktok_klines_long, ticker)
    s = mon2._evaluate(dict(ticker), None)
    saldo2 = mon2.state["virtual_balance"]
    check("Tiktok margin 5-10%: margin fixture di dalam rentang -> lolos",
          s is not None
          and 0.05 * saldo2 <= s["margin_usdt"] <= 0.10 * saldo2,
          "s=%s" % (s,))
    # (3) Di bawah minimum: step 0,004 (SL ~2,9%) -> margin ~$2,54
    # < 5% saldo ($3,67) -> tolak.
    mon3, _ = _tiktok_mon(
        tempfile.mkdtemp(),
        lambda: _tiktok_klines_long(step=0.004),
        ticker)
    check("Tiktok margin 5-10%: margin < 5% saldo -> tolak",
          mon3._evaluate(dict(ticker), None) is None)
    check("Tiktok margin 5-10%: alasan menyebut 'di bawah 5% saldo'",
          any("di bawah 5% saldo" in r.get("reason", "")
              for r in mon3._rejects),
          "rejects=%s" % (mon3._rejects,))
    # (4) Batas tepat (inklusif): ukur margin fixture dengan rentang
    # dilonggarkan, lalu pasang batas tepat di rasio itu — lolos;
    # geser batas 0,1% ke luar — ditolak.
    mon4, _ = _tiktok_mon(tempfile.mkdtemp(), _tiktok_klines_long, ticker)
    mon4.cfg["tiktok_margin_min_pct"] = 0.0
    mon4.cfg["tiktok_margin_max_pct"] = 1.0
    s4 = mon4._evaluate(dict(ticker), None)
    check("Tiktok margin 5-10%: probe margin fixture",
          s4 is not None, "s4=%s" % (s4,))
    if s4:
        rasio = s4["margin_usdt"] / mon4.state["virtual_balance"]
        mon5, _ = _tiktok_mon(tempfile.mkdtemp(), _tiktok_klines_long,
                              ticker)
        mon5.cfg["tiktok_margin_min_pct"] = rasio * 0.999
        mon5.cfg["tiktok_margin_max_pct"] = rasio * 1.001
        check("Tiktok margin 5-10%: margin tepat di batas -> lolos",
              mon5._evaluate(dict(ticker), None) is not None)
        mon6, _ = _tiktok_mon(tempfile.mkdtemp(), _tiktok_klines_long,
                              ticker)
        mon6.cfg["tiktok_margin_min_pct"] = rasio * 1.001
        check("Tiktok margin 5-10%: min 0,1% di atas margin -> tolak",
              mon6._evaluate(dict(ticker), None) is None)
        mon7, _ = _tiktok_mon(tempfile.mkdtemp(), _tiktok_klines_long,
                              ticker)
        mon7.cfg["tiktok_margin_max_pct"] = rasio * 0.999
        check("Tiktok margin 5-10%: maks 0,1% di bawah margin -> tolak",
              mon7._evaluate(dict(ticker), None) is None)
    logging.disable(logging.NOTSET)


def test_tiktok_open_position_market():
    """v1.6.0: open posisi tiktok = MARKET (bukan LIMIT harian),
    TP/SL algo langsung terpasang + terverifikasi, TP1 limit di
    0,9x jarak SL, state posisi berflag tiktok + angka risiko."""
    import logging
    logging.disable(logging.CRITICAL)
    ticker = _tiktok_ticker()
    mon, mc = _tiktok_mon(tempfile.mkdtemp(), _tiktok_klines_long, ticker)
    s = mon._evaluate(dict(ticker), None)
    check("Tiktok open: setup didapat", s is not None, "s=%s" % (s,))
    if s is None:
        logging.disable(logging.NOTSET)
        return
    # Mock tidak mensimulasikan fill di positionRisk (di live, posisi
    # langsung terbaca sesudah market terisi) — tanpa ini ensure_tp_sl
    # berhenti lebih awal ("posisi sudah tutup") dan TP/SL tidak
    # terpasang. Jalur _position_open sendiri sudah diuji tes v1.4.1.
    mon._position_open = lambda symbol: True
    ok = mon.open_position(dict(s))
    market = [p for p in mc.place_calls if p.get("type") == "MARKET"]
    check("Tiktok open: entry MARKET (1 order market, bukan LIMIT)",
          ok is True and len(market) == 1
          and market[0]["symbol"] == "TESTUSDT",
          "place_calls=%s" % (mc.place_calls,))
    algos = [o for o in mc._algo_orders if o.get("algoStatus") == "NEW"]
    check("Tiktok open: TP2 + SL algo terpasang (2 kaki NEW)",
          len(algos) == 2, "algos=%s" % (algos,))
    limits = [o for o in mc._orders if o.get("type") == "LIMIT"
              and o.get("reduceOnly") in ("true", True)]
    check("Tiktok open: TP1 limit terpasang di 0,9x jarak SL",
          len(limits) == 1
          and abs(float(limits[0]["price"]) - s["tp1_price"]) <= 0.0001,
          "limits=%s tp1=%s" % (limits, s["tp1_price"]))
    st = mon.state["positions"].get("TESTUSDT", {})
    check("Tiktok open: state berflag tiktok + risiko/margin/tp2/sl_dist",
          st.get("tiktok") is True
          and abs(st.get("risk_usdt", 0) - s["risk_usdt"]) < 1e-9
          and abs(st.get("margin_usdt", 0) - s["margin_usdt"]) < 1e-9
          and st.get("tp2_price") == s["tp2_price"]
          and abs(st.get("sl_dist", 0) - s["sl_dist"]) < 1e-9,
          "st=%s" % (st,))
    check("Tiktok open: trade tiktok #1 hari ini dicatat",
          mon.state.get("tiktok_trades_today") == 1)
    check("Tiktok open: tidak ada pending limit entry (bukan harian)",
          len(mon.state.get("pending_entries", {})) == 0)
    logging.disable(logging.NOTSET)


def _tiktok_mon_pos(tmp, age_min, pnl, qty=500.0, qty_open=500.0,
                    entry=0.1000, side="BUY", mark=0.1005):
    """Monitor + posisi tiktok untuk uji exit. TP/SL algo sudah aktif."""
    import datetime as _dt
    mc = MockClient()
    mon = M.Monitor(_tiktok_cfg(tmp), mc, _logger())
    mon.filters["TESTUSDT"] = {"tickSize": 0.0001, "stepSize": 1,
                               "minQty": 1, "minNotional": 5}
    st = {"entry_time": (_dt.datetime.now(M.WIB)
                        - _dt.timedelta(minutes=age_min)).isoformat(),
          "peak": 0.0, "breakeven_done": False,
          "tp_price": entry + 0.0002, "sl_price": entry - 0.0001,
          "tp1_price": entry + 0.0001, "tp1_qty": qty_open * 0.4,
          "tp2_price": entry + 0.0002, "risk_usdt": 1.0,
          "margin_usdt": 10.0, "qty_open": qty_open, "tiktok": True,
          "scalp": False,
          "entry_price": entry, "qty": qty_open, "side": side}
    mon.state["positions"]["TESTUSDT"] = dict(st)
    amt = qty if side == "BUY" else -qty
    mc.positions = [{"symbol": "TESTUSDT", "positionAmt": "%.0f" % amt,
                     "entryPrice": "%.4f" % entry,
                     "markPrice": "%.4f" % mark,
                     "unRealizedProfit": "%.2f" % pnl, "leverage": "20"}]
    mc.place_tp_sl("TESTUSDT", side, entry + 0.0002, entry - 0.0001)
    pos = {"symbol": "TESTUSDT", "side": side, "entry": entry,
           "qty": qty, "pnl": pnl, "mark": mark}
    return mon, mc, pos


def test_tiktok_manage():
    """v1.6.0: exit tiktok — BEP sesudah TP1, safety net 1,2x risiko,
    pasang ulang TP1 bila hilang; dan yang TIDAK ada: tutup akhir
    hari, time exit, TP fleksibel, tutup manual, potong setengah
    risiko (posisi boleh lintas hari)."""
    import logging
    logging.disable(logging.CRITICAL)
    # BEP: qty tinggal 60% (TP1 40% kena) -> SL ke entry +0,1%.
    mon, mc, pos = _tiktok_mon_pos(tempfile.mkdtemp(), 10, 0.60,
                                   qty=300.0, qty_open=500.0, entry=0.1000,
                                   mark=0.1005)
    got = mon.manage_position(dict(pos))
    be = [o for o in mc._algo_orders if o.get("orderType") == "STOP_MARKET"
          and o.get("algoStatus") == "NEW"]
    check("Tiktok BEP: TP1 kena -> SL digeser ke entry +0,1% (0.1001)",
          got is False and any(
              abs(float(o["triggerPrice"]) - 0.1001) < 1e-6 for o in be)
          and mon.state["positions"]["TESTUSDT"].get("breakeven_done")
          is True,
          "be=%s" % [o.get("triggerPrice") for o in be])
    # TP1 hilang: posisi utuh, limit TP1 tidak ada -> dipasang ulang.
    mon, mc, pos = _tiktok_mon_pos(tempfile.mkdtemp(), 10, 0.10)
    check("Tiktok TP1: limit hilang -> dipasang ulang 1x per tick",
          mon.manage_position(dict(pos)) is False
          and any(o.get("type") == "LIMIT"
                  and abs(float(o.get("price", 0)) - 0.1001) <= 0.0002
                  for o in mc._orders),
          "orders=%s" % (mc._orders,))
    # Safety net tiktok: -1,30 (1,2x risiko $1,00) -> tutup; -1,00 -> tahan.
    mon, mc, pos = _tiktok_mon_pos(tempfile.mkdtemp(), 10, -1.30)
    check("Tiktok safety net: -1,30 > 1,2x risiko -> tutup",
          mon.manage_position(dict(pos)) is True
          and len(mc.close_calls) == 1)
    mon, mc, pos = _tiktok_mon_pos(tempfile.mkdtemp(), 10, -1.00)
    check("Tiktok safety net: -1,00 di bawah 1,2x risiko -> ditahan",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    # TIDAK ada tutup akhir hari: entry kemarin (UTC) -> DITAHAN.
    mon, mc, pos = _tiktok_mon_pos(tempfile.mkdtemp(), 60 * 26, 0.10)
    check("Tiktok: ganti hari UTC -> DITAHAN (posisi boleh lintas hari)",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    # TIDAK ada time exit / TP fleksibel: umur 60 mnt, profit +0,60,
    # momentum berbalik (candle 1m merah) -> DITAHAN.
    mon, mc, pos = _tiktok_mon_pos(tempfile.mkdtemp(), 60, 0.60)
    mc.klines = lambda s, iv, limit=100: (
        [kline(0.0102, 0.0100) for _ in range(12)] if iv == "1m" else
        MockClient.klines(mc, s, iv, limit))
    check("Tiktok: umur 60 mnt + profit +0,60 & reversal 1m -> DITAHAN "
          "(tanpa time exit / TP fleksibel)",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    # TIDAK ada potong setengah risiko: umur >= 3 mnt, floating -0,60
    # (di bawah -0,5x risiko $1,00) -> DITAHAN (harian akan menutup).
    mon, mc, pos = _tiktok_mon_pos(tempfile.mkdtemp(), 10, -0.60)
    check("Tiktok: floating -0,60 (lewat -0,5x risiko) -> DITAHAN "
          "(tanpa potong setengah risiko)",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    logging.disable(logging.NOTSET)


def test_tiktok_reversal_close():
    """v1.6.1 (perintah Ayah 10 Des 2026 09:22 WIB): tutup balik
    arah tiktok — floating pernah mencapai puncak >= $0,30 lalu
    menyusut >= $0,30 dari puncak -> tutup PENUH via market
    (berlaku juga sesudah TP1). v1.6.2 (perintah Ayah 10 Des 2026
    19:59 WIB): tambah pemicu persen — menyusut >= 30% dari
    puncak juga tutup penuh (OR). Puncak dilacak naik saja; posisi
    warisan mulai dari max(0, floating). Tidak terpicu bila
    puncak < $0,30, susut < $0,30 DAN < 30%, atau floating masih
    di puncak. Mode normal/harian tidak terpengaruh."""
    import logging
    logging.disable(logging.CRITICAL)
    # Puncak naik saja + pemicu tepat di puncak - 0,30 (tutup PENUH).
    mon, mc, pos = _tiktok_mon_pos(tempfile.mkdtemp(), 10, 0.50)
    check("Tiktok balik arah: puncak pertama +0,50 tercatat",
          mon.manage_position(dict(pos)) is False
          and mon.state["positions"]["TESTUSDT"].get("peak_float_usdt")
          == 0.50 and len(mc.close_calls) == 0)
    pos["pnl"] = 0.40
    check("Tiktok balik arah: susut 0,10 (< 0,30) -> ditahan, puncak "
          "tetap 0,50",
          mon.manage_position(dict(pos)) is False
          and mon.state["positions"]["TESTUSDT"].get("peak_float_usdt")
          == 0.50 and len(mc.close_calls) == 0)
    pos["pnl"] = 0.36
    check("Tiktok balik arah: susut 0,14 (< 0,30 dan < 30%) -> "
          "ditahan",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    pos["pnl"] = 0.20
    check("Tiktok balik arah: susut 0,30 (tepat) -> tutup PENUH qty "
          "500 (bukan parsial 300), limit TP1 ikut dibatalkan",
          mon.manage_position(dict(pos)) is True
          and len(mc.close_calls) == 1
          and float(mc.close_calls[0].get("quantity")) == 500.0
          and not any(o.get("status") == "NEW"
                      and o.get("type") == "LIMIT"
                      for o in mc._orders),
          "close=%s orders=%s" % (mc.close_calls, mc._orders))
    # TIDAK terpicu bila puncak < 0,30 (walau susut sudah 0,30).
    mon, mc, pos = _tiktok_mon_pos(tempfile.mkdtemp(), 10, 0.29)
    check("Tiktok balik arah: puncak +0,29 -> ditahan",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    pos["pnl"] = -0.01
    check("Tiktok balik arah: puncak 0,29, susut 0,30 tapi puncak "
          "< 0,30 -> ditahan",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    # TIDAK terpicu bila floating masih di puncak.
    mon, mc, pos = _tiktok_mon_pos(tempfile.mkdtemp(), 10, 0.50)
    check("Tiktok balik arah: floating masih di puncak +0,50 -> "
          "ditahan",
          mon.manage_position(dict(pos)) is False
          and mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    # Posisi warisan: mulai dari max(0, floating) — rugi sebelum
    # redeploy tidak dihitung sebagai puncak.
    mon, mc, pos = _tiktok_mon_pos(tempfile.mkdtemp(), 10, -0.20)
    check("Tiktok balik arah warisan: pertama terlihat -0,20 -> "
          "puncak mulai 0,00",
          mon.manage_position(dict(pos)) is False
          and mon.state["positions"]["TESTUSDT"].get("peak_float_usdt")
          == 0.0 and len(mc.close_calls) == 0)
    pos["pnl"] = 0.10
    check("Tiktok balik arah warisan: puncak baru 0,10 (< 0,30) -> "
          "ditahan",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    pos["pnl"] = 0.40
    check("Tiktok balik arah warisan: puncak naik ke 0,40 -> ditahan "
          "(di puncak)",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    pos["pnl"] = 0.10
    check("Tiktok balik arah warisan: susut 0,30 dari puncak 0,40 -> "
          "tutup penuh",
          mon.manage_position(dict(pos)) is True
          and len(mc.close_calls) == 1)
    # Berlaku sesudah TP1: sisa 60% ikut tertutup penuh.
    mon, mc, pos = _tiktok_mon_pos(tempfile.mkdtemp(), 10, 0.50,
                                   qty=300.0, qty_open=500.0, entry=0.1000,
                                   mark=0.1005)
    check("Tiktok balik arah sesudah TP1: puncak +0,50 (sisa 60%) -> "
          "ditahan",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    pos["pnl"] = 0.20
    check("Tiktok balik arah sesudah TP1: susut 0,30 -> tutup PENUH "
          "sisa qty 300 (bukan parsial 180)",
          mon.manage_position(dict(pos)) is True
          and len(mc.close_calls) == 1
          and float(mc.close_calls[0].get("quantity")) == 300.0,
          "close=%s" % (mc.close_calls,))
    # Regresi: mode normal + harian tidak terpengaruh (puncak +0,50,
    # floating +0,20 -> ditahan).
    mon, mc, pos = _normal_mon_pos(tempfile.mkdtemp(), 10, 0.20)
    mon.state["positions"]["TESTUSDT"]["peak"] = 0.50
    check("Normal: puncak +0,50, floating +0,20 -> ditahan (aturan "
          "balik arah hanya tiktok)",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    mon, mc, pos = _harian_mon_pos(tempfile.mkdtemp(), 1, 0.20)
    mon.state["positions"]["TESTUSDT"]["peak"] = 0.50
    check("Harian: puncak +0,50, floating +0,20 -> ditahan (aturan "
          "balik arah hanya tiktok)",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    logging.disable(logging.NOTSET)


def test_tiktok_reversal_giveback_pct():
    """v1.6.2 (perintah Ayah 10 Des 2026 19:59 WIB): tutup balik
    arah tiktok — pemicu persen, OR dengan pemicu absolut $0,30.
    Puncak 0,50: floating 0,35 (tepat 30%) tutup, 0,36 ditahan.
    Puncak 2,00: floating 1,70 tutup lewat pemicu absolut (susut
    $0,30, baru 15%), 1,71 ditahan. Puncak 0,20 (< peak_min 0,30)
    tidak tutup walau susut 50%. Override pct lewat config string
    (20) -> pemicu di 0,8x puncak: 0,40 tutup, 0,41 ditahan."""
    import logging
    logging.disable(logging.CRITICAL)
    # Pemicu persen tepat di batas: puncak 0,50 -> 0,35 tutup.
    mon, mc, pos = _tiktok_mon_pos(tempfile.mkdtemp(), 10, 0.50)
    check("Tiktok balik arah persen: puncak +0,50 tercatat",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    pos["pnl"] = 0.35
    check("Tiktok balik arah persen: floating 0,35 (tepat 30% dari "
          "puncak 0,50) -> tutup PENUH qty 500, limit TP1 ikut "
          "dibatalkan",
          mon.manage_position(dict(pos)) is True
          and len(mc.close_calls) == 1
          and float(mc.close_calls[0].get("quantity")) == 500.0
          and not any(o.get("status") == "NEW"
                      and o.get("type") == "LIMIT"
                      for o in mc._orders),
          "close=%s orders=%s" % (mc.close_calls, mc._orders))
    # Satu sen di atas batas persen -> ditahan.
    mon, mc, pos = _tiktok_mon_pos(tempfile.mkdtemp(), 10, 0.50)
    mon.manage_position(dict(pos))
    pos["pnl"] = 0.36
    check("Tiktok balik arah persen: floating 0,36 (susut 28% < "
          "30%, < $0,30) -> ditahan",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    # Puncak besar: pemicu absolut lebih dulu kena (susut $0,30
    # baru 15% dari puncak 2,00).
    mon, mc, pos = _tiktok_mon_pos(tempfile.mkdtemp(), 10, 2.00)
    mon.manage_position(dict(pos))
    pos["pnl"] = 1.70
    check("Tiktok balik arah persen: puncak 2,00, floating 1,70 "
          "(susut $0,30, baru 15%) -> tutup lewat pemicu absolut",
          mon.manage_position(dict(pos)) is True
          and len(mc.close_calls) == 1)
    mon, mc, pos = _tiktok_mon_pos(tempfile.mkdtemp(), 10, 2.00)
    mon.manage_position(dict(pos))
    pos["pnl"] = 1.71
    check("Tiktok balik arah persen: puncak 2,00, floating 1,71 "
          "(susut $0,29 dan 14,5%) -> ditahan",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    # Puncak di bawah peak_min: tidak tutup walau susut 50%.
    mon, mc, pos = _tiktok_mon_pos(tempfile.mkdtemp(), 10, 0.20)
    mon.manage_position(dict(pos))
    pos["pnl"] = 0.10
    check("Tiktok balik arah persen: puncak 0,20 (< 0,30), "
          "floating 0,10 (susut 50%) -> ditahan",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    # Override pct lewat config string: 20 -> pemicu di 0,8x
    # puncak (puncak 0,50 -> tutup di 0,40, ditahan di 0,41).
    tmp = tempfile.mkdtemp()
    ini_path = os.path.join(tmp, "config.ini")
    with open(ini_path, "w", encoding="utf-8") as f:
        f.write("[monitor]\ntiktok_reversal_giveback_pct = 20\n")
    cfg = M.load_config(ini_path)
    check("Tiktok balik arah persen: load_config dari string config "
          "pct 20 -> float 20.0",
          isinstance(cfg["tiktok_reversal_giveback_pct"], float)
          and cfg["tiktok_reversal_giveback_pct"] == 20.0)
    mon, mc, pos = _tiktok_mon_pos(tempfile.mkdtemp(), 10, 0.50)
    mon.cfg["tiktok_reversal_giveback_pct"] = \
        cfg["tiktok_reversal_giveback_pct"]
    mon.manage_position(dict(pos))
    pos["pnl"] = 0.41
    check("Tiktok balik arah persen override 20: floating 0,41 "
          "(susut 18% < 20%) -> ditahan",
          mon.manage_position(dict(pos)) is False
          and len(mc.close_calls) == 0)
    pos["pnl"] = 0.40
    check("Tiktok balik arah persen override 20: floating 0,40 "
          "(tepat 20% dari puncak 0,50) -> tutup penuh",
          mon.manage_position(dict(pos)) is True
          and len(mc.close_calls) == 1)
    logging.disable(logging.NOTSET)


def test_tiktok_lock_green_dan_circuit_breaker():
    """v1.6.0: kunci hijau tiktok (PnL >= +$5,00 stop buka baru)
    dan circuit breaker tiktok (2 SL beruntun stop hari itu) —
    kunci dan counter sendiri, tidak memakai kunci harian."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_tiktok_cfg(tempfile.mkdtemp()), mc, _logger())
    mon.cfg["funding_avoid_minutes"] = 0
    mon.state["tiktok_consec_sl"] = 0
    calls = []
    orig_ticker = mc.ticker_24h

    def counting_ticker(symbol=None):
        """Pembungkus ticker_24h yang menghitung pemanggilan ticker, untuk membuktikan scan terkunci (tidak memanggil ticker) saat PnL hijau mencapai ambang."""
        calls.append(1)
        return orig_ticker(symbol)

    mc.ticker_24h = counting_ticker
    check("Tiktok kunci hijau: PnL +5,60 -> scan None, ticker tidak "
          "dipanggil",
          mon.scan(5.60) is None and len(calls) == 0)
    check("Tiktok kunci hijau: PnL tepat +5,00 -> terkunci juga",
          mon.scan(5.00) is None and len(calls) == 0)
    # Circuit breaker: 2 SL beruntun -> scan None; 1 SL -> jalan.
    mon.state["tiktok_consec_sl"] = 2
    check("Tiktok circuit breaker: 2 SL beruntun -> scan None, ticker "
          "tidak dipanggil",
          mon.scan(-1.00) is None and len(calls) == 0)
    mon.state["tiktok_consec_sl"] = 1
    check("Tiktok circuit breaker: 1 SL beruntun -> scan jalan (ticker "
          "dipanggil)",
          mon.scan(-1.00) is not None or len(calls) == 1)
    # Kunci harian tidak mempengaruhi tiktok (dan sebaliknya).
    mon.state["tiktok_consec_sl"] = 0
    mon.state["harian_consec_sl"] = 2
    n_calls = len(calls)
    mon.scan(-1.00)
    check("Tiktok: harian_consec_sl=2 tidak memblokir scan tiktok",
          len(calls) == n_calls + 1)
    logging.disable(logging.NOTSET)


def test_tiktok_reentry_cooldown_4h():
    """v1.6.0: jeda re-entry sesudah tutup rugi di mode tiktok = 4 jam
    (seperti harian). Mode normal tetap 7 jam."""
    import logging
    logging.disable(logging.CRITICAL)
    mon = M.Monitor(_tiktok_cfg(tempfile.mkdtemp()), MockClient(),
                    _logger())
    check("tiktok: _reentry_hours() == 4", mon._reentry_hours() == 4)
    mon.state["loss_cooldown"]["TESTUSDT"] = M.ts_ms() - 5 * 3600 * 1000
    check("tiktok: rugi 5 jam lalu -> TIDAK dalam jeda (4 jam)",
          not mon._in_loss_cooldown("TESTUSDT"))
    mon.state["loss_cooldown"]["TESTUSDT"] = M.ts_ms() - 3 * 3600 * 1000
    check("tiktok: rugi 3 jam lalu -> masih dalam jeda",
          mon._in_loss_cooldown("TESTUSDT"))
    logging.disable(logging.NOTSET)


def test_tiktok_precedence():
    """v1.6.0: precedence mode tiktok > harian > scalp > normal —
    bila tiktok_mode dan harian_mode sama-sama menyala, scan memakai
    jalur tiktok; bila tiktok mati, jalur harian jalan."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_tiktok_cfg(tempfile.mkdtemp()), mc, _logger())
    mon.cfg["harian_mode"] = True
    mon.cfg["funding_avoid_minutes"] = 0
    mc.tickers = [{"symbol": "TESTUSDT", "quoteVolume": "80000000",
                   "lastPrice": "0.9990", "priceChangePercent": "5.0",
                   "highPrice": "1.01", "lowPrice": "0.98"}]

    def _eval_tiktok(t, side):
        """Stub _evaluate_tiktok yang selalu mengembalikan setup tiktok berskor 100, untuk menguji precedence dispatch."""
        return {"symbol": "TESTUSDT", "side": "BUY", "entry": 0.9990,
                "tp": 1.02, "sl": 0.99, "qty": 10, "score": 100,
                "alasan": "stub tiktok", "tiktok": True}

    def _eval_harian(t, side):
        """Stub _evaluate_harian yang selalu mengembalikan setup harian berskor 80, untuk menguji precedence dispatch."""
        return {"symbol": "TESTUSDT", "side": "BUY", "entry": 0.9990,
                "tp": 1.02, "sl": 0.99, "qty": 10, "score": 80,
                "alasan": "stub harian", "harian": True}

    mon._evaluate_tiktok = _eval_tiktok
    mon._evaluate_harian = _eval_harian
    orig_fetch = M.fetch_market_caps
    M.fetch_market_caps = _fetch_market_caps_mati
    try:
        s = mon.scan(0.0)
        check("Tiktok precedence: tiktok + harian menyala -> setup tiktok",
              s is not None and s.get("tiktok") is True,
              "s=%s" % (s,))
        mon.cfg["tiktok_mode"] = False
        s2 = mon.scan(0.0)
        check("Tiktok precedence: tiktok mati -> setup harian",
              s2 is not None and s2.get("harian") is True,
              "s2=%s" % (s2,))
    finally:
        M.fetch_market_caps = orig_fetch
    logging.disable(logging.NOTSET)


def test_tiktok_scan_universe_volume():
    """v1.6.0: scan() mode tiktok mengevaluasi kandidat dalam urutan
    volume 24 jam (bukan |perubahan 24 jam|) — koin volume terbesar
    dievaluasi pertama."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_tiktok_cfg(tempfile.mkdtemp()), mc, _logger())
    mon.cfg["funding_avoid_minutes"] = 0
    mc.tickers = [
        {"symbol": "AAAUSDT", "quoteVolume": "10000000",
         "lastPrice": "1.0", "priceChangePercent": "50.0",
         "highPrice": "1.1", "lowPrice": "0.9"},
        {"symbol": "BBBUSDT", "quoteVolume": "900000000",
         "lastPrice": "1.0", "priceChangePercent": "1.0",
         "highPrice": "1.1", "lowPrice": "0.9"},
        {"symbol": "CCCUSDT", "quoteVolume": "500000000",
         "lastPrice": "1.0", "priceChangePercent": "-30.0",
         "highPrice": "1.1", "lowPrice": "0.9"}]
    seen = []

    def _eval_tt(t, side):
        """Stub _evaluate_tiktok yang mencatat urutan simbol yang dievaluasi lalu menolak semuanya."""
        seen.append(t["symbol"])
        return None

    mon._evaluate_tiktok = _eval_tt
    orig_fetch = M.fetch_market_caps
    M.fetch_market_caps = _fetch_market_caps_mati
    try:
        mon.scan(0.0)
    finally:
        M.fetch_market_caps = orig_fetch
    check("Tiktok scan: urutan evaluasi = volume menurun",
          seen == ["BBBUSDT", "CCCUSDT", "AAAUSDT"],
          "seen=%s" % (seen,))
    logging.disable(logging.NOTSET)


def test_guard_live_mode_v170():
    """v1.7.0 (perintah Ayah 13 Des 2026 00:41 WIB — mulai live):
    penjaga host dua arah. Tanpa flag live, host produksi tetap
    ditolak seperti dulu; dengan live_mode=True hanya
    fapi.binance.com yang lolos, host demo/testnet/spot/asing
    ditolak (fail-closed)."""
    # Tanpa flag live: perilaku lama persis.
    check("Guard v1.7.0 demo: host demo lolos",
          M.check_base_url("https://demo-fapi.binance.com")
          == "demo-fapi.binance.com")
    check("Guard v1.7.0 demo: host testnet lolos",
          M.check_base_url("https://testnet.binancefuture.com")
          == "testnet.binancefuture.com")
    for url in ("https://fapi.binance.com", "https://api.binance.com",
                "https://fapi1.binance.com", "https://evil.example.com"):
        try:
            M.check_base_url(url)
            check("Guard v1.7.0 demo menolak: %s" % url, False,
                  "tidak ditolak!")
        except M.DemoGuardError:
            check("Guard v1.7.0 demo menolak: %s" % url, True)
    # Dengan flag live: hanya fapi.binance.com.
    check("Guard v1.7.0 live: fapi.binance.com lolos",
          M.check_base_url("https://fapi.binance.com", live_mode=True)
          == "fapi.binance.com")
    for url in ("https://demo-fapi.binance.com",
                "https://testnet.binancefuture.com",
                "https://api.binance.com",
                "https://fapi1.binance.com",
                "https://evil.example.com"):
        try:
            M.check_base_url(url, live_mode=True)
            check("Guard v1.7.0 live menolak: %s" % url, False,
                  "tidak ditolak!")
        except M.DemoGuardError:
            check("Guard v1.7.0 live menolak: %s" % url, True)


def test_load_config_v170_live_keys():
    """v1.7.0 (live, perintah Ayah 13 Des 2026 00:41 WIB): kunci
    live_mode / daily_loss_limit_usdt / entries_enabled WAJIB
    dinormalisasi di load_config (pelajaran v1.5.7) dan diuji dari
    config string + ENV override. Default entries_enabled: True di
    demo, False di live (fail-closed fase verifikasi); nilai
    eksplisit selalu menang. Kombinasi host/mode yang salah
    menolak start lewat DemoGuardError."""
    import logging
    import configparser
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    ini_path = os.path.join(tmp, "config.ini")
    cp = configparser.ConfigParser()
    cp["binance"] = {"api_key": "K", "api_secret": "S",
                     "base_url": "https://demo-fapi.binance.com",
                     "recv_window": "5000"}
    mon_sec = {}
    for k, v in M.DEFAULTS.items():
        if k in ("base_url", "recv_window", "log_dir", "state_file",
                 "sim_log"):
            continue
        mon_sec[k] = str(v)
    cp["monitor"] = mon_sec
    cp["paths"] = {"log_dir": "logs", "state_file": "state.json",
                   "sim_log": "sim-50-usdt.md"}
    with open(ini_path, "w", encoding="utf-8") as f:
        cp.write(f)
    check("load_config v1.7.0: ENV live ADA di ENV_OVERRIDES",
          "MONITOR_LIVE_MODE" in M.ENV_OVERRIDES
          and "MONITOR_DAILY_LOSS_LIMIT_USDT" in M.ENV_OVERRIDES
          and "MONITOR_ENTRIES_ENABLED" in M.ENV_OVERRIDES)
    # Default demo: perilaku lama, entry aktif, batas rugi mati.
    cfg = M.load_config(ini_path)
    check("load_config v1.7.0 demo: live_mode False (bool)",
          cfg["live_mode"] is False)
    check("load_config v1.7.0 demo: daily_loss_limit_usdt 0.0 float",
          isinstance(cfg["daily_loss_limit_usdt"], float)
          and cfg["daily_loss_limit_usdt"] == 0.0)
    check("load_config v1.7.0 demo: entries_enabled default True",
          cfg["entries_enabled"] is True)
    check("load_config v1.7.0 demo: host demo",
          cfg["host"] == "demo-fapi.binance.com")
    env_baru = ("MONITOR_LIVE_MODE", "MONITOR_ENTRIES_ENABLED",
                "MONITOR_DAILY_LOSS_LIMIT_USDT", "BINANCE_BASE_URL")
    simpan = {k: os.environ.get(k) for k in env_baru}
    try:
        # Live tanpa entries eksplisit: entry default MATI.
        os.environ["MONITOR_LIVE_MODE"] = "true"
        os.environ["BINANCE_BASE_URL"] = "https://fapi.binance.com"
        cfg = M.load_config(ini_path)
        check("load_config v1.7.0 live: live_mode True, host live",
              cfg["live_mode"] is True
              and cfg["host"] == "fapi.binance.com")
        check("load_config v1.7.0 live: entries_enabled default False",
              cfg["entries_enabled"] is False)
        # Entries eksplisit true + batas rugi $5.
        os.environ["MONITOR_ENTRIES_ENABLED"] = "true"
        os.environ["MONITOR_DAILY_LOSS_LIMIT_USDT"] = "5"
        cfg = M.load_config(ini_path)
        check("load_config v1.7.0 live: entries eksplisit true menang",
              cfg["entries_enabled"] is True)
        check("load_config v1.7.0 live: daily_loss_limit_usdt 5.0 float",
              isinstance(cfg["daily_loss_limit_usdt"], float)
              and cfg["daily_loss_limit_usdt"] == 5.0)
        # Live tapi host demo: menolak start.
        del os.environ["BINANCE_BASE_URL"]
        try:
            M.load_config(ini_path)
            check("load_config v1.7.0: live + host demo ditolak",
                  False, "tidak ditolak!")
        except M.DemoGuardError:
            check("load_config v1.7.0: live + host demo ditolak", True)
        # Host live tanpa flag live: menolak start.
        del os.environ["MONITOR_LIVE_MODE"]
        os.environ["BINANCE_BASE_URL"] = "https://fapi.binance.com"
        try:
            M.load_config(ini_path)
            check("load_config v1.7.0: host live tanpa flag ditolak",
                  False, "tidak ditolak!")
        except M.DemoGuardError:
            check("load_config v1.7.0: host live tanpa flag ditolak",
                  True)
        # Demo + entries eksplisit false: entry mati juga di demo.
        del os.environ["BINANCE_BASE_URL"]
        os.environ["MONITOR_ENTRIES_ENABLED"] = "false"
        cfg = M.load_config(ini_path)
        check("load_config v1.7.0 demo: entries eksplisit false menang",
              cfg["live_mode"] is False
              and cfg["entries_enabled"] is False)
    finally:
        for k, v in simpan.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    logging.disable(logging.NOTSET)


def _hitung_ticker(mc):
    """Membungkus ticker_24h client tiruan dengan penghitung panggilan.

    Args:
        mc: MockClient yang ticker_24h-nya dibungkus.

    Returns:
        Daftar calls; len(calls) = berapa kali ticker dipanggil
        (0 berarti scan berhenti di gerbang sebelum membaca ticker).
    """
    calls = []
    orig_ticker = mc.ticker_24h

    def counting_ticker(symbol=None):
        """Pembungkus ticker_24h yang menghitung pemanggilan lalu meneruskan ke aslinya."""
        calls.append(1)
        return orig_ticker(symbol)

    mc.ticker_24h = counting_ticker
    return calls


def test_daily_loss_limit_gate_v170():
    """v1.7.0 (live): batas rugi harian — PnL harian <= -limit
    menghentikan entry baru di SEMUA mode (normal/harian/tiktok),
    sejajar kunci hijau; limit 0 = mati (perilaku demo lama);
    tepat di atas -limit scan tetap jalan."""
    import logging
    logging.disable(logging.CRITICAL)
    # Mode normal (yang akan live).
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc, _logger())
    mon.cfg["funding_avoid_minutes"] = 0
    mon.cfg["daily_loss_limit_usdt"] = 5.0
    mon._warm_market_cap_cache = lambda symbols: None
    calls = _hitung_ticker(mc)
    check("Batas rugi v1.7.0 normal: PnL -5,60 -> scan None, ticker "
          "tidak dipanggil",
          mon.scan(-5.60) is None and len(calls) == 0)
    check("Batas rugi v1.7.0 normal: PnL tepat -5,00 -> berhenti juga",
          mon.scan(-5.00) is None and len(calls) == 0)
    mon.scan(-4.99)
    check("Batas rugi v1.7.0 normal: PnL -4,99 -> scan jalan",
          len(calls) == 1)
    # Limit 0 = mati: PnL sedalam apa pun tidak menggerbang.
    mon.cfg["daily_loss_limit_usdt"] = 0.0
    mon.scan(-100.0)
    check("Batas rugi v1.7.0: limit 0 (mati) -> scan jalan di -100",
          len(calls) == 2)
    # Mode tiktok: gerbang yang sama.
    mc2 = MockClient()
    mon2 = M.Monitor(_tiktok_cfg(tempfile.mkdtemp()), mc2, _logger())
    mon2.cfg["funding_avoid_minutes"] = 0
    mon2.cfg["daily_loss_limit_usdt"] = 5.0
    calls2 = _hitung_ticker(mc2)
    check("Batas rugi v1.7.0 tiktok: PnL -6,00 -> scan None",
          mon2.scan(-6.00) is None and len(calls2) == 0)
    # Mode harian: gerbang yang sama.
    mc3 = MockClient()
    mon3 = M.Monitor(_harian_cfg(tempfile.mkdtemp()), mc3, _logger())
    mon3.cfg["funding_avoid_minutes"] = 0
    mon3.cfg["daily_loss_limit_usdt"] = 5.0
    calls3 = _hitung_ticker(mc3)
    check("Batas rugi v1.7.0 harian: PnL -6,00 -> scan None",
          mon3.scan(-6.00) is None and len(calls3) == 0)
    logging.disable(logging.NOTSET)


def test_entries_enabled_gate_v170():
    """v1.7.0 (live): saklar entry — entries_enabled=False membuat
    scan berhenti di gerbang (ticker tidak dibaca) dan
    open_position menolak membuka (pengaman kedua), tanpa order
    apa pun terkirim; True = scan jalan seperti biasa."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc, _logger())
    mon.cfg["funding_avoid_minutes"] = 0
    mon._warm_market_cap_cache = lambda symbols: None
    calls = _hitung_ticker(mc)
    mon.cfg["entries_enabled"] = False
    check("Entry mati v1.7.0: scan None, ticker tidak dipanggil",
          mon.scan(0.0) is None and len(calls) == 0)
    setup = {"symbol": "TESTUSDT", "side": "BUY", "score": 90}
    check("Entry mati v1.7.0: open_position menolak, tanpa order",
          mon.open_position(setup) is False
          and len(mc.place_calls) == 0)
    mon.cfg["entries_enabled"] = True
    mon.scan(0.0)
    check("Entry aktif v1.7.0: scan jalan (ticker dipanggil)",
          len(calls) == 1)
    logging.disable(logging.NOTSET)


def test_public_ip_v171():
    """v1.7.1: IP publik server untuk whitelist API key live —
    jalur sukses mengembalikan IP dari fetcher, jalur gagal
    (exception/timeout/respons bukan IP) mengembalikan
    "tidak terbaca" tanpa melempar, supaya start monitor tidak
    pernah gagal gara-gara pencatatan IP."""
    panggilan = []

    def fetcher_ok(url, timeout):
        """Fetcher palsu sukses: mencatat panggilan, mengembalikan IP."""
        panggilan.append((url, timeout))
        return "203.0.113.7\n"

    check("IP publik v1.7.1: sukses -> IP terbaca",
          M.public_ip(fetcher_ok) == "203.0.113.7")
    check("IP publik v1.7.1: URL ipify + timeout singkat 3 detik",
          panggilan == [(M.PUBLIC_IP_URL, 3)]
          and M.PUBLIC_IP_URL == "https://api.ipify.org")

    def fetcher_gagal(url, timeout):
        """Fetcher palsu gagal: melempar seperti timeout jaringan."""
        raise TimeoutError("timeout")

    hasil = None
    try:
        hasil = M.public_ip(fetcher_gagal)
    except Exception:
        hasil = "MELEMPAR"
    check("IP publik v1.7.1: exception -> tidak terbaca, tidak melempar",
          hasil == "tidak terbaca")
    check("IP publik v1.7.1: respons bukan IP -> tidak terbaca",
          M.public_ip(lambda url, timeout: "bukan ip")
          == "tidak terbaca")
    check("IP publik v1.7.1: respons kosong -> tidak terbaca",
          M.public_ip(lambda url, timeout: "") == "tidak terbaca")


def test_sinkron_saldo_live_v172():
    """v1.7.2 (pertanyaan Ayah 13 Des 2026 — di live saldonya
    asli): saat startup live, saldo internal disamakan dengan
    saldo wallet Futures USDT asli dari GET /fapi/v2/account dan
    log startup menyebut saldo wallet asli vs env awal; gagal
    baca = fallback nilai env + peringatan, tanpa crash; demo
    tidak memanggil account() sama sekali."""
    import logging

    class Penangkap(logging.Handler):
        """Handler log penangkap pesan untuk pemeriksaan tes."""

        def __init__(self):
            """Menyiapkan handler dengan daftar pesan kosong."""
            super().__init__()
            self.pesan = []

        def emit(self, record):
            """Menyimpan pesan log terformat ke daftar pesan."""
            self.pesan.append(record.getMessage())

    def logger_tangkap():
        """Membuat logger tes berhandler penangkap + daftar pesannya."""
        penangkap = Penangkap()
        lg = logging.getLogger("test-sinkron-saldo-v172")
        lg.handlers = [penangkap]
        lg.setLevel(logging.DEBUG)
        lg.propagate = False
        return lg, penangkap.pesan

    # Parser saldo wallet: aset USDT diutamakan, fallback total.
    check("Saldo wallet v1.7.2: aset USDT walletBalance diutamakan",
          M.saldo_wallet_usdt(
              {"totalWalletBalance": "99.00", "assets": [
                  {"asset": "BNB", "walletBalance": "1.00"},
                  {"asset": "USDT", "walletBalance": "60.38"}]})
          == 60.38)
    check("Saldo wallet v1.7.2: tanpa aset USDT pakai totalWalletBalance",
          M.saldo_wallet_usdt({"totalWalletBalance": "61.25",
                               "assets": []}) == 61.25)
    for data_aneh in (None, {}, {"assets": [{"asset": "USDT",
                                             "walletBalance": "-5"}]},
                      {"totalWalletBalance": "bukan angka"}):
        try:
            M.saldo_wallet_usdt(data_aneh)
            check("Saldo wallet v1.7.2: respons aneh ditolak %r"
                  % (data_aneh,), False, "tidak ditolak!")
        except ValueError:
            check("Saldo wallet v1.7.2: respons aneh ditolak %r"
                  % (data_aneh,), True)

    # Live sukses: saldo internal = wallet asli, bukan env.
    mc = MockClient()
    cfg = _base_cfg(tempfile.mkdtemp(), False)
    cfg.update({"live_mode": True, "entries_enabled": False,
                "initial_virtual_balance": 50.00})
    lg, pesan = logger_tangkap()
    mon = M.Monitor(cfg, mc, lg)
    check("Sinkron saldo v1.7.2 live: account() dipanggil sekali",
          mc.account_calls == 1)
    check("Sinkron saldo v1.7.2 live: saldo internal = wallet asli",
          mon.state["virtual_balance"] == 60.38
          and mon._saldo_wallet_asli == 60.38)
    check("Sinkron saldo v1.7.2 live: label log 'saldo'",
          mon._label_saldo() == "saldo"
          and mon._label_saldo(kapital=True) == "Saldo")
    mon.run(once=True)
    check("Sinkron saldo v1.7.2 live: startup menyebut wallet asli "
          "vs env awal",
          any("saldo wallet asli $60.38 (env awal $50.00)" in p
              for p in pesan), pesan[:2])

    # Live gagal (exception): fallback env, tidak crash, ada peringatan.
    mc2 = MockClient()
    mc2.account_error = Exception("IP tidak di-whitelist (tes)")
    cfg2 = _base_cfg(tempfile.mkdtemp(), False)
    cfg2.update({"live_mode": True, "entries_enabled": False,
                 "initial_virtual_balance": 50.00})
    lg2, pesan2 = logger_tangkap()
    mon2 = M.Monitor(cfg2, mc2, lg2)
    check("Sinkron saldo v1.7.2 live gagal: fallback env, tidak crash",
          mon2.state["virtual_balance"] == 50.00
          and mon2._saldo_wallet_asli is None)
    check("Sinkron saldo v1.7.2 live gagal: peringatan jelas di log",
          any("Sinkron saldo wallet asli GAGAL" in p for p in pesan2))

    # Live respons aneh: fallback env juga.
    mc3 = MockClient()
    mc3.account_data = {"assets": []}
    cfg3 = _base_cfg(tempfile.mkdtemp(), False)
    cfg3.update({"live_mode": True, "entries_enabled": False,
                 "initial_virtual_balance": 50.00})
    mon3 = M.Monitor(cfg3, mc3, _logger())
    check("Sinkron saldo v1.7.2 live respons aneh: fallback env",
          mon3.state["virtual_balance"] == 50.00
          and mon3._saldo_wallet_asli is None)

    # Demo: account() tidak dipanggil, saldo dari env, label lama.
    mc4 = MockClient()
    mon4 = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc4,
                     _logger())
    check("Sinkron saldo v1.7.2 demo: account() tidak dipanggil",
          mc4.account_calls == 0)
    check("Sinkron saldo v1.7.2 demo: saldo env + label saldo virtual",
          mon4.state["virtual_balance"] == 73.36
          and mon4._saldo_wallet_asli is None
          and mon4._label_saldo() == "saldo virtual")


def test_sinkron_gagal_v173():
    """v1.7.3 (kejadian 13 Des 2026 01:18 WIB — redeploy mengganti
    IP egress, whitelist tidak cocok, sinkron gagal -2015, monitor
    crash-loop): kegagalan sinkron wallet/posisi di live TIDAK
    fatal, proses tetap hidup, log ERROR memuat IP publik +
    pesan Binance, entry ditahan (fail-closed) sampai sinkron
    pernah berhasil, lalu pulih sendiri tanpa redeploy/restart
    dan saldo tersinkron ke wallet asli; demo tidak berubah
    (401 tetap fatal, tanpa gerbang sinkron)."""
    import logging

    class Penangkap(logging.Handler):
        """Handler log penangkap pesan untuk pemeriksaan tes."""

        def __init__(self):
            """Menyiapkan handler dengan daftar pesan kosong."""
            super().__init__()
            self.pesan = []

        def emit(self, record):
            """Menyimpan pesan log terformat ke daftar pesan."""
            self.pesan.append(record.getMessage())

    def logger_tangkap():
        """Membuat logger tes berhandler penangkap + daftar pesannya."""
        penangkap = Penangkap()
        lg = logging.getLogger("test-sinkron-gagal-v173")
        lg.handlers = [penangkap]
        lg.setLevel(logging.DEBUG)
        lg.propagate = False
        return lg, penangkap.pesan

    def cfg_live():
        """Konfigurasi live normal untuk tes: entry aktif, env $50."""
        cfg = _base_cfg(tempfile.mkdtemp(), False)
        cfg.update({"live_mode": True, "entries_enabled": True,
                    "initial_virtual_balance": 50.00,
                    "public_ip": "152.55.188.61",
                    "funding_avoid_minutes": 0})
        return cfg

    galat_2015 = M.BinanceApiError(
        401, -2015,
        "Invalid API-key, IP, or permissions for action.")
    # IP publik ditiru tetap: tes tidak menyentuh jaringan.
    public_ip_asli = M.public_ip
    M.public_ip = lambda fetcher=None: "152.55.188.61"
    try:
        # A. Live, wallet + posisi gagal -2015 sejak startup:
        # proses tidak keluar, entry terblokir.
        mc = MockClient()
        mc.account_error = galat_2015
        mc.position_error = galat_2015
        lg, pesan = logger_tangkap()
        mon = M.Monitor(cfg_live(), mc, lg)
        mon._warm_market_cap_cache = lambda symbols: None
        calls = _hitung_ticker(mc)
        check("Sinkron gagal v1.7.3: startup tidak crash, saldo env",
              mon.state["virtual_balance"] == 50.00
              and not mon._sinkron_berhasil())
        check("Sinkron gagal v1.7.3: log ERROR memuat IP + -2015 "
              "+ entry ditahan",
              any("Sinkron saldo wallet asli GAGAL" in p
                  and "152.55.188.61" in p and "-2015" in p
                  and "entry DITAHAN" in p for p in pesan), pesan)
        check("Sinkron gagal v1.7.3: tick retry, bukan fatal",
              mon.tick() == "retry")
        check("Sinkron gagal v1.7.3: log posisi gagal memuat IP",
              any("Sinkron posisi GAGAL" in p
                  and "152.55.188.61" in p for p in pesan), pesan)
        check("Sinkron gagal v1.7.3: run(once) keluar 0, bukan fatal",
              mon.run(once=True) == 0)
        check("Sinkron gagal v1.7.3: scan ditahan, ticker tidak dibaca",
              mon.scan(0.0) is None and len(calls) == 0)
        setup = {"symbol": "TESTUSDT", "side": "BUY", "score": 90}
        check("Sinkron gagal v1.7.3: open_position menolak, tanpa order",
              mon.open_position(setup) is False
              and len(mc.place_calls) == 0)

        # B. Whitelist diperbaiki: sinkron pulih sendiri, blokir
        # lepas, saldo tersinkron, scan jalan lagi.
        mc.account_error = None
        mc.position_error = None
        check("Sinkron pulih v1.7.3: tick ok sesudah whitelist beres",
              mon.tick() == "ok")
        check("Sinkron pulih v1.7.3: sinkron berhasil + saldo wallet asli",
              mon._sinkron_berhasil()
              and mon.state["virtual_balance"] == 60.38)
        check("Sinkron pulih v1.7.3: log pemulihan tercatat",
              any("Sinkron wallet/posisi PULIH" in p
                  and "$60.38" in p for p in pesan), pesan)
        check("Sinkron pulih v1.7.3: scan jalan lagi (ticker dibaca)",
              len(calls) >= 1)

        # C. Wallet saja yang gagal, posisi terbaca: tick tetap ok
        # (pengelolaan jalan) tapi entry ditahan; retry tick
        # berikut memulihkan.
        mc2 = MockClient()
        mc2.account_error = galat_2015
        lg2, pesan2 = logger_tangkap()
        mon2 = M.Monitor(cfg_live(), mc2, lg2)
        mon2._warm_market_cap_cache = lambda symbols: None
        calls2 = _hitung_ticker(mc2)
        check("Sinkron wallet gagal v1.7.3: tick ok, scan ditahan",
              mon2.tick() == "ok" and len(calls2) == 0
              and not mon2._sinkron_berhasil())
        check("Sinkron wallet gagal v1.7.3: sinkron dicoba lagi tiap tick",
              mc2.account_calls == 2)
        check("Sinkron wallet gagal v1.7.3: log entry ditahan di scan",
              any("entry ditahan" in p for p in pesan2), pesan2)
        mc2.account_error = None
        check("Sinkron wallet pulih v1.7.3: tick ok, scan jalan",
              mon2.tick() == "ok" and len(calls2) >= 1
              and mon2._sinkron_berhasil()
              and mon2.state["virtual_balance"] == 60.38)
        check("Sinkron wallet pulih v1.7.3: log pemulihan tercatat",
              any("Sinkron wallet/posisi PULIH" in p for p in pesan2),
              pesan2)

        # D. Live posisi gagal 451: retry, bukan fatal.
        mc3 = MockClient()
        mc3.position_error = M.BinanceApiError(
            451, 0, "Service unavailable from a restricted location")
        mon3 = M.Monitor(cfg_live(), mc3, _logger())
        check("Sinkron gagal v1.7.3 live 451: tick retry, bukan fatal",
              mon3.tick() == "retry")

        # E. Demo tidak berubah: 401 posisi tetap fatal, account()
        # tidak dipanggil, scan tanpa gerbang sinkron.
        mc4 = MockClient()
        mc4.position_error = galat_2015
        mon4 = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc4,
                         _logger())
        check("Sinkron gagal v1.7.3 demo: 401 tetap fatal seperti dulu",
              mon4.tick() == "fatal" and mc4.account_calls == 0)
        mc5 = MockClient()
        mon5 = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc5,
                         _logger())
        mon5.cfg["funding_avoid_minutes"] = 0
        mon5._warm_market_cap_cache = lambda symbols: None
        calls5 = _hitung_ticker(mc5)
        mon5.scan(0.0)
        check("Sinkron gagal v1.7.3 demo: scan jalan tanpa gerbang sinkron",
              len(calls5) == 1 and mon5._sinkron_berhasil())
    finally:
        M.public_ip = public_ip_asli


def test_mode_strategi_live_v174():
    """v1.7.4 DARURAT (kejadian 13 Des 2026: service live jalan
    HARIAN sejak 01:32 WIB padahal perintah Ayah NORMAL — default
    harian_mode=true + env MONITOR_HARIAN_MODE kosong): di LIVE
    harian/tiktok hanya menyala bila env-nya EKSPLISIT "true";
    selain itu mati dan strategi live bawaan NORMAL, dengan
    pematian paksa tercatat. Demo tidak berubah (default lama)."""
    import logging
    import configparser
    logging.disable(logging.CRITICAL)
    tmp = tempfile.mkdtemp()
    ini_path = os.path.join(tmp, "config.ini")
    cp = configparser.ConfigParser()
    cp["binance"] = {"api_key": "K", "api_secret": "S",
                     "base_url": "https://demo-fapi.binance.com",
                     "recv_window": "5000"}
    mon_sec = {}
    for k, v in M.DEFAULTS.items():
        if k in ("base_url", "recv_window", "log_dir", "state_file",
                 "sim_log"):
            continue
        mon_sec[k] = str(v)
    cp["monitor"] = mon_sec
    cp["paths"] = {"log_dir": "logs", "state_file": "state.json",
                   "sim_log": "sim-50-usdt.md"}
    with open(ini_path, "w", encoding="utf-8") as f:
        cp.write(f)
    env_keys = ("MONITOR_LIVE_MODE", "BINANCE_BASE_URL",
                "MONITOR_HARIAN_MODE", "MONITOR_TIKTOK_MODE")
    simpan = {k: os.environ.get(k) for k in env_keys}
    try:
        for k in env_keys:
            os.environ.pop(k, None)
        # Demo + env kosong: perilaku lama persis (harian menyala
        # dari default), tidak ada pematian paksa.
        cfg = M.load_config(ini_path)
        check("Mode strategi v1.7.4 demo env kosong: harian lama",
              cfg["live_mode"] is False
              and cfg["harian_mode"] is True
              and cfg["tiktok_mode"] is False
              and M.nama_mode_strategi(cfg) == "HARIAN"
              and cfg["mode_dimatikan_paksa"] == [])
        # Live + env harian/tiktok kosong: keduanya mati, strategi
        # NORMAL, HARIAN tercatat dimatikan paksa.
        os.environ["MONITOR_LIVE_MODE"] = "true"
        os.environ["BINANCE_BASE_URL"] = "https://fapi.binance.com"
        cfg = M.load_config(ini_path)
        check("Mode strategi v1.7.4 live env kosong: NORMAL",
              cfg["live_mode"] is True
              and cfg["harian_mode"] is False
              and cfg["tiktok_mode"] is False
              and M.nama_mode_strategi(cfg) == "NORMAL")
        check("Mode strategi v1.7.4 live env kosong: paksa tercatat",
              cfg["mode_dimatikan_paksa"] == ["HARIAN"])
        # Live + MONITOR_HARIAN_MODE=true eksplisit: harian menyala.
        os.environ["MONITOR_HARIAN_MODE"] = "true"
        cfg = M.load_config(ini_path)
        check("Mode strategi v1.7.4 live harian eksplisit: HARIAN",
              cfg["harian_mode"] is True
              and M.nama_mode_strategi(cfg) == "HARIAN"
              and cfg["mode_dimatikan_paksa"] == [])
        # Live + tiktok eksplisit, harian kosong: TIKTOK menang,
        # harian tetap mati + tercatat dimatikan paksa.
        del os.environ["MONITOR_HARIAN_MODE"]
        os.environ["MONITOR_TIKTOK_MODE"] = "true"
        cfg = M.load_config(ini_path)
        check("Mode strategi v1.7.4 live tiktok eksplisit: TIKTOK",
              cfg["tiktok_mode"] is True
              and cfg["harian_mode"] is False
              and M.nama_mode_strategi(cfg) == "TIKTOK"
              and cfg["mode_dimatikan_paksa"] == ["HARIAN"])
        # Live + env "1" (bukan "true"): tetap mati (fail-closed).
        del os.environ["MONITOR_TIKTOK_MODE"]
        os.environ["MONITOR_HARIAN_MODE"] = "1"
        cfg = M.load_config(ini_path)
        check("Mode strategi v1.7.4 live env '1': tetap NORMAL",
              cfg["harian_mode"] is False
              and M.nama_mode_strategi(cfg) == "NORMAL")
        # Precedence nama strategi: tiktok > harian > scalp > normal.
        check("Mode strategi v1.7.4 precedence nama",
              M.nama_mode_strategi({"tiktok_mode": True,
                                    "harian_mode": True}) == "TIKTOK"
              and M.nama_mode_strategi({"scalp_mode": True}) == "SCALP"
              and M.nama_mode_strategi({}) == "NORMAL")
    finally:
        for k, v in simpan.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    logging.disable(logging.NOTSET)


def test_hedge_mode_v175():
    """v1.7.5 (perintah Ayah 13 Des 2026 "Buat mode hedge juga" —
    akun live Hedge, 63x open gagal -4061): deteksi
    dualSidePosition true/false/gagal, override env
    MONITOR_POSITION_MODE, parameter order persis per jalur
    (entry market/limit, TP1, TP2/SL algo, BEP, tutup penuh/
    parsial) di hedge vs one-way termasuk tidak ada reduceOnly
    di hedge, parsing positionRisk LONG/SHORT, KRITIS dua sisi
    satu simbol, pengenalan TP/SL + TP1 per sisi, deteksi
    berkala, dan deteksi ulang sesudah -4061."""
    import logging

    class _Cap(logging.Handler):
        """Penangkap log untuk memeriksa baris KRITIS/peringatan."""

        def __init__(self):
            """Menyiapkan daftar pesan kosong."""
            super().__init__()
            self.msgs = []

        def emit(self, record):
            """Menangkap satu pesan log ke daftar msgs."""
            self.msgs.append(record.getMessage())

    def _mon(mc, cfg=None, logger=None):
        """Membuat Monitor tes dari MockClient yang diberikan."""
        return M.Monitor(cfg or _base_cfg(tempfile.mkdtemp(), False),
                         mc, logger or _logger())

    # --- deteksi dual true/false/gagal + override -------------------
    mc = MockClient()
    mc.dual_side = True
    mon = _mon(mc)
    check("Hedge v1.7.5 deteksi dual=true: HEDGE",
          mon._hedge_mode is True and mc.dual_calls == 1
          and "dualSidePosition=true" in mon._mode_posisi_sumber)
    mc = MockClient()
    mon = _mon(mc)
    check("Hedge v1.7.5 deteksi dual=false: ONE-WAY",
          mon._hedge_mode is False and mc.dual_calls == 1)
    mc = MockClient()
    mc.dual_error = M.BinanceApiError(401, -2015, "Invalid API-key, IP")
    cap = _Cap()
    lg = logging.getLogger("test-hedge-175")
    lg.handlers = [cap]
    lg.setLevel(logging.DEBUG)
    lg.propagate = False
    mon = _mon(mc, logger=lg)
    check("Hedge v1.7.5 deteksi gagal: anggap ONE-WAY + peringatan",
          mon._hedge_mode is False
          and any("Deteksi mode posisi akun gagal" in m
                  for m in cap.msgs), cap.msgs)
    cfg = _base_cfg(tempfile.mkdtemp(), False)
    cfg["position_mode"] = "hedge"
    mc = MockClient()           # dual false, override harus menang
    mon = _mon(mc, cfg)
    check("Hedge v1.7.5 override hedge: HEDGE tanpa deteksi",
          mon._hedge_mode is True and mc.dual_calls == 0)
    cfg = _base_cfg(tempfile.mkdtemp(), False)
    cfg["position_mode"] = "oneway"
    mc = MockClient()
    mc.dual_side = True         # dual true, override harus menang
    mon = _mon(mc, cfg)
    check("Hedge v1.7.5 override oneway: ONE-WAY tanpa deteksi",
          mon._hedge_mode is False and mc.dual_calls == 0)

    # --- load_config override env -----------------------------------
    simpan = os.environ.get("MONITOR_POSITION_MODE")
    try:
        for nilai, harap in (("hedge", "hedge"), ("oneway", "oneway"),
                             ("HEDGE", "hedge"), ("auto", "auto"),
                             ("ngawur", "auto")):
            os.environ["MONITOR_POSITION_MODE"] = nilai
            cfg = M.load_config(os.path.join(tempfile.mkdtemp(),
                                             "tidak-ada.ini"))
            check("Hedge v1.7.5 load_config MONITOR_POSITION_MODE=%s"
                  % nilai, cfg["position_mode"] == harap,
                  cfg["position_mode"])
    finally:
        if simpan is None:
            os.environ.pop("MONITOR_POSITION_MODE", None)
        else:
            os.environ["MONITOR_POSITION_MODE"] = simpan

    # --- parameter klien asli: close_market + kaki TP/SL ------------
    bc = M.BinanceClient(_base_cfg(tempfile.mkdtemp(), False), _logger())
    kirim = []

    def _rekam_order(**p):
        """Merekam parameter place_order klien asli."""
        kirim.append(p)
        return {"orderId": 1}

    def _rekam_algo(**p):
        """Merekam parameter place_algo_order klien asli."""
        kirim.append(p)
        return {"algoId": 1}

    bc.place_order = _rekam_order
    bc.place_algo_order = _rekam_algo
    bc.close_market("TESTUSDT", "BUY", "5000", hedge=True)
    check("Hedge v1.7.5 close_market BUY hedge: SELL+LONG tanpa "
          "reduceOnly",
          kirim[-1] == {"symbol": "TESTUSDT", "side": "SELL",
                        "type": "MARKET", "quantity": "5000",
                        "positionSide": "LONG"}, kirim[-1])
    bc.close_market("TESTUSDT", "SELL", "5000", hedge=True)
    check("Hedge v1.7.5 close_market SELL hedge: BUY+SHORT tanpa "
          "reduceOnly",
          kirim[-1].get("side") == "BUY"
          and kirim[-1].get("positionSide") == "SHORT"
          and "reduceOnly" not in kirim[-1], kirim[-1])
    bc.close_market("TESTUSDT", "BUY", "5000")
    check("Hedge v1.7.5 close_market one-way: reduceOnly, tanpa "
          "positionSide",
          kirim[-1].get("reduceOnly") == "true"
          and "positionSide" not in kirim[-1], kirim[-1])
    bc.place_tp_sl_leg("TESTUSDT", "SELL", "tp", "0.0095", hedge=True)
    check("Hedge v1.7.5 kaki TP SELL hedge: BUY+SHORT+closePosition",
          kirim[-1].get("side") == "BUY"
          and kirim[-1].get("positionSide") == "SHORT"
          and kirim[-1].get("closePosition") == "true"
          and kirim[-1].get("type") == "TAKE_PROFIT_MARKET",
          kirim[-1])
    bc.place_tp_sl_leg("TESTUSDT", "BUY", "sl", "0.0098")
    check("Hedge v1.7.5 kaki SL one-way: tanpa positionSide",
          "positionSide" not in kirim[-1]
          and kirim[-1].get("side") == "SELL", kirim[-1])
    req = []

    def _rekam_request(method, path, params=None, signed=False,
                       timeout=15):
        """Merekam panggilan _request klien asli."""
        req.append((method, path, signed))
        return {"dualSidePosition": True}

    bc._request = _rekam_request
    hasil = bc.position_side_dual()
    check("Hedge v1.7.5 endpoint deteksi positionSide/dual signed",
          req == [("GET", "/fapi/v1/positionSide/dual", True)]
          and hasil == {"dualSidePosition": True}, req)

    # --- entry market + TP/SL + TP1 hedge (BUY dan SELL) ------------
    for side, ps, lawan in (("BUY", "LONG", "SELL"),
                            ("SELL", "SHORT", "BUY")):
        mc = MockClient()
        mc.dual_side = True
        mon = _mon(mc)
        mon._position_open = lambda symbol: True
        tp = 0.0102 if side == "BUY" else 0.0098
        sl = 0.0098 if side == "BUY" else 0.0102
        ok = mon.open_position(
            {"symbol": "TESTUSDT", "side": side, "score": 90,
             "qty": 5000, "entry": 0.0100, "tp": tp, "sl": sl,
             "leverage": 20})
        # v1.7.7: entry Normal kini LIMIT — simulasikan fill, baru
        # TP2/SL + TP1 dipasang oleh _check_pending_entries.
        amt = "5000" if side == "BUY" else "-5000"
        mc.positions = [{"symbol": "TESTUSDT", "positionAmt": amt,
                         "entryPrice": "0.0100", "markPrice": "0.0100",
                         "unRealizedProfit": "0.00", "leverage": "20"}]
        mon._check_pending_entries()
        entry = [c for c in mc.place_calls
                 if c.get("type") == "LIMIT"
                 and c.get("side") == side]
        algo = [c for c in mc.place_calls
                if c.get("algoType") == "CONDITIONAL"]
        tp1 = [c for c in mc.place_calls
               if c.get("type") == "LIMIT"
               and c.get("side") == lawan]
        check("Hedge v1.7.5 entry %s: LIMIT positionSide %s" % (side, ps),
              ok and len(entry) == 1
              and entry[0].get("side") == side
              and entry[0].get("positionSide") == ps
              and "reduceOnly" not in entry[0], entry)
        check("Hedge v1.7.5 TP2/SL %s: algo positionSide %s" % (side, ps),
              len(algo) == 2
              and all(c.get("positionSide") == ps
                      and c.get("side") == lawan
                      and c.get("closePosition") == "true"
                      for c in algo), algo)
        check("Hedge v1.7.5 TP1 %s: LIMIT %s positionSide %s tanpa "
              "reduceOnly" % (side, lawan, ps),
              len(tp1) == 1 and tp1[0].get("side") == lawan
              and tp1[0].get("positionSide") == ps
              and "reduceOnly" not in tp1[0], tp1)

    # --- entry one-way tidak berubah --------------------------------
    mc = MockClient()
    mon = _mon(mc)
    mon._position_open = lambda symbol: True
    ok = mon.open_position(
        {"symbol": "TESTUSDT", "side": "BUY", "score": 90,
         "qty": 5000, "entry": 0.0100, "tp": 0.0102, "sl": 0.0098,
         "leverage": 20})
    # v1.7.7: entry Normal kini LIMIT — simulasikan fill.
    mc.positions = [{"symbol": "TESTUSDT", "positionAmt": "5000",
                     "entryPrice": "0.0100", "markPrice": "0.0100",
                     "unRealizedProfit": "0.00", "leverage": "20"}]
    mon._check_pending_entries()
    check("Hedge v1.7.5 entry one-way: tanpa positionSide di semua "
          "order, TP1 reduceOnly",
          ok and all("positionSide" not in c for c in mc.place_calls)
          and any(c.get("type") == "LIMIT"
                  and c.get("reduceOnly") == "true"
                  for c in mc.place_calls), mc.place_calls)

    # --- entry limit harian hedge -----------------------------------
    mc = MockClient()
    mc.dual_side = True
    mon = _mon(mc)
    ok = mon.open_position(
        {"symbol": "TESTUSDT", "side": "SELL", "score": 90,
         "harian": True, "qty": 5000, "entry": 0.0100,
         "tp1_price": 0.0099, "tp2_price": 0.0098, "tp1_qty": 2000,
         "sl": 0.0102, "risk_usdt": 1.0, "margin_usdt": 3.0,
         "sl_dist": 0.0002, "leverage": 20})
    lim = [c for c in mc.place_calls if c.get("type") == "LIMIT"]
    check("Hedge v1.7.5 entry limit harian SELL: positionSide SHORT",
          ok and len(lim) == 1 and lim[0].get("side") == "SELL"
          and lim[0].get("positionSide") == "SHORT"
          and "reduceOnly" not in lim[0], lim)

    # --- tutup penuh/parsial + BEP hedge ----------------------------
    mc = MockClient()
    mc.dual_side = True
    mon = _mon(mc)
    pos = {"symbol": "TESTUSDT", "side": "BUY", "qty": 5000,
           "entry": 0.0100, "mark": 0.0101, "pnl": 0.5}
    check("Hedge v1.7.5 tutup penuh BUY: SELL+LONG tanpa reduceOnly",
          mon.close_position(pos, "uji")
          and mc.place_calls[-1].get("side") == "SELL"
          and mc.place_calls[-1].get("positionSide") == "LONG"
          and "reduceOnly" not in mc.place_calls[-1],
          mc.place_calls[-1])
    check("Hedge v1.7.5 tutup parsial BUY: qty 60% SELL+LONG",
          mon.close_position_partial(pos, "uji")
          and float(mc.place_calls[-1].get("quantity")) == 3000
          and mc.place_calls[-1].get("positionSide") == "LONG"
          and "reduceOnly" not in mc.place_calls[-1],
          mc.place_calls[-1])
    mc._new_algo_order("TESTUSDT", "STOP_MARKET", "BUY", 0.0102,
                       position_side="SHORT")
    pos_sell = {"symbol": "TESTUSDT", "side": "SELL", "qty": 5000,
                "entry": 0.0100, "mark": 0.0099, "pnl": 0.5}
    check("Hedge v1.7.5 BEP SELL: SL baru BUY+SHORT+closePosition",
          mon.move_sl_to_breakeven(pos_sell)
          and mc.algo_calls[-1].get("side") == "BUY"
          and mc.algo_calls[-1].get("positionSide") == "SHORT"
          and mc.algo_calls[-1].get("closePosition") == "true",
          mc.algo_calls[-1])

    # --- parsing positionRisk hedge + dua sisi KRITIS ---------------
    mc = MockClient()
    mc.dual_side = True
    mc.positions = [
        {"symbol": "AAAUSDT", "positionSide": "LONG",
         "positionAmt": "100", "entryPrice": "1.0",
         "markPrice": "1.1", "unRealizedProfit": "10",
         "leverage": "20"},
        {"symbol": "BBBUSDT", "positionSide": "SHORT",
         "positionAmt": "-50", "entryPrice": "2.0",
         "markPrice": "1.9", "unRealizedProfit": "5",
         "leverage": "20"},
        {"symbol": "CCCUSDT", "positionSide": "LONG",
         "positionAmt": "0", "entryPrice": "0",
         "markPrice": "1", "unRealizedProfit": "0",
         "leverage": "20"},
    ]
    mon = _mon(mc)
    poss = mon.get_positions()
    check("Hedge v1.7.5 parsing positionRisk LONG/SHORT",
          [(p["symbol"], p["side"], p["qty"], p["position_side"])
           for p in poss]
          == [("AAAUSDT", "BUY", 100.0, "LONG"),
              ("BBBUSDT", "SELL", 50.0, "SHORT")], poss)
    mc.positions.append(
        {"symbol": "AAAUSDT", "positionSide": "SHORT",
         "positionAmt": "-100", "entryPrice": "1.0",
         "markPrice": "1.1", "unRealizedProfit": "-10",
         "leverage": "20"})
    cap2 = _Cap()
    lg2 = logging.getLogger("test-hedge-175-dual")
    lg2.handlers = [cap2]
    lg2.setLevel(logging.DEBUG)
    lg2.propagate = False
    mon.log = lg2
    mon.get_positions()
    mon.get_positions()
    kritis = [m for m in cap2.msgs if m.startswith("KRITIS: AAAUSDT")]
    check("Hedge v1.7.5 dua sisi satu simbol: KRITIS sekali",
          len(kritis) == 1, cap2.msgs)
    check("Hedge v1.7.5 dua sisi: entry baru simbol itu ditolak",
          mon.open_position(
              {"symbol": "AAAUSDT", "side": "BUY", "score": 90,
               "qty": 100, "entry": 1.0, "tp": 1.02, "sl": 0.98,
               "leverage": 20}) is False
          and len(mc.place_calls) == 0)

    # --- pengenalan TP/SL + TP1 per sisi ----------------------------
    mc = MockClient()
    mc.dual_side = True
    mon = _mon(mc)
    mc._new_algo_order("TESTUSDT", "TAKE_PROFIT_MARKET", "SELL",
                       0.0102, position_side="LONG")
    mc._new_algo_order("TESTUSDT", "TAKE_PROFIT_MARKET", "BUY",
                       0.0098, position_side="SHORT")
    mc._new_algo_order("TESTUSDT", "STOP_MARKET", "SELL",
                       0.0098, position_side="LONG")
    tp, sl = mon.get_tp_sl("TESTUSDT", "BUY")
    check("Hedge v1.7.5 get_tp_sl BUY: kaki LONG, bukan SHORT",
          tp and float(tp["triggerPrice"]) == 0.0102
          and sl and float(sl["triggerPrice"]) == 0.0098, (tp, sl))
    mc.place_order(symbol="TESTUSDT", side="SELL", type="LIMIT",
                   quantity="2000", price="0.0101",
                   timeInForce="GTC", positionSide="LONG")
    mc.place_order(symbol="TESTUSDT", side="BUY", type="LIMIT",
                   quantity="2000", price="0.0097",
                   timeInForce="GTC", positionSide="SHORT")
    check("Hedge v1.7.5 TP1 terbuka dikenali per sisi",
          mon._tp1_limit_open("TESTUSDT", 0.0101, "BUY")
          and not mon._tp1_limit_open("TESTUSDT", 0.0101, "SELL"))
    mon._cancel_tp1_limit("TESTUSDT", "BUY")
    sisa = mc.open_orders("TESTUSDT")
    check("Hedge v1.7.5 batal TP1 hanya sisi posisi itu",
          len(sisa) == 1
          and sisa[0].get("positionSide") == "SHORT", sisa)

    # --- deteksi berkala + deteksi ulang sesudah -4061 --------------
    mc = MockClient()
    mon = _mon(mc)
    mc.dual_side = True
    mon._tick_sejak_deteksi_posisi = \
        M.POSITION_MODE_DETECT_INTERVAL_TICKS - 1
    mon.tick()
    check("Hedge v1.7.5 deteksi berkala di tick menangkap perubahan",
          mon._hedge_mode is True and mc.dual_calls == 2)
    mc = MockClient()
    mon = _mon(mc)               # one-way saat startup
    mc.dual_side = True          # akun berubah sesudahnya

    def _gagal_4061(**p):
        """Stub place_order yang selalu ditolak -4061."""
        raise M.BinanceApiError(
            400, -4061,
            "Order's position side does not match user's setting.")

    mc.place_order = _gagal_4061
    ok = mon.open_position(
        {"symbol": "TESTUSDT", "side": "BUY", "score": 90,
         "qty": 5000, "entry": 0.0100, "tp": 0.0102, "sl": 0.0098,
         "leverage": 20})
    check("Hedge v1.7.5 -4061: entry gagal, mode terdeteksi ulang "
          "jadi HEDGE",
          ok is False and mon._hedge_mode is True)
    logging.disable(logging.NOTSET)


def test_debu_v176():
    """v1.7.6 (kejadian LIVE LITUSDT 13 Des 2026: SELL qty 23,9
    ditutup penjaga rugi, sisa debu 0,1 tertinggal memakan slot):
    floor desimal-aman (23,9 step 0,1 tidak turun jadi 23,8),
    tutup penuh qty positionAmt terbaru persis di hedge dan
    one-way, qty berubah karena TP1 terisi, posisi sudah tutup
    tidak diorder lagi, debu milik monitor dibersihkan, debu
    asing tidak disentuh tapi dilewati slot, pembersihan ditolak
    bursa tidak dicoba berulang, posisi normal bukan debu."""

    def _mon(mc):
        """Membuat Monitor tes dengan filter LITUSDT step 0,1."""
        mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc,
                        _logger())
        mon.filters["LITUSDT"] = {"tickSize": 0.0001, "stepSize": 0.1,
                                  "minQty": 0.1, "minNotional": 5.0}
        return mon

    def _pos_risk(qty, ps="SHORT"):
        """Membuat baris positionRisk LITUSDT SELL qty tertentu."""
        return {"symbol": "LITUSDT", "positionSide": ps,
                "positionAmt": str(-qty), "entryPrice": "2.0908",
                "markPrice": "2.11", "unRealizedProfit": "-0.53",
                "leverage": "20"}

    # --- floor/fmt desimal-aman: akar masalah LIT -------------------
    check("Debu v1.7.6 floor 23.9 step 0.1 = 23.9 (bukan 23.8)",
          M.floor_to_step(23.9, 0.1) == 23.9,
          M.floor_to_step(23.9, 0.1))
    check("Debu v1.7.6 fmt_qty 23.9 step 0.1 = \"23.9\"",
          M.fmt_qty(23.9, 0.1) == "23.9", M.fmt_qty(23.9, 0.1))
    check("Debu v1.7.6 floor sungguh di bawah kelipatan tetap turun",
          M.floor_to_step(23.89, 0.1) == 23.8
          and M.fmt_qty(0.30000000000000004, 0.1) == "0.3")

    # --- tutup penuh hedge: qty persis positionAmt terbaru ----------
    mc = MockClient()
    mc.dual_side = True
    mc.positions = [_pos_risk(23.9)]
    mon = _mon(mc)
    pos = mon.get_positions()[0]
    check("Debu v1.7.6 tutup penuh hedge qty \"23.9\" BUY+SHORT",
          mon.close_position(pos, "penjaga rugi")
          and mc.place_calls[-1].get("quantity") == "23.9"
          and mc.place_calls[-1].get("side") == "BUY"
          and mc.place_calls[-1].get("positionSide") == "SHORT"
          and "reduceOnly" not in mc.place_calls[-1],
          mc.place_calls[-1])

    # --- tutup penuh one-way: qty persis + reduceOnly ---------------
    mc = MockClient()
    mc.positions = [_pos_risk(23.9, ps="BOTH")]
    mon = _mon(mc)
    pos = mon.get_positions()[0]
    check("Debu v1.7.6 tutup penuh one-way qty \"23.9\" reduceOnly",
          mon.close_position(pos, "penjaga rugi")
          and mc.place_calls[-1].get("quantity") == "23.9"
          and mc.place_calls[-1].get("reduceOnly") == "true"
          and "positionSide" not in mc.place_calls[-1],
          mc.place_calls[-1])

    # --- qty berubah (TP1 terisi) sesudah sinkron tick --------------
    mc = MockClient()
    mc.dual_side = True
    mc.positions = [_pos_risk(14.4)]
    mon = _mon(mc)
    pos = {"symbol": "LITUSDT", "side": "SELL", "qty": 23.9,
           "position_side": "SHORT", "entry": 2.0908,
           "mark": 2.11, "pnl": -0.53}
    check("Debu v1.7.6 tutup penuh pakai qty terbaru 14.4, "
          "bukan tercatat 23.9",
          mon.close_position(pos, "penjaga rugi")
          and mc.place_calls[-1].get("quantity") == "14.4",
          mc.place_calls[-1])

    # --- posisi sudah tutup di bursa: tidak ada order ---------------
    mc = MockClient()
    mc.dual_side = True
    mc.positions = []
    mon = _mon(mc)
    check("Debu v1.7.6 posisi sudah tutup: True tanpa order "
          "(hedge tidak membuka posisi lawan)",
          mon.close_position(pos, "penjaga rugi") is True
          and mc.place_calls == [], mc.place_calls)

    # --- debu milik monitor dibersihkan -----------------------------
    mc = MockClient()
    mc.dual_side = True
    mc.positions = [_pos_risk(0.1)]
    mon = _mon(mc)
    mon.state["positions"]["LITUSDT"] = {
        "qty_open": 23.9, "side": "SELL",
        "entry_time": M.now_wib().isoformat()}
    debu = mon.get_positions()[0]
    debu["pnl"] = -0.001
    lewati = mon._tangani_debu([debu], {"LITUSDT": True})
    check("Debu v1.7.6 debu milik dibersihkan qty \"0.1\" + dilewati",
          lewati == {"LITUSDT"}
          and mc.place_calls[-1].get("quantity") == "0.1"
          and mc.place_calls[-1].get("positionSide") == "SHORT",
          mc.place_calls)

    # --- debu asing: tidak disentuh, tetap dilewati slot ------------
    mc = MockClient()
    mc.dual_side = True
    mc.positions = [_pos_risk(0.1)]
    mon = _mon(mc)
    mon.state["positions"]["LITUSDT"] = {
        "side": "SELL", "entry_time": M.now_wib().isoformat()}
    debu = mon.get_positions()[0]
    debu["pnl"] = -0.001
    lewati = mon._tangani_debu([debu], {"LITUSDT": False})
    check("Debu v1.7.6 debu asing tidak diorder, dilewati slot",
          lewati == {"LITUSDT"} and mc.place_calls == [],
          mc.place_calls)

    # --- pembersihan ditolak bursa: sekali coba, lalu diabaikan -----
    mc = MockClient()
    mc.dual_side = True
    mc.positions = [_pos_risk(0.1)]
    mon = _mon(mc)
    mon.state["positions"]["LITUSDT"] = {
        "qty_open": 23.9, "side": "SELL",
        "entry_time": M.now_wib().isoformat()}

    def _tolak(**p):
        """Meniru penolakan bursa order di bawah minimum."""
        raise M.BinanceApiError(400, -4164, "Order notional too small")

    mc.place_order = _tolak
    debu = mon.get_positions()[0]
    debu["pnl"] = -0.001
    lewati1 = mon._tangani_debu([debu], {"LITUSDT": True})
    lewati2 = mon._tangani_debu([debu], {"LITUSDT": True})
    check("Debu v1.7.6 debu ditolak bursa: diabaikan, tidak spam "
          "coba lagi",
          lewati1 == {"LITUSDT"} and lewati2 == {"LITUSDT"}
          and mon.state["positions"]["LITUSDT"].get(
              "debu_bersih_dicoba") is True)

    # --- posisi normal bukan debu ------------------------------------
    mc = MockClient()
    mc.dual_side = True
    mc.positions = [_pos_risk(23.9)]
    mon = _mon(mc)
    mon.state["positions"]["LITUSDT"] = {
        "qty_open": 23.9, "side": "SELL",
        "entry_time": M.now_wib().isoformat()}
    normal = mon.get_positions()[0]
    check("Debu v1.7.6 posisi normal qty penuh bukan debu",
          mon._tangani_debu([normal], {"LITUSDT": True}) == set()
          and mc.place_calls == [], mc.place_calls)
    kecil_asing = dict(normal, qty=2.0, pnl=-0.50)
    check("Debu v1.7.6 posisi asing notional kecil tapi floating "
          "besar bukan debu asing",
          mon._klasifikasi_debu(kecil_asing, {}, False) is None)



def test_sr_ema_normal_v177():
    """v1.7.7: S/R + EMA 9/20/50/200 mode Normal — LONG naik lolos
    dengan entry LIMIT di bawah harga dan TP di resistance; LONG
    di tren 4h turun penuh ditolak; data kurang fail-open."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc, _logger())

    def _naik(iv):
        """Klines naik 250 candle untuk tes S/R+EMA."""
        closes = [0.0080 + i * 0.00001 for i in range(250)]
        return _series(closes)

    def _turun(iv):
        """Klines turun curam 250 candle untuk tes veto EMA 4h."""
        closes = [0.0150 - i * 0.00002 for i in range(250)]
        return _series(closes)
    # Seri naik: EMA 4h/1h searah naik, harga di atas EMA50.
    mc.klines = lambda s2, iv, limit=100: _naik(iv)
    lv, alasan = mon._sr_ema_normal("TESTUSDT", "BUY", 0.0105)
    check("S/R+EMA v1.7.7: LONG tren naik lolos", lv is not None,
          "alasan=%s" % alasan)
    if lv:
        check("S/R+EMA v1.7.7: entry LIMIT di bawah harga",
              lv["entry"] < 0.0105 and lv["entry"] >= 0.0100,
              "entry=%s" % lv["entry"])
        check("S/R+EMA v1.7.7: TP di atas entry >=0,5%",
              lv["tp"] > lv["entry"]
              and (lv["tp"] - lv["entry"]) / lv["entry"] >= 0.005,
              "tp=%s" % lv["tp"])
        check("S/R+EMA v1.7.7: SL di bawah entry",
              lv["sl"] < lv["entry"], "sl=%s" % lv["sl"])
        check("S/R+EMA v1.7.7: EMA200 1h terhitung",
              lv["emas"]["1h"][200] is not None,
              "ema200=%s" % lv["emas"]["1h"][200])
    # Seri turun curam: veto EMA 4h.
    mc.klines = lambda s2, iv, limit=100: _turun(iv)
    lv2, alasan2 = mon._sr_ema_normal("TESTUSDT", "BUY", 0.0100)
    check("S/R+EMA v1.7.7: LONG ditolak di tren 4h turun penuh",
          lv2 is None and alasan2 and "EMA 4h" in alasan2,
          "alasan=%s" % alasan2)
    # Data kurang: fail-open (None, None).
    mc2 = MockClient()
    mon2 = M.Monitor(_base_cfg(tempfile.mkdtemp(), True), mc2, _logger())
    lv3, alasan3 = mon2._sr_ema_normal("TESTUSDT", "BUY", 0.0100)
    check("S/R+EMA v1.7.7: data kurang fail-open",
          lv3 is None and alasan3 is None, "alasan=%s" % alasan3)
    logging.disable(logging.NOTSET)


def test_open_position_normal_limit_v177():
    """v1.7.7: open_position mode Normal memakai LIMIT GTC (bukan
    MARKET), dicatat pending_entries mode normal; TikTok tetap
    MARKET (diuji terpisah)."""
    import logging
    logging.disable(logging.CRITICAL)
    mc = MockClient()
    mon = M.Monitor(_base_cfg(tempfile.mkdtemp(), False), mc, _logger())
    setup = dict(_setup_normal_1547())
    setup["margin_usdt"] = 2.5
    ok = mon.open_position(setup)
    calls = [c for c in mc.place_calls if c.get("type") == "LIMIT"]
    check("Open Normal v1.7.7: LIMIT dikirim, bukan MARKET",
          ok is True and len(calls) == 1
          and not any(c.get("type") == "MARKET" for c in mc.place_calls),
          "place=%s" % mc.place_calls)
    pe = mon.state.get("pending_entries", {}).get("TESTUSDT")
    check("Open Normal v1.7.7: pending mode normal tercatat",
          pe is not None and pe.get("mode") == "normal"
          and pe.get("tp2_price") == 0.00975,
          "pending=%s" % pe)
    logging.disable(logging.NOTSET)


def test_load_config_v177_keys():
    """v1.7.7: config.example.ini memuat kunci baru dan load_config
    menormalisasinya jadi int."""
    import logging
    logging.disable(logging.CRITICAL)
    cfg = M.load_config(os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "config.example.ini"))
    check("Config v1.7.7: NORMAL_LIMIT_ENTRY_TIMEOUT_MINUTES=30 (int)",
          cfg.get("normal_limit_entry_timeout_minutes") == 30,
          "%s" % cfg.get("normal_limit_entry_timeout_minutes"))
    logging.disable(logging.NOTSET)


def main():
    """Menjalankan semua fungsi tes secara berurutan, mencetak ringkasan jumlah uji dan kegagalan, dan mengembalikan 1 bila ada yang gagal atau 0 bila semua lolos."""
    print("== Uji monitor.py v%s ==" % M.VERSION)
    test_signing()
    test_guard()
    test_public_endpoints()
    test_mock_tick()
    test_rsi_atr()
    test_near_miss()
    test_scan_rejects_detail()
    test_funding_filter()
    test_trend4h_veto()
    test_trend1h_veto()
    test_rsi_none_fail_closed()
    test_fmt_price()
    test_fmt_qty()
    test_fmt_qty_tp1_order()
    test_ensure_tp_sl_position_closed()
    test_ensure_tp_sl_race_tp_exists()
    test_no_duplicate_symbol()
    test_tp_min_floor()
    test_reentry_cooldown()
    test_safety_net()
    test_normal_max_loss_050()
    test_scalp_eval_net()
    test_scalp_mode()
    test_max_positions_recheck()
    test_flexible_tp_immediate()
    test_harian_indicators()
    test_harian_evaluate()
    test_harian_tp1_midpoint()
    test_harian_funding_directional()
    test_harian_funding_v1549_longgar()
    test_harian_bias_v1549_sep_03()
    test_normal_funding_tetap_05()
    test_harian_margin_rentang_5_10_persen()
    test_harian_limit_entry()
    test_harian_exits()
    test_harian_limits()
    test_harian_lock_green()
    test_harian_eval_net()
    test_harian_reentry_cooldown_4h()
    test_harian_bias_tanpa_vwap()
    test_harian_15m_lunak()
    test_harian_ikut_tren_bias_lemah()
    test_harian_bias_kuat()
    test_harian_ikut_tren_gainer_naik_jadi_buy()
    test_harian_ikut_tren_loser_turun_jadi_sell()
    test_btc_1h_ranging_scan_jalan_v1555()
    test_btc_1h_trending_scan_jalan()
    test_btc_15m_dan_anomali_tetap_jalan_v1555()
    test_harian_scan_universe()
    test_normal_scan_universe_top50_abs()
    test_normal_hipotesis_tanda_perubahan_tetap()
    test_harian_universe_top50_abs()
    test_load_config_v1544_keys()
    test_load_config_v1547_keys()
    test_load_config_v1549_keys()
    test_load_config_v1551_keys()
    test_income_harian_v1550_rincian()
    test_income_harian_v1550_hanya_saat_berubah()
    test_income_harian_v1550_lima_terbesar()
    test_income_harian_v1550_gagal_endpoint()
    test_income_harian_v1552_limit_1000()
    test_income_harian_v1552_rincian_baris()
    test_income_harian_v1552_rincian_kosong()
    test_income_harian_v1552_rincian_hanya_saat_berubah()
    test_effective_leverage_bracket()
    test_harian_leverage_margin_cap()
    test_normal_leverage_margin_cap()
    test_open_position_sets_effective_leverage()
    test_skip_2027_entry_gagal_dilewati()
    test_skip_2027_error_lain_tidak_dilewati()
    test_skip_2027_kedaluwarsa_ganti_hari()
    test_harian_tanpa_15m()
    test_load_config_harian_types()
    test_env_key_diag()
    test_load_config_v1529_keys()
    test_load_config_v1535_keys()
    test_load_config_v1537_keys()
    test_tp1_partial_pct_load_config_v1556()
    test_load_config_v1558_margin_rentang()
    test_load_config_v1559_score_min_normal()
    test_load_config_v1538_keys()
    test_coingecko_symbol()
    test_fetch_market_caps()
    test_market_cap_filter()
    test_market_cap_cache_ttl()
    test_load_config_v1540_keys()
    test_normal_tp1()
    test_tp1_midpoint_normal()
    test_tp1_midpoint_dari_tp_state()
    test_tp1_midpoint_tick_dan_fail_closed()
    test_manual_close_partial_normal()
    test_manual_close_partial_harian()
    test_manual_close_full_when_any_loss_harian()
    test_harian_potong_setengah_risiko()
    test_inherited_entry_time_from_api()
    test_reconcile_partial_plus_final()
    test_stale_close_reconciled_before_open()
    test_pending_close_retry_then_recorded()
    test_pending_close_exhaustion_seeds_cooldowns()
    test_open_position_fail_closed_on_positions_error()
    test_pending_fill_keeps_earliest_entry_time()
    test_pending_close_retry_while_reopened()
    test_reconcile_dedup_husdt_16_fills()
    test_reconcile_dedup_duplicate_id_once()
    test_reconcile_dedup_different_orders_same_ms()
    test_reconcile_dedup_tp1_plus_final()
    test_reconcile_dedup_tanpa_id_fallback()
    test_reconcile_entry_fee_baru()
    test_reconcile_entry_fee_tidak_bocor_posisi_lama()
    test_reconcile_entry_fee_warisan()
    test_reconcile_entry_fee_tp1_plus_final()
    test_reconcile_entry_fee_duplikat_sekali()
    test_harian_fill_race_no_normal_tp_sl()
    test_ensure_tp_sl_wrong_price_replaced()
    test_move_sl_breakeven_cancel_first()
    test_tp1_limit_cancel_first()
    test_tp1_limit_open_detects_existing()
    test_time_sync_offset_applied()
    test_time_sync_1021_retry_once()
    test_time_sync_1021_twice_raises()
    test_time_sync_failure_keeps_running()
    test_time_sync_periodic()
    test_tiktok_load_config_keys()
    test_tiktok_universe_top50_volume()
    test_tiktok_evaluate_long_lolos()
    test_tiktok_evaluate_short_lolos()
    test_tiktok_evaluate_tolak()
    test_tiktok_structural_sl()
    test_tiktok_sl_batas()
    test_tiktok_margin_band()
    test_tiktok_open_position_market()
    test_tiktok_manage()
    test_tiktok_reversal_close()
    test_tiktok_reversal_giveback_pct()
    test_tiktok_lock_green_dan_circuit_breaker()
    test_tiktok_reentry_cooldown_4h()
    test_tiktok_precedence()
    test_tiktok_scan_universe_volume()
    test_guard_live_mode_v170()
    test_load_config_v170_live_keys()
    test_daily_loss_limit_gate_v170()
    test_entries_enabled_gate_v170()
    test_public_ip_v171()
    test_sinkron_saldo_live_v172()
    test_sinkron_gagal_v173()
    test_mode_strategi_live_v174()
    test_hedge_mode_v175()
    test_debu_v176()
    test_sr_ema_normal_v177()
    test_open_position_normal_limit_v177()
    test_load_config_v177_keys()
    bad = [r for r in RESULTS if not r[1]]
    print("\n%d uji, %d gagal." % (len(RESULTS), len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

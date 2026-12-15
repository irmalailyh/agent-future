#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Probe jangkauan demo API Binance dari mesin ini — TANPA kredensial.

Memanggil endpoint publik demo-fapi: /fapi/v1/ping dan /fapi/v1/exchangeInfo.
Dipakai untuk menguji dari Northflank Sandbox (region Singapura/Frankfurt)
apakah demo API terjangkau, SEBELUM API key dibuat.

Pakai:
    python probe-demo-api.py
    python probe-demo-api.py --base-url https://demo-fapi.binance.com

Keluar 0 bila terjangkau, 1 bila tidak (misal HTTP 451 = geo-block).
Hanya host demo/testnet yang diizinkan — host live ditolak mentah-mentah.
"""

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_BASE_URL = "https://demo-fapi.binance.com"
ALLOWED_HOSTS = {"demo-fapi.binance.com", "testnet.binancefuture.com"}


def get(base_url, path, timeout=15):
    """Mengirim satu request GET ke endpoint demo API Binance dan mengembalikan status beserta isi JSON-nya.

    Args:
        base_url: URL dasar API, misalnya https://demo-fapi.binance.com.
        path: Path endpoint, misalnya /fapi/v1/ping.
        timeout: Batas waktu request dalam detik (default 15).

    Returns:
        Tuple (status HTTP, kamus JSON respons)."""
    req = urllib.request.Request(
        base_url.rstrip("/") + path,
        headers={"User-Agent": "binance-demo-probe/1.0"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def main(argv=None):
    """Menjalankan probe: menolak host selain demo/testnet, memanggil /fapi/v1/ping dan /fapi/v1/exchangeInfo, lalu mencetak apakah demo API terjangkau dari mesin ini.

    Args:
        argv: Argumen baris perintah (None berarti memakai sys.argv).

    Returns:
        Kode keluar: 0 bila terjangkau, 1 bila tidak terjangkau atau gagal koneksi, 2 bila host ditolak."""
    ap = argparse.ArgumentParser(
        description="Probe endpoint publik demo API Binance (tanpa kredensial).")
    ap.add_argument("--base-url", default=DEFAULT_BASE_URL,
                    help="default: %(default)s")
    args = ap.parse_args(argv)

    host = (urllib.parse.urlparse(args.base_url).hostname or "").lower()
    if host not in ALLOWED_HOSTS:
        print("DITOLAK: host %s bukan demo/testnet." % host, file=sys.stderr)
        return 2

    try:
        status, _ = get(args.base_url, "/fapi/v1/ping")
        print("ping: HTTP %s" % status)
        status, info = get(args.base_url, "/fapi/v1/exchangeInfo")
        symbols = info.get("symbols", [])
        limits = [r for r in info.get("rateLimits", [])
                  if r.get("rateLimitType") == "REQUEST_WEIGHT"]
        print("exchangeInfo: HTTP %s | %d simbol | limit %s"
              % (status, len(symbols), limits))
        print("HASIL: demo API TERJANGKAU dari mesin ini (%s)." % host)
        return 0
    except urllib.error.HTTPError as e:
        print("HASIL: demo API TIDAK terjangkau — HTTP %s %s"
              % (e.code, e.reason), file=sys.stderr)
        if e.code == 451:
            print("HTTP 451 = geo-block: IP mesin ini diblokir Binance. "
                  "Pilih region lain (Singapura/Frankfurt), bukan AS.",
                  file=sys.stderr)
        return 1
    except Exception as e:  # timeout, DNS, koneksi putus
        print("HASIL: gagal koneksi: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

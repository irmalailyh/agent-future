#!/usr/bin/env python3
"""Cek kelengkapan docstring di semua fungsi/metode Python repo ini.

Aturan tetap (28 Nov 2026, berlaku semua repo): setiap fungsi/metode WAJIB
punya docstring berbahasa Indonesia di atasnya — tujuan + parameter/kembalian
bila ada; yang sepele satu baris cukup.

Pemakaian:
    python3 scripts/cek-docstring.py            # cek repo ini
    python3 scripts/cek-docstring.py <folder>   # cek folder lain

Keluar 0 bila tidak ada yang bolong, 1 bila masih ada fungsi tanpa docstring.
"""

import ast
import sys
from pathlib import Path


def cari_fungsi_tanpa_docstring(path_file):
    """Cari fungsi/metode tanpa docstring di satu file Python.

    Mengembalikan tuple (jumlah_total_fungsi, daftar (nomor_baris, nama)).
    """
    sumber = Path(path_file).read_text(encoding="utf-8")
    pohon = ast.parse(sumber, filename=str(path_file))
    bolong = []
    jumlah = [0]

    def kunjungi(node, awalan=""):
        """Telusuri node AST dan catat fungsi tanpa docstring."""
        for anak in ast.iter_child_nodes(node):
            if isinstance(anak, (ast.FunctionDef, ast.AsyncFunctionDef)):
                jumlah[0] += 1
                nama = f"{awalan}{anak.name}" if awalan else anak.name
                if ast.get_docstring(anak) is None:
                    bolong.append((anak.lineno, nama))
                kunjungi(anak, awalan=f"{nama}.")
            elif isinstance(anak, ast.ClassDef):
                nama = f"{awalan}{anak.name}" if awalan else anak.name
                kunjungi(anak, awalan=f"{nama}.")
            else:
                kunjungi(anak, awalan=awalan)

    kunjungi(pohon)
    return jumlah[0], bolong


def main():
    """Jalankan pengecekan docstring untuk seluruh file *.py di repo."""
    akar = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
    berkas_py = sorted(
        p for p in akar.rglob("*.py") if "__pycache__" not in p.parts
    )
    total = 0
    total_bolong = 0
    for berkas in berkas_py:
        jumlah_file, bolong = cari_fungsi_tanpa_docstring(berkas)
        total += jumlah_file
        if bolong:
            print(f"{berkas.relative_to(akar)}: {len(bolong)} bolong")
            for baris, nama in bolong:
                print(f"  baris {baris}: {nama}")
            total_bolong += len(bolong)
    print(f"\nTotal fungsi/metode: {total}")
    print(f"Tanpa docstring: {total_bolong}")
    if total_bolong:
        print("GAGAL: masih ada fungsi tanpa docstring.")
        return 1
    print("OK: semua fungsi/metode sudah punya docstring.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

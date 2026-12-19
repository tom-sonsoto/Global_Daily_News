# -*- coding: utf-8 -*-
"""
Kiểm tra "kho gọn" — chạy trên CI để repo không phình ra mà không ai biết.

    python -m tools.kiem_tra_kho            # thoát mã 1 nếu vượt ngưỡng
    python -m tools.kiem_tra_kho --chi-tiet # in bảng chi tiết

Ngưỡng đặt theo thực tế đang chạy (60 ngày PDF):
  - tối đa 700 file PDF trong docs/pdf  (60 ngày × 2 phiên × 3 ngôn ngữ = 360, dư địa để tăng)
  - tổng dung lượng docs/pdf <= 120 MB
  - mỗi file JSON ngày <= 400 KB (một ngày quá lớn là dấu hiệu tin bị lặp)
Vượt ngưỡng nghĩa là công cụ dọn kho (tools/don_kho.py) chưa chạy đủ lâu — không phải lỗi code.
"""
from __future__ import annotations

import argparse
import glob
import os
import sys

TOI_DA_PDF = 700                 # số file
TOI_DA_DUNG_LUONG_MB = 120       # MB
TOI_DA_JSON_KB = 400             # mỗi ngày
PDF_DIR = "docs/pdf"
DATA_DIR = "docs/data"


def kiem_tra(thu_muc_pdf=PDF_DIR, thu_muc_data=DATA_DIR):
    """Trả về danh sách vấn đề (rỗng = kho gọn)."""
    van_de = []

    pdfs = glob.glob(os.path.join(thu_muc_pdf, "*.pdf"))
    if len(pdfs) > TOI_DA_PDF:
        van_de.append(f"docs/pdf có {len(pdfs)} file (ngưỡng {TOI_DA_PDF}) — cần chạy "
                      f"`python -m tools.don_kho --don-pdf`")

    tong_mb = sum(os.path.getsize(p) for p in pdfs) / (1024 * 1024)
    if tong_mb > TOI_DA_DUNG_LUONG_MB:
        van_de.append(f"docs/pdf nặng {tong_mb:.0f} MB (ngưỡng {TOI_DA_DUNG_LUONG_MB} MB) — "
                      f"giảm số ngày giữ PDF bằng `--giu-ngay`")

    for p in sorted(glob.glob(os.path.join(thu_muc_data, "20*.json"))):
        kb = os.path.getsize(p) / 1024
        if kb > TOI_DA_JSON_KB:
            van_de.append(f"{os.path.basename(p)} nặng {kb:.0f} KB (ngưỡng {TOI_DA_JSON_KB} KB) — "
                          f"kiểm tra tin lặp bằng `python -m tools.soat_du_lieu`")
    return van_de


def main(argv=None):
    ap = argparse.ArgumentParser(description="Kiểm tra kho bản tin có gọn không")
    ap.add_argument("--chi-tiet", action="store_true")
    args = ap.parse_args(argv)

    van_de = kiem_tra(PDF_DIR, DATA_DIR)   # truyền tường minh: mặc định của kiem_tra() bị gắn lúc khai báo, test không đổi được
    if args.chi_tiet:
        pdfs = glob.glob(os.path.join(PDF_DIR, "*.pdf"))
        ngay = glob.glob(os.path.join(DATA_DIR, "20*.json"))
        tong = sum(os.path.getsize(p) for p in pdfs) / (1024 * 1024)
        lon_nhat = max(((os.path.getsize(p), p) for p in ngay), default=(0, "-"))
        print(f"PDF: {len(pdfs)} file · {tong:.1f} MB")
        print(f"Ngày dữ liệu: {len(ngay)} · file lớn nhất {lon_nhat[0]/1024:.0f} KB "
              f"({os.path.basename(lon_nhat[1])})")

    for v in van_de:
        print("✗", v)
    if not van_de:
        print("Kho gọn: số file PDF và dung lượng trong ngưỡng.")
    return 1 if van_de else 0


if __name__ == "__main__":
    sys.exit(main())

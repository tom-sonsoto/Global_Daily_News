# -*- coding: utf-8 -*-
"""
tools/backfill_pdfs.py — XUẤT BỔ SUNG PDF TIẾNG ANH / SONG NGỮ CHO KHO CŨ
==========================================================================
Trước khi có bản tiếng Anh, kho chỉ có PDF tiếng Việt (docs/pdf/YYYY-MM-DD-<phiên>.pdf).
Script này dựng thêm, cho MỌI ngày (hoặc một khoảng ngày) trong kho lưu trữ:

    docs/pdf/YYYY-MM-DD-<phiên>-en.pdf    báo cáo tiếng Anh
    docs/pdf/YYYY-MM-DD-<phiên>-bi.pdf    báo cáo song ngữ

Quy tắc an toàn:
  * Không ghi đè PDF đã có (trừ khi truyền --force).
  * Ngày không có tin (file lỗi/ rỗng) chỉ bị bỏ qua, không làm dừng cả script.
  * Không gọi AI, không gọi mạng: chỉ đọc docs/data/*.json đã có sẵn.

Cách dùng:
    python tools/backfill_pdfs.py                 # tất cả các ngày còn thiếu
    python tools/backfill_pdfs.py --from 2026-11-01 --to 2026-12-07
    python tools/backfill_pdfs.py --lang en       # chỉ bù bản tiếng Anh
    python tools/backfill_pdfs.py --force         # dựng lại cả bản tiếng Việt
"""

import argparse
import json
import os
import re
import sys

GOC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, GOC)

from archive import (  # noqa: E402
    PDF_DIR, DATA_DIR, THU_TU_PHIEN, _file_pdf, phien_tu_gio, xay_lai_index,
)
from pdf_report import tao_pdf, tao_pdf_song_ngu  # noqa: E402

RE_NGAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _phien_cua_ngay(goi):
    """Các phiên có trong kho của ngày này (theo thứ tự sáng -> chiều).

    Bản ghi cũ không có trường ``editions``: suy phiên từ giờ tổng hợp — cùng quy tắc
    mà archive.xay_lai_index() dùng, nếu không file PDF sẽ nằm ở phiên chưa từng tồn tại.
    """
    editions = goi.get("editions") or {}
    co = [e for e in THU_TU_PHIEN if e in editions]
    if co:
        return co
    return [phien_tu_gio(goi.get("generated_at", ""))]


def xuat_bu(ngay_tu=None, ngay_den=None, ngon_ngu=("en", "bilingual"), force=False):
    """Dựng bù PDF cho các ngày trong khoảng [ngay_tu, ngay_den]. Trả về thống kê."""
    thong_ke = {"ngay": 0, "bo_qua": 0, "da_tao": 0, "loi": 0}
    if not os.path.isdir(DATA_DIR):
        print(f"❌ Không tìm thấy kho dữ liệu: {DATA_DIR}")
        return thong_ke

    cac_ngay = sorted(f[:-5] for f in os.listdir(DATA_DIR)
                      if f.endswith(".json") and RE_NGAY.match(f[:-5]))
    for ngay in cac_ngay:
        if ngay_tu and ngay < ngay_tu:
            continue
        if ngay_den and ngay > ngay_den:
            continue
        thong_ke["ngay"] += 1
        try:
            with open(os.path.join(DATA_DIR, f"{ngay}.json"), encoding="utf-8") as f:
                goi = json.load(f)
        except Exception as e:
            print(f"  ⚠️ {ngay}: không đọc được dữ liệu ({e}) -> bỏ qua.")
            thong_ke["loi"] += 1
            continue

        for ed in _phien_cua_ngay(goi):
            for lang in ngon_ngu:
                dich = _file_pdf(ngay, ed, lang)
                if os.path.exists(dich) and not force:
                    thong_ke["bo_qua"] += 1
                    continue
                try:
                    if lang == "bilingual":
                        tao_pdf_song_ngu(goi, dich, ten_file=os.path.basename(dich))
                    else:
                        tao_pdf(goi, lang, dich, ten_file=os.path.basename(dich))
                    thong_ke["da_tao"] += 1
                    print(f"  ✅ {os.path.basename(dich)}")
                except Exception as e:
                    thong_ke["loi"] += 1
                    print(f"  ❌ {os.path.basename(dich)}: {e}")

    xay_lai_index()
    print(f"\nKẾT QUẢ: {thong_ke['ngay']} ngày, tạo {thong_ke['da_tao']} file, "
          f"bỏ qua {thong_ke['bo_qua']} file đã có, {thong_ke['loi']} lỗi.")
    return thong_ke


def main(argv=None):
    p = argparse.ArgumentParser(description="Xuất bù PDF tiếng Anh / song ngữ cho kho lưu trữ.")
    p.add_argument("--from", dest="ngay_tu", default="", help="Từ ngày YYYY-MM-DD")
    p.add_argument("--to", dest="ngay_den", default="", help="Đến ngày YYYY-MM-DD")
    p.add_argument("--lang", default="en,bilingual", help="en,bilingual (mặc định) hoặc vi,en,bilingual")
    p.add_argument("--force", action="store_true", help="Dựng lại cả file đã có")
    args = p.parse_args(argv)

    ngon_ngu = tuple(x.strip() for x in args.lang.split(",") if x.strip())
    sai = [x for x in ngon_ngu if x not in ("vi", "en", "bilingual")]
    if sai:
        sys.exit(f"❌ --lang không hợp lệ: {sai}")
    xuat_bu(args.ngay_tu or None, args.ngay_den or None, ngon_ngu, args.force)
    return 0


if __name__ == "__main__":
    sys.exit(main())

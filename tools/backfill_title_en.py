# -*- coding: utf-8 -*-
"""
tools/backfill_title_en.py — CHÉP TIÊU ĐỀ TIẾNG ANH GỐC SANG title_en CHO KHO CŨ
=================================================================================
Tin quốc tế lấy từ AP, BBC, Politico, CNN… vốn đã có tiêu đề tiếng Anh; trước đây
`translate_en.py` chỉ chép khi tin đó đã có `summary_en`, nên một số tin chỉ còn
`title` mà không có `title_en` -> trang bản tiếng Anh gắn nhãn "Chưa dịch" oan.

Script này chỉ làm MỘT việc: với tin có tiêu đề KHÔNG chứa chữ tiếng Việt mà thiếu
`title_en`, chép nguyên văn tiêu đề đó vào `title_en`.
  * Không dịch, không gọi AI, không gọi mạng, không bịa nội dung.
  * Bỏ qua tin có tiêu đề tiếng Việt (những tin đó do bước dịch lo).
  * Chạy lại bao nhiêu lần cũng an toàn (idempotent).

Cách dùng:
    python tools/backfill_title_en.py            # sửa toàn bộ kho
    python tools/backfill_title_en.py --dry-run  # chỉ đếm, không ghi
"""

import argparse
import json
import os
import re
import sys

GOC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, GOC)

# Đường dẫn dữ liệu của trang web (không phụ thuộc thư mục làm việc)
DATA_DIR = os.path.join(GOC, "docs", "data")
RE_NGAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
RE_VN = re.compile(
    "[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]", re.IGNORECASE
)


def chay(dry_run=False, thu_muc=None):
    thu_muc = thu_muc or DATA_DIR
    if not os.path.isdir(thu_muc):
        print(f"❌ Không thấy thư mục dữ liệu: {thu_muc}")
        return 0, 1

    tong_da_sua = 0
    for ten in sorted(os.listdir(thu_muc)):
        if not ten.endswith(".json") or not RE_NGAY.match(ten[:-5]):
            continue
        duong_dan = os.path.join(thu_muc, ten)
        with open(duong_dan, encoding="utf-8") as f:
            goi = json.load(f)
        sua = 0
        for muc in goi.get("sections", []):
            for it in muc.get("items", []):
                tieu_de = " ".join(str(it.get("title") or "").split())
                if not tieu_de or (it.get("title_en") or "").strip() or RE_VN.search(tieu_de):
                    continue
                it["title_en"] = tieu_de[:400]
                sua += 1
        if sua and not dry_run:
            # Ghi lại đúng kiểu gọn như pipeline (mỗi ngày một dòng) để diff nhỏ, dễ soát
            with open(duong_dan, "w", encoding="utf-8") as f:
                json.dump(goi, f, ensure_ascii=False, separators=(",", ":"))
        if sua:
            print(f"  {ten[:-5]}: +{sua} tiêu đề tiếng Anh")
        tong_da_sua += sua

    print(f"\n{'[thử] ' if dry_run else ''}Tổng: {tong_da_sua} tin được chép tiêu đề tiếng Anh gốc.")
    return tong_da_sua, 0


def main(argv=None):
    p = argparse.ArgumentParser(description="Chép tiêu đề tiếng Anh gốc sang title_en cho kho cũ.")
    p.add_argument("--dry-run", action="store_true", help="Chỉ đếm, không ghi file")
    args = p.parse_args(argv)
    _, ma = chay(dry_run=args.dry_run)
    return ma


if __name__ == "__main__":
    sys.exit(main())

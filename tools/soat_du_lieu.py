# -*- coding: utf-8 -*-
"""
Soát chất lượng kho bản tin (docs/data/*.json) — dùng cho CI và chạy tay.

    python -m tools.soat_du_lieu              # soát toàn bộ kho
    python -m tools.soat_du_lieu --nghiem-khac  # chỉ báo LỖI (dùng trên CI), thoát mã 1 nếu có lỗi
    python -m tools.soat_du_lieu --ngay 2026-12-08 2026-12-07

Mỗi phát hiện có mức: LOI (phải sửa, chặn merge) hoặc CANH_BAO (nên xem, không chặn).
Quy tắc ở đây phản ánh đúng ba sự cố đã xảy ra: thiếu bản dịch (PR #19), bản tiếng Anh
còn tiếng Việt, và câu lỗi API lọt vào bản tin.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
import unicodedata

LOI = "LOI"
CANH_BAO = "CANH_BAO"

# Câu thay thế do pipeline sinh ra khi gọi AI thất bại — tuyệt đối không được lọt vào bản tin.
CAU_LOI = {
    "Lỗi xử lý API.",
    "Lỗi xử lý AI đa ngôn ngữ.",
    "Không thể dịch và tóm tắt.",
    "Không đủ dữ liệu để tóm tắt.",
    "No summary available.",
}

# Dấu hiệu "còn nguyên tiếng Việt" trong bản tiếng Anh. Tên riêng/địa danh Việt được giữ nguyên
# có chủ đích (Flávio, Phú Quý, Long Thành, Nguyễn Hồng Phúc → 1–3 dấu) nên KHÔNG thể chỉ dựa
# vào tỷ lệ. Câu tiếng Việt thật luôn có từ 6 dấu trở lên, nên dùng hai cửa:
#   - số ký tự có dấu >= NGUONG_DAU_TUYET_DOI, hoặc
#   - tỷ lệ ký tự có dấu >= NGUONG_DAU_TY_LE (bắt câu ngắn như "Lãi suất tăng.")
NGUONG_DAU_TUYET_DOI = 6
NGUONG_DAU_TY_LE = 0.15

DAU_TIENG_VIET = re.compile(
    "[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]", re.I
)


def dem_dau_tieng_viet(s: str) -> int:
    """Số ký tự có dấu tiếng Việt trong chuỗi."""
    return len(DAU_TIENG_VIET.findall(s or ""))


def ty_le_tieng_viet(s: str) -> float:
    """Tỷ lệ ký tự chữ có dấu tiếng Việt trên tổng số ký tự chữ. 0.0 nếu không có chữ."""
    chu = [c for c in (s or "") if c.isalpha()]
    if not chu:
        return 0.0
    return len(DAU_TIENG_VIET.findall(s)) / len(chu)


def _sach(s) -> str:
    return (s or "").strip()


def _khong_dau(s: str) -> str:
    """Bỏ dấu + hạ chữ thường để so trùng tiêu đề."""
    return unicodedata.normalize("NFD", (s or "").lower()).replace("\u0111", "d") \
        .encode("ascii", "ignore").decode()


def soat_ngay(duong_dan: str) -> list[dict]:
    """Soát một file ngày. Trả về danh sách phát hiện."""
    ngay = os.path.basename(duong_dan)[:-5]
    with open(duong_dan, encoding="utf-8") as f:
        du_lieu = json.load(f)

    phat_hien: list[dict] = []
    tong = 0
    tieu_de_ngay: dict[str, str] = {}

    for muc in du_lieu.get("sections", []):
        for it in muc.get("items", []):
            tong += 1
            tieu_de = _sach(it.get("title"))
            tom_tat = _sach(it.get("summary"))
            tieu_de_en = _sach(it.get("title_en"))
            tom_tat_en = _sach(it.get("summary_en"))
            nhan = f"{ngay} · {_sach(it.get('source')) or '?'} · {tieu_de[:60] or '(không tiêu đề)'}"

            def them(muc_do, ma, chi_tiet):
                phat_hien.append({"muc": muc_do, "ma": ma, "ngay": ngay,
                                  "tin": nhan, "chi_tiet": chi_tiet})

            # --- bản tiếng Việt
            if not tieu_de:
                them(LOI, "thieu_tieu_de", "không có tiêu đề")
            if not tom_tat:
                them(LOI, "thieu_tom_tat", "không có tóm tắt")
            elif tom_tat in CAU_LOI:
                them(LOI, "loi_api", f"tóm tắt là câu lỗi: {tom_tat!r}")

            # --- bản tiếng Anh (mọi tin đều phải có, kể cả tin nguồn nước ngoài)
            if not tieu_de_en:
                them(LOI, "thieu_title_en", "thiếu bản dịch tiêu đề")
            if not tom_tat_en:
                them(LOI, "thieu_summary_en", "thiếu bản dịch tóm tắt")
            elif tom_tat_en in CAU_LOI:
                them(LOI, "loi_api_en", f"bản dịch là câu lỗi: {tom_tat_en!r}")

            for ten_truong, gia_tri in (("title_en", tieu_de_en), ("summary_en", tom_tat_en)):
                so_dau = dem_dau_tieng_viet(gia_tri)
                ty_le = ty_le_tieng_viet(gia_tri)
                if so_dau >= NGUONG_DAU_TUYET_DOI and ty_le > NGUONG_DAU_TY_LE / 3:
                    them(LOI, "chua_dich", f"{ten_truong} còn {so_dau} dấu tiếng Việt ({ty_le:.0%} ký tự)")
                elif ty_le >= NGUONG_DAU_TY_LE:
                    them(LOI, "chua_dich", f"{ten_truong} còn {ty_le:.0%} ký tự có dấu tiếng Việt")

            # --- trùng tin trong cùng một ngày (giữa phiên sáng và chiều)
            khoa = _khong_dau(tieu_de)[:80]
            if khoa:
                if khoa in tieu_de_ngay:
                    them(CANH_BAO, "trung_tieu_de", "tiêu đề lặp trong ngày (thường vì có ở cả hai phiên)")
                else:
                    tieu_de_ngay[khoa] = tieu_de

    if tong == 0:
        phat_hien.append({"muc": LOI, "ma": "ngay_rong", "ngay": ngay,
                          "tin": ngay, "chi_tiet": "file ngày không có tin nào"})
    return phat_hien


def soat_index(thu_muc: str) -> list[dict]:
    """Kiểm tra index.json có khớp với các file ngày đang có."""
    phat_hien: list[dict] = []
    duong_dan = os.path.join(thu_muc, "index.json")
    if not os.path.exists(duong_dan):
        return [{"muc": LOI, "ma": "thieu_index", "ngay": "-", "tin": "index.json",
                 "chi_tiet": "không tìm thấy docs/data/index.json"}]
    with open(duong_dan, encoding="utf-8") as f:
        idx = json.load(f)

    tren_dia = {os.path.basename(p)[:-5]
                for p in glob.glob(os.path.join(thu_muc, "20*.json"))}
    trong_index = {d.get("date") for d in idx.get("days", [])}

    for ngay in sorted(trong_index - tren_dia):
        phat_hien.append({"muc": LOI, "ma": "index_thua", "ngay": ngay, "tin": "index.json",
                          "chi_tiet": "index.json nhắc tới ngày không có file"})
    for ngay in sorted(tren_dia - trong_index):
        phat_hien.append({"muc": LOI, "ma": "index_thieu", "ngay": ngay, "tin": "index.json",
                          "chi_tiet": "có file ngày nhưng index.json không liệt kê"})
    return phat_hien


def soat_kho(thu_muc: str = "docs/data", ngay: list[str] | None = None) -> list[dict]:
    """Soát toàn bộ kho (hoặc vài ngày chỉ định)."""
    if ngay:
        files = [os.path.join(thu_muc, f"{n}.json") for n in ngay]
        files = [p for p in files if os.path.exists(p)]
    else:
        files = sorted(glob.glob(os.path.join(thu_muc, "20*.json")))
    phat_hien: list[dict] = []
    for p in files:
        phat_hien.extend(soat_ngay(p))
    if not ngay:
        phat_hien.extend(soat_index(thu_muc))
    return phat_hien


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Soát chất lượng kho bản tin")
    parser.add_argument("--thu-muc", default="docs/data")
    parser.add_argument("--ngay", nargs="+", help="chỉ soát các ngày này (YYYY-MM-DD)")
    parser.add_argument("--nghiem-khac", action="store_true",
                        help="chỉ in lỗi và trả mã thoát 1 nếu có lỗi (dùng trên CI)")
    args = parser.parse_args(argv)

    phat_hien = soat_kho(args.thu_muc, args.ngay)
    loi = [p for p in phat_hien if p["muc"] == LOI]
    canh_bao = [p for p in phat_hien if p["muc"] == CANH_BAO]

    # Luôn in chi tiết LỖI (kể cả khi --nghiem-khac) để log CI cho biết tin nào, ngày nào bị lỗi.
    for p in loi:
        print(f"✗ [{p['ma']}] {p['tin']} — {p['chi_tiet']}")
    if not args.nghiem_khac:
        for p in canh_bao[:50]:
            print(f"! [{p['ma']}] {p['tin']} — {p['chi_tiet']}")
        if len(canh_bao) > 50:
            print(f"! … và {len(canh_bao) - 50} cảnh báo khác")

    print(f"\nSoát kho: {len(loi)} lỗi, {len(canh_bao)} cảnh báo.")
    return 1 if loi else 0


if __name__ == "__main__":
    sys.exit(main())

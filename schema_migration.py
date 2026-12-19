# -*- coding: utf-8 -*-
"""
MIGRATION SCHEMA (CỘNG THÊM, TƯƠNG THÍCH NGƯỢC)
===============================================
Thêm các trường chuẩn hoá vào từng tin trong docs/data/YYYY-MM-DD.json mà KHÔNG đổi tên,
xoá hay sửa giá trị của bất kỳ trường cũ nào (time, category, title, source, summary, link, ed,
title_en, summary_en, tt_loi...). Chạy lại nhiều lần cho cùng kết quả (idempotent).

Trường được suy ra từ dữ liệu có sẵn, không gọi AI và không đoán:
  market            "VN" (nhóm "Trong nước") | "INTL" (nhóm "Quốc tế"). Không suy "UAE" từ dữ liệu cũ.
  published_at      ISO 8601 có múi giờ (+07:00) từ chuỗi giờ Việt Nam; bỏ trống nếu không đọc được
  source_url        sao từ link
  canonical_url     link đã bỏ tham số theo dõi; BỎ TRỐNG với link chuyển hướng news.google.com
  id                băm ổn định từ canonical_url, hoặc từ nguồn + tiêu đề chuẩn hoá + published_at
  translation_status "done" | "pending" | "failed_source" (xem _trang_thai_dich)

Trường chưa suy ra được (country, sector, importance..., relevance..., impact...) KHÔNG được tạo ở đây;
chúng do các agent ở Phase 4 điền.

Dùng:
  python schema_migration.py --kiem-tra            # đọc toàn bộ kho, báo cáo, không ghi
  python schema_migration.py --ap-dung [--thu-muc DIR]   # ghi (mặc định docs/data)
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import re
import sys
import unicodedata
from typing import Any, Dict, List, Tuple
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

PHIEN_BAN_SCHEMA = 2
CAC_TRUONG_MOI = ("market", "published_at", "source_url", "canonical_url", "id", "translation_status")

GOC = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(GOC, "docs", "data")

MUI_GIO_VN = ZoneInfo("Asia/Ho_Chi_Minh")
_RE_GIO = re.compile(r"^\s*(\d{2})/(\d{2})/(\d{4})\s+(\d{1,2}):(\d{2})\s*$")
_THAM_SO_THEO_DOI = re.compile(r"^(utm_.*|fbclid|gclid|mc_cid|mc_eid|igshid|ref|ref_src|oc)$", re.IGNORECASE)
_NHOM_THI_TRUONG = {"Trong nước": "VN", "Quốc tế": "INTL"}


def phan_tich_gio_vn(chuoi: Any) -> str:
    """'18/12/2026 08:42' (giờ Việt Nam) -> '2026-12-18T08:42:00+07:00'; không đọc được -> ''."""
    m = _RE_GIO.match(str(chuoi or ""))
    if not m:
        return ""
    d, mo, y, h, mi = (int(x) for x in m.groups())
    try:
        from datetime import datetime
        return datetime(y, mo, d, h, mi, tzinfo=MUI_GIO_VN).isoformat()
    except ValueError:
        return ""


def chuan_hoa_url(url: Any) -> str:
    """Link đã chuẩn hoá cho chống trùng. Link chuyển hướng Google News -> '' (chưa giải được, không đoán)."""
    url = str(url or "").strip()
    if not url or url == "#":
        return ""
    try:
        p = urlsplit(url)
    except ValueError:
        return ""
    if p.scheme not in ("http", "https") or not p.netloc:
        return ""
    host = p.netloc.lower()
    if host.endswith("news.google.com"):
        return ""
    query = urlencode(sorted((k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
                             if not _THAM_SO_THEO_DOI.match(k)))
    duong = p.path.rstrip("/") or "/"
    return urlunsplit((p.scheme, host, duong, query, ""))


def _tieu_de_chuan(s: Any) -> str:
    s = unicodedata.normalize("NFC", str(s or "")).lower()
    s = re.sub(r"\s+-\s+[^-]{2,40}$", "", s)          # bỏ đuôi " - Tên báo"
    return re.sub(r"[\W_]+", " ", s).strip()


def tao_id(it: Dict[str, Any], canonical: str, published_at: str) -> str:
    """Mã ổn định 16 ký tự hex."""
    if canonical:
        goc = "u|" + canonical
    else:
        goc = "t|" + "|".join([str(it.get("source") or "").strip().lower(), _tieu_de_chuan(it.get("title")), published_at])
    return hashlib.sha1(goc.encode("utf-8")).hexdigest()[:16]


def _trang_thai_dich(it: Dict[str, Any]) -> str:
    if it.get("title_en") and it.get("summary_en"):
        return "done"
    if it.get("tt_loi"):
        return "failed_source"            # tóm tắt tiếng Việt lỗi: chưa có gì để dịch
    return "pending"


def them_truong(it: Dict[str, Any], nhom: str) -> Dict[str, Any]:
    """Thêm trường mới vào một tin. Không đổi trường cũ; không ghi đè trường mới đã có."""
    published = phan_tich_gio_vn(it.get("time"))
    canonical = chuan_hoa_url(it.get("link"))
    moi = {
        "market": _NHOM_THI_TRUONG.get(nhom, ""),
        "published_at": published,
        "source_url": str(it.get("link") or ""),
        "canonical_url": canonical,
        "translation_status": _trang_thai_dich(it),
    }
    for k, v in moi.items():
        if not it.get(k):
            it[k] = v
    if not it.get("id"):
        it["id"] = tao_id(it, it["canonical_url"], it["published_at"])
    return it


def di_cu_ngay(goi: Dict[str, Any]) -> Dict[str, Any]:
    """Migrate một file ngày (in place). Trả về chính `goi`."""
    for muc in goi.get("sections", []):
        for it in muc.get("items", []):
            them_truong(it, str(muc.get("group") or ""))
    goi["schema_version"] = PHIEN_BAN_SCHEMA
    return goi


def kiem_tra_bao_toan(truoc: Dict[str, Any], sau: Dict[str, Any]) -> List[str]:
    """Danh sách vi phạm bất biến: mất tin, mất/đổi trường cũ, đổi thứ tự. Rỗng = đạt."""
    loi: List[str] = []
    ms, mt = truoc.get("sections", []), sau.get("sections", [])
    if [m.get("id") for m in ms] != [m.get("id") for m in mt]:
        loi.append("thay đổi danh sách/thứ tự mục")
        return loi
    for a, b in zip(ms, mt):
        if len(a.get("items", [])) != len(b.get("items", [])):
            loi.append(f"mục {a.get('id')}: số tin {len(a['items'])} -> {len(b['items'])}")
            continue
        for i, (x, y) in enumerate(zip(a["items"], b["items"])):
            for k, v in x.items():
                if k not in y or y[k] != v:
                    loi.append(f"mục {a.get('id')} tin #{i}: trường cũ {k!r} bị đổi/mất")
    for k, v in truoc.items():
        if k not in ("sections", "schema_version") and sau.get(k) != v:
            loi.append(f"trường cấp ngày {k!r} bị đổi")
    return loi


def chay(thu_muc: str, ghi: bool) -> Tuple[int, int, List[str], Dict[str, int]]:
    """Duyệt các file ngày. Trả về (số file, số tin, danh sách lỗi, thống kê độ phủ trường)."""
    n_file = n_tin = 0
    loi: List[str] = []
    phu = {k: 0 for k in CAC_TRUONG_MOI}
    for duong_dan in sorted(glob.glob(os.path.join(thu_muc, "20*.json"))):
        with open(duong_dan, encoding="utf-8") as f:
            goc = json.load(f)
        da = json.loads(json.dumps(goc))
        di_cu_ngay(da)
        for v in kiem_tra_bao_toan(goc, da):
            loi.append(f"{os.path.basename(duong_dan)}: {v}")
        da2 = json.loads(json.dumps(da))
        di_cu_ngay(da2)
        if da2 != da:
            loi.append(f"{os.path.basename(duong_dan)}: không idempotent")
        n_file += 1
        for m in da.get("sections", []):
            for it in m.get("items", []):
                n_tin += 1
                for k in CAC_TRUONG_MOI:
                    phu[k] += 1 if it.get(k) else 0
        if ghi and not loi:
            tmp = duong_dan + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(da, f, ensure_ascii=False, separators=(",", ":"))   # cùng định dạng nén với archive._ghi_json
            os.replace(tmp, duong_dan)
    return n_file, n_tin, loi, phu


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--thu-muc", default=DATA_DIR)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--kiem-tra", action="store_true", help="không ghi, chỉ báo cáo")
    g.add_argument("--ap-dung", action="store_true", help="ghi vào các file ngày")
    a = ap.parse_args(argv)
    n_file, n_tin, loi, phu = chay(a.thu_muc, ghi=a.ap_dung)
    print(f"{n_file} file, {n_tin} tin.")
    for k, v in phu.items():
        print(f"  {k:20} có giá trị: {v}/{n_tin} ({v / n_tin:.1%})" if n_tin else f"  {k}: -")
    for e in loi[:50]:
        print("  ✗", e)
    print("KẾT QUẢ:", "ĐẠT" if not loi else f"{len(loi)} vi phạm")
    return 0 if not loi else 1


if __name__ == "__main__":
    sys.exit(main())

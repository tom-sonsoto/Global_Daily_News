# -*- coding: utf-8 -*-
"""Khung bù tin UAE **offline/mock** — không thu thập tin thật.

Phạm vi được duyệt: đọc RSS/XML đã có trong file local, dựng URL và test mock.
Công cụ KHÔNG gọi HTTP, KHÔNG gọi Gemini, KHÔNG ghi docs/data, docs/pdf và
KHÔNG bật nguồn nào. `uae_google_news` vẫn phải giữ `enabled: false`.

Dữ liệu trong `tests/fixtures/uae_backfill/` là dữ liệu giả lập để kiểm tra
luồng xử lý ngày và khử trùng. Không dùng báo cáo này để thay thế tin thật.

Ví dụ chạy offline:
    python tools/backfill_uae_news.py \
        --ngay-cap-nhat 2026-12-21 --tu-ngay 2026-12-01 --den-ngay 2026-12-20 \
        --mock-dir tests/fixtures/uae_backfill
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

GOC = Path(__file__).resolve().parents[1]
if str(GOC) not in sys.path:
    sys.path.insert(0, str(GOC))

# Import parser offline hiện có; parser nhận bytes/text, không nhận URL và
# vì vậy không thể tự thực hiện request khi đọc fixture.
import uae_sources as us
import dedup

MUI_GIO_VN = ZoneInfo("Asia/Ho_Chi_Minh")


def _ngay(giatri: str) -> Any:
    """Đọc ngày YYYY-MM-DD, ném ValueError nếu sai định dạng."""
    return datetime.strptime(giatri, "%Y-%m-%d").date()


def _ngay_vn(iso: str) -> Any:
    """Ngày đăng theo giờ Việt Nam; chỉ chấp nhận timestamp có múi giờ."""
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(str(iso).strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return None
        return dt.astimezone(MUI_GIO_VN).date()
    except (TypeError, ValueError, OverflowError):
        return None


def _cac_ngay(tu_ngay: Any, den_ngay: Any) -> List[str]:
    """Danh sách ngày trong khoảng đóng, bao gồm cả hai đầu."""
    if tu_ngay > den_ngay:
        raise ValueError("tu_ngay phải nhỏ hơn hoặc bằng den_ngay")
    return [(tu_ngay + timedelta(days=i)).isoformat() for i in range((den_ngay - tu_ngay).days + 1)]


def xay_url_rss(truy_van: str, gio: Optional[int] = None) -> str:
    """Dựng URL Google News RSS offline; `gio=None` để không thêm when:24h.

    Đây chỉ là URL builder. Nó không gọi mạng và không chứng minh rằng feed
    hỗ trợ tra cứu theo khoảng ngày lịch sử.
    """
    return us.xay_url_google_news(truy_van, gio=gio, endpoint=us.GOOGLE_NEWS_RSS_SEARCH)


def xay_url_phan_trang(endpoint: str, offset: int = 0, limit: int = 100) -> str:
    """Dựng URL phân trang thuần túy, không gửi request.

    Hàm này dùng cho các adapter JSON đã có; không phải bằng chứng endpoint
    hỗ trợ bù lịch sử. Không đặt giới hạn thấp hơn để che giấu thiếu dữ liệu.
    """
    if offset < 0:
        raise ValueError("offset phải >= 0")
    if not 1 <= limit <= 100:
        raise ValueError("limit phải từ 1 đến 100")
    p = urlsplit(endpoint)
    q = dict(parse_qsl(p.query, keep_blank_values=True))
    q.update({"limit": str(limit), "offset": str(offset)})
    return urlunsplit((p.scheme, p.netloc, p.path, urlencode(q), p.fragment))


def _tin_tu_rss(t: us.TinTho) -> Dict[str, Any]:
    """Chuyển TinTho sang dict metadata; không lưu toàn văn bài báo."""
    return {
        "title": t.title,
        "link": t.link,
        "source": t.source_name,
        "story_id": t.story_id,
        "source_id": t.source_id,
        "published_at": t.published_at,
        "time_basis": t.time_basis,
        "summary": t.summary,
        "author": t.author,
        "mock": True,
    }


def doc_rss_mock(raw: Any) -> Tuple[List[Dict[str, Any]], int]:
    """Đọc một RSS/XML local bằng adapter offline; tuyệt đối không gọi HTTP."""
    adapter = us.GoogleNewsRssAdapter(params={"max_items_per_feed": 10000})
    tin, bo = adapter.phan_tich(raw)
    return [_tin_tu_rss(t) for t in tin], bo


def doc_mock_thu_muc(thu_muc: str) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Đọc mọi file `.xml`/`.rss` trong thư mục fixture local."""
    thu = Path(thu_muc)
    if not thu.is_dir():
        raise ValueError(f"Thư mục mock không tồn tại: {thu}")
    files = sorted(p for p in thu.iterdir() if p.suffix.lower() in (".xml", ".rss"))
    if not files:
        raise ValueError(f"Không có file RSS/XML mock trong: {thu}")
    items: List[Dict[str, Any]] = []
    tk: Dict[str, Any] = {"files": len(files), "doc": 0, "bo": 0, "loi": []}
    for p in files:
        try:
            tin, bo = doc_rss_mock(p.read_bytes())
            items.extend(tin)
            tk["doc"] += len(tin)
            tk["bo"] += bo
        except Exception as e:
            tk["loi"].append({"file": p.name, "loi": str(e)[:300]})
    if tk["loi"]:
        raise ValueError("Không đọc được RSS mock: " + json.dumps(tk["loi"], ensure_ascii=False))
    return items, tk


def loc_theo_khoang(
    items: Iterable[Dict[str, Any]], tu_ngay: str, den_ngay: str,
    ngay_duoc_phep: Optional[set] = None,
) -> Tuple[Dict[str, List[Dict[str, Any]]], Dict[str, Any]]:
    """Lọc theo NGÀY ĐĂNG (`published`, không dùng `updated` làm ngày đăng).

    `ngay_duoc_phep` cho phép chỉ nhận một tập ngày rời nhau; nếu để `None`,
    nhận mọi ngày trong khoảng đóng `tu_ngay`–`den_ngay`.
    """
    bat_dau, ket_thuc = _ngay(tu_ngay), _ngay(den_ngay)
    _cac_ngay(bat_dau, ket_thuc)  # kiểm tra thứ tự khoảng ngày
    theo_ngay: Dict[str, List[Dict[str, Any]]] = {}
    tk: Dict[str, Any] = {
        "doc": 0, "thieu_ngay_dang": 0, "ngoai_khoang": 0, "trung_lo": 0,
    }
    ung_vien: List[Dict[str, Any]] = []
    for it in items:
        tk["doc"] += 1
        # updated-only không được suy ra ngày đăng; bỏ để tránh gán nhầm lịch sử.
        if it.get("time_basis") != "published" or not it.get("published_at"):
            tk["thieu_ngay_dang"] += 1
            continue
        ngay = _ngay_vn(it.get("published_at", ""))
        if ngay is None:
            tk["thieu_ngay_dang"] += 1
            continue
        if ngay_duoc_phep is not None:
            if ngay.isoformat() not in ngay_duoc_phep:
                tk["ngoai_khoang"] += 1
                continue
        elif not (bat_dau <= ngay <= ket_thuc):
            tk["ngoai_khoang"] += 1
            continue
        ung_vien.append(it)
    giu, bo = dedup.khu_trung_trong_lo(list(ung_vien))
    tk["trung_lo"] = len(bo)
    for it in giu:
        ngay = _ngay_vn(it.get("published_at", ""))
        if ngay is not None:
            theo_ngay.setdefault(ngay.isoformat(), []).append(it)
    for ds in theo_ngay.values():
        ds.sort(key=lambda x: x.get("published_at") or "", reverse=True)
    return theo_ngay, tk


def bu_mock(
    mock_dir: str,
    ngay_cap_nhat: str,
    tu_ngay: str = "",
    den_ngay: str = "",
) -> Dict[str, Any]:
    """Chạy báo cáo mock cho ngày hôm nay và/hoặc khoảng lịch sử.

    Không đọc registry, không đối chiếu/ghi kho và không tạo dữ liệu thật.
    `ngay_mo_phong` liệt kê đủ ngày được yêu cầu để dễ thấy những ngày còn trống.
    """
    hom_nay = _ngay(ngay_cap_nhat)
    tu = _ngay(tu_ngay) if tu_ngay else hom_nay
    den = _ngay(den_ngay) if den_ngay else tu
    _cac_ngay(tu, den)
    items, doc_tk = doc_mock_thu_muc(mock_dir)
    # Khoảng lịch sử tường minh là phạm vi duy nhất.  ngay_cap_nhat chỉ là
    # nhãn của lần chạy; không tự động thêm ngày cập nhật vào báo cáo bù.
    # Khi không có khoảng, tu/den mặc định bằng hom_nay nên vẫn mô phỏng đúng
    # một ngày cập nhật thường ngày.
    cac_ngay = _cac_ngay(tu, den)
    theo_ngay, loc_tk = loc_theo_khoang(
        items, tu.isoformat(), den.isoformat(), ngay_duoc_phep=set(cac_ngay)
    )
    ngay_mo_phong = []
    for ngay in cac_ngay:
        ds = theo_ngay.get(ngay, [])
        ngay_mo_phong.append({
            "ngay": ngay,
            "so_tin_mock": len(ds),
            "tin": [
                {"title": x.get("title", ""), "published_at": x.get("published_at", ""),
                 "link": x.get("link", ""), "source": x.get("source", "")}
                for x in ds
            ],
        })
    return {
        "che_do": "OFFLINE_MOCK_KHONG_GHI_KHO",
        "ngay_cap_nhat": hom_nay.isoformat(),
        "tu_ngay": tu.isoformat(),
        "den_ngay": den.isoformat(),
        "ngay_mo_phong": ngay_mo_phong,
        "doc": doc_tk,
        "loc": loc_tk,
        "tong_ngay": len(cac_ngay),
    }


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ngay-cap-nhat", required=True, help="Ngày cập nhật cần mô phỏng, YYYY-MM-DD")
    p.add_argument("--tu-ngay", default="", help="Ngày bắt đầu bù mock, YYYY-MM-DD")
    p.add_argument("--den-ngay", default="", help="Ngày kết thúc bù mock, YYYY-MM-DD")
    p.add_argument("--mock-dir", default="tests/fixtures/uae_backfill", help="Thư mục RSS/XML local (không phải URL)")
    args = p.parse_args(argv)
    try:
        kq = bu_mock(args.mock_dir, args.ngay_cap_nhat, args.tu_ngay, args.den_ngay)
    except Exception as e:
        print(f"❌ {e}", file=sys.stderr)
        return 1
    print("CHẾ ĐỘ OFFLINE MOCK — KHÔNG CÓ TIN THẬT ĐƯỢC BÙ")
    print(json.dumps(kq, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
"""
KIỂM TRA TRỰC TIẾP NGUỒN UAE (chạy trên máy CÓ INTERNET, ví dụ máy của bạn hoặc GitHub Actions)
==============================================================================================
Chỉ ĐỌC, không ghi vào kho. Mỗi nguồn: 1 yêu cầu API + (tuỳ chọn) 3 yêu cầu mở thử link bài + 1 yêu cầu robots.txt.
Báo cáo những điều mà bản chạy trong sandbox KHÔNG kiểm chứng được:
  1. API có trả HTTP 200 và JSON không; bộ đọc đọc ra bao nhiêu bài, bỏ qua bao nhiêu
  2. Tỷ lệ bài có tiêu đề / link / giờ đăng / mô tả; link là trường của nguồn hay do ghép từ slug (suy ra)
  3. (--mo-link) Link ghép từ slug có mở được không (HTTP status của 3 link đầu)
  4. robots.txt của site có cho phép bot truy cập đường dẫn API không (giải thích theo urllib.robotparser)
Không tìm cách lách chặn: gặp 403/429 chỉ báo lại. Cách dùng:
    python -m tools.kiem_tra_nguon [--mo-link] [--json]
KẾT QUẢ KHÔNG THAY THẾ việc đọc điều khoản sử dụng của từng báo.
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import source_registry as sr
import uae_sources as us


def _http_text(url: str, timeout: int = 15) -> tuple:
    import requests
    r = requests.get(url, headers={"User-Agent": us.USER_AGENT}, timeout=timeout, allow_redirects=True)
    return r.status_code, r.text


def kiem_tra_mot_nguon(s: sr.Source, http_get: Optional[us.HttpGet] = None,
                       http_text: Optional[Callable[[str], tuple]] = None, mo_link: bool = False) -> Dict[str, Any]:
    http_get = http_get or us.http_get_json
    http_text = http_text or _http_text
    kq: Dict[str, Any] = {"source_id": s.source_id, "endpoint": s.api_endpoint}
    if not sr.duoc_phep_thu_thap(s):
        kq["ket_luan"] = f"NGUỒN {s.trang_thai()}: không gọi mạng khi kiểm tra."
        return kq
    if us.api_bi_robots_chan(s):
        kq["api_skipped"] = True
        kq["ket_luan"] = "BỎ QUA API: robots.txt disallow endpoint này; không gọi mạng API."
        return kq
    if s.source_type == "google_news":
        # Adapter offline chỉ dành cho test mock tới khi quyền sử dụng feed được xác nhận.
        kq["ket_luan"] = "CHƯA CHẠY LIVE: Google News RSS còn disabled/chưa xác nhận quyền sử dụng."
        return kq
    ad = us.ADAPTERS[s.source_id](s.api_endpoint)
    try:
        ma, raw = http_get(s.api_endpoint)
        kq["http"] = ma
        if ma != 200 or raw is None:
            kq["ket_luan"] = f"KHÔNG ĐỌC ĐƯỢC (HTTP {ma}, JSON={'có' if raw is not None else 'không'}). Không thử lách."
            return kq
        kq["khoa_cap_tren"] = sorted(raw.keys()) if isinstance(raw, dict) else type(raw).__name__
        tin, bo = ad.phan_tich(raw)
    except us.NguonLoi as e:
        kq["ket_luan"] = f"LỖI: {e}"
        return kq
    n = len(tin) or 1
    kq.update(doc=len(tin), bo_qua=bo,
              co_gio_dang=sum(1 for t in tin if t.published_at and t.time_basis == "published"),
              chi_co_gio_cap_nhat=sum(1 for t in tin if t.time_basis == "updated"),
              co_mo_ta=sum(1 for t in tin if t.summary), link_suy_ra=sum(1 for t in tin if t.link_suy_ra),
              mau=[{"title": t.title[:90], "link": t.link, "published_at": t.published_at} for t in tin[:3]])
    kq["ty_le_co_mo_ta"] = round(kq["co_mo_ta"] / n, 2)
    if mo_link:
        kq["mo_link"] = []
        for t in tin[:3]:
            try:
                ma_l, _ = http_text(t.link)
            except Exception as e:  # noqa: BLE001
                ma_l = f"loi:{str(e)[:60]}"
            kq["mo_link"].append({"link": t.link, "http": ma_l})
    try:
        goc = urlsplit(s.api_endpoint)
        ma_r, txt = http_text(f"{goc.scheme}://{goc.netloc}/robots.txt")
        if ma_r == 200:
            rp = RobotFileParser()
            rp.parse(txt.splitlines())
            duong = goc.path + ("?" + goc.query if goc.query else "")
            kq["robots"] = {"http": 200, "bot_cua_ban_duoc_phep_goi_endpoint": rp.can_fetch(us.USER_AGENT, duong),
                            "endpoint_path": goc.path}
        else:
            kq["robots"] = {"http": ma_r, "ghi_chu": "không đọc được robots.txt; KHÔNG suy ra là được phép"}
    except Exception as e:  # noqa: BLE001
        kq["robots"] = {"loi": str(e)[:100]}
    kq["ket_luan"] = ("ĐỌC ĐƯỢC" if kq["doc"] else "KHÔNG ĐỌC RA BÀI NÀO") + \
        (" — cần xem lại: " + "link do ghép từ slug" if kq["link_suy_ra"] else "")
    return kq


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mo-link", action="store_true", help="mở thử 3 link bài đầu của mỗi nguồn (3 yêu cầu thêm)")
    ap.add_argument("--json", action="store_true", help="in kết quả dạng JSON")
    a = ap.parse_args(argv)
    ket_qua = [kiem_tra_mot_nguon(s, mo_link=a.mo_link) for s in sr.tai_nguon()
               if s.source_id in us.ADAPTERS and sr.duoc_phep_thu_thap(s)]
    if a.json:
        print(json.dumps(ket_qua, ensure_ascii=False, indent=2))
    else:
        for k in ket_qua:
            print(f"\n== {k['source_id']} ==\n{json.dumps(k, ensure_ascii=False, indent=2)}")
    return 0 if all(k.get("doc") or k.get("api_skipped") for k in ket_qua) else 1


if __name__ == "__main__":
    sys.exit(main())

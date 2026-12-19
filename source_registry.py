# -*- coding: utf-8 -*-
"""
SOURCE REGISTRY: đọc và kiểm tra config/news_sources.yaml.

* Trạng thái nguồn được TÍNH, không khai báo: ACTIVE | DISABLED | NOT_CONFIGURED.
* Trạng thái chạy (last_success_at, last_error) nằm trong file riêng docs/data/_nguon_trang_thai.json,
  để bot ghi trạng thái không đụng vào file cấu hình do người chỉnh.
* Registry KHÔNG tạo dữ liệu: nguồn không ACTIVE thì không được phép trả tin (xem `duoc_phep_thu_thap`).
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional

import yaml

GOC = os.path.dirname(os.path.abspath(__file__))
DUONG_DAN_NGUON = os.path.join(GOC, "config", "news_sources.yaml")
DUONG_DAN_TRANG_THAI = os.path.join(GOC, "docs", "data", "_nguon_trang_thai.json")

TRUONG_BAT_BUOC = ("source_id", "source_name", "country", "market", "language", "source_type", "api_endpoint",
                   "api_key_env", "enabled", "priority", "polling_interval", "rate_limit", "reliability_score",
                   "attribution_url")
THI_TRUONG_HOP_LE = ("UAE", "VN", "INTL")
LOAI_NGUON_HOP_LE = ("api", "rss", "google_news", "media", "website")
ACTIVE, DISABLED, NOT_CONFIGURED = "ACTIVE", "DISABLED", "NOT_CONFIGURED"


@dataclass
class Source:
    source_id: str
    source_name: str
    country: str
    market: str
    language: str
    source_type: str
    api_endpoint: str
    api_key_env: str
    enabled: bool
    priority: int
    polling_interval: str
    rate_limit: str
    reliability_score: Optional[float]
    attribution_url: str
    queries: List[str] = field(default_factory=list)
    params: Dict[str, Any] = field(default_factory=dict)
    note: str = ""

    def trang_thai(self, env: Optional[Mapping[str, str]] = None) -> str:
        """ACTIVE / DISABLED / NOT_CONFIGURED, tính từ cấu hình và biến môi trường."""
        env = os.environ if env is None else env
        if not self.enabled:
            return DISABLED
        co_dau_vao = bool(self.api_endpoint) or bool(self.queries)
        co_khoa = (not self.api_key_env) or bool(env.get(self.api_key_env))
        return ACTIVE if (co_dau_vao and co_khoa) else NOT_CONFIGURED


def kiem_tra(du_lieu: Dict[str, Any]) -> List[str]:
    """Danh sách lỗi cấu hình; rỗng = hợp lệ."""
    loi: List[str] = []
    da_thay = set()
    for i, s in enumerate(du_lieu.get("sources") or []):
        ten = s.get("source_id") or f"#{i}"
        for k in TRUONG_BAT_BUOC:
            if k not in s:
                loi.append(f"{ten}: thiếu trường {k}")
        if s.get("source_id") in da_thay:
            loi.append(f"{ten}: source_id trùng")
        da_thay.add(s.get("source_id"))
        if s.get("market") not in THI_TRUONG_HOP_LE:
            loi.append(f"{ten}: market {s.get('market')!r} không hợp lệ")
        if s.get("source_type") not in LOAI_NGUON_HOP_LE:
            loi.append(f"{ten}: source_type {s.get('source_type')!r} không hợp lệ")
        if s.get("enabled") and s.get("market") == "UAE" and not (s.get("api_endpoint") or s.get("queries")):
            loi.append(f"{ten}: nguồn UAE bật nhưng chưa có endpoint/truy vấn (phải để enabled: false)")
        rs = s.get("reliability_score")
        if rs is not None and not (0 <= rs <= 100):
            loi.append(f"{ten}: reliability_score ngoài khoảng 0-100")
        if "api_key" in s or "api_key_value" in s:
            loi.append(f"{ten}: không được ghi khóa API vào file cấu hình; dùng api_key_env")
    return loi


def tai_nguon(duong_dan: Optional[str] = None) -> List[Source]:
    with open(duong_dan or DUONG_DAN_NGUON, encoding="utf-8") as f:
        du_lieu = yaml.safe_load(f) or {}
    loi = kiem_tra(du_lieu)
    if loi:
        raise ValueError("news_sources.yaml không hợp lệ:\n  " + "\n  ".join(loi))
    cac_truong = {f for f in Source.__dataclass_fields__}
    return [Source(**{k: v for k, v in s.items() if k in cac_truong}) for s in du_lieu["sources"]]


def duoc_phep_thu_thap(nguon: Source, env: Optional[Mapping[str, str]] = None) -> bool:
    """Chỉ nguồn ACTIVE mới được thu thập. NOT_CONFIGURED/DISABLED không bao giờ trả tin."""
    return nguon.trang_thai(env) == ACTIVE


def tom_tat(nguon: List[Source], env: Optional[Mapping[str, str]] = None) -> Dict[str, Dict[str, int]]:
    """Đếm theo thị trường và trạng thái, dùng cho thanh số liệu và báo cáo độ phủ."""
    kq: Dict[str, Dict[str, int]] = {}
    for s in nguon:
        kq.setdefault(s.market, {ACTIVE: 0, DISABLED: 0, NOT_CONFIGURED: 0})[s.trang_thai(env)] += 1
    return kq


# ---- Trạng thái chạy (tách khỏi cấu hình) ----
def doc_trang_thai(duong_dan: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
    duong_dan = duong_dan or DUONG_DAN_TRANG_THAI
    try:
        with open(duong_dan, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def ghi_ket_qua(source_id: str, thanh_cong: bool, loi: str = "", duong_dan: Optional[str] = None) -> None:
    """Ghi last_success_at hoặc last_error của một nguồn (UTC, có múi giờ)."""
    duong_dan = duong_dan or DUONG_DAN_TRANG_THAI
    tt = doc_trang_thai(duong_dan)
    m = tt.setdefault(source_id, {"last_success_at": None, "last_error": None})
    bay_gio = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if thanh_cong:
        m["last_success_at"], m["last_error"] = bay_gio, None
    else:
        m["last_error"] = {"at": bay_gio, "message": str(loi)[:300]}
    os.makedirs(os.path.dirname(duong_dan), exist_ok=True)
    tam = duong_dan + ".tmp"
    with open(tam, "w", encoding="utf-8") as f:
        json.dump(tt, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tam, duong_dan)

# -*- coding: utf-8 -*-
"""Kiểm thử Source Registry (source_registry.py + config/news_sources.yaml). Không gọi mạng."""
import os
import re
import sys

import pytest
import yaml

GOC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, GOC)

import source_registry as sr  # noqa: E402


def _s(**kw):
    base = dict(source_id="x", source_name="X", country="UAE", market="UAE", language="en", source_type="api",
                api_endpoint="https://api.example.test/v1", api_key_env="X_KEY", enabled=True, priority=1,
                polling_interval="2/day", rate_limit="", reliability_score=None, attribution_url="")
    base.update(kw)
    return sr.Source(**base)


def test_cau_hinh_that_hop_le():
    nguon = sr.tai_nguon()
    assert len({n.source_id for n in nguon}) == len(nguon)


def test_nguon_uae_chi_bat_khi_co_endpoint_do_nguoi_dung_cung_cap_va_khong_tu_che():
    uae = [n for n in sr.tai_nguon() if n.market == "UAE"]
    assert len(uae) >= 10
    # Chỉ các nguồn người dùng cung cấp endpoint (19/12 và 21/12/2026) được bật; mọi nguồn UAE khác phải tắt và để trống endpoint
    DUOC_BAT = {"uae_gulf_news", "uae_khaleej_times", "uae_wam_latest", "uae_wam_emirates",
                "uae_emirates247_trending", "uae_emirates247_featured"}
    for n in uae:
        if n.source_id in DUOC_BAT:
            assert n.enabled and n.trang_thai({}) == sr.ACTIVE and n.api_endpoint.startswith("https://")
            assert n.params["verified"] is False
        else:
            assert n.enabled is False, n.source_id
            assert n.trang_thai({}) == sr.DISABLED
            assert not n.api_endpoint, f"{n.source_id}: endpoint UAE chưa được xác minh, phải để trống"
    gn = next(n for n in uae if n.source_id == "uae_google_news")
    assert gn.params["verified"] is False and len(gn.queries) == 16


def test_nguon_chua_cau_hinh_khong_duoc_thu_thap():
    assert _s().trang_thai({}) == sr.NOT_CONFIGURED                   # thiếu khóa API
    assert not sr.duoc_phep_thu_thap(_s(), env={})
    assert _s().trang_thai({"X_KEY": "k"}) == sr.ACTIVE and sr.duoc_phep_thu_thap(_s(), env={"X_KEY": "k"})
    assert _s(enabled=False).trang_thai({"X_KEY": "k"}) == sr.DISABLED
    assert _s(api_endpoint="").trang_thai({"X_KEY": "k"}) == sr.NOT_CONFIGURED


def test_kiem_tra_bat_loi_cau_hinh():
    cu = {"sources": [dict(source_id="a", source_name="A", country="UAE", market="UAE", language="en", source_type="api",
                           api_endpoint="", api_key_env="", enabled=True, priority=1, polling_interval="", rate_limit="",
                           reliability_score=150, attribution_url="", api_key="SECRET")]}
    loi = " | ".join(sr.kiem_tra(cu))
    assert "chưa có endpoint" in loi and "0-100" in loi and "không được ghi khóa API" in loi


def test_khong_co_khoa_api_trong_file_cau_hinh():
    for ten in ("news_sources.yaml", "editorial_filter.yaml"):
        van_ban = open(os.path.join(GOC, "config", ten), encoding="utf-8").read()
        assert not re.search(r"(?i)(api[_-]?key|token|secret|password)\s*:\s*['\"]?[A-Za-z0-9_\-]{16,}", van_ban), ten


def test_trang_thai_chay_tach_khoi_cau_hinh(tmp_path):
    p = str(tmp_path / "tt.json")
    sr.ghi_ket_qua("vn_cafef", False, "timeout", p)
    assert sr.doc_trang_thai(p)["vn_cafef"]["last_error"]["message"] == "timeout"
    sr.ghi_ket_qua("vn_cafef", True, duong_dan=p)
    tt = sr.doc_trang_thai(p)["vn_cafef"]
    assert tt["last_error"] is None and tt["last_success_at"].endswith("+00:00")
    cau_hinh = yaml.safe_load(open(os.path.join(GOC, "config", "news_sources.yaml"), encoding="utf-8"))
    assert all("last_success_at" not in n and "last_error" not in n for n in cau_hinh["sources"])


def test_thieu_file_trang_thai_tra_ve_rong(tmp_path):
    assert sr.doc_trang_thai(str(tmp_path / "khong_co.json")) == {}

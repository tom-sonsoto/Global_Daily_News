# -*- coding: utf-8 -*-
"""Kiểm thử migration schema cộng thêm (schema_migration.py). Không đụng docs/ thật khi ghi."""
import copy
import glob
import json
import os
import shutil
import sys

import pytest

GOC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, GOC)

import schema_migration as sm  # noqa: E402


def _ngay():
    return {"date": "2026-12-18", "generated_at": "18:06 ngày 18/12/2026", "editions": {"chieu": {"generated_at": "18:06"}},
            "tz_mediastack": "vn", "sections": [
                {"id": "trong-nuoc", "group": "Trong nước", "title": "T", "items": [
                    {"time": "18/12/2026 08:42", "category": "Kinh tế Vĩ mô", "title": "A", "source": "S", "summary": "x",
                     "link": "https://news.google.com/rss/articles/CBMi?oc=5", "ed": "chieu", "title_en": "A", "summary_en": "x"},
                    {"time": "", "category": "c", "title": "B", "source": "S", "summary": "", "link": "https://b.vn/p/?utm_source=f&id=3#top",
                     "ed": "sang", "tt_loi": 1}]},
                {"id": "quoc-te", "group": "Quốc tế", "title": "Q", "items": [
                    {"time": "18/12/2026 10:00", "category": "c", "title": "C", "source": "S", "summary": "y", "link": "https://c.com/x", "ed": "sang"}]}]}


def test_them_truong_dung_gia_tri():
    d = sm.di_cu_ngay(_ngay())
    a, b = d["sections"][0]["items"]
    c = d["sections"][1]["items"][0]
    assert a["market"] == "VN" and c["market"] == "INTL"
    assert a["published_at"] == "2026-12-18T08:42:00+07:00"
    assert b["published_at"] == ""                                  # không đoán khi không có giờ
    assert a["canonical_url"] == ""                                 # link Google News: chưa giải được -> để trống
    assert b["canonical_url"] == "https://b.vn/p?id=3"              # bỏ utm_*, bỏ fragment, bỏ '/' cuối
    assert a["translation_status"] == "done" and b["translation_status"] == "failed_source" and c["translation_status"] == "pending"
    assert d["schema_version"] == sm.PHIEN_BAN_SCHEMA


def test_khong_suy_ra_UAE_tu_du_lieu_cu():
    d = sm.di_cu_ngay(_ngay())
    assert all(it["market"] in ("VN", "INTL") for m in d["sections"] for it in m["items"])


def test_bao_toan_truong_cu_va_idempotent():
    goc = _ngay()
    d = sm.di_cu_ngay(copy.deepcopy(goc))
    assert sm.kiem_tra_bao_toan(goc, d) == []
    d2 = sm.di_cu_ngay(copy.deepcopy(d))
    assert d2 == d


def test_id_on_dinh_va_khac_nhau():
    d = sm.di_cu_ngay(_ngay())
    ids = [it["id"] for m in d["sections"] for it in m["items"]]
    assert len(set(ids)) == 3 and all(len(i) == 16 for i in ids)
    assert ids == [it["id"] for m in sm.di_cu_ngay(_ngay())["sections"] for it in m["items"]]


def test_phat_hien_mat_tin_hoac_doi_truong_cu():
    goc = _ngay()
    hong = copy.deepcopy(goc); hong["sections"][0]["items"].pop()
    assert sm.kiem_tra_bao_toan(goc, hong)
    hong2 = sm.di_cu_ngay(copy.deepcopy(goc)); hong2["sections"][0]["items"][0]["title"] = "khác"
    assert sm.kiem_tra_bao_toan(goc, hong2)


def test_khong_ghi_de_truong_moi_da_co():
    it = {"time": "18/12/2026 08:42", "link": "https://a.com/x", "title": "T", "id": "abc", "market": "UAE"}
    sm.them_truong(it, "Trong nước")
    assert it["id"] == "abc" and it["market"] == "UAE"


def test_migration_tren_kho_that_khong_mat_tin(tmp_path):
    """Chạy trên bản sao toàn bộ docs/data thật: đạt bất biến và idempotent."""
    nguon = os.path.join(GOC, "docs", "data")
    files = glob.glob(os.path.join(nguon, "20*.json"))
    if not files:
        pytest.skip("chưa có dữ liệu thật")
    for f in files:
        shutil.copy(f, tmp_path)
    n_file, n_tin, loi, phu = sm.chay(str(tmp_path), ghi=True)
    assert loi == [] and n_file == len(files) and phu["id"] == n_tin
    n_file2, n_tin2, loi2, _ = sm.chay(str(tmp_path), ghi=True)      # chạy lần hai trên dữ liệu đã migrate
    assert loi2 == [] and n_tin2 == n_tin

# -*- coding: utf-8 -*-
"""Kiểm thử công cụ soát chất lượng kho bản tin (tools/soat_du_lieu.py)."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import soat_du_lieu as soat  # noqa: E402


def _ghi(tmp_path, ngay, muc, ten="2026-12-08.json"):
    os.makedirs(tmp_path, exist_ok=True)
    duong_dan = tmp_path / ten
    duong_dan.write_text(json.dumps({"date": ngay, "sections": muc}, ensure_ascii=False), encoding="utf-8")
    return str(duong_dan)


def _tin(**kw):
    goc = {
        "time": "2026-12-08T08:00:00", "category": "macro", "title": "Tin tiếng Việt",
        "source": "CafeF", "summary": "Tóm tắt tiếng Việt đầy đủ.", "link": "https://x/1",
        "ed": "sang", "title_en": "English title", "summary_en": "Full English summary.",
    }
    goc.update(kw)
    return goc


def _ma(phat_hien):
    return [p["ma"] for p in phat_hien]


def test_kho_sach_khong_bao_loi(tmp_path):
    p = _ghi(tmp_path, "2026-12-08", [{"id": "trong-nuoc", "items": [_tin()]}])
    assert soat.soat_ngay(p) == []


@pytest.mark.parametrize("khoa,ma_loi", [
    ("title", "thieu_tieu_de"),
    ("summary", "thieu_tom_tat"),
    ("title_en", "thieu_title_en"),
    ("summary_en", "thieu_summary_en"),
])
def test_thieu_ban_dich_la_loi(tmp_path, khoa, ma_loi):
    p = _ghi(tmp_path, "2026-12-08", [{"id": "trong-nuoc", "items": [_tin(**{khoa: ""})]}])
    phat_hien = soat.soat_ngay(p)
    assert phat_hien and all(x["muc"] == soat.LOI for x in phat_hien)
    assert ma_loi in _ma(phat_hien), "không bắt được thiếu " + khoa


def test_cau_loi_api_bi_bat(tmp_path):
    p = _ghi(tmp_path, "2026-12-08", [{"id": "trong-nuoc",
                                        "items": [_tin(summary="Lỗi xử lý API.")]}])
    assert "loi_api" in _ma(soat.soat_ngay(p))


def test_ban_anh_con_tieng_viet_bi_bat(tmp_path):
    """Sự cố PR #19: bản tiếng Anh hiển thị nguyên văn tóm tắt tiếng Việt."""
    p = _ghi(tmp_path, "2026-12-08", [{"id": "trong-nuoc", "items": [
        _tin(summary_en="Ngân hàng Nhà nước vừa công bố điều chỉnh lãi suất điều hành.")]}])
    assert "chua_dich" in _ma(soat.soat_ngay(p))


def test_ten_rieng_tieng_viet_van_chap_nhan(tmp_path):
    """Tên riêng/địa danh có dấu trong câu tiếng Anh là hợp lệ (dưới ngưỡng)."""
    p = _ghi(tmp_path, "2026-12-08", [{"id": "quoc-te", "items": [
        _tin(source="Mediastack", title="Flávio Bolsonaro nears the presidency",
             summary="Flávio Bolsonaro is closing in on the Brazilian presidency, reports say.",
             title_en="Flávio Bolsonaro nears the presidency",
             summary_en="Flávio Bolsonaro is closing in on the Brazilian presidency, reports say.")]}])
    assert soat.soat_ngay(p) == []


def test_ngay_khong_co_tin_la_loi(tmp_path):
    p = _ghi(tmp_path, "2026-12-08", [{"id": "trong-nuoc", "items": []}])
    assert "ngay_rong" in _ma(soat.soat_ngay(p))


def test_trung_tieu_de_chi_la_canh_bao(tmp_path):
    p = _ghi(tmp_path, "2026-12-08", [{"id": "trong-nuoc", "items": [
        _tin(ed="sang"), _tin(ed="chieu", link="https://x/2")]}])
    phat_hien = soat.soat_ngay(p)
    assert _ma(phat_hien) == ["trung_tieu_de"]
    assert phat_hien[0]["muc"] == soat.CANH_BAO


def test_index_lech_voi_file_ngay(tmp_path):
    _ghi(tmp_path, "2026-12-08", [{"id": "trong-nuoc", "items": [_tin()]}])
    (tmp_path / "index.json").write_text(json.dumps({"days": [{"date": "2026-12-07"}]}), encoding="utf-8")
    ma = _ma(soat.soat_index(str(tmp_path)))
    assert set(ma) == {"index_thua", "index_thieu"}


def test_ma_thoat_1_khi_co_loi(tmp_path, capsys):
    _ghi(tmp_path, "2026-12-08", [{"id": "trong-nuoc", "items": [_tin(summary="")]}])
    assert soat.main(["--thu-muc", str(tmp_path), "--nghiem-khac"]) == 1
    out = capsys.readouterr().out
    assert "Soát kho" in out
    # chế độ nghiêm khắc phải nói RÕ tin nào bị lỗi (không chỉ báo số lượng), nhưng không in cảnh báo
    assert "✗ [thieu_tom_tat] 2026-12-08" in out
    assert "! [" not in out


def test_dem_dau_tieng_viet():
    assert soat.dem_dau_tieng_viet("Full English summary.") == 0
    assert soat.dem_dau_tieng_viet("") == 0
    assert soat.dem_dau_tieng_viet("Ngân hàng Nhà nước Việt Nam") >= 6
    # tên riêng có dấu trong câu tiếng Anh: ít dấu, không bị coi là chưa dịch
    assert soat.dem_dau_tieng_viet("CEO Nguyễn Hồng Phúc said the group grew.") < 6

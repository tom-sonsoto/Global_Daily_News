# -*- coding: utf-8 -*-
"""
Kiểm thử bộ lọc tín hiệu cho nhà đầu tư (signal_filter.py + config/editorial_filter.yaml).
Không gọi mạng, không gọi AI. Mọi thao tác ghi diễn ra trong tmp_path.
"""
import json
import os
import sys

import pandas as pd
import pytest

GOC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, GOC)

import archive  # noqa: E402
import signal_filter as sf  # noqa: E402


@pytest.fixture(scope="module")
def cfg():
    return sf.tai_cau_hinh(dung_cache=False)


def _tin(title, summary="", category="Tin Thời sự", **kw):
    return {"title": title, "summary": summary, "category": category, "link": "https://vidu.vn/" + str(abs(hash(title))), **kw}


# ---------- Cấu hình ----------
def test_che_do_mac_dinh_la_shadow(cfg):
    assert cfg["mode"] == "shadow"          # không loại tin nào cho tới khi người vận hành đổi sang enforce


def test_che_do_sai_bi_tu_choi(tmp_path):
    p = tmp_path / "x.yaml"
    p.write_text("mode: chaos\n", encoding="utf-8")
    with pytest.raises(ValueError):
        sf.tai_cau_hinh(str(p), dung_cache=False)


# ---------- Hành vi phân loại (các ca có thật trong kho, xem tài liệu audit A2-A6) ----------
@pytest.mark.parametrize("tieu_de,ly_do", [
    ("Dự báo thời tiết hôm nay 14.12: Bắc Bộ mưa do không khí lạnh", "thoi_tiet_thien_tai"),
    ("Former DHS secretary Kristi L. Noem’s divorce is finalized", "giai_tri"),
    ("Tornado injures at least 25 in Arkansas as dangerous storm system pushes across South", "thoi_tiet_thien_tai"),
    ("Mục lục Nghiên cứu Kinh tế - Tài chính Online số 1203, tháng 12/2026", "khong_phai_tin"),
    ("Làm thế nào để nhận kim cương từ PNJ mà không mất tiền?", "khong_phai_tin"),
])
def test_tin_khong_phai_dau_tu_bi_de_xuat_loai(cfg, tieu_de, ly_do):
    r = sf.phan_loai(_tin(tieu_de), cfg)
    assert r["decision"] == "drop" and r["reason"] == ly_do


@pytest.mark.parametrize("tieu_de", [
    "Ngân hàng Nhà nước giữ nguyên lãi suất điều hành",
    "ADNOC acquires stake in chemicals group in $1 billion deal",
    "Fed signals rate cut as inflation cools",
    "23 hợp đồng tổng giá trị hơn 1 tỉ USD được ký tại Triển lãm Quốc phòng 2026",   # từ khóa 'triển lãm quốc phòng' nhưng là hợp đồng 1 tỉ USD
])
def test_tin_tai_chinh_khong_bi_loai(cfg, tieu_de):
    assert sf.phan_loai(_tin(tieu_de), cfg)["decision"] != "drop"


def test_tin_hieu_loi_thang_cap_loai(cfg):
    """Doanh nghiệp niêm yết + từ khóa loại -> 'review', không bao giờ bị loại âm thầm."""
    r = sf.phan_loai(_tin("Chủ tịch công ty niêm yết hầu tòa vụ thao túng cổ phiếu"), cfg)
    assert r["decision"] == "review" and r["reason"] == "xung_dot_tin_hieu"


def test_tu_khoa_tieng_viet_khop_co_dau(cfg):
    """'chưa' (chưa có) không được nhầm với 'chùa' (nhóm đời sống)."""
    r = sf.phan_loai(_tin("Chưa có quyết định về lãi suất cho vay mới"), cfg)
    assert r["decision"] == "keep"
    assert sf.phan_loai(_tin("Chưa rõ ngày áp dụng quy định mới"), cfg)["reason"] != "doi_song"


def test_khop_theo_ranh_gioi_tu(cfg):
    """'bank' không khớp trong 'Bankroll'; 'oil' không khớp trong 'Boilerplate'."""
    r = sf.phan_loai(_tin("Bankroll and Boilerplate: a style guide"), cfg)
    assert not r["core"]


def test_boi_canh_dia_chinh_tri_la_lan_B(cfg):
    r = sf.phan_loai(_tin("Iranian oil trickles through U.S. blockade of Hormuz"), cfg)
    assert r["lane"] == "B" and r["decision"] == "keep"          # có từ khóa dầu -> có kênh tác động
    r2 = sf.phan_loai(_tin("US F-16 pilot in good condition after fighter downed near Iran"), cfg)
    assert r2["lane"] == "B" and r2["decision"] == "review"      # thiếu kênh tác động -> chờ tầng AI, không loại


def test_tin_chua_chac_khong_bi_loai(cfg):
    r = sf.phan_loai(_tin("Tổng thống Trump nói Tổng thống Putin dự trực tuyến Hội nghị G20"), cfg)
    assert r["decision"] == "review"


def test_keep_relevant_chi_giu_tin_hieu_va_boi_canh_dia_chinh_tri(cfg):
    tin_hieu = sf.phan_loai(_tin("UAE central bank cuts interest rates"), cfg)
    dia_chinh_tri = sf.phan_loai(_tin("US F-16 pilot in good condition after fighter downed near Iran"), cfg)
    review_chung = sf.phan_loai(_tin("Tổng thống Trump nói Tổng thống Putin dự trực tuyến Hội nghị G20"), cfg)
    xung_dot = sf.phan_loai(_tin("Six suspected gang members arrested over bank card fraud"), cfg)
    assert sf.giu_theo_chinh_sach("keep_relevant", tin_hieu)
    assert sf.giu_theo_chinh_sach("keep_relevant", dia_chinh_tri)
    assert not sf.giu_theo_chinh_sach("keep_relevant", review_chung)
    assert not sf.giu_theo_chinh_sach("keep_relevant", xung_dot)
    # Chính sách cũ vẫn giữ nguyên để không làm đổi caller bên ngoài.
    assert sf.giu_theo_chinh_sach("keep_and_review", review_chung)


def test_ghi_co_thuc_the_uae(cfg):
    assert sf.phan_loai(_tin("Dubai property prices rise", category="Bất động sản"), cfg)["uae"] is True
    assert sf.phan_loai(_tin("Hà Nội mở thêm tuyến buýt"), cfg)["uae"] is False


# ---------- Điểm ưu tiên (phát hiện A6) ----------
def test_nhan_feed_khong_con_cong_diem(cfg):
    muc_luc = _tin("Mục lục Nghiên cứu Kinh tế - Tài chính Online số 1203", "Tài liệu cung cấp mục lục chi tiết.", category="Kinh tế Vĩ mô")
    tin_that = _tin("Ngân hàng Nhà nước giữ nguyên lãi suất điều hành", "NHNN quyết định giữ lãi suất.", category="Kinh tế Vĩ mô")
    assert sf.diem_noi_dung(tin_that, cfg) > sf.diem_noi_dung(muc_luc, cfg)
    assert sf.diem_noi_dung(muc_luc, cfg) < 0


# ---------- Chế độ chạy ----------
def _moi():
    return {"trong-nuoc": [_tin("Dự báo thời tiết hôm nay: rét đậm"), _tin("Lãi suất huy động tăng nhẹ", category="Kinh tế Vĩ mô")]}


def test_shadow_gan_nhan_nhung_khong_loai(tmp_path):
    moi, tk = sf.ap_dung(_moi(), "2026-12-18", cau_hinh=sf.tai_cau_hinh(dung_cache=False), thu_muc_loai=str(tmp_path))
    assert len(moi["trong-nuoc"]) == 2 and tk["da_loai"] == 0
    assert moi["trong-nuoc"][0]["loc"] == "drop"              # chỉ đề xuất
    assert moi["trong-nuoc"][1]["loc"] == "keep"
    assert not list(tmp_path.iterdir())                       # chưa ghi sổ loại


def test_enforce_loai_tin_va_ghi_so(tmp_path):
    cfg = dict(sf.tai_cau_hinh(dung_cache=False)); cfg["mode"] = "enforce"
    moi, tk = sf.ap_dung(_moi(), "2026-12-18", cau_hinh=cfg, thu_muc_loai=str(tmp_path))
    assert [x["title"] for x in moi["trong-nuoc"]] == ["Lãi suất huy động tăng nhẹ"]
    so = json.loads((tmp_path / "2026-12-18.json").read_text(encoding="utf-8"))
    assert so["items"][0]["ly_do"] == "thoi_tiet_thien_tai" and so["items"][0]["title"].startswith("Dự báo thời tiết")
    # chạy lại cùng dữ liệu: sổ không nhân đôi
    sf.ap_dung(_moi(), "2026-12-18", cau_hinh=cfg, thu_muc_loai=str(tmp_path))
    assert len(json.loads((tmp_path / "2026-12-18.json").read_text(encoding="utf-8"))["items"]) == 1


def test_enforce_khong_bao_gio_loai_tin_review(tmp_path):
    cfg = dict(sf.tai_cau_hinh(dung_cache=False)); cfg["mode"] = "enforce"
    moi, _ = sf.ap_dung({"quoc-te": [_tin("Tổng thống Trump nói Tổng thống Putin dự G20")]}, "2026-12-18", cau_hinh=cfg, thu_muc_loai=str(tmp_path))
    assert len(moi["quoc-te"]) == 1


def test_che_do_off_khong_dung_vao_tin():
    cfg = dict(sf.tai_cau_hinh(dung_cache=False)); cfg["mode"] = "off"
    dau_vao = _moi()
    moi, tk = sf.ap_dung(dau_vao, "2026-12-18", cau_hinh=cfg)
    assert moi is dau_vao and "loc" not in moi["trong-nuoc"][0] and tk["tong"] == 0


def test_loi_bo_loc_khong_lam_hong_ban_tin(monkeypatch):
    def hong(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(sf, "phan_loai", hong)
    dau_vao = _moi()
    moi, tk = sf.ap_dung(dau_vao, "2026-12-18", cau_hinh=sf.tai_cau_hinh(dung_cache=False))
    assert moi is dau_vao and tk["tong"] == 0


# ---------- Tích hợp với kho lưu trữ ----------
@pytest.fixture
def kho_tam(tmp_path, monkeypatch):
    docs = tmp_path / "docs"
    (docs / "data").mkdir(parents=True); (docs / "pdf").mkdir(parents=True)
    monkeypatch.setattr(archive, "DOCS_DIR", str(docs))
    monkeypatch.setattr(archive, "DATA_DIR", str(docs / "data"))
    monkeypatch.setattr(archive, "PDF_DIR", str(docs / "pdf"))
    return docs


def test_luu_ban_tin_gan_nhan_va_them_truong_moi_khong_mat_tin(kho_tam):
    df = pd.DataFrame([
        {"Thời gian": "18/12/2026 08:42", "Chuyên mục": "Kinh tế Vĩ mô", "Tiêu đề gốc": "Lãi suất huy động tăng nhẹ - VnExpress",
         "Link": "https://vnexpress.net/a?utm_source=x", "Tóm tắt AI (Đã xác minh)": "Các ngân hàng tăng lãi suất huy động."},
        {"Thời gian": "18/12/2026 09:00", "Chuyên mục": "Tin Thời sự", "Tiêu đề gốc": "Dự báo thời tiết hôm nay - Báo X",
         "Link": "https://baox.vn/t", "Tóm tắt AI (Đã xác minh)": "Rét đậm."},
    ])
    archive.luu_ban_tin(df, None, None, None, None, gio_hien_thi="09:05 ngày 18/12/2026", ngay="2026-12-18", phien="sang")
    d = json.loads((kho_tam / "data" / "2026-12-18.json").read_text(encoding="utf-8"))
    items = d["sections"][0]["items"]
    assert len(items) == 2                                   # shadow: không mất tin
    by = {i["title"]: i for i in items}
    a, b = by["Lãi suất huy động tăng nhẹ"], by["Dự báo thời tiết hôm nay"]
    assert a["loc"] == "keep" and b["loc"] == "drop"
    assert a["market"] == "VN" and a["published_at"] == "2026-12-18T08:42:00+07:00"
    assert a["canonical_url"] == "https://vnexpress.net/a" and len(a["id"]) == 16
    for k in ("time", "category", "title", "source", "summary", "link", "ed"):   # trường cũ còn nguyên
        assert k in a

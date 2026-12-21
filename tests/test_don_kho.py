# -*- coding: utf-8 -*-
"""Kiểm thử công cụ dọn kho (tools/don_kho.py) và việc gộp tin trùng trong archive.py."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import archive  # noqa: E402
from tools import don_kho  # noqa: E402


@pytest.fixture(autouse=True)
def _so_kho_lanh_tam(tmp_path, monkeypatch):
    """Chặn test ghi vào sổ kho lạnh THẬT (docs/data/_pdf_luu_tru.json).

    Trước đây một số test quên monkeypatch FILE_LUU_TRU nên mỗi lần chạy pytest là sổ thật
    bị ghi đè (đổi `cap_nhat`, có thể cả `da_don`) — dữ liệu của trang web bị bẩn mà không ai biết.
    """
    monkeypatch.setattr(don_kho, "FILE_LUU_TRU", str(tmp_path / "_pdf_luu_tru.json"))


def _tin(**kw):
    goc = {
        "time": "2026-12-08T08:00:00", "category": "macro",
        "title": "Ngân hàng Nhà nước giữ nguyên lãi suất điều hành",
        "source": "CafeF", "summary": "Ngân hàng Nhà nước quyết định giữ nguyên các mức lãi suất điều hành.",
        "link": "https://cafef.vn/a-1.html", "ed": "sang",
        "title_en": "SBV keeps policy rates unchanged", "summary_en": "The SBV kept its policy rates unchanged.",
    }
    goc.update(kw)
    return goc


def _ngay(tmp_path, ngay, muc_items, ten=None):
    ten = ten or f"{ngay}.json"
    p = tmp_path / ten
    p.write_text(json.dumps({"date": ngay, "generated_at": "08:00 ngày 08/12/2026",
                             "editions": {"sang": {"generated_at": "08:00"}},
                             "sections": [{"id": k, "group": "Trong nước", "title": k, "items": v}
                                          for k, v in muc_items.items()]}, ensure_ascii=False),
                 encoding="utf-8")
    return p


# --------------------------- so trùng ---------------------------
def test_khoa_tieu_de_bo_dau_va_duoi_nguon():
    a = don_kho.khoa_tieu_de("Ngân hàng Nhà nước giữ nguyên lãi suất điều hành - VnExpress")
    b = don_kho.khoa_tieu_de("ngan hang nha nuoc giu nguyen lai suat dieu hanh")
    assert a == b


def test_link_chuan_bo_query_va_www():
    assert don_kho.link_chuan("https://www.cafef.vn/a-1.html?utm=1") == "cafef.vn/a-1.html"
    assert don_kho.link_chuan("http://cafef.vn/a-1.html/") == "cafef.vn/a-1.html"
    assert don_kho.link_chuan("") == ""


def test_ban_sao_cung_tieu_de_khac_nguon_la_trung():
    a = _tin(source="VnExpress")
    b = _tin(source="VietnamNet", link="https://vietnamnet.vn/b-2.html")
    assert don_kho._la_ban_sao(a, b) is True


def test_hai_tin_cung_tieu_de_nhung_tom_tat_khac_han_thi_giu_ca_hai():
    a = _tin(summary="Ngân hàng Nhà nước quyết định giữ nguyên các mức lãi suất điều hành trong tháng này, "
                     "theo thông báo phát đi chiều nay.")
    b = _tin(summary="Uỷ ban Chứng khoán phạt một công ty chứng khoán vì vi phạm quy định về báo cáo tài chính "
                     "và công bố thông tin định kỳ.")
    assert don_kho._la_ban_sao(a, b) is False


# --------------------------- khử trùng ---------------------------
def test_khu_trung_tin_giu_mot_ban_va_bo_sung_cho_trong(tmp_path):
    _ngay(tmp_path, "2026-12-08", {"trong-nuoc": [
        _tin(ed="sang", summary_en="", title_en=""),
        _tin(ed="chieu", link="https://vietnamnet.vn/b-2.html"),
    ]})
    bo, ngay = don_kho.khu_trung_tin(thu_muc_data=str(tmp_path))
    assert bo == 1 and ngay == ["2026-12-08"]
    goi = json.loads((tmp_path / "2026-12-08.json").read_text(encoding="utf-8"))
    items = goi["sections"][0]["items"]
    assert len(items) == 1, "phải gộp còn 1 tin"
    assert items[0]["ed"] == "sang", "phải giữ bản của phiên sớm hơn"
    assert items[0]["summary_en"], "phải bổ sung bản dịch còn thiếu từ bản sao"


def test_khu_trung_tin_mac_dinh_khong_dung_giua_cac_muc(tmp_path):
    _ngay(tmp_path, "2026-12-08", {
        "cafef": [_tin(source="CafeF")],
        "cafebiz": [_tin(source="CafeBiz", link="https://cafebiz.vn/c-3.html")],
    })
    bo, ngay = don_kho.khu_trung_tin(thu_muc_data=str(tmp_path))
    assert bo == 0 and ngay == [], "mặc định phải giữ nguyên hai mục riêng"


def test_khu_trung_tin_ca_muc_khi_duoc_bat(tmp_path):
    _ngay(tmp_path, "2026-12-08", {
        "cafef": [_tin(source="CafeF")],
        "cafebiz": [_tin(source="CafeBiz", link="https://cafebiz.vn/c-3.html")],
    })
    bo, _ = don_kho.khu_trung_tin(thu_muc_data=str(tmp_path), ca_muc=True)
    assert bo == 1
    goi = json.loads((tmp_path / "2026-12-08.json").read_text(encoding="utf-8"))
    assert [len(m["items"]) for m in goi["sections"]] == [1, 0]


def test_xem_truoc_khong_ghi_gi(tmp_path):
    p = _ngay(tmp_path, "2026-12-08", {"trong-nuoc": [_tin(), _tin(summary_en="")]})
    truoc = p.read_text(encoding="utf-8")
    don_kho.khu_trung_tin(xem_truoc=True, thu_muc_data=str(tmp_path))
    assert p.read_text(encoding="utf-8") == truoc, "chế độ xem trước không được sửa file"


# --------------------------- dọn PDF ---------------------------
def _pdf_gia(tmp_path, ngay, ed="sang", lang="vi"):
    d = tmp_path / "pdf"
    d.mkdir(exist_ok=True)
    duoi = {"vi": "", "en": "-en", "bilingual": "-bi"}[lang]
    p = d / f"{ngay}-{ed}{duoi}.pdf"
    p.write_bytes(b"%PDF-1.4\n% gia lap\n")
    return p


def test_don_pdf_giu_n_ngay_gan_nhat(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    for ngay in ["2026-10-01", "2026-10-02", "2026-12-07", "2026-12-08"]:
        _ngay(data, ngay, {"trong-nuoc": [_tin()]})
    cu = _pdf_gia(tmp_path, "2026-10-01")
    moi = _pdf_gia(tmp_path, "2026-12-08")
    da_xoa, da_giu = don_kho.don_pdf(giu_ngay=2, thu_muc_data=str(data),
                                    thu_muc_pdf=str(tmp_path / "pdf"))
    assert da_xoa == ["2026-10-01-sang.pdf"]
    assert not cu.exists() and moi.exists()
    assert "2026-12-08-sang.pdf" in da_giu


def test_don_pdf_ghi_so_file_da_don(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    for ngay in ["2026-10-01", "2026-12-08"]:
        _ngay(data, ngay, {"trong-nuoc": [_tin()]})
    _pdf_gia(tmp_path, "2026-10-01")
    _pdf_gia(tmp_path, "2026-12-08")
    so = tmp_path / "data" / "_pdf_luu_tru.json"
    monkeypatch.setattr(don_kho, "FILE_LUU_TRU", str(so))
    don_kho.don_pdf(giu_ngay=1, thu_muc_data=str(data), thu_muc_pdf=str(tmp_path / "pdf"))
    du_lieu = json.loads(so.read_text(encoding="utf-8"))
    assert du_lieu["da_don"] == ["2026-10-01-sang.pdf"]
    assert du_lieu["so_file_da_don"] == 1


def test_don_pdf_khong_dung_file_la(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    _ngay(data, "2026-12-08", {"trong-nuoc": [_tin()]})
    pdf = tmp_path / "pdf"
    pdf.mkdir()
    la = pdf / "ghi-chu.pdf"
    la.write_bytes(b"%PDF-1.4\n")
    da_xoa, da_giu = don_kho.don_pdf(giu_ngay=1, thu_muc_data=str(data), thu_muc_pdf=str(pdf))
    assert da_xoa == [] and da_giu == ["ghi-chu.pdf"] and la.exists()


def test_don_pdf_xem_truoc_khong_xoa(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    for ngay in ["2026-10-01", "2026-12-08"]:
        _ngay(data, ngay, {"trong-nuoc": [_tin()]})
    cu = _pdf_gia(tmp_path, "2026-10-01")
    da_xoa, _ = don_kho.don_pdf(giu_ngay=1, thu_muc_data=str(data),
                                thu_muc_pdf=str(tmp_path / "pdf"), xem_truoc=True)
    assert da_xoa == ["2026-10-01-sang.pdf"] and cu.exists()


# --------------------------- gộp ngay trong pipeline ---------------------------
def test_gop_ban_tin_gop_luon_tin_trung_trong_cung_muc():
    cu = {"date": "2026-12-08", "generated_at": "08:00", "editions": {"sang": {"generated_at": "08:00"}},
          "sections": []}
    sang = {"trong-nuoc": [_tin(ed="sang")]}
    goi = archive.gop_ban_tin(cu, sang, "sang", "08:00", "2026-12-08")
    chieu = {"trong-nuoc": [_tin(ed="chieu", link="https://vietnamnet.vn/b-2.html")]}
    goi = archive.gop_ban_tin(goi, chieu, "chieu", "17:00", "2026-12-08")
    items = goi["sections"][0]["items"]
    assert len(items) == 1, "tin xuất hiện ở cả hai phiên chỉ được còn một bản"
    assert items[0]["ed"] == "sang"


def test_gop_ban_tin_van_giu_tin_khac_noi_dung():
    goi = {"date": "2026-12-08", "generated_at": "08:00", "editions": {"sang": {"generated_at": "08:00"}},
           "sections": []}
    goi = archive.gop_ban_tin(goi, {"trong-nuoc": [_tin()]}, "sang", "08:00", "2026-12-08")
    goi = archive.gop_ban_tin(goi, {"trong-nuoc": [
        _tin(title="Uỷ ban Chứng khoán phạt công ty chứng khoán vi phạm báo cáo tài chính",
             link="https://cafef.vn/z-9.html")]}, "chieu", "17:00", "2026-12-08")
    assert len(goi["sections"][0]["items"]) == 2


def test_gop_tin_trung_khong_lam_hong_khi_danh_sach_ngan():
    assert archive.gop_tin_trung([]) == []
    mot = [_tin()]
    assert archive.gop_tin_trung(mot) is mot


# --------------------------- tin rác (tiêu đề là mẫu giữ chỗ của nguồn) ---------------------------
@pytest.mark.parametrize("tieu_de", ["META_TITLE_QUOTE", " META_TITLE_QUOTE ", "PAGE_TITLE_2", "A_B"])
def test_la_tin_rac_nhan_ra_mau_giu_cho(tieu_de):
    assert archive.la_tin_rac({"title": tieu_de})


@pytest.mark.parametrize("tieu_de", [
    "VN30", "FPT", "S&P 500 hits record", "META_TITLE_QUOTE is a placeholder", "Meta_title_quote",
    "Ngân hàng Nhà nước giữ nguyên lãi suất", "", None, "_LEADING", "TRAILING_",
])
def test_la_tin_rac_khong_nhan_nham_tin_that(tieu_de):
    assert not archive.la_tin_rac({"title": tieu_de})


def test_gop_ban_tin_khong_dang_tin_rac_va_tu_don_tin_rac_cu():
    rac = _tin(title="META_TITLE_QUOTE", source="Yahoo Finance", link="https://finance.yahoo.com/q")
    cu = {"date": "2026-12-08", "generated_at": "08:00", "editions": {"sang": {"generated_at": "08:00"}},
          "sections": [{"id": "quoc-te", "group": "Quốc tế", "title": "Quốc tế", "items": [dict(rac, ed="sang")]}]}
    goi = archive.gop_ban_tin(cu, {"quoc-te": [rac, _tin(link="https://x.com/ok")]}, "chieu", "17:00", "2026-12-08")
    tieu_de = [it["title"] for m in goi["sections"] for it in m["items"]]
    assert "META_TITLE_QUOTE" not in tieu_de
    assert len(tieu_de) == 1, "tin thật vẫn được giữ"


def test_loai_tin_rac_xoa_dung_tin_rac_va_giu_tin_that(tmp_path):
    p = _ngay(tmp_path, "2026-12-20", {
        "quoc-te": [_tin(title="META_TITLE_QUOTE", source="Yahoo Finance", link="https://y/1"), _tin()],
        "mediastack": [_tin(title="NOTHING_HERE", link="https://y/2")],     # mục chỉ có tin rác -> bỏ mục
    })
    bo, ngay = don_kho.loai_tin_rac(thu_muc_data=str(tmp_path))
    assert bo == 2 and ngay == ["2026-12-20"]
    goi = json.loads(p.read_text(encoding="utf-8"))
    assert [m["id"] for m in goi["sections"]] == ["quoc-te"]
    assert [it["title"] for it in goi["sections"][0]["items"]] == [_tin()["title"]]


def test_loai_tin_rac_xem_truoc_khong_ghi_gi(tmp_path):
    p = _ngay(tmp_path, "2026-12-20", {"quoc-te": [_tin(title="META_TITLE_QUOTE")]})
    truoc = p.read_text(encoding="utf-8")
    bo, _ = don_kho.loai_tin_rac(xem_truoc=True, thu_muc_data=str(tmp_path))
    assert bo == 1 and p.read_text(encoding="utf-8") == truoc


def test_workflow_don_kho_co_buoc_loai_tin_rac():
    yml = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            ".github", "workflows", "don_kho.yml"), encoding="utf-8").read()
    assert "tools.don_kho --loai-tin-rac" in yml

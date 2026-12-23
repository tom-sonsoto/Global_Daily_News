# -*- coding: utf-8 -*-
"""
Kiểm thử kho lưu trữ (archive.py): gộp bản tin, đặt tên PDF theo ngôn ngữ, index.json.
=====================================================================================
Chạy:  pytest -q tests/test_archive.py

Mọi thao tác ghi đều diễn ra trong thư mục tạm (tmp_path) — không đụng docs/ thật.
"""
import json
import os
import sys

import pandas as pd
import pytest

GOC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, GOC)

import archive  # noqa: E402


@pytest.fixture
def kho_tam(tmp_path, monkeypatch):
    """Kho lưu trữ tạm: docs/data + docs/pdf trỏ vào tmp_path."""
    docs = tmp_path / "docs"
    (docs / "data").mkdir(parents=True)
    (docs / "pdf").mkdir(parents=True)
    monkeypatch.setattr(archive, "DOCS_DIR", str(docs))
    monkeypatch.setattr(archive, "DATA_DIR", str(docs / "data"))
    monkeypatch.setattr(archive, "PDF_DIR", str(docs / "pdf"))
    return docs


def _df(*dong):
    return pd.DataFrame(list(dong))


def _tin(tieu_de, tom_tat="Tóm tắt nội dung tin.", link="https://vidu.vn/1", chuyen_muc="Kinh tế Vĩ mô"):
    return {"Thời gian": "07/12/2026 06:00", "Chuyên mục": chuyen_muc,
            "Tiêu đề gốc": tieu_de, "Link": link, "Tóm tắt AI (Đã xác minh)": tom_tat}


# ----------------------------------------------------------------------
# Tên file PDF theo ngôn ngữ
# ----------------------------------------------------------------------
def test_ten_file_pdf_giu_nguyen_ban_viet():
    assert archive._file_pdf("2026-12-07", "sang").endswith("2026-12-07-sang.pdf")


def test_ten_file_pdf_theo_ngon_ngu():
    assert archive._file_pdf("2026-12-07", "chieu", "en").endswith("2026-12-07-chieu-en.pdf")
    assert archive._file_pdf("2026-12-07", "chieu", "bilingual").endswith("2026-12-07-chieu-bi.pdf")


def test_ten_file_pdf_ngon_ngu_sai():
    with pytest.raises(ValueError):
        archive._file_pdf("2026-12-07", "sang", "fr")


def test_duong_dan_tuong_doi():
    assert archive.duong_dan_tuong_doi_pdf("2026-12-07", "sang", "en") == "pdf/2026-12-07-sang-en.pdf"


# ----------------------------------------------------------------------
# Lưu bản tin + gộp
# ----------------------------------------------------------------------
def test_luu_ban_tin_tao_file_va_index(kho_tam):
    duong_dan = archive.luu_ban_tin(_df(_tin("Tin A")), None, None, None, None,
                                    gio_hien_thi="07:31 ngày 07/12/2026",
                                    ngay="2026-12-07", phien="sang")
    assert duong_dan and os.path.exists(duong_dan)
    with open(duong_dan, encoding="utf-8") as f:
        goi = json.load(f)
    assert goi["date"] == "2026-12-07"
    assert goi["editions"]["sang"]["generated_at"] == "07:31 ngày 07/12/2026"
    assert goi["sections"][0]["items"][0]["title"] == "Tin A"
    idx = json.load(open(os.path.join(str(kho_tam), "data", "index.json"), encoding="utf-8"))
    assert idx["days"][0]["date"] == "2026-12-07"


def test_gop_khong_mat_tin_cu(kho_tam):
    archive.luu_ban_tin(_df(_tin("Tin A")), None, None, None, None,
                        gio_hien_thi="07:31 ngày 07/12/2026", ngay="2026-12-07", phien="sang")
    archive.luu_ban_tin(_df(_tin("Tin B", link="https://vidu.vn/2")), None, None, None, None,
                        gio_hien_thi="16:31 ngày 07/12/2026", ngay="2026-12-07", phien="chieu")
    goi = json.load(open(os.path.join(str(kho_tam), "data", "2026-12-07.json"), encoding="utf-8"))
    tieu_de = [it["title"] for m in goi["sections"] for it in m["items"]]
    assert tieu_de == ["Tin B", "Tin A"]          # tin mới trước, tin cũ còn nguyên
    assert set(goi["editions"]) == {"sang", "chieu"}


def test_chay_lai_sang_khong_lui_moc_chieu(kho_tam):
    archive.luu_ban_tin(_df(_tin("Tin A")), None, None, None, None,
                        gio_hien_thi="07:31 ngày 07/12/2026", ngay="2026-12-07", phien="sang")
    archive.luu_ban_tin(_df(_tin("Tin B", link="https://vidu.vn/2")), None, None, None, None,
                        gio_hien_thi="16:31 ngày 07/12/2026", ngay="2026-12-07", phien="chieu")
    archive.luu_ban_tin(_df(_tin("Tin C", link="https://vidu.vn/3")), None, None, None, None,
                        gio_hien_thi="09:31 ngày 07/12/2026", ngay="2026-12-07", phien="sang")
    goi = json.load(open(kho_tam / "data" / "2026-12-07.json", encoding="utf-8"))
    assert goi["generated_at"] == "16:31 ngày 07/12/2026"
    assert goi["editions"]["chieu"]["generated_at"] == "16:31 ngày 07/12/2026"


def test_trung_link_khong_nhan_doi(kho_tam):
    for lan in ("sang", "chieu"):
        archive.luu_ban_tin(_df(_tin("Tin A")), None, None, None, None,
                            gio_hien_thi="07:31 ngày 07/12/2026", ngay="2026-12-07", phien=lan)
    goi = json.load(open(os.path.join(str(kho_tam), "data", "2026-12-07.json"), encoding="utf-8"))
    assert sum(len(m["items"]) for m in goi["sections"]) == 1


def test_lan_chay_rong_khong_doi_kho(kho_tam):
    archive.luu_ban_tin(_df(_tin("Tin A")), None, None, None, None,
                        gio_hien_thi="07:31 ngày 07/12/2026", ngay="2026-12-07", phien="sang")
    truoc = open(os.path.join(str(kho_tam), "data", "2026-12-07.json"), encoding="utf-8").read()
    assert archive.luu_ban_tin(None, None, None, None, None, ngay="2026-12-07") is None
    assert open(os.path.join(str(kho_tam), "data", "2026-12-07.json"), encoding="utf-8").read() == truoc


def test_backfill_idempotent_giu_kho_va_tra_duong_dan(kho_tam):
    duong_dan = archive.luu_ban_tin(
        _df(_tin("Tin A")), None, None, None, None,
        gio_hien_thi="17:00 ngày 07/12/2026", ngay="2026-12-07", phien="chieu",
        cap_nhat_gio=False, backfilled_at="2026-12-21T12:00:00+00:00",
    )
    assert duong_dan
    truoc = open(duong_dan, encoding="utf-8").read()
    lap_lai = archive.luu_ban_tin(
        _df(_tin("Tin A")), None, None, None, None,
        gio_hien_thi="17:00 ngày 07/12/2026", ngay="2026-12-07", phien="chieu",
        cap_nhat_gio=False, backfilled_at="2026-12-21T12:00:00+00:00",
    )
    assert lap_lai == duong_dan
    assert open(duong_dan, encoding="utf-8").read() == truoc


def test_tom_tat_loi_api_khong_len_web(kho_tam):
    archive.luu_ban_tin(_df(_tin("Tin A", tom_tat="Lỗi kết nối và xử lý dữ liệu từ API.")),
                        None, None, None, None, gio_hien_thi="07:31 ngày 07/12/2026",
                        ngay="2026-12-07", phien="sang")
    goi = json.load(open(os.path.join(str(kho_tam), "data", "2026-12-07.json"), encoding="utf-8"))
    tin = goi["sections"][0]["items"][0]
    assert tin["summary"] == ""
    assert tin.get("tt_loi") == 1


# ----------------------------------------------------------------------
# PDF theo ngôn ngữ
# ----------------------------------------------------------------------
def test_luu_pdf_ba_ngon_ngu(kho_tam, tmp_path):
    archive.luu_ban_tin(_df(_tin("Tin A")), None, None, None, None,
                        gio_hien_thi="07:31 ngày 07/12/2026", ngay="2026-12-07", phien="sang")
    nguon = tmp_path / "x.pdf"
    nguon.write_bytes(b"%PDF-1.4 test")
    for lang in ("vi", "en", "bilingual"):
        dich = archive.luu_pdf(str(nguon), "2026-12-07", "sang", lang)
        assert os.path.exists(dich)
    idx = json.load(open(os.path.join(str(kho_tam), "data", "index.json"), encoding="utf-8"))
    ngay = idx["days"][0]
    assert ngay["reports"]["sang"] == {
        "vi": "pdf/2026-12-07-sang.pdf",
        "en": "pdf/2026-12-07-sang-en.pdf",
        "bilingual": "pdf/2026-12-07-sang-bi.pdf",
    }
    # Khóa cũ vẫn còn để trang web bản cũ không hỏng
    assert ngay["pdfs"]["sang"] == "pdf/2026-12-07-sang.pdf"


def test_luu_pdf_thieu_file_nguon(kho_tam):
    assert archive.luu_pdf("/khong/ton/tai.pdf", "2026-12-07", "sang", "en") is None


def test_luu_ban_tin_voi_dict_pdf(kho_tam, tmp_path):
    nguon = tmp_path / "y.pdf"
    nguon.write_bytes(b"%PDF-1.4 test")
    ngay = "2026-12-07"
    archive.luu_ban_tin(_df(_tin("Tin A")), None, None, None, None,
                        gio_hien_thi="07:31 ngày 07/12/2026", ngay=ngay, phien="sang",
                        pdf_theo_ngon_ngu={"vi": str(nguon), "en": str(nguon)})
    assert os.path.exists(os.path.join(str(kho_tam), "pdf", "2026-12-07-sang.pdf"))
    assert os.path.exists(os.path.join(str(kho_tam), "pdf", "2026-12-07-sang-en.pdf"))


def test_ngay_sai_dinh_dang(kho_tam):
    with pytest.raises(ValueError):
        archive.luu_ban_tin(_df(_tin("Tin A")), None, None, None, None, ngay="07-12-2026")


# ----------------------------------------------------------------------
# Phiên
# ----------------------------------------------------------------------
def test_phien_theo_gio(monkeypatch):
    monkeypatch.delenv("PHIEN", raising=False)
    assert archive.phien_hien_tai(pd.Timestamp("2026-12-07 07:00", tz="Asia/Ho_Chi_Minh")) == "sang"
    assert archive.phien_hien_tai(pd.Timestamp("2026-12-07 16:30", tz="Asia/Ho_Chi_Minh")) == "chieu"


def test_phien_tu_gio():
    assert archive.phien_tu_gio("16:35 ngày 14/10/2026") == "chieu"
    assert archive.phien_tu_gio("07:31 ngày 14/10/2026") == "sang"
    assert archive.phien_tu_gio("") == "sang"


# ----------------------------------------------------------------------
# Công cụ xuất bù PDF tiếng Anh / song ngữ cho kho cũ
# ----------------------------------------------------------------------
def test_backfill_suy_phien_cho_ban_ghi_cu_thieu_editions(kho_tam):
    """Bản ghi cũ (chỉ có generated_at) phải được suy phiên giống archive.xay_lai_index()."""
    # kho_tam phải được bật TRƯỚC khi import: backfill_pdfs giữ bản sao DATA_DIR/PDF_DIR.
    import tools.backfill_pdfs as bf

    assert bf._phien_cua_ngay({"generated_at": "14:49 ngày 04/10/2026"}) == ["chieu"]
    assert bf._phien_cua_ngay({"generated_at": "07:31 ngày 04/10/2026"}) == ["sang"]
    assert bf._phien_cua_ngay({"editions": {"sang": {}}}) == ["sang"]


def test_backfill_tao_bo_sung_va_khong_ghi_de(kho_tam, monkeypatch):
    import importlib
    import tools.backfill_pdfs as bf

    # Nạp lại để module đọc đúng DATA_DIR/PDF_DIR của kho tạm (fixture đã bật trước đó).
    bf = importlib.reload(bf)

    # Kho tạm: 1 ngày có PDF tiếng Việt sẵn, 1 ngày chưa có gì
    archive.luu_ban_tin(_df(_tin("Tin A")), None, None, None, None,
                        gio_hien_thi="07:31 ngày 07/12/2026", ngay="2026-12-07", phien="sang")
    archive.luu_ban_tin(_df(_tin("Tin B", link="https://vidu.vn/9")), None, None, None, None,
                        gio_hien_thi="07:31 ngày 06/12/2026", ngay="2026-12-06", phien="sang")
    nguon = os.path.join(str(kho_tam), "x.pdf")
    open(nguon, "wb").write(b"%PDF-1.4 cu")
    archive.luu_pdf(nguon, "2026-12-06", "sang", "en")          # đã có bản tiếng Anh
    truoc = os.path.getsize(os.path.join(str(kho_tam), "pdf", "2026-12-06-sang-en.pdf"))

    thong_ke = bf.xuat_bu(ngon_ngu=("en", "bilingual"))
    # 2026-12-06: bỏ qua bản en đã có, tạo bản bi; 2026-12-07: tạo cả en và bi
    assert thong_ke["da_tao"] == 3
    assert thong_ke["bo_qua"] == 1
    # Không ghi đè file đã tồn tại
    assert os.path.getsize(os.path.join(str(kho_tam), "pdf", "2026-12-06-sang-en.pdf")) == truoc
    for ten in ("2026-12-07-sang-en.pdf", "2026-12-07-sang-bi.pdf", "2026-12-06-sang-bi.pdf"):
        assert os.path.exists(os.path.join(str(kho_tam), "pdf", ten))
    idx = json.load(open(os.path.join(str(kho_tam), "data", "index.json"), encoding="utf-8"))
    ngay = {d["date"]: d for d in idx["days"]}
    assert set(ngay["2026-12-07"]["reports"]["sang"]) == {"en", "bilingual"}

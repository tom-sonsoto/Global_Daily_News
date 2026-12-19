# -*- coding: utf-8 -*-
"""Kiểm thử kho lạnh PDF (tools/kho_lanh.py) và khôi phục PDF từ lịch sử Git."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import don_kho, kho_lanh, khoi_phuc_pdf  # noqa: E402


def _pdf(thu_muc, ten, kb=4):
    thu_muc.mkdir(parents=True, exist_ok=True)
    p = thu_muc / ten
    p.write_bytes(b"%PDF-1.4\n" + b"0" * (kb * 1024))
    return p


def _so(tmp_path, **kw):
    du_lieu = {"ghi_chu": "", "da_don": [], "da_luu_tru": {}}
    du_lieu.update(kw)
    data = tmp_path / "data"
    data.mkdir(exist_ok=True)
    (data / "_pdf_luu_tru.json").write_text(json.dumps(du_lieu, ensure_ascii=False), encoding="utf-8")
    return data


# ----------------------------- URL & tên release -----------------------------
def test_ten_release_theo_thang():
    assert kho_lanh.ten_release("2026-10") == "pdf-2026-10"


def test_link_tai_tro_dung_asset():
    u = kho_lanh.link_tai("FTU-kudo/Daily_news_updated_and_Email_sent", "2026-10", "2026-10-04-chieu.pdf")
    assert u == ("https://github.com/FTU-kudo/Daily_news_updated_and_Email_sent/releases/download/"
                 "pdf-2026-10/2026-10-04-chieu.pdf")


# ----------------------------- liệt kê & sổ -----------------------------
def test_chi_liet_ke_ngay_con_du_lieu(tmp_path):
    data = _so(tmp_path, da_don=["2026-10-04-chieu.pdf", "2026-10-01-sang.pdf"])
    # chỉ có dữ liệu cho 2026-10-04
    (data / "2026-10-04.json").write_text("{}", encoding="utf-8")
    da_don = kho_lanh.ngay_da_don(str(data))
    assert da_don == {"2026-10": ["2026-10-04"]}, "ngày không có dữ liệu thì không đưa vào kế hoạch"


def test_danh_sach_biet_thang_can_luu_tru(tmp_path):
    data = _so(tmp_path, da_don=["2026-10-04-chieu.pdf"])
    (data / "2026-10-04.json").write_text("{}", encoding="utf-8")
    pdf = tmp_path / "pdf"
    _pdf(pdf, "2026-11-01-sang.pdf")
    tt = kho_lanh.danh_sach(thu_muc_data=str(data), thu_muc_pdf=str(pdf))
    assert tt["can_luu_tru"] == {"2026-10": ["2026-10-04"]}


def test_da_luu_tru_roi_thi_khong_lap_lai(tmp_path):
    data = _so(tmp_path, da_don=["2026-10-04-chieu.pdf"],
               da_luu_tru={"2026-10": {"ngay": ["2026-10-04"], "file": ["2026-10-04-chieu.pdf"]}})
    (data / "2026-10-04.json").write_text("{}", encoding="utf-8")
    tt = kho_lanh.danh_sach(thu_muc_data=str(data), thu_muc_pdf=str(tmp_path / "pdf"))
    assert tt["can_luu_tru"] == {}, "đã lưu trữ rồi thì không làm lại"


# ----------------------------- đóng gói -----------------------------
def test_dong_goi_thang_gom_dung_file(tmp_path):
    pdf = tmp_path / "pdf"
    for ngay in ["2026-10-04", "2026-10-05"]:
        _pdf(pdf, f"{ngay}-chieu.pdf")
        _pdf(pdf, f"{ngay}-chieu-en.pdf")
    _pdf(pdf, "2026-10-06-chieu.pdf")          # ngoài khoảng -> không lấy
    tam, ten_file, _ = kho_lanh.dong_goi_thang("2026-10", ["2026-10-04", "2026-10-05"],
                                              thu_muc_pdf=str(pdf), dung_lai=False)
    assert sorted(ten_file) == ["2026-10-04-chieu-en.pdf", "2026-10-04-chieu.pdf",
                                "2026-10-05-chieu-en.pdf", "2026-10-05-chieu.pdf"]
    for ten in ten_file:
        assert os.path.exists(os.path.join(tam, ten))


def test_ghi_so_sau_khi_luu_tru(tmp_path, monkeypatch):
    data = _so(tmp_path, da_don=["2026-10-04-chieu.pdf"])
    (data / "2026-10-04.json").write_text("{}", encoding="utf-8")
    pdf = tmp_path / "pdf"
    _pdf(pdf, "2026-10-04-chieu.pdf")
    monkeypatch.setattr(kho_lanh, "REPO_MAC_DINH", "FTU-kudo/x")
    kho_lanh.luu_tru("FTU-kudo/x", thu_muc_data=str(data), thu_muc_pdf=str(pdf), chi_ghi_so=True)
    so = json.loads((data / "_pdf_luu_tru.json").read_text(encoding="utf-8"))
    muc = so["da_luu_tru"]["2026-10"]
    assert muc["ngay"] == ["2026-10-04"]
    assert muc["file"] == ["2026-10-04-chieu.pdf"]
    assert "{file}" in muc["url"]


def test_luu_tru_xoa_file_tam_da_dung_lai(tmp_path, monkeypatch):
    """PDF dựng lại chỉ để đóng gói — sau khi lưu trữ phải được dọn khỏi docs/pdf."""
    data = _so(tmp_path, da_don=["2026-10-04-chieu.pdf"])
    (data / "2026-10-04.json").write_text("{}", encoding="utf-8")
    pdf = tmp_path / "pdf"
    pdf.mkdir()

    def dung_lai(thieu, thu_muc_pdf=None):
        _pdf(pdf, "2026-10-04-chieu.pdf")
        return thieu

    monkeypatch.setattr(kho_lanh, "dung_lai_pdf", dung_lai)
    kho_lanh.luu_tru("FTU-kudo/x", thu_muc_data=str(data), thu_muc_pdf=str(pdf), chi_ghi_so=True)
    assert not (pdf / "2026-10-04-chieu.pdf").exists(), "file dựng lại tạm phải bị dọn"


def test_kiem_tra_link_bao_thieu_asset(tmp_path, monkeypatch):
    data = _so(tmp_path, da_don=["2026-10-04-chieu.pdf"],
               da_luu_tru={"2026-10": {"ngay": ["2026-10-04"], "file": ["2026-10-04-chieu.pdf"],
                                       "release": "pdf-2026-10",
                                       "url": "https://github.com/x/y/releases/download/pdf-2026-10/{file}"}})
    so_luu = json.loads((data / "_pdf_luu_tru.json").read_text(encoding="utf-8"))
    lop = type("K", (), {"returncode": 0, "stdout": "", "stderr": ""})()   # Release rỗng
    monkeypatch.setattr(kho_lanh, "_gh", lambda *a, **k: lop)
    so_kiem, hong = kho_lanh.kiem_tra_link("x/y", so=so_luu)
    assert so_kiem == 1 and len(hong) == 1, "sổ ghi có file mà Release không có -> phải báo hỏng"


def test_kiem_tra_link_dat_khi_asset_co_that(tmp_path, monkeypatch):
    data = _so(tmp_path, da_don=["2026-10-04-chieu.pdf"],
               da_luu_tru={"2026-10": {"ngay": ["2026-10-04"], "file": ["2026-10-04-chieu.pdf"],
                                       "release": "pdf-2026-10",
                                       "url": "https://github.com/x/y/releases/download/pdf-2026-10/{file}"}})
    so_luu = json.loads((data / "_pdf_luu_tru.json").read_text(encoding="utf-8"))
    lop = type("K", (), {"returncode": 0, "stdout": "2026-10-04-chieu.pdf\n", "stderr": ""})()
    monkeypatch.setattr(kho_lanh, "_gh", lambda *a, **k: lop)
    so_kiem, hong = kho_lanh.kiem_tra_link("x/y", so=so_luu)
    assert so_kiem == 1 and hong == []


# ----------------------------- đánh dấu trước khi dọn -----------------------------
def test_danh_dau_se_don_khong_xoa_file(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    for ngay in ["2026-10-01", "2026-12-08"]:
        (data / f"{ngay}.json").write_text("{}", encoding="utf-8")
    pdf = tmp_path / "pdf"
    cu = _pdf(pdf, "2026-10-01-sang.pdf")
    moi = _pdf(pdf, "2026-12-08-sang.pdf")
    so = data / "_pdf_luu_tru.json"
    monkeypatch.setattr(don_kho, "FILE_LUU_TRU", str(so))
    se_don = don_kho.danh_dau_se_don(giu_ngay=1, thu_muc_data=str(data), thu_muc_pdf=str(pdf))
    assert se_don == ["2026-10-01-sang.pdf"]
    assert cu.exists() and moi.exists(), "đánh dấu không được xoá file"
    phieu = json.loads(so.read_text(encoding="utf-8"))
    assert phieu["da_don"] == ["2026-10-01-sang.pdf"]


# ----------------------------- khôi phục từ lịch sử Git -----------------------------
def test_cac_file_can_khoi_phuc_bo_qua_file_da_co(tmp_path, monkeypatch):
    data = _so(tmp_path, da_don=["2026-10-04-chieu.pdf", "2026-10-05-sang.pdf"])
    (data / "2026-10-04.json").write_text("{}", encoding="utf-8")
    (data / "2026-10-05.json").write_text("{}", encoding="utf-8")
    pdf = tmp_path / "pdf"
    _pdf(pdf, "2026-10-04-chieu.pdf")
    monkeypatch.setattr(khoi_phuc_pdf, "PDF_DIR", str(pdf))
    can = khoi_phuc_pdf.cac_file_can_khoi_phuc(str(data))
    assert can == ["2026-10-05-sang.pdf"], "bỏ qua file đã có"


def test_cac_file_can_khoi_phuc_bo_qua_ngay_khong_co_du_lieu(tmp_path, monkeypatch):
    data = _so(tmp_path, da_don=["2026-10-01-sang.pdf"])
    monkeypatch.setattr(khoi_phuc_pdf, "PDF_DIR", str(tmp_path / "pdf"))
    assert khoi_phuc_pdf.cac_file_can_khoi_phuc(str(data)) == [], \
        "ngày không có docs/data thì không đưa vào danh sách khôi phục"


def test_khoi_phuc_ghi_dung_byte_nhi_phan(tmp_path, monkeypatch):
    """Sự cố 08/12: đọc PDF bằng text=True làm Python ném UnicodeDecodeError."""
    pdf = tmp_path / "pdf"
    noi_dung = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n\xff\xfe nhi\x00 ph\n"
    monkeypatch.setattr(khoi_phuc_pdf, "_git", lambda *a, **k: "abc123")
    monkeypatch.setattr(khoi_phuc_pdf, "_git_bytes", lambda *a: noi_dung)
    assert khoi_phuc_pdf.khoi_phuc("2026-10-04-chieu.pdf", str(pdf)) is True
    assert (pdf / "2026-10-04-chieu.pdf").read_bytes() == noi_dung, "file phải giống hệt bản gốc"


def test_khoi_phuc_tu_choi_file_khong_phai_pdf(tmp_path, monkeypatch):
    pdf = tmp_path / "pdf"
    monkeypatch.setattr(khoi_phuc_pdf, "_git", lambda *a, **k: "abc123")
    monkeypatch.setattr(khoi_phuc_pdf, "_git_bytes", lambda *a: b"<html>loi</html>")
    assert khoi_phuc_pdf.khoi_phuc("2026-10-04-chieu.pdf", str(pdf)) is False
    assert not (pdf / "2026-10-04-chieu.pdf").exists(), "không được ghi file rác vào kho"


def test_khoi_phuc_that_su_tu_git_giu_nguyen_byte(tmp_path, monkeypatch):
    """Kiểm thử với Git thật: PDF nhị phân phải được khôi phục y nguyên từng byte."""
    import subprocess

    if not shutil_which("git"):
        pytest.skip("máy không có git")

    goc = tmp_path / "repo"
    (goc / "docs" / "pdf").mkdir(parents=True)
    (goc / "docs" / "data").mkdir(parents=True)
    pdf = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n\xff\xfe\x00 binary \x80\x81\n%%EOF\n"

    def git(*a):
        subprocess.run(["git", "-C", str(goc), *a], check=True, capture_output=True)

    git("init", "-q")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "t")
    (goc / "docs" / "pdf" / "2026-10-04-chieu.pdf").write_bytes(pdf)
    (goc / "docs" / "data" / "2026-10-04.json").write_text("{}", encoding="utf-8")
    (goc / "docs" / "data" / "_pdf_luu_tru.json").write_text(
        json.dumps({"da_don": ["2026-10-04-chieu.pdf"], "da_luu_tru": {}}), encoding="utf-8")
    git("add", "-A")
    git("commit", "-qm", "co pdf")
    (goc / "docs" / "pdf" / "2026-10-04-chieu.pdf").unlink()
    git("add", "-A")
    git("commit", "-qm", "don pdf")

    monkeypatch.chdir(goc)
    can = khoi_phuc_pdf.cac_file_can_khoi_phuc("docs/data")
    assert can == ["2026-10-04-chieu.pdf"]
    assert khoi_phuc_pdf.khoi_phuc("2026-10-04-chieu.pdf", "docs/pdf") is True
    assert (goc / "docs" / "pdf" / "2026-10-04-chieu.pdf").read_bytes() == pdf, \
        "nội dung khôi phục phải giống hệt bản gốc (không qua giải mã utf-8)"


def shutil_which(ten):
    import shutil
    return shutil.which(ten)


def test_khoi_phuc_khong_co_lich_su_tra_ve_false(tmp_path, monkeypatch):
    monkeypatch.setattr(khoi_phuc_pdf, "_git", lambda *a, **k: None)
    assert khoi_phuc_pdf.khoi_phuc("khong-co.pdf", str(tmp_path / "pdf")) is False

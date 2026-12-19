# -*- coding: utf-8 -*-
"""Kiểm thử bộ kiểm tra 'kho gọn' (tools/kiem_tra_kho.py)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import kiem_tra_kho  # noqa: E402


def _pdf(thu_muc, ten, kb=10):
    thu_muc.mkdir(parents=True, exist_ok=True)
    p = thu_muc / ten
    p.write_bytes(b"0" * (kb * 1024))
    return p


def test_kho_gon_khong_bao_loi(tmp_path):
    pdf = tmp_path / "pdf"
    data = tmp_path / "data"
    data.mkdir()
    _pdf(pdf, "2026-12-08-sang.pdf", 20)
    (data / "2026-12-08.json").write_text("{}", encoding="utf-8")
    assert kiem_tra_kho.kiem_tra(str(pdf), str(data)) == []


def test_qua_nhieu_file_pdf_bi_bao(tmp_path, monkeypatch):
    monkeypatch.setattr(kiem_tra_kho, "TOI_DA_PDF", 2)
    pdf = tmp_path / "pdf"
    for i in range(3):
        _pdf(pdf, f"2026-12-0{i}-sang.pdf", 1)
    van_de = kiem_tra_kho.kiem_tra(str(pdf), str(tmp_path / "data"))
    assert any("file" in v for v in van_de)


def test_qua_dung_luong_bi_bao(tmp_path, monkeypatch):
    monkeypatch.setattr(kiem_tra_kho, "TOI_DA_DUNG_LUONG_MB", 0)
    pdf = tmp_path / "pdf"
    _pdf(pdf, "2026-12-08-sang.pdf", 5)
    van_de = kiem_tra_kho.kiem_tra(str(pdf), str(tmp_path / "data"))
    assert any("MB" in v for v in van_de)


def test_file_json_qua_lon_bi_bao(tmp_path, monkeypatch):
    monkeypatch.setattr(kiem_tra_kho, "TOI_DA_JSON_KB", 1)
    data = tmp_path / "data"
    data.mkdir()
    (data / "2026-12-08.json").write_text("x" * 4096, encoding="utf-8")
    van_de = kiem_tra_kho.kiem_tra(str(tmp_path / "pdf"), str(data))
    assert any("2026-12-08.json" in v for v in van_de)


def test_ma_thoat_1_khi_co_van_de(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(kiem_tra_kho, "TOI_DA_PDF", 0)
    pdf = tmp_path / "pdf"
    _pdf(pdf, "2026-12-08-sang.pdf", 1)
    monkeypatch.setattr(kiem_tra_kho, "PDF_DIR", str(pdf))
    monkeypatch.setattr(kiem_tra_kho, "DATA_DIR", str(tmp_path / "data"))
    assert kiem_tra_kho.main([]) == 1
    assert "✗" in capsys.readouterr().out


def test_kho_that_trong_repo_dang_gon():
    """Kho thật phải qua được ngưỡng — nếu đỏ thì cần chạy tools/don_kho.py."""
    assert kiem_tra_kho.kiem_tra() == []

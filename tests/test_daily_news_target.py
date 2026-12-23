# -*- coding: utf-8 -*-
"""Kiểm thử chọn ngày/phiên cho daily workflow, không gọi mạng hoặc AI."""

import importlib.util
import json
import os
from datetime import datetime, timezone

import pytest

GOC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC = importlib.util.spec_from_file_location("chon_ban_tin", os.path.join(GOC, "tools", "chon_ban_tin.py"))
chon = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(chon)


def _vn(ngay, gio, phut):
    # Đầu vào UTC để mô phỏng đúng thời điểm GitHub Actions ghi log.
    from zoneinfo import ZoneInfo
    return datetime.fromisoformat(f"{ngay}T{gio:02d}:{phut:02d}:00+07:00").astimezone(timezone.utc)


def test_auto_sau_nua_dem_chon_chieu_cua_ngay_truoc():
    # 01:19 ngày 24/12 giờ VN = 18:19 UTC ngày 23/12.
    bay_gio = datetime(2026, 12, 23, 18, 19, tzinfo=timezone.utc)
    assert chon.chon_ban_tin(bay_gio=bay_gio) == ("2026-12-23", "chieu")


def test_auto_tai_slot_sang_va_chieu():
    assert chon.chon_ban_tin(bay_gio=_vn("2026-12-23", 8, 0)) == ("2026-12-23", "sang")
    assert chon.chon_ban_tin(bay_gio=_vn("2026-12-23", 17, 0)) == ("2026-12-23", "chieu")


def test_schedule_bi_tre_van_chon_dung_slot():
    # Cron chiều 20 9 * * * chạy muộn sau nửa đêm vẫn là chiều 23/12.
    bay_gio = datetime(2026, 12, 23, 18, 28, tzinfo=timezone.utc)
    assert chon.chon_ban_tin(
        su_kien="schedule", lich="20 9 * * *", bay_gio=bay_gio
    ) == ("2026-12-23", "chieu")


def test_chi_dinh_ngay_phien_luon_dung():
    bay_gio = datetime(2026, 12, 23, 18, 19, tzinfo=timezone.utc)
    assert chon.chon_ban_tin("2026-12-23", "sang", bay_gio=bay_gio) == ("2026-12-23", "sang")
    assert chon.chon_ban_tin("2026-12-23", bay_gio=bay_gio) == ("2026-12-23", "chieu")


def test_cli_schedule_cho_phep_edition_trong(tmp_path, capsys):
    rc = chon.main([
        "--event", "schedule", "--schedule", "20 9 * * *", "--edition", "",
        "--now", "2026-12-23T18:28:49Z", "--data-dir", str(tmp_path),
    ])
    assert rc == 0
    assert "2026-12-23 (chieu)" in capsys.readouterr().out


def test_preflight_chot_chay_bu_cho_build_va_publish(tmp_path):
    output = tmp_path / "github-output"
    rc = chon.main([
        "--event", "workflow_dispatch", "--now", "2026-12-23T18:19:53Z",
        "--data-dir", str(tmp_path), "--output", str(output),
    ])
    assert rc == 0
    text = output.read_text(encoding="utf-8")
    assert "ngay=2026-12-23" in text and "phien=chieu" in text
    assert "chay_bu=true" in text


def test_slot_binh_thuong_khong_danh_dau_chay_bu(tmp_path):
    output = tmp_path / "github-output"
    rc = chon.main([
        "--event", "schedule", "--schedule", "20 9 * * *", "--now", "2026-12-23T09:20:00Z",
        "--data-dir", str(tmp_path), "--output", str(output),
    ])
    assert rc == 0
    assert "chay_bu=false" in output.read_text(encoding="utf-8")


def test_cli_chay_lai_phien_da_co_khong_bo_qua(tmp_path):
    (tmp_path / "2026-12-23.json").write_text(
        json.dumps({"editions": {"sang": {}}}), encoding="utf-8"
    )
    output = tmp_path / "github-output"
    rc = chon.main([
        "--event", "workflow_dispatch", "--date", "2026-12-23", "--edition", "sang",
        "--now", "2026-12-24T01:19:00Z", "--data-dir", str(tmp_path),
        "--output", str(output),
    ])
    assert rc == 0
    assert "bo_qua=false" in output.read_text(encoding="utf-8")


def test_edition_khong_hop_le_bi_chan():
    with pytest.raises(ValueError):
        chon.chon_ban_tin("2026-12-23", "toi")


def test_kiem_tra_phien_da_co(tmp_path):
    (tmp_path / "2026-12-23.json").write_text(
        json.dumps({"editions": {"sang": {}}}), encoding="utf-8"
    )
    assert chon.da_xuat_ban("2026-12-23", "sang", str(tmp_path))
    assert not chon.da_xuat_ban("2026-12-23", "chieu", str(tmp_path))
    assert not chon.da_xuat_ban("2026-12-24", "sang", str(tmp_path))


def test_target_chua_den_lich_bi_chan():
    bay_gio = _vn("2026-12-23", 1, 0)
    with pytest.raises(ValueError):
        chon.chon_ban_tin("2026-12-23", "sang", bay_gio=bay_gio)
    with pytest.raises(ValueError):
        chon.chon_ban_tin("2026-12-24", "auto", bay_gio=bay_gio)


@pytest.mark.parametrize("ngay", ["23/12/2026", "2026-02-30"])
def test_ngay_khong_hop_le_bi_chan(ngay):
    with pytest.raises(ValueError):
        chon.chon_ban_tin(ngay, "sang")

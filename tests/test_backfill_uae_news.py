# -*- coding: utf-8 -*-
"""Test offline/mock cho khung bù UAE; không có request mạng hoặc AI."""
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import yaml

import uae_sources as us
from tools import backfill_uae_news as backfill


FIXTURE = Path(__file__).parent / "fixtures" / "uae_backfill"


def test_ngay_dang_doi_sang_gio_vn():
    # 20/12 17:30 UTC = 21/12 00:30 giờ Việt Nam.
    assert backfill._ngay_vn("2026-12-20T17:30:00+00:00").isoformat() == "2026-12-21"
    assert backfill._ngay_vn("2026-12-21T03:00:00Z").isoformat() == "2026-12-21"
    assert backfill._ngay_vn("") is None
    assert backfill._ngay_vn("2026-12-21") is None  # thiếu múi giờ, không đoán
    assert backfill._ngay_vn("không-phải-giờ") is None


def test_url_builder_chi_tao_chuoi_khong_goi_mang():
    url = backfill.xay_url_rss("UAE economy", gio=None)
    q = parse_qs(urlsplit(url).query)
    assert q["q"] == ["UAE economy"]
    assert "when" not in q["q"][0]
    assert q["gl"] == ["AE"]
    trang = backfill.xay_url_phan_trang(
        "https://example.com/feed?lang=en", offset=100, limit=100
    )
    q2 = parse_qs(urlsplit(trang).query)
    assert q2["lang"] == ["en"]
    assert q2["offset"] == ["100"]
    assert q2["limit"] == ["100"]


def test_doc_rss_mock_khong_goi_http(monkeypatch):
    def khong_duoc_goi(*args, **kwargs):
        raise AssertionError("offline parser không được gọi HTTP")

    monkeypatch.setattr(us, "http_get_rss", khong_duoc_goi)
    monkeypatch.setattr(us, "http_get_json", khong_duoc_goi)
    items, tk = backfill.doc_mock_thu_muc(str(FIXTURE))
    assert tk["files"] == 1
    assert len(items) == 6
    assert all(x["mock"] is True for x in items)
    assert all(x["published_at"].endswith("+00:00") for x in items)


def test_loc_chi_dung_ngay_dang_khong_dung_updated():
    items = [
        {"title": "valid", "link": "https://news.google.com/rss/articles/valid",
         "story_id": "valid", "source": "Mock", "published_at": "2026-12-20T17:30:00+00:00",
         "time_basis": "published"},
        {"title": "updated only", "link": "https://news.google.com/rss/articles/updated",
         "story_id": "updated", "source": "Mock", "published_at": "2026-12-21T03:00:00+00:00",
         "time_basis": "updated"},
        {"title": "outside", "link": "https://news.google.com/rss/articles/outside",
         "story_id": "outside", "source": "Mock", "published_at": "2026-11-30T10:00:00+00:00",
         "time_basis": "published"},
    ]
    theo_ngay, tk = backfill.loc_theo_khoang(items, "2026-12-01", "2026-12-21")
    assert set(theo_ngay) == {"2026-12-21"}
    assert theo_ngay["2026-12-21"][0]["title"] == "valid"
    assert tk["thieu_ngay_dang"] == 1
    assert tk["ngoai_khoang"] == 1


def test_khu_trung_mock_theo_link():
    base = {
        "title": "Same story", "source": "Mock", "story_id": "one",
        "published_at": "2026-12-21T03:00:00+00:00", "time_basis": "published",
    }
    items = [
        dict(base, link="https://news.google.com/rss/articles/same"),
        dict(base, story_id="two", link="https://news.google.com/rss/articles/same"),
    ]
    theo_ngay, tk = backfill.loc_theo_khoang(items, "2026-12-21", "2026-12-21")
    assert tk["trung_lo"] == 1
    assert len(theo_ngay["2026-12-21"]) == 1


def test_bu_mock_bao_cao_du_ngay_yeu_cau():
    kq = backfill.bu_mock(
        str(FIXTURE), "2026-12-21", "2026-12-01", "2026-12-20"
    )
    assert kq["che_do"] == "OFFLINE_MOCK_KHONG_GHI_KHO"
    assert kq["ngay_cap_nhat"] == "2026-12-21"
    assert kq["tu_ngay"] == "2026-12-01"
    assert kq["den_ngay"] == "2026-12-20"
    assert kq["tong_ngay"] == 20
    theo_ngay = {x["ngay"]: x for x in kq["ngay_mo_phong"]}
    assert theo_ngay["2026-12-01"]["so_tin_mock"] == 1
    assert theo_ngay["2026-12-20"]["so_tin_mock"] == 1
    # 21/12 chỉ là ngày chạy, không nằm trong khoảng 01–20/12.
    assert "2026-12-21" not in theo_ngay
    assert theo_ngay["2026-12-02"]["so_tin_mock"] == 0
    # Ba bản ghi 21/12 (gồm một bản trùng link) và một bản 30/11 bị loại.
    assert kq["loc"]["ngoai_khoang"] == 4
    assert kq["loc"]["trung_lo"] == 0


def test_bu_mock_khong_tu_y_them_ngay_giua_hai_khoang():
    kq = backfill.bu_mock(str(FIXTURE), "2026-12-21", "2026-12-01", "2026-12-01")
    assert kq["tong_ngay"] == 1
    assert [x["ngay"] for x in kq["ngay_mo_phong"]] == ["2026-12-01"]
    # Chỉ một tin 01/12 được giữ; năm bản ghi còn lại đều ngoài khoảng.
    assert kq["loc"]["ngoai_khoang"] == 5


def test_cli_offline_khong_goi_mang_va_khong_ghi_kho(monkeypatch, capsys, tmp_path):
    def khong_duoc_goi(*args, **kwargs):
        raise AssertionError("CLI offline không được gọi HTTP")

    monkeypatch.setattr(us, "http_get_rss", khong_duoc_goi)
    monkeypatch.setattr(us, "http_get_json", khong_duoc_goi)
    # Kho thật có thể đã có dữ liệu sau backfill; cô lập CLI trong thư mục tạm
    # để kiểm tra chính xác việc mock không tạo/ghi file.
    monkeypatch.chdir(tmp_path)
    rc = backfill.main([
        "--ngay-cap-nhat", "2026-12-21", "--tu-ngay", "2026-12-01",
        "--den-ngay", "2026-12-20", "--mock-dir", str(FIXTURE.resolve()),
    ])
    assert rc == 0
    out = capsys.readouterr().out
    assert "OFFLINE MOCK" in out
    assert "KHÔNG CÓ TIN THẬT ĐƯỢC BÙ" in out
    assert "2026-12-01" in out and "2026-12-21" in out
    # Không có docs/data hoặc docs/pdf nào được tạo bởi CLI mock.
    assert not Path("docs/data/2026-12-01.json").exists()
    assert not Path("docs/pdf/2026-12-01").exists()


def test_workflow_co_mock_va_live_rieng_biet_va_nguon_google_van_tat():
    path = Path(__file__).parents[1] / ".github" / "workflows" / "cap_nhat_bu_uae.yml"
    text = path.read_text()
    bp = yaml.safe_load(text)
    on = bp.get("on", bp.get(True))
    inputs = on["workflow_dispatch"]["inputs"]
    assert {"che_do", "ngay_cap_nhat", "tu_ngay", "den_ngay", "dry_run"} <= set(inputs)
    assert inputs["che_do"]["options"] == ["mock", "live"]
    assert inputs["dry_run"]["default"] is True
    assert "tools/backfill_uae_news.py" in text
    assert "tools/backfill_uae_live.py" in text
    assert "deploy-pages" not in text
    assert "upload-pages-artifact" not in text
    assert "backfill_pdfs" not in text
    mock_job = yaml.safe_dump(bp["jobs"]["offline-mock"])
    live_job = yaml.safe_dump(bp["jobs"]["live-backfill"])
    assert "GEMINI_API_KEY" not in mock_job
    assert "GEMINI_API_KEY" in live_job
    config = yaml.safe_load((Path(__file__).parents[1] / "config" / "news_sources.yaml").read_text())
    google = next(x for x in config["sources"] if x["source_id"] == "uae_google_news")
    assert google["enabled"] is False

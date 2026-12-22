# -*- coding: utf-8 -*-
"""Test mock cho backfill UAE live; không có request mạng trong test."""
import json
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import dedup
import source_registry as sr
import uae_sources as us
from tools import backfill_uae_live as live


def _ms(iso):
    return int(datetime.fromisoformat(iso).timestamp() * 1000)


def _source(source_id="uae_gulf_news"):
    endpoint = (
        "https://gulfnews.com/api/v1/collections/trending-stories?limit=100"
        if source_id == "uae_gulf_news"
        else "https://example.com/" + source_id
    )
    return sr.Source(
        source_id=source_id, source_name="Gulf News" if source_id == "uae_gulf_news" else source_id,
        country="UAE", market="UAE", language="en", source_type="api", api_endpoint=endpoint,
        api_key_env="", enabled=True, priority=1, polling_interval="", rate_limit="",
        reliability_score=None, attribution_url="", params={"filter_policy": "off", "exclude_sections": []},
    )


def _gn_raw(items):
    """items: (id, title, first_published_iso, updated_iso, co_published_field).

    Khi có trường xuất bản, fixture mô phỏng cả một lần xuất bản lại muộn hơn
    để kiểm tra adapter không nhầm hai timestamp này.
    """
    ds = []
    for item_id, title, iso, updated_iso, co_published in items:
        story = {
            "id": item_id, "headline": title, "slug": f"uae/{item_id}",
            "updated-at": _ms(updated_iso or iso), "last-published-at": _ms(updated_iso or iso),
            "subheadline": "UAE economy investment market", "sections": [{"name": "Business"}],
        }
        if co_published:
            story["first-published-at"] = _ms(iso)
            story["published-at"] = _ms(updated_iso or iso)
        ds.append({"type": "story", "story": story})
    return {"items": ds}


class FakeHttp:
    def __init__(self, pages):
        self.pages = pages
        self.urls = []

    def __call__(self, url):
        self.urls.append(url)
        offset = int(parse_qs(urlsplit(url).query).get("offset", ["0"])[0])
        return 200, self.pages.get(offset, {"items": []})


def test_gulf_chi_dung_published_at_khong_dung_updated(tmp_path, monkeypatch):
    monkeypatch.setattr(live.archive, "DATA_DIR", str(tmp_path / "data"))
    raw = _gn_raw([
        ("a", "UAE economy grows", "2026-12-20T17:30:00+00:00", "2026-12-21T10:00:00+00:00", True),
        ("b", "Missing publication date", "2026-12-21T10:00:00+00:00", "2026-12-21T11:00:00+00:00", False),
    ])
    tin, _ = live._doc_gulf_trang(us.GulfNewsAdapter("x"), raw)
    assert tin[0].published_at == "2026-12-20T17:30:00+00:00"
    assert tin[0].time_basis == "published"
    assert tin[1].published_at == ""
    assert tin[1].time_basis == "updated"
    theo_ngay, tk = live.thu_thap_live(
        "2026-12-01", "2026-12-21", http_get=FakeHttp({0: raw}), nguon=[_source()], env={}, in_log=lambda _: None
    )
    assert set(theo_ngay) == {"2026-12-21"}
    assert theo_ngay["2026-12-21"][0]["title"] == "UAE economy grows"
    assert tk["thieu_ngay_dang"] == 1


def test_gulf_backfill_khong_dung_published_at_khi_thieu_first():
    raw = _gn_raw([
        ("published-only", "Published again, original unknown",
         "2026-12-20T10:00:00+00:00", "2026-12-21T10:00:00+00:00", True),
    ])
    del raw["items"][0]["story"]["first-published-at"]
    tin, _ = live._doc_gulf_trang(us.GulfNewsAdapter("x"), raw)
    assert tin[0].published_at == ""
    assert tin[0].time_basis == "updated"
    assert tin[0].updated_at == "2026-12-21T10:00:00+00:00"


def test_explicit_range_does_not_include_update_day(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    monkeypatch.setattr(live.archive, "DATA_DIR", str(data_dir))
    monkeypatch.setattr(live.archive, "PDF_DIR", str(tmp_path / "pdf"))
    raw = _gn_raw([
        ("start", "Start of requested range", "2026-12-01T10:00:00+00:00", None, True),
        ("end", "End of requested range", "2026-12-20T10:00:00+00:00", None, True),
        ("outside", "Update day is outside range", "2026-12-21T10:00:00+00:00", None, True),
    ])

    def ai_khong_duoc_goi(_prompt):
        raise AssertionError("dry-run không được gọi AI")

    tk = live.chay_live(
        "2026-12-21", "2026-12-01", "2026-12-20", dry_run=True,
        http_get=FakeHttp({0: raw}), nguon=[_source()], env={},
        goi_gemini=ai_khong_duoc_goi, lich_su=dedup.LichSu(), in_log=lambda _: None,
        backfilled_at="2026-12-21T12:00:00+00:00",
    )
    assert set(tk["theo_ngay"]) == {"2026-12-01", "2026-12-20"}
    assert tk["ung_dung"] == 2
    assert tk["ngoai_khoang"] == 1
    assert tk["ngay_cap_nhat"] == "2026-12-21"
    bao_cao = live._bao_cao(tk)
    assert len(bao_cao["ngay"]["2026-12-01"]["cac_ung_vien"]) == 1
    assert len(bao_cao["ngay"]["2026-12-20"]["cac_ung_vien"]) == 1
    assert not data_dir.exists()
    assert not (tmp_path / "pdf").exists()


def test_gulf_offset_tang_theo_so_muc_va_gioi_han_trang(monkeypatch):
    monkeypatch.setattr(live.time, "sleep", lambda _: None)
    page0 = _gn_raw([
        (f"p0-{i}", f"Story {i}", "2026-12-21T10:00:00+00:00", None, True) for i in range(100)
    ])
    page1 = _gn_raw([
        (f"p1-{i}", f"Old story {i}", "2026-12-01T10:00:00+00:00", None, True) for i in range(100)
    ])
    http = FakeHttp({0: page0, 100: page1, 200: {"items": []}})
    tin, tk = live._doc_gulf(_source(), http, 2, lambda _: None)
    assert len(tin) == 200
    assert tk["trang"] == 2
    assert [parse_qs(urlsplit(u).query)["offset"] for u in http.urls] == [["0"], ["100"]]
    for url in http.urls:
        fields = parse_qs(urlsplit(url).query)["fields"][0].split(",")
        assert "first-published-at" in fields
        assert "headline" in fields and "slug" in fields


def test_gulf_dung_limit_lon_va_offset_theo_so_muc_thuc(monkeypatch):
    monkeypatch.setattr(live.time, "sleep", lambda _: None)
    source = _source()
    source.api_endpoint = "https://gulfnews.com/api/v1/collections/latest-stories?limit=1000"
    # Mô phỏng server trả 100 mục dù client yêu cầu 1000; không được dừng sau
    # trang đầu hoặc nhảy offset sai.
    page0 = _gn_raw([
        (f"cap-{i}", f"Story {i}", "2026-12-20T10:00:00+00:00", None, True)
        for i in range(100)
    ])
    page1 = _gn_raw([
        ("next", "Next page", "2026-12-19T10:00:00+00:00", None, True),
    ])
    http = FakeHttp({0: page0, 100: page1, 101: {"items": []}})
    tin, tk = live._doc_gulf(source, http, 3, lambda _: None)
    assert len(tin) == 101
    assert tk["page_size"] == 1000
    assert [parse_qs(urlsplit(u).query)["offset"] for u in http.urls] == [["0"], ["100"], ["101"]]
    assert all(parse_qs(urlsplit(u).query)["limit"] == ["1000"] for u in http.urls)


def test_backfill_loai_duong_dan_sport_khi_ten_chuyen_muc_chi_la_ipl(tmp_path, monkeypatch):
    monkeypatch.setattr(live.archive, "DATA_DIR", str(tmp_path / "data"))
    source = _source()
    source.params = {"filter_policy": "off", "exclude_sections": ["sport", "cricket"]}
    raw = _gn_raw([(
        "ipl", "Delhi Capitals name KL Rahul captain for IPL 2027",
        "2026-12-14T10:49:17+00:00", None, True,
    )])
    raw["items"][0]["story"]["slug"] = "sport/cricket/ipl/delhi-capitals"
    raw["items"][0]["story"]["sections"] = [
        {"name": "IPL", "section-url": "https://gulfnews.com/sport/cricket/ipl"}
    ]
    theo_ngay, tk = live.thu_thap_live(
        "2026-12-14", "2026-12-14", http_get=FakeHttp({0: raw}),
        nguon=[source], env={}, in_log=lambda _: None,
    )
    assert theo_ngay == {}
    assert tk["loai_muc"] == 1


def test_dry_run_khong_goi_ai_va_khong_ghi_kho(tmp_path, monkeypatch):
    monkeypatch.setattr(live.archive, "DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(live.archive, "PDF_DIR", str(tmp_path / "pdf"))
    raw = _gn_raw([("a", "UAE economy grows", "2026-12-21T10:00:00+00:00", None, True)])

    def ai_khong_duoc_goi(_prompt):
        raise AssertionError("dry-run không được gọi AI")

    tk = live.chay_live(
        "2026-12-21", dry_run=True, http_get=FakeHttp({0: raw}), nguon=[_source()], env={},
        goi_gemini=ai_khong_duoc_goi, lich_su=dedup.LichSu(), in_log=lambda _: None,
    )
    assert tk["ung_dung"] == 1
    assert tk["da_them"] == 0
    assert not (tmp_path / "data").exists()
    assert not (tmp_path / "pdf").exists()


def test_ghi_kho_giu_tin_cu_va_them_metadata(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    pdf_dir = tmp_path / "pdf"
    monkeypatch.setattr(live.archive, "DATA_DIR", str(data_dir))
    monkeypatch.setattr(live.archive, "PDF_DIR", str(pdf_dir))
    data_dir.mkdir()
    old = {
        "title": "Old UAE story", "title_en": "Old UAE story", "summary": "Cũ nhưng đủ dài để không bị sửa.",
        "summary_en": "Old summary", "link": "https://gulfnews.com/uae/old", "source": "Gulf News",
        "story_id": "gn:old", "published_at": "2026-12-21T08:00:00+00:00", "market": "UAE",
        "content_rights": "metadata_only", "ed": "chieu",
    }
    (data_dir / "2026-12-21.json").write_text(json.dumps({
        "date": "2026-12-21", "generated_at": "08:00 ngày 21/12/2026",
        "editions": {"chieu": {"generated_at": "08:00 ngày 21/12/2026"}},
        "sections": [{"id": "uae-news", "group": "Quốc tế", "title": "Tin nổi bật UAE", "items": [old]}],
    }, ensure_ascii=False))
    raw = _gn_raw([("new", "New UAE story", "2026-12-21T10:00:00+00:00", None, True)])

    def ai(prompt):
        if "TITLE_VI:" in prompt or "SUMMARY_VI:" in prompt:
            return {"ket_qua": [{"id": 0, "title_en": "New UAE story", "summary_en": "New summary"}]}
        return {"ket_qua": [{"id": 0, "tom_tat_vn": "Tin UAE mới được thêm."}]}

    monkeypatch.setattr(live, "_xuat_pdf_cho_ngay", lambda _ngay, _log: 0)
    tk = live.chay_live(
        "2026-12-21", http_get=FakeHttp({0: raw}), nguon=[_source()], env={},
        goi_gemini=ai, lich_su=dedup.LichSu(), in_log=lambda _: None,
    )
    assert tk["da_them"] == 1
    goi = json.loads((data_dir / "2026-12-21.json").read_text())
    muc = next(m for m in goi["sections"] if m["id"] == "uae-news")
    titles = {x["title"] for x in muc["items"]}
    assert titles == {"Old UAE story", "New UAE story"}
    new = next(x for x in muc["items"] if x["title"] == "New UAE story")
    assert new["summary"] == "Tin UAE mới được thêm."
    assert new["published_at"] == "2026-12-21T10:00:00+00:00"
    assert new["market"] == "UAE"
    assert new["content_rights"] == "metadata_only"
    assert new["ed"] == "chieu"


def test_dich_chi_theo_ngay_chi_dinh(tmp_path):
    import translate_en
    for d in ("2026-12-20", "2026-12-21"):
        (tmp_path / f"{d}.json").write_text(json.dumps({
            "date": d, "sections": [{"id": "uae-news", "items": [{
                "title": "Tin cũ", "link": f"https://example.com/{d}", "source": "Test",
                "published_at": f"{d}T10:00:00+00:00",
            }]}]
        }, ensure_ascii=False))

    def ai(_prompt):
        return {"ket_qua": [{"id": 0, "title_en": "Old", "summary_en": "Old"}]}

    tk = translate_en.dich_kho_luu_tru(ai, thu_muc=str(tmp_path), ngay_chi_dinh=["2026-12-20"])
    def item(d):
        return json.loads((tmp_path / f"{d}.json").read_text())["sections"][0]["items"][0]
    assert "title_en" in item("2026-12-20")
    assert "title_en" not in item("2026-12-21")
    assert tk["da_dich"] == 1


def test_khong_chon_google_news():
    assert all(s.source_id != "uae_google_news" for s in live._nguon_live({}))


def test_phien_backfill_auto_theo_kho_va_cho_phep_ghi_de(tmp_path, monkeypatch):
    monkeypatch.setattr(live.archive, "DATA_DIR", str(tmp_path))
    (tmp_path / "2026-12-01.json").write_text(json.dumps({
        "date": "2026-12-01", "generated_at": "17:00 ngày 01/12/2026",
        "editions": {"sang": {}, "chieu": {}}, "sections": [],
    }))
    monkeypatch.setattr(live.archive, "phien_hien_tai", lambda: "sang")
    assert live._phien_cho_ngay("2026-12-01") == "chieu"
    assert live._phien_cho_ngay("2026-12-01", "sang") == "sang"

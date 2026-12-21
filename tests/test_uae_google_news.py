# -*- coding: utf-8 -*-
"""Offline tests for the additive UAE Google News RSS adapter.

Every HTTP response and every RSS document below is a fixture.  No test calls
Google, Gemini, the archive, or a live collection.
"""
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit

import pytest
import requests

import dedup
import source_registry as sr
import uae_sources as us


BAY_GIO = datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc)

RSS_MOCK = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>UAE economy - Google News</title>
    <copyright>Personal, non-commercial feed reader use only (fixture)</copyright>
    <item>
      <title><![CDATA[UAE central bank cuts interest rates & lifts growth outlook]]></title>
      <link>https://news.google.com/rss/articles/ABC123?oc=5&amp;hl=en-AE&amp;gl=AE</link>
      <guid isPermaLink="false">ABC123</guid>
      <pubDate>Sat, 19 Dec 2026 06:00:00 GMT</pubDate>
      <description><![CDATA[<ol><li><a href="https://news.google.com/rss/articles/RELATED">Related story</a></li></ol>]]></description>
      <source url="https://publisher.example">Publisher &amp; Co</source>
    </item>
    <item>
      <title>Dubai property transactions hit record high</title>
      <link>https://news.google.com/rss/articles/DEF456?oc=5</link>
      <guid isPermaLink="false">DEF456</guid>
      <pubDate>Sat, 19 Dec 2026 07:30:00 GMT</pubDate>
      <source url="https://property.example">Property Daily</source>
    </item>
    <item>
      <title>Missing link must be skipped</title>
      <pubDate>Sat, 19 Dec 2026 08:00:00 GMT</pubDate>
    </item>
    <item>
      <title>Wrong host must be skipped</title>
      <link>https://evil.example/article</link>
      <pubDate>Sat, 19 Dec 2026 08:00:00 GMT</pubDate>
    </item>
  </channel>
</rss>
"""


def _nguon_mock():
    """A registry object for a mocked run; this never changes the YAML file."""
    s = next(x for x in sr.tai_nguon() if x.source_id == "uae_google_news")
    s.enabled = True
    s.api_endpoint = ""
    s.queries = ["UAE economy", "UAE banking"]
    s.params = dict(s.params, filter_policy="off", max_age_hours=48, max_items_per_feed=5)
    return s


def _chay_mock(tmp_path, s, fetcher):
    return us.thu_thap(
        env={}, http_get=fetcher, nguon=[s], lich_su=dedup.LichSu(),
        duong_dan_trang_thai=str(tmp_path / "status.json"), bay_gio=BAY_GIO,
        in_log=lambda *_: None,
    )


# ---------- URL builder ----------
def test_url_builder_tao_truy_van_24h_va_locale_ma_khong_goi_mang():
    url = us.xay_url_google_news("UAE economy & banking")
    p = urlsplit(url)
    q = parse_qs(p.query)
    assert p.scheme == "https" and p.netloc == "news.google.com" and p.path == "/rss/search"
    assert q["q"] == ["(UAE economy & banking) when:24h"]
    assert q["hl"] == ["en-AE"] and q["gl"] == ["AE"] and q["ceid"] == ["AE:en"]
    assert "when%3A24h" in url
    da_co_gio = parse_qs(urlsplit(us.xay_url_google_news("UAE economy when:7d")).query)
    assert da_co_gio["q"] == ["(UAE economy when:7d)"]


def test_adapter_tao_nhieu_url_va_feed_top_khi_khong_co_query():
    ad = us.GoogleNewsRssAdapter(queries=["UAE economy", "Dubai economy"])
    urls = ad.urls()
    assert len(urls) == 2
    assert [parse_qs(urlsplit(u).query)["q"][0] for u in urls] == [
        "(UAE economy) when:24h", "(Dubai economy) when:24h"
    ]
    top = us.GoogleNewsRssAdapter(params={"hl": "en", "gl": "AE", "ceid": "AE:en"})
    top_url = urlsplit(top.urls()[0])
    assert top_url.path == "/rss" and "q" not in parse_qs(top_url.query)


def test_placeholder_16_query_tao_16_url_offline():
    s = next(x for x in sr.tai_nguon() if x.source_id == "uae_google_news")
    ad = us.GoogleNewsRssAdapter(s.api_endpoint, queries=s.queries, params=s.params)
    urls = ad.urls()
    assert len(urls) == 16
    assert all(parse_qs(urlsplit(u).query)["gl"] == ["AE"] for u in urls)
    assert all("when%3A24h" in u for u in urls)


# ---------- RSS parser ----------
def test_parser_doc_tieu_de_publisher_gio_va_giu_link_chuyen_tiep():
    tin, bo = us.GoogleNewsRssAdapter().phan_tich(RSS_MOCK)
    assert len(tin) == 2 and bo == 2
    t = tin[0]
    assert t.title == "UAE central bank cuts interest rates & lifts growth outlook"
    assert t.source_name == "Publisher & Co"
    assert t.published_at == "2026-12-19T06:00:00+00:00"
    assert t.time_basis == "published" and t.link_suy_ra is False
    assert t.link.startswith("https://news.google.com/rss/articles/ABC123?")
    assert t.story_id.startswith("gnr:") and len(t.story_id) == len("gnr:") + 16
    # Google's description contains related links, not an article summary.
    assert t.summary == "" and "Related story" not in t.title


def test_story_id_on_dinh_khi_bo_query_theo_doi():
    a = us.GoogleNewsRssAdapter().phan_tich(RSS_MOCK)[0][0]
    khac = RSS_MOCK.replace("ABC123?oc=5&amp;hl=en-AE&amp;gl=AE", "ABC123?hl=en-US")
    b = us.GoogleNewsRssAdapter().phan_tich(khac)[0][0]
    assert a.story_id == b.story_id
    assert a.link != b.link


def test_parser_dung_gio_cap_nhat_khi_khong_co_gio_dang():
    entry = {
        "title": "UAE markets update", "link": "https://news.google.com/rss/articles/UPDATE1",
        "updated": "Sat, 19 Dec 2026 09:00:00 GMT",
        "source": {"title": "Market Desk"},
    }
    feed = {"feed": {"title": "UAE"}, "entries": [entry]}
    tin, bo = us.GoogleNewsRssAdapter().phan_tich(feed)
    assert bo == 0 and tin[0].published_at == "2026-12-19T09:00:00+00:00"
    assert tin[0].time_basis == "updated"


def test_parser_chi_giu_mo_ta_ngan_khi_khong_phai_related_links():
    entry = {
        "title": "UAE banks update", "link": "https://news.google.com/rss/articles/SUMMARY1",
        "summary": "<p>UAE banks &amp; markets <b>update</b>.</p>",
        "source": {"title": "Market Desk"},
    }
    feed = {"feed": {"title": "UAE"}, "entries": [entry]}
    tin, _ = us.GoogleNewsRssAdapter().phan_tich(feed)
    assert tin[0].summary == "UAE banks & markets update."
    assert us._thanh_tin_kho(tin[0])["source_type"] == "google_news"


def test_parser_gioi_han_so_bai_moi_feed():
    ad = us.GoogleNewsRssAdapter(params={"max_items_per_feed": 1})
    tin, _ = ad.phan_tich(RSS_MOCK)
    assert len(tin) == 1


def test_parser_bao_loi_cau_truc_thay_vi_im_lang():
    for raw in ("", "not an rss document", {"unexpected": 1}):
        with pytest.raises(us.NguonLoi) as e:
            us.GoogleNewsRssAdapter().phan_tich(raw)
        assert e.value.loai == "cau_truc"


# ---------- Mocked collection through the existing UAE pipeline ----------
def test_thu_thap_google_rss_hai_query_khu_trung_va_giu_source_type(tmp_path):
    calls = []

    def fetcher(url):
        calls.append(url)
        return 200, RSS_MOCK.encode("utf-8")

    items, rejected, tk = _chay_mock(tmp_path, _nguon_mock(), fetcher)
    assert len(calls) == 2 and all("when%3A24h" in u for u in calls)
    assert len(items) == 2 and tk["tai_ve"] == 4 and tk["trung_lo"] == 2
    assert {i["source"] for i in items} == {"Publisher & Co", "Property Daily"}
    assert all(i["source_id"] == "uae_google_news" for i in items)
    assert all(i["source_type"] == "google_news" for i in items)
    assert all(i["content_rights"] == "metadata_only" for i in items)
    assert all(i["summary_en"] == "" for i in items)
    assert tk["nguon"]["uae_google_news"]["so_feed"] == 2
    assert len(rejected) == 2


def test_mot_feed_loi_khong_lam_mat_feed_khac(tmp_path):
    def fetcher(url):
        if "banking" in url:
            return 503, b"unavailable"
        return 200, RSS_MOCK

    items, _, tk = _chay_mock(tmp_path, _nguon_mock(), fetcher)
    assert len(items) == 2
    tt = tk["nguon"]["uae_google_news"]
    assert tt["trang_thai"] == sr.ACTIVE and tt["so_feed"] == 1
    assert tt["canh_bao"] and "503" in tt["canh_bao"][0]


def test_tat_ca_feed_loi_ghi_trang_thai_nguon(tmp_path):
    items, _, tk = _chay_mock(tmp_path, _nguon_mock(), lambda _: (403, b"forbidden"))
    assert items == []
    tt = tk["nguon"]["uae_google_news"]
    assert tt["trang_thai"] == "LOI" and "403" in tt["loi"]


def test_nguon_google_disabled_khong_duoc_goi_http_du_da_co_adapter(tmp_path):
    s = next(x for x in sr.tai_nguon() if x.source_id == "uae_google_news")
    assert s.enabled is False and s.api_endpoint == ""
    assert s.trang_thai({}) == sr.DISABLED
    assert us.ADAPTERS[s.source_id] is us.GoogleNewsRssAdapter
    calls = []

    def fetcher(url):
        calls.append(url)
        raise AssertionError("disabled source must not fetch")

    items, _, tk = _chay_mock(tmp_path, s, fetcher)
    assert items == [] and calls == []
    assert tk["nguon"]["uae_google_news"]["trang_thai"] == sr.DISABLED


# ---------- HTTP reader is mockable and never parse-a-URL implicitly ----------
def test_http_get_rss_dung_response_mock(monkeypatch):
    calls = []

    class Response:
        status_code = 200
        content = RSS_MOCK.encode("utf-8")

    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        return Response()

    monkeypatch.setattr(requests, "get", fake_get)
    ma, raw = us.http_get_rss("https://news.google.com/rss/search?q=mock", thu_lai=0)
    assert ma == 200 and raw == RSS_MOCK.encode("utf-8")
    assert len(calls) == 1
    assert "rss+xml" in calls[0][1]["headers"]["Accept"]

# -*- coding: utf-8 -*-
"""Offline tests for publisher-owned sitemap/RSS metadata adapters."""
from datetime import datetime

import source_registry as sr
import uae_metadata as um
import uae_sources as us
from tools import backfill_uae_live as live


def _source(source_id):
    return next(s for s in sr.tai_nguon() if s.source_id == source_id)


def test_lastmod_is_not_publication_and_image_caption_is_not_headline():
    source = _source("uae_gulf_news")
    raw = b"""<urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'
      xmlns:image='http://www.google.com/schemas/sitemap-image/1.1'>
      <url><loc>https://gulfnews.com/uae/example-1.500767060</loc>
      <lastmod>2026-12-21T12:39:13+04:00</lastmod>
      <image:image><image:title>Image caption, not the article title</image:title></image:image>
      </url></urlset>"""
    tin, tk = um.doc_sitemap(raw, source, "2026-12-01")
    assert len(tin) == 1
    it = tin[0]
    assert it.title == ""
    assert it.published_at == ""
    assert it.published_date == ""
    assert it.time_basis == "updated"
    assert it.updated_at == "2026-12-21T08:39:13+00:00"
    assert it.summary == ""
    assert tk["thieu_ngay_dang"] == 1
    assert tk["thieu_tieu_de"] == 1


def test_explicit_news_publication_date_beats_later_lastmod():
    source = _source("uae_wam_latest")
    raw = b"""<urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'
      xmlns:news='http://www.google.com/schemas/sitemap-news/0.9'>
      <url><loc>https://www.wam.ae/en/article/abc-example</loc>
      <lastmod>2026-12-21T22:34:56+04:00</lastmod>
      <news:news><news:publication_date>2026-12-01T10:00:00+04:00</news:publication_date>
      <news:title>Original headline</news:title></news:news></url></urlset>"""
    tin, tk = um.doc_sitemap(raw, source)
    it = tin[0]
    assert it.title == "Original headline"
    assert it.published_at == "2026-12-01T06:00:00+00:00"
    assert it.time_basis == "published"
    assert it.updated_at == "2026-12-21T18:34:56+00:00"
    assert tk["thieu_ngay_dang"] == 0


def test_explicit_date_only_publication_does_not_invent_midnight():
    source = _source("uae_wam_latest")
    raw = b"""<urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'
      xmlns:news='http://www.google.com/schemas/sitemap-news/0.9'>
      <url><loc>https://www.wam.ae/en/article/abc-date-only</loc>
      <news:news><news:publication_date>2026-12-01</news:publication_date>
      <news:title>Date only story</news:title></news:news></url></urlset>"""
    tin, _ = um.doc_sitemap(raw, source)
    it = tin[0]
    assert it.published_at == ""
    assert it.published_date == "2026-12-01"
    assert it.time_precision == "date"
    archive_it = us._thanh_tin_kho(it)
    assert archive_it["time"] == "01/12/2026"
    assert archive_it["published_date"] == "2026-12-01"


def test_daily_sitemap_date_is_opt_in_not_assumed():
    source = _source("uae_gulf_news")
    raw = b"""<urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'>
      <url><loc>https://gulfnews.com/uae/example-1.500767060</loc>
      <title>Headline from a direct title element</title></url></urlset>"""
    tin, _ = um.doc_sitemap(raw, source, "2026-12-01")
    assert tin[0].published_date == ""
    assert tin[0].time_basis == "unknown"
    tin_opt, _ = um.doc_sitemap(raw, source, "2026-12-01", dung_ngay_sitemap=True)
    assert tin_opt[0].published_date == "2026-12-01"
    assert tin_opt[0].time_precision == "date"


def test_rss_updated_only_and_description_are_not_persisted_as_publication():
    source = _source("uae_emirates247_trending")
    raw = b"""<rss version='2.0'><channel><title>UAE</title>
      <item><title>RSS headline</title>
      <link>https://www.emirates247.com/business/example/8311</link>
      <updated>Mon, 21 Dec 2026 10:00:00 GMT</updated>
      <description>Full article body must not be copied</description></item>
      </channel></rss>"""
    tin, tk = um.doc_rss(raw, source)
    it = tin[0]
    assert it.published_at == ""
    assert it.time_basis == "updated"
    assert it.updated_at == "2026-12-21T10:00:00+00:00"
    assert it.summary == ""
    assert it.sections == ["business"]
    assert tk["thieu_ngay_dang"] == 1


def test_same_publisher_api_can_fill_only_missing_metadata():
    source = _source("uae_gulf_news")
    sitemap = b"""<urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'>
      <url><loc>https://gulfnews.com/uae/example-1.500767060</loc>
      <lastmod>2026-12-21T12:39:13+04:00</lastmod></url></urlset>"""
    tin, _ = um.doc_sitemap(sitemap, source)
    published_ms = int(datetime.fromisoformat("2026-12-01T06:11:16+00:00").timestamp() * 1000)
    api_raw = {"items": [{"story": {
        "id": "1.500767060", "headline": "API original headline",
        "slug": "uae/example-1.500767060", "first-published-at": published_ms,
        "subheadline": "This API excerpt is not copied by sitemap enrichment",
    }}]}
    api_tin = um.tin_json_de_quy(source, api_raw)
    enriched, tk = um.giau_metadata(tin, api_tin)
    it = enriched[0]
    assert it.title == "API original headline"
    assert it.published_at == "2026-12-01T06:11:16+00:00"
    assert it.time_basis == "published"
    assert it.summary == ""
    assert tk["da_giau_tieu_de"] == 1
    assert tk["da_giau_ngay_dang"] == 1


def test_gulf_linked_story_update_timestamp_cannot_enrich_publication():
    source = _source("uae_gulf_news")
    link = "https://gulfnews.com/uae/example-1.500767060"
    sitemap = f"""<urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'>
      <url><loc>{link}</loc><lastmod>2026-12-21T12:39:13+04:00</lastmod></url>
      </urlset>""".encode()
    api_raw = {"items": [{"story": {
        "id": "root", "headline": "Root story", "slug": "uae/root-1.500700000",
        "first-published-at": 1796000000000,
        "linked-stories": {"linked": {
            "story-content-id": "linked", "headline": "Linked story",
            "slug": "uae/example-1.500767060", "url": link,
            "last-published-at": 1797000000000,
            "updated-at": 1797000000000,
        }},
    }}]}
    api_tin = um.tin_json_de_quy(source, api_raw)
    linked = next(t for t in api_tin if t.link == link)
    assert linked.published_at == ""
    assert linked.time_basis == "updated"
    enriched, _ = um.giau_metadata(um.doc_sitemap(sitemap, source)[0], api_tin)
    assert enriched[0].published_at == ""
    assert enriched[0].time_basis == "updated"


def test_naive_emirates_api_date_is_not_used_for_historical_enrichment():
    source = _source("uae_emirates247_trending")
    sitemap = b"""<urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'>
      <url><loc>https://www.emirates247.com/uae/example/8311</loc>
      <lastmod>2026-12-01T00:49:00+04:00</lastmod></url></urlset>"""
    tin, _ = um.doc_sitemap(sitemap, source)
    api_raw = {"posts": [{
        "title": "Emirates headline", "url": "https://www.emirates247.com/uae/example/8311",
        "pubDate": "2026-12-01T00:49:00",
    }]}
    api_tin = um.tin_json_de_quy(source, api_raw)
    assert api_tin[0].published_at == ""
    assert api_tin[0].time_basis == "unknown"
    enriched, _ = um.giau_metadata(tin, api_tin)
    assert enriched[0].title == "Emirates headline"
    assert enriched[0].published_at == ""
    assert enriched[0].published_date == ""


def test_pipeline_rejects_lastmod_only_sitemap_item(tmp_path, monkeypatch):
    monkeypatch.setattr(live.archive, "DATA_DIR", str(tmp_path / "data"))
    source = _source("uae_gulf_news")
    source.params = dict(source.params or {})
    source.params["filter_policy"] = "off"
    source.params["exclude_sections"] = []
    source.params["sitemap"] = {
        "index": "https://gulfnews.com/sitemap.xml",
        "daily": "https://gulfnews.com/sitemap/sitemap-daily-{date}.xml",
    }

    def json_get(_url):
        return 200, {"items": []}

    index = b"""<sitemapindex xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'>
      <sitemap><loc>https://gulfnews.com/sitemap/sitemap-daily-2026-12-01.xml</loc></sitemap>
      </sitemapindex>"""
    urlset = b"""<urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'>
      <url><loc>https://gulfnews.com/uae/example-1.500767060</loc>
      <title>Headline without a publication timestamp</title>
      <lastmod>2026-12-21T12:39:13+04:00</lastmod></url></urlset>"""

    def xml_get(url):
        if url == source.params["sitemap"]["index"]:
            return 200, index
        if url == "https://gulfnews.com/sitemap/sitemap-daily-2026-12-01.xml":
            return 200, urlset
        raise AssertionError("unexpected request: " + url)

    theo_ngay, tk = live.thu_thap_live(
        "2026-12-01", "2026-12-01", http_get=json_get, http_get_xml=xml_get,
        nguon=[source], env={}, in_log=lambda _: None,
    )
    assert theo_ngay == {}
    assert tk["thieu_ngay_dang"] == 1


def test_pipeline_dem_thieu_tieu_de_va_ngay_dang_doc_lap(tmp_path, monkeypatch):
    monkeypatch.setattr(live.archive, "DATA_DIR", str(tmp_path / "data"))
    source = _source("uae_gulf_news")
    source.params = dict(source.params or {})
    source.params.update({"filter_policy": "off", "exclude_sections": []})
    source.params["sitemap"] = {
        "index": "https://gulfnews.com/sitemap.xml",
        "daily": "https://gulfnews.com/sitemap/sitemap-daily-{date}.xml",
    }

    def json_get(_url):
        return 200, {"items": []}

    index = b"""<sitemapindex xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'>
      <sitemap><loc>https://gulfnews.com/sitemap/sitemap-daily-2026-12-01.xml</loc></sitemap>
      </sitemapindex>"""
    urlset = b"""<urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'>
      <url><loc>https://gulfnews.com/uae/example-1.500767060</loc>
      <lastmod>2026-12-21T12:39:13+04:00</lastmod></url></urlset>"""

    def xml_get(url):
        if url == source.params["sitemap"]["index"]:
            return 200, index
        if url == "https://gulfnews.com/sitemap/sitemap-daily-2026-12-01.xml":
            return 200, urlset
        raise AssertionError("unexpected request: " + url)

    theo_ngay, tk = live.thu_thap_live(
        "2026-12-01", "2026-12-01", http_get=json_get, http_get_xml=xml_get,
        nguon=[source], env={}, in_log=lambda _: None,
    )
    assert theo_ngay == {}
    assert tk["thieu_tieu_de"] == 1
    assert tk["thieu_ngay_dang"] == 1


def test_backfill_never_calls_robots_disallowed_emirates_api(tmp_path, monkeypatch):
    monkeypatch.setattr(live.archive, "DATA_DIR", str(tmp_path / "data"))
    source = _source("uae_emirates247_trending")
    api_urls = []

    def json_get(url):
        api_urls.append(url)
        raise AssertionError("must not call /api")

    def xml_get(_url):
        return 404, b"not found"

    _theo_ngay, tk = live.thu_thap_live(
        "2026-12-01", "2026-12-01", http_get=json_get, http_get_xml=xml_get,
        nguon=[source], env={}, in_log=lambda _: None,
    )
    assert api_urls == []
    assert tk["bo_qua_robots"] == 1
    assert tk["nguon"][source.source_id]["api_skipped"] is True


def test_only_official_publisher_hosts_are_accepted():
    source = _source("uae_gulf_news")
    raw = b"""<urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'>
      <url><loc>https://evil.example/uae/story-1.500767060</loc>
      <title>Not publisher metadata</title></url></urlset>"""
    tin, tk = um.doc_sitemap(raw, source)
    assert tin == []
    assert tk["bo_qua"] == 1


def test_khaleej_news_sitemap_uses_only_explicit_news_metadata():
    source = _source("uae_khaleej_times")
    raw = b"""<urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'
      xmlns:news='http://www.google.com/schemas/sitemap-news/0.9'
      xmlns:image='http://www.google.com/schemas/sitemap-image/1.1'>
      <url><loc>https://www.khaleejtimes.com/uae/example-story</loc>
      <lastmod>2026-12-21T19:27:50.472Z</lastmod>
      <image:image><image:title>Caption, not a headline</image:title></image:image>
      <news:news><news:publication_date>2026-12-01T10:00:00.000Z</news:publication_date>
      <news:title>Verified Khaleej headline</news:title></news:news></url></urlset>"""
    tin, tk = um.doc_sitemap(raw, source)
    assert len(tin) == 1
    it = tin[0]
    assert it.title == "Verified Khaleej headline"
    assert it.published_at == "2026-12-01T10:00:00+00:00"
    assert it.time_basis == "published"
    assert it.updated_at == "2026-12-21T19:27:50+00:00"
    assert it.summary == ""
    assert tk["thieu_tieu_de"] == 0 and tk["thieu_ngay_dang"] == 0


def test_news_sitemap_is_read_when_daily_index_is_unavailable():
    source = _source("uae_khaleej_times")
    source.params = dict(source.params or {})
    source.params["sitemap"] = dict(source.params["sitemap"])
    source.params["sitemap"]["daily"] = "https://www.khaleejtimes.com/sitemap/sitemap-daily-{date}.xml"
    news_url = source.params["sitemap"]["news_sitemap"]
    news_xml = b"""<urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'
      xmlns:news='http://www.google.com/schemas/sitemap-news/0.9'>
      <url><loc>https://www.khaleejtimes.com/uae/example-story</loc>
      <news:news><news:publication_date>2026-12-01T10:00:00.000Z</news:publication_date>
      <news:title>Verified Khaleej headline</news:title></news:news></url></urlset>"""
    requested = []

    def xml_get(url):
        requested.append(url)
        if url == news_url:
            return 200, news_xml
        return 403, b"blocked"

    tin, tk = um.thu_thap_sitemap(
        source, "2026-12-01", "2026-12-01", xml_get, in_log=lambda _: None,
    )
    assert len(tin) == 1 and tin[0].title == "Verified Khaleej headline"
    assert news_url in requested and news_url in tk["urls"]
    assert any(x["url"] == source.params["sitemap"]["index"] for x in tk["loi"])

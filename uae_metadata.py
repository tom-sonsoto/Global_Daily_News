# -*- coding: utf-8 -*-
"""Metadata-only historical adapters for the existing UAE publishers.

This module deliberately does not use Google News.  It reads the publishers'
own sitemap/RSS documents and can enrich a sitemap URL with metadata already
returned by that publisher's JSON API.  It never stores article bodies or RSS
Descriptions: a sitemap/RSS item has an empty summary even when the XML feed
contains a description.

The functions are offline parsers/orchestrators.  HTTP is injected by the
caller, which keeps tests and dry runs explicit about every request.

A sitemap URL or ``lastmod`` is discovery/modification metadata only.  It is
never, by itself, proof of the original publication timestamp or headline.
Only an explicit news publication date, RSS publication date, or verified
same-publisher API metadata can supply those fields.
"""
from __future__ import annotations

import hashlib
import io
import re
from datetime import datetime
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple
from urllib.parse import unquote, urlsplit

import dedup
import source_registry as sr
import uae_sources as us
from schema_migration import chuan_hoa_url

HttpGetXML = Callable[[str], Tuple[int, Any]]
Log = Callable[[str], None]

# A sitemap is attached to an existing source, not created as a new publisher.
# Keeping this mapping here also prevents two WAM/Emirates247 API entries from
# downloading the same monthly document twice.
SITEMAP_GROUPS = {
    "uae_gulf_news": "gulf-news",
    "uae_khaleej_times": "khaleej-times",
    "uae_wam_latest": "wam",
    "uae_emirates247_trending": "emirates247",
}


def _ten_the(tag: Any) -> str:
    return str(tag or "").rsplit("}", 1)[-1].lower()


def _con_truc(the: Any, ten: str) -> List[Any]:
    return [x for x in list(the or []) if _ten_the(x.tag) == ten]


def _con_dau_tien(the: Any, ten: str) -> Any:
    ds = _con_truc(the, ten)
    return ds[0] if ds else None


def _van_ban(the: Any) -> str:
    return "" if the is None or the.text is None else the.text.strip()


def _xml(raw: Any) -> Any:
    import xml.etree.ElementTree as ET

    if hasattr(raw, "getroot"):
        return raw.getroot()
    if isinstance(raw, (bytes, bytearray)):
        if not raw:
            raise us.NguonLoi("cau_truc", "nội dung XML rỗng")
        return ET.fromstring(bytes(raw))
    if isinstance(raw, str):
        if not raw.strip():
            raise us.NguonLoi("cau_truc", "nội dung XML rỗng")
        return ET.fromstring(raw.encode("utf-8"))
    raise us.NguonLoi("cau_truc", "phản hồi không phải XML")


def _doc_index(raw: Any) -> List[str]:
    root = _xml(raw)
    if _ten_the(root.tag) != "sitemapindex":
        raise us.NguonLoi("cau_truc", "không phải sitemap index")
    out: List[str] = []
    for node in _con_truc(root, "sitemap"):
        loc = _van_ban(_con_dau_tien(node, "loc"))
        if loc:
            out.append(loc)
    return out


def _ma_story(source_id: str, link: str) -> str:
    """Stable ID which also matches the IDs used by the existing adapters."""
    p = urlsplit(link)
    parts = [unquote(x) for x in p.path.split("/") if x]
    last = parts[-1] if parts else p.path
    if source_id == "uae_gulf_news":
        m = re.search(r"(1\.\d+)$", last)
        return "gn:" + (m.group(1) if m else hashlib.sha1(link.encode()).hexdigest()[:16])
    if source_id == "uae_khaleej_times":
        return "kt:" + hashlib.sha1(("kt|" + link).encode()).hexdigest()[:20]
    if source_id.startswith("uae_wam"):
        if len(parts) >= 2 and parts[-2] == "article":
            return "wam:" + last.split("-", 1)[0]
        return "wam:" + hashlib.sha1(link.encode()).hexdigest()[:16]
    if source_id.startswith("uae_emirates247"):
        m = re.search(r"(\d{3,})$", last)
        return "e247:" + (m.group(1) if m else hashlib.sha1(link.encode()).hexdigest()[:16])
    return hashlib.sha1(link.encode()).hexdigest()[:20]


def _sections_tu_url(link: str) -> List[str]:
    """URL path is metadata; it is useful for the existing section exclusions."""
    parts = [unquote(x).lower() for x in urlsplit(link).path.split("/") if x]
    if not parts:
        return []
    # Keep only path components which are actual section-like components.  In
    # particular, do not turn an article slug into a category.
    known = {
        "uae", "business", "world", "sport", "sports", "technology", "health",
        "entertainment", "lifestyle", "food", "travel", "opinion", "crime",
        "emergencies", "government", "markets", "banking", "energy", "property",
        "aviation", "corporate-news", "gn-focus", "living-in-uae", "why-dubai",
        "uae-guide", "dubai-it", "gallery", "videos", "kt-network", "friday",
    }
    return [x for x in parts[:2] if x in known]


def _tin_tu_url(
    source: sr.Source,
    link_nguyen: str,
    tieu_de: str = "",
    gio_dang: str = "",
    gio_cap_nhat: str = "",
    ngay_sitemap: str = "",
    tac_gia: str = "",
    muc: Optional[List[str]] = None,
    dung_ngay_sitemap: bool = False,
) -> Optional[us.TinTho]:
    """Build metadata without turning a modification time into a publication time.

    ``lastmod`` is retained only in ``updated_at``.  A sitemap's URL date is
    not assumed to be the article's original publication day: that semantics
    has not been verified for these publishers.  It can be enabled explicitly
    per source only after such semantics have been established.
    """
    link = chuan_hoa_url(link_nguyen)
    hosts = {
        "uae_gulf_news": ("gulfnews.com",),
        "uae_khaleej_times": ("khaleejtimes.com",),
        "uae_wam_latest": ("wam.ae",),
        "uae_wam_emirates": ("wam.ae",),
        "uae_emirates247_trending": ("emirates247.com",),
        "uae_emirates247_featured": ("emirates247.com",),
    }.get(source.source_id, ())
    if not link or not hosts or not us._host_hop_le(link, hosts):
        return None
    title = us.lam_sach_van_ban(tieu_de, 300)
    iso = us.doi_thoi_gian(gio_dang)
    updated = us.doi_thoi_gian(gio_cap_nhat)
    published_date = ""
    precision = "datetime"
    # Some feeds publish a date without a clock time.  Accept that only when
    # the field itself is explicitly a publication date, never from lastmod.
    if not iso and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(gio_dang or "").strip()):
        try:
            datetime.strptime(str(gio_dang).strip(), "%Y-%m-%d")
            published_date = str(gio_dang).strip()
            precision = "date"
        except ValueError:
            published_date = ""
    if iso or published_date:
        basis = "published"
    elif dung_ngay_sitemap and ngay_sitemap:
        # Opt-in only; the checked-in configurations leave this disabled.
        try:
            datetime.strptime(ngay_sitemap, "%Y-%m-%d")
        except (TypeError, ValueError):
            ngay_sitemap = ""
        if ngay_sitemap:
            published_date = ngay_sitemap
            basis = "published"
            precision = "date"
        elif updated:
            basis = "updated"
        else:
            basis = "unknown"
    elif updated:
        basis = "updated"
    else:
        basis = "unknown"
    return us.TinTho(
        source_id=source.source_id,
        source_name=source.source_name,
        story_id=_ma_story(source.source_id, link),
        title=title,
        link=link,
        summary="",  # intentional: no sitemap/RSS description is persisted
        author=us.lam_sach_van_ban(tac_gia, 120),
        published_at=iso,
        time_basis=basis,
        sections=muc if muc is not None else _sections_tu_url(link),
        link_suy_ra=False,
        published_date=published_date,
        time_precision=precision,
        updated_at=updated,
    )


def doc_sitemap(
    raw: Any, source: sr.Source, ngay_sitemap: str = "", dung_ngay_sitemap: bool = False
) -> Tuple[List[us.TinTho], Dict[str, int]]:
    """Parse a urlset sitemap without following any article links.

    Only ``news:title``/a direct article title is accepted.  ``image:title``
    is an image caption and is never mistaken for the news headline.
    """
    root = _xml(raw)
    if _ten_the(root.tag) != "urlset":
        raise us.NguonLoi("cau_truc", "không phải sitemap urlset")
    tin: List[us.TinTho] = []
    tk = {"muc": 0, "bo_qua": 0, "thieu_tieu_de": 0, "thieu_ngay_dang": 0}
    for node in _con_truc(root, "url"):
        tk["muc"] += 1
        link = _van_ban(_con_dau_tien(node, "loc"))
        if not link:
            tk["bo_qua"] += 1
            continue
        title = ""
        published = ""
        # Google News sitemap extension, when present.  Look only inside the
        # news element so image titles/captions cannot leak into the headline.
        for child in list(node):
            if _ten_the(child.tag) == "news":
                title = _van_ban(_con_dau_tien(child, "title"))
                published = _van_ban(_con_dau_tien(child, "publication_date"))
                break
        if not title:
            title = _van_ban(_con_dau_tien(node, "title"))
        item = _tin_tu_url(
            source, link, title, published, _van_ban(_con_dau_tien(node, "lastmod")), ngay_sitemap,
            dung_ngay_sitemap=dung_ngay_sitemap,
        )
        if item is None:
            tk["bo_qua"] += 1
            continue
        if not item.title:
            tk["thieu_tieu_de"] += 1
        if not _co_ngay_dang(item):
            tk["thieu_ngay_dang"] += 1
        tin.append(item)
    return tin, tk


def doc_rss(raw: Any, source: sr.Source) -> Tuple[List[us.TinTho], Dict[str, int]]:
    """Parse an official RSS feed, explicitly ignoring every Description."""
    import feedparser

    try:
        if isinstance(raw, (bytes, bytearray)):
            feed = feedparser.parse(io.BytesIO(bytes(raw)))
        elif isinstance(raw, str):
            feed = feedparser.parse(io.BytesIO(raw.encode("utf-8")))
        elif hasattr(raw, "get") and raw.get("entries") is not None:
            feed = raw
        else:
            raise us.NguonLoi("cau_truc", "phản hồi không phải RSS/XML")
    except us.NguonLoi:
        raise
    except Exception as e:
        raise us.NguonLoi("cau_truc", f"không đọc được RSS/XML: {str(e)[:160]}") from e
    entries = feed.get("entries") if hasattr(feed, "get") else getattr(feed, "entries", None)
    if not isinstance(entries, (list, tuple)):
        raise us.NguonLoi("cau_truc", "RSS không có entries")
    tin: List[us.TinTho] = []
    tk = {"muc": len(entries), "bo_qua": 0, "thieu_tieu_de": 0, "thieu_ngay_dang": 0}
    for entry in entries:
        if not hasattr(entry, "get"):
            tk["bo_qua"] += 1
            continue
        title = str(entry.get("title") or "")
        link = str(entry.get("link") or "")
        published, basis = us.doi_gio_rss(entry)
        # Do not read entry.summary/description at all.  This is important for
        # Emirates247, whose RSS descriptions can contain the full article.
        # An updated-only entry must not become a published_at value.
        gio_dang = published if basis == "published" else ""
        gio_cap_nhat = published if basis == "updated" else ""
        item = _tin_tu_url(
            source, link, title, gio_dang, gio_cap_nhat, "", str(entry.get("author") or ""), None
        )
        if item is None:
            tk["bo_qua"] += 1
            continue
        if not item.title:
            tk["thieu_tieu_de"] += 1
        if not _co_ngay_dang(item):
            tk["thieu_ngay_dang"] += 1
        tin.append(item)
    return tin, tk


def _canon(link: str) -> str:
    return chuan_hoa_url(link) or str(link or "")


def _co_ngay_dang(item: us.TinTho) -> bool:
    if item.time_basis != "published":
        return False
    return bool(item.published_at or (
        item.published_date and item.time_precision == "date"
    ))


def chi_muc_metadata(tin: Iterable[us.TinTho]) -> Dict[str, us.TinTho]:
    out: Dict[str, us.TinTho] = {}
    for item in tin:
        k = _canon(item.link)
        if k and (k not in out or (not out[k].title and item.title)):
            out[k] = item
    return out


def giau_metadata(
    tin: List[us.TinTho], api_tin: Iterable[us.TinTho]
) -> Tuple[List[us.TinTho], Dict[str, int]]:
    """Fill missing sitemap fields only from the same publisher's API data."""
    chi_muc = chi_muc_metadata(api_tin)
    tk = {"da_giau_tieu_de": 0, "da_giau_ngay_dang": 0, "van_thieu_tieu_de": 0, "van_thieu_ngay_dang": 0}
    for item in tin:
        other = chi_muc.get(_canon(item.link))
        if other is None:
            tk["van_thieu_tieu_de"] += 1 if not item.title else 0
            tk["van_thieu_ngay_dang"] += 0 if _co_ngay_dang(item) else 1
            continue
        if not item.title and other.title:
            item.title = other.title
            item.author = other.author or item.author
            tk["da_giau_tieu_de"] += 1
        if not _co_ngay_dang(item) and other.time_basis == "published" and _co_ngay_dang(other):
            item.published_at = other.published_at
            item.published_date = other.published_date
            item.time_basis = "published"
            item.time_precision = other.time_precision
            tk["da_giau_ngay_dang"] += 1
        if not item.title:
            tk["van_thieu_tieu_de"] += 1
        if not _co_ngay_dang(item):
            tk["van_thieu_ngay_dang"] += 1
    return tin, tk


def _co_mui_gio(giatri: Any) -> bool:
    # Epoch seconds/milliseconds là timestamp tuyệt đối, không phải chuỗi naive.
    if isinstance(giatri, (int, float)) or re.fullmatch(r"\d{9,14}", str(giatri or "").strip()):
        return True
    return bool(re.search(r"(?:Z|[+-]\d{2}:?\d{2})$", str(giatri or "").strip(), re.IGNORECASE))


def _lay_gio_api(b: Dict[str, Any]) -> Any:
    return us._lay(b, "publishTime", "pubDate", "publishedAt", "articleDate",
                   "first-published-at", "published-at", "first_published_at")


def _looks_like_story(x: Dict[str, Any]) -> bool:
    return bool((x.get("headline") or x.get("title")) and any(
        x.get(k) for k in ("slug", "url", "urlSlug", "permalinkPath", "link")
    ))


def tin_json_de_quy(source: sr.Source, raw: Any) -> List[us.TinTho]:
    """Read story objects nested in API responses (including linked_stories).

    This is used only to enrich sitemap URLs.  The normal pipeline continues to
    consume just its original top-level adapter items.
    """
    ad = us.ADAPTERS.get(source.source_id)
    if ad is None:
        return []
    ad = ad(source.api_endpoint)
    out: List[us.TinTho] = []

    def parse_one(b: Dict[str, Any]) -> None:
        try:
            if source.source_id == "uae_gulf_news":
                payload = {"items": [b]}
            elif source.source_id == "uae_khaleej_times":
                payload = {"data": [b]}
            elif source.source_id.startswith("uae_wam"):
                payload = {"sections": [{"articlesResult": {"items": [b]}}]}
            else:
                payload = {"posts": [b]}
            tin, _ = ad.phan_tich(payload)
            if source.source_id == "uae_gulf_news":
                # Enrichment cũng phải dùng cùng quy tắc lịch sử như API chính:
                # một linked-story chỉ có published-at/last-published-at không
                # đủ bằng chứng để trở thành ngày đăng đầu tiên.
                iso, co_so, updated = us.gulf_news_times(b, require_first=True)
                for t in tin:
                    t.published_at = iso
                    t.time_basis = co_so
                    t.updated_at = updated
            if source.source_id == "uae_emirates247_trending":
                raw_gio = _lay_gio_api(b)
                # Emirates trending pubDate có thể thiếu múi giờ.  Adapter
                # không suy UTC+4; lớp bảo vệ này giữ nguyên cho dữ liệu cũ.
                if raw_gio and not _co_mui_gio(raw_gio) and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(raw_gio).strip()):
                    for t in tin:
                        t.published_at = ""
                        t.time_basis = "unknown"
            out.extend(tin)
        except Exception:
            # A nested linked-story object is often partial.  It must not make
            # the valid top-level API response unusable.
            return

    def walk(x: Any) -> None:
        if isinstance(x, dict):
            if _looks_like_story(x):
                parse_one(x)
            for v in x.values():
                walk(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                walk(v)

    walk(raw)
    return out


def _template_urls(cfg: Dict[str, Any], tu_ngay: str, den_ngay: str) -> List[Tuple[str, str]]:
    """Build official URLs from the checked templates; no network access."""
    from datetime import timedelta

    start = datetime.strptime(tu_ngay, "%Y-%m-%d").date()
    end = datetime.strptime(den_ngay, "%Y-%m-%d").date()
    out: List[Tuple[str, str]] = []
    if cfg.get("daily"):
        d = start
        while d <= end:
            ds = d.isoformat()
            out.append((cfg["daily"].format(date=ds), ds))
            d += timedelta(days=1)
    if cfg.get("monthly"):
        seen = set()
        d = start
        while d <= end:
            key = (d.year, d.month)
            if key not in seen:
                seen.add(key)
                out.append((cfg["monthly"].format(year=d.year, month=f"{d.month:02d}"), ""))
            d += timedelta(days=1)
    return out


def _chon_loc_theo_khoang(locs: List[str], cfg: Dict[str, Any], tu_ngay: str, den_ngay: str) -> List[Tuple[str, str]]:
    wanted = _template_urls(cfg, tu_ngay, den_ngay)
    wanted_paths = {urlsplit(u).path: (u, d) for u, d in wanted}
    out: List[Tuple[str, str]] = []
    for loc in locs:
        p = urlsplit(loc).path
        if p in wanted_paths:
            out.append(wanted_paths[p])
    # Preserve template order and add any missing official URL.  This also
    # handles sitemap indexes which use a different query string/version.
    seen = {urlsplit(u).path for u, _ in out}
    out.extend((u, d) for u, d in wanted if urlsplit(u).path not in seen)
    return out


def thu_thap_sitemap(
    source: sr.Source,
    tu_ngay: str,
    den_ngay: str,
    http_get_xml: HttpGetXML,
    api_tin: Iterable[us.TinTho] = (),
    in_log: Log = print,
) -> Tuple[List[us.TinTho], Dict[str, Any]]:
    cfg = (source.params or {}).get("sitemap") or {}
    if not cfg:
        return [], {}
    tk: Dict[str, Any] = {
        "index": cfg.get("index", ""), "sitemaps": 0, "muc": 0, "bo_qua": 0,
        "thieu_tieu_de": 0, "thieu_ngay_dang": 0, "loi": [], "urls": [],
    }
    urls = _template_urls(cfg, tu_ngay, den_ngay)
    index_url = cfg.get("index", "")
    if index_url:
        try:
            ma, raw = http_get_xml(index_url)
            if ma == 200:
                locs = _doc_index(raw)
                urls = _chon_loc_theo_khoang(locs, cfg, tu_ngay, den_ngay)
                tk["index_ok"] = True
            else:
                tk["loi"].append({"url": index_url, "loi": f"HTTP {ma}"})
        except Exception as e:
            tk["loi"].append({"url": index_url, "loi": str(e)[:200]})
    # Some publishers expose a separate Google News urlset which contains
    # explicit news:title and news:publication_date fields.  It is useful only
    # for those explicit fields: lastmod, URL dates and image captions still
    # have no publication semantics.  Keep it as an additional urlset rather
    # than treating the index as though it were an RSS feed.
    news_sitemap = cfg.get("news_sitemap", "")
    if news_sitemap:
        seen_paths = {urlsplit(url).path for url, _ in urls}
        if urlsplit(news_sitemap).path not in seen_paths:
            urls.append((news_sitemap, ""))
    # A checked direct template remains a fallback if an index is temporarily
    # unavailable; it is still the same publisher's public sitemap.
    if not urls:
        tk["loi"].append({"url": index_url, "loi": "không tìm thấy sitemap trong khoảng ngày"})
        return [], tk
    all_tin: List[us.TinTho] = []
    for url, ngay_daily in urls:
        try:
            ma, raw = http_get_xml(url)
            if ma != 200:
                raise us.NguonLoi("http", f"HTTP {ma}")
            tin, st = doc_sitemap(
                raw, source, ngay_daily,
                dung_ngay_sitemap=bool(cfg.get("daily_date_is_publication", False)),
            )
            tk["sitemaps"] += 1
            tk["urls"].append(url)
            for k in ("muc", "bo_qua", "thieu_tieu_de", "thieu_ngay_dang"):
                tk[k] += st.get(k, 0)
            all_tin.extend(tin)
            in_log(f"  -> {source.source_id} sitemap: {url} ({len(tin)} mục)")
        except Exception as e:
            tk["loi"].append({"url": url, "loi": str(e)[:200]})
            in_log(f"  ❌ {source.source_name} sitemap {url}: {e}")
    all_tin, enrich_tk = giau_metadata(all_tin, api_tin)
    tk["giau_metadata"] = enrich_tk
    return all_tin, tk


def thu_thap_rss(
    source: sr.Source,
    http_get_xml: HttpGetXML,
    api_tin: Iterable[us.TinTho] = (),
    in_log: Log = print,
) -> Tuple[List[us.TinTho], Dict[str, Any]]:
    urls = list((source.params or {}).get("rss") or [])
    tk: Dict[str, Any] = {
        "urls": [], "muc": 0, "bo_qua": 0, "thieu_tieu_de": 0,
        "thieu_ngay_dang": 0, "loi": [],
    }
    all_tin: List[us.TinTho] = []
    for url in urls:
        try:
            ma, raw = http_get_xml(url)
            if ma != 200:
                raise us.NguonLoi("http", f"HTTP {ma}")
            tin, st = doc_rss(raw, source)
            all_tin.extend(tin)
            tk["urls"].append(url)
            tk["muc"] += st["muc"]
            tk["bo_qua"] += st["bo_qua"]
            tk["thieu_tieu_de"] += st.get("thieu_tieu_de", 0)
            tk["thieu_ngay_dang"] += st.get("thieu_ngay_dang", 0)
            in_log(f"  -> {source.source_id} RSS: {url} ({len(tin)} mục, chỉ metadata)")
        except Exception as e:
            tk["loi"].append({"url": url, "loi": str(e)[:200]})
            in_log(f"  ❌ {source.source_name} RSS {url}: {e}")
    all_tin, enrich_tk = giau_metadata(all_tin, api_tin)
    tk["giau_metadata"] = enrich_tk
    return all_tin, tk

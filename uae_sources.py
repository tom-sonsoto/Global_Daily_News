# -*- coding: utf-8 -*-
"""
NGUỒN TIN UAE QUA API CÔNG KHAI CỦA BÁO VÀ ADAPTER RSS OFFLINE
===============================================================
Các adapter JSON dưới đây dùng endpoint mà chính website của hai báo dùng, người dùng cung cấp. Chúng KHÔNG có tài liệu
công khai: cấu trúc có thể đổi mà không báo trước. Vì vậy:

  * Mọi trường được đọc "phòng thủ" (thử nhiều tên trường, bỏ qua bài thiếu tiêu đề/link, đếm số bài bỏ qua).
  * Nếu API trả dữ liệu nhưng không đọc ra được bài nào -> ghi LỖI CẤU TRÚC vào trạng thái nguồn (không im lặng).
  * Mọi nguồn đi qua Source Registry (config/news_sources.yaml): chỉ nguồn ACTIVE mới được gọi, và có thể tắt khẩn
    cấp bằng biến môi trường NEWS_SOURCES_DISABLED=uae_gulf_news,uae_khaleej_times (không cần sửa code/commit).

BẢN QUYỀN: chỉ lưu SIÊU DỮ LIỆU — tiêu đề, đoạn mô tả ngắn (meta description, <= 300 ký tự), tác giả, giờ đăng,
tên báo và LINK VỀ BÀI GỐC. Không lưu, không hiển thị toàn văn. Tóm tắt tiếng Việt là bản tóm tắt AI từ chính
đoạn mô tả đó, luôn kèm tên báo và link gốc. Xem ghi chú `terms_status` của từng nguồn trong news_sources.yaml.

`GoogleNewsRssAdapter` là phần ADDITIVE OFFLINE cho Google News RSS: URL builder, đọc XML đã tải và test mock.
Nguồn `uae_google_news` vẫn DISABLED vì điều khoản feed chưa được xác nhận; adapter không resolve link chuyển tiếp
và chỉ giữ mô tả ngắn khi description không phải related-links của Google. Với nguồn này, `link` là redirect của
Google kèm tên nhà xuất bản, không được trình bày như URL bài gốc đã xác minh.

Luồng xử lý một lần chạy (`thu_thap`):
  tải -> đọc -> bỏ bài quá cũ -> khử trùng trong lần thu thập -> đối chiếu kho 14 ngày -> lọc theo tín hiệu
  đầu tư (bộ lọc Phase 2) -> trả về tin giữ lại + sổ tin bị loại (có lý do).
"""
from __future__ import annotations

import hashlib
import html
import io
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

import dedup
import source_registry as sr
from schema_migration import chuan_hoa_url

MUI_GIO_VN = ZoneInfo("Asia/Ho_Chi_Minh")
USER_AGENT = "DailyMarketIntelligenceBot/1.0 (+https://github.com/FTU-kudo/Daily_News_Updated_and_Email_Sent; metadata-only, links back to source)"
TOI_DA_MO_TA = 300
TIMEOUT_GIAY = 20


class NguonLoi(Exception):
    """Lỗi khi gọi/đọc một nguồn. `loai`: mang | http | json | rss | cau_truc."""

    def __init__(self, loai: str, thong_diep: str):
        super().__init__(f"[{loai}] {thong_diep}")
        self.loai = loai


@dataclass
class TinTho:
    source_id: str
    source_name: str
    story_id: str
    title: str
    link: str
    summary: str = ""
    author: str = ""
    published_at: str = ""          # ISO 8601 có múi giờ; rỗng nếu nguồn không cho biết
    time_basis: str = "published"   # "published" | "updated" | "unknown"
    sections: List[str] = field(default_factory=list)
    link_suy_ra: bool = False       # True nếu link được ghép từ slug (chưa kiểm chứng), không phải trường url của nguồn
    # Một ngày đăng chỉ dùng khi nguồn có trường publication date rõ ràng;
    # tuyệt đối không suy từ lastmod.  Trường này cho phép giữ ngày mà không
    # bịa giờ 00:00 cho một metadata chỉ có ngày.
    published_date: str = ""        # YYYY-MM-DD, time_precision=date
    time_precision: str = "datetime"  # "datetime" | "date"
    updated_at: str = ""            # lastmod/update timestamp, không phải ngày đăng


# ----------------------------------------------------------------------
# Tiện ích đọc dữ liệu
# ----------------------------------------------------------------------
_RE_THE_HTML = re.compile(r"<[^>]+>")


def lam_sach_van_ban(s: Any, toi_da: int = TOI_DA_MO_TA) -> str:
    """Bỏ thẻ HTML, giải mã entity, gộp khoảng trắng, cắt ở ranh giới từ (thêm '…' nếu bị cắt)."""
    t = html.unescape(_RE_THE_HTML.sub(" ", str(s or "")))
    t = " ".join(t.split())
    if len(t) <= toi_da:
        return t
    cat = t[:toi_da].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return cat + "…"


def doi_thoi_gian(v: Any) -> str:
    """Epoch (giây hoặc mili giây) hoặc chuỗi ISO -> ISO 8601 có múi giờ UTC. Không đọc được -> ''."""
    if v in (None, "", 0):
        return ""
    try:
        if isinstance(v, (int, float)) or (isinstance(v, str) and re.fullmatch(r"\d{9,14}", v.strip())):
            x = float(v)
            if x > 1e11:             # mili giây
                x /= 1000.0
            return datetime.fromtimestamp(x, tz=timezone.utc).isoformat(timespec="seconds")
        t = datetime.fromisoformat(str(v).strip().replace("Z", "+00:00"))
        if t.tzinfo is None:
            return ""
        return t.astimezone(timezone.utc).isoformat(timespec="seconds")
    except (ValueError, OverflowError, OSError):
        return ""


def _doi_gio_rss_chuoi(v: Any) -> str:
    """Đọc pubDate RFC 2822 của RSS (vd. 'Sat, 19 Dec 2026 06:00:00 GMT')."""
    if v in (None, ""):
        return ""
    try:
        dt = parsedate_to_datetime(str(v).strip())
        if dt.tzinfo is None:
            # RSS date không múi giờ được RSS 2.0 quy ước là UTC; không tự gán giờ địa phương.
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat(timespec="seconds")
    except (TypeError, ValueError, OverflowError):
        return doi_thoi_gian(v)


def doi_gio_rss(entry: Any) -> Tuple[str, str]:
    """Trả (ISO UTC, 'published'|'updated') từ một entry feedparser đã đọc sẵn.

    Hàm nhận entry/dict, KHÔNG nhận URL và không bao giờ tự tải feed. Ưu tiên giờ đăng;
    chỉ dùng giờ cập nhật khi entry không có giờ đăng.
    """
    for ten, co_so in (("published", "published"), ("updated", "updated")):
        iso = _doi_gio_rss_chuoi(entry.get(ten)) if hasattr(entry, "get") else ""
        if iso:
            return iso, co_so
        moc = entry.get(ten + "_parsed") if hasattr(entry, "get") else None
        if moc:
            try:
                dt = datetime(*moc[:6], tzinfo=timezone.utc)
                return dt.isoformat(timespec="seconds"), co_so
            except (TypeError, ValueError, OverflowError):
                pass
    return "", "published"


def sang_gio_vn(iso: str) -> str:
    """ISO có múi giờ -> 'dd/mm/yyyy HH:MM' giờ Việt Nam (định dạng của kho). Rỗng nếu không đọc được."""
    try:
        return datetime.fromisoformat(iso).astimezone(MUI_GIO_VN).strftime("%d/%m/%Y %H:%M")
    except (ValueError, TypeError):
        return ""


def _lay(d: Any, *khoa: str) -> Any:
    """Giá trị đầu tiên khác rỗng theo danh sách tên trường."""
    if not isinstance(d, dict):
        return None
    for k in khoa:
        v = d.get(k)
        if v not in (None, "", [], {}):
            return v
    return None


def _host_hop_le(link: str, cac_host: Tuple[str, ...]) -> bool:
    h = (urlsplit(link).hostname or "").lower()
    return any(h == x or h.endswith("." + x) for x in cac_host)


# ----------------------------------------------------------------------
# Bộ đọc (adapter) — cùng một giao diện: URL, phan_tich(raw) -> (tin, số_bài_bỏ_qua)
# ----------------------------------------------------------------------
class Adapter:
    source_id = ""
    source_name = ""
    base_url = ""
    hosts: Tuple[str, ...] = ()

    def __init__(self, endpoint: str):
        self.endpoint = endpoint

    def phan_tich(self, raw: Any) -> Tuple[List[TinTho], int]:       # pragma: no cover - lớp con cài đặt
        raise NotImplementedError

    def _dung_link(self, url_nguon: Any, slug: Any) -> Tuple[str, bool]:
        """Link bài: ưu tiên trường url của nguồn; nếu không có thì ghép base_url + slug (đánh dấu suy ra)."""
        u = str(url_nguon or "").strip()
        suy_ra = False
        if u:
            u = urljoin(self.base_url + "/", u)
        else:
            s = str(slug or "").strip()
            if not s:
                return "", False
            u = urljoin(self.base_url + "/", s.lstrip("/"))
            suy_ra = True
        if urlsplit(u).scheme not in ("http", "https") or not _host_hop_le(u, self.hosts):
            return "", False
        return chuan_hoa_url(u) or u, suy_ra


def gulf_news_times(
    story: Dict[str, Any], require_first: bool = False
) -> Tuple[str, str, str]:
    """Trả ``(ngày đăng, cơ sở, ngày cập nhật)`` của một story Gulf News.

    Với luồng đọc chung, ``published-at`` vẫn là fallback khi không có trường
    đầu tiên.  Với backfill lịch sử (`require_first=True`), chỉ chấp nhận
    ``first-published-at``: API có thể dùng ``published-at`` cho lần xuất bản
    lại của một live-blog, nên fallback đó không chứng minh ngày đăng đầu tiên.
    ``last-published-at``, ``updated-at`` và ``content-updated-at`` chỉ được
    trả như metadata cập nhật, không bao giờ được gán vào ``published_at``.
    """
    published = doi_thoi_gian(story.get("first-published-at"))
    if not published and not require_first:
        published = doi_thoi_gian(story.get("published-at"))
    updated = doi_thoi_gian(_lay(
        story, "last-published-at", "updated-at", "content-updated-at"
    ))
    if published:
        basis = "published"
    elif updated:
        basis = "updated"
    else:
        basis = "unknown"
    return published, basis, updated


class GulfNewsAdapter(Adapter):
    """https://gulfnews.com/api/v1/collections/trending-stories?limit=100  (kiểu Quintype: items[].story{...}).

    CẤU TRÚC CHƯA XÁC MINH ĐẦY ĐỦ: từ ảnh chụp chỉ thấy story{updated-at, seo{meta-keywords, meta-title,
    meta-description}, author-name, tags...}. Các trường headline/url/slug/published-at được thử theo tên phổ biến
    của Quintype; chạy `python -m tools.kiem_tra_nguon` trên máy có mạng để xác nhận trước khi tin tưởng.
    """
    source_id = "uae_gulf_news"
    source_name = "Gulf News"
    base_url = "https://gulfnews.com"
    hosts = ("gulfnews.com",)

    def phan_tich(self, raw: Any) -> Tuple[List[TinTho], int]:
        if not isinstance(raw, dict):
            raise NguonLoi("cau_truc", "phản hồi không phải đối tượng JSON")
        ds = raw.get("items")
        if ds is None and isinstance(raw.get("collection"), dict):
            ds = raw["collection"].get("items")
        if not isinstance(ds, list):
            raise NguonLoi("cau_truc", "không tìm thấy mảng 'items'")
        tin: List[TinTho] = []
        bo = 0
        for ph in ds:
            story = ph.get("story") if isinstance(ph, dict) and isinstance(ph.get("story"), dict) else ph
            if not isinstance(story, dict) or (isinstance(ph, dict) and ph.get("type") not in (None, "story")):
                bo += 1
                continue
            seo = story.get("seo") if isinstance(story.get("seo"), dict) else {}
            tieu_de = lam_sach_van_ban(_lay(story, "headline", "title") or _lay(seo, "meta-title", "meta_title"), 300)
            link, suy_ra = self._dung_link(_lay(story, "url", "story-url"), _lay(story, "slug"))
            if not tieu_de or not link:
                bo += 1
                continue
            iso, co_so, updated = gulf_news_times(story)
            if not iso and co_so == "updated":
                # Tương thích luồng thu thập thường: legacy vẫn lưu timestamp
                # cập nhật với time_basis='updated'.  Backfill và enrichment
                # gọi gulf_news_times(require_first=True) và ghi đè lại nên không
                # bao giờ kế thừa fallback này làm ngày đăng lịch sử.
                iso = updated
            ma = _lay(story, "id", "story-content-id") or (ph.get("id") if isinstance(ph, dict) else None) or link
            mo_ta = _lay(story, "subheadline") or _lay(seo, "meta-description", "meta_description")
            muc = [str(s.get("name") or s.get("display-name") or "") for s in (story.get("sections") or []) if isinstance(s, dict)]
            tin.append(TinTho(self.source_id, self.source_name, f"gn:{ma}", tieu_de, link,
                              lam_sach_van_ban(mo_ta), lam_sach_van_ban(story.get("author-name"), 120), iso,
                              co_so, [m for m in muc if m], suy_ra, updated_at=updated))
        return tin, bo


class KhaleejTimesAdapter(Adapter):
    """Đọc cả hai phản hồi công khai của Khaleej Times.

    Định dạng cũ: ``data`` là mảng story. Endpoint ``searchadvancestories``
    mới hơn trả ``data`` là object chứa ``stories``; mỗi story có thể có
    ``url`` trực tiếp, ``subheadline`` và epoch milliseconds cho ngày đăng.
    Khi không có ``url``, vẫn dùng base_url + slug và đánh dấu ``link_suy_ra``.
    """
    source_id = "uae_khaleej_times"
    source_name = "Khaleej Times"
    base_url = "https://www.khaleejtimes.com"
    hosts = ("khaleejtimes.com",)

    def phan_tich(self, raw: Any) -> Tuple[List[TinTho], int]:
        if not isinstance(raw, dict):
            raise NguonLoi("cau_truc", "phản hồi không phải đối tượng JSON")
        if raw.get("status") not in (None, "success", "ok", True):
            raise NguonLoi("cau_truc", f"status={raw.get('status')!r}, message={str(raw.get('message'))[:80]!r}")
        data = raw.get("data")
        ds = data.get("stories") if isinstance(data, dict) else data
        if not isinstance(ds, list):
            raise NguonLoi("cau_truc", "không tìm thấy mảng 'data' hoặc 'data.stories'")
        tin: List[TinTho] = []
        bo = 0
        for b in ds:
            if not isinstance(b, dict):
                bo += 1
                continue
            seo = b.get("seo") if isinstance(b.get("seo"), dict) else {}
            tieu_de = lam_sach_van_ban(_lay(b, "headline", "title") or _lay(seo, "meta_title", "meta-title"), 300)
            link, suy_ra = self._dung_link(_lay(b, "url", "story_url"), _lay(b, "slug"))
            if not tieu_de or not link:
                bo += 1
                continue
            iso, co_so = doi_thoi_gian(_lay(b, "first_published_at", "published_at")), "published"
            if not iso:
                iso, co_so = doi_thoi_gian(_lay(b, "last_published_at", "content_updated_at")), "updated"
            ma = _lay(b, "id", "story_content_id") or link
            muc = [str(s.get("name") or s.get("display_name") or "") for s in (b.get("sections") or []) if isinstance(s, dict)]
            mo_ta = _lay(seo, "meta_description", "meta-description") or _lay(b, "subheadline", "summary")
            tin.append(TinTho(self.source_id, self.source_name, f"kt:{ma}", tieu_de, link,
                              lam_sach_van_ban(mo_ta),
                              lam_sach_van_ban(b.get("author_name"), 120), iso, co_so if iso else "published",
                              [m for m in muc if m], suy_ra))
        return tin, bo


_RE_DAU_CHAM_DINH_LIEN = re.compile(r"(?<=[a-z0-9\)\"'])\.(?=[A-Z])")


def cat_mo_ta_bi_cat(s: Any) -> str:
    """Mô tả WAM bị nguồn cắt giữa chừng và kết thúc bằng '...' (vd. '...highlighted the importan...').

    Bỏ '...' và từ cuối (nhiều khả năng đã đứt giữa chữ), thêm '…' để người đọc biết là đoạn trích. Cũng tách chỗ
    dính liền kiểu 'families.Sheikh' (nguồn nối các đoạn mà không có khoảng trắng) để câu đọc được.
    """
    t = lam_sach_van_ban(s, 10_000)
    t = _RE_DAU_CHAM_DINH_LIEN.sub(". ", t)
    if t.endswith(("...", "…")):
        t = t.rstrip(".…").rstrip()
        t = t.rsplit(" ", 1)[0].rstrip(" ,;:-") if " " in t else t
        t += "…"
    return lam_sach_van_ban(t)


class WamAdapter(Adapter):
    """Emirates News Agency (WAM) — API JSON mà chính website wam.ae dùng:
        https://www.wam.ae/api/app/views/GetViewByUrl?url=en/list/latest-news
        https://www.wam.ae/api/app/views/GetViewByUrl?url=en/category/emirates-news

    Cấu trúc CHỈ thấy qua ảnh chụp màn hình người dùng gửi (chưa gọi được từ sandbox): {url, templatekey, language,
    sections:[{articlesResult:{paging{pageNumber,pageSize,hasNext}, items:[{id, title, subTitle, slug, articleDate
    (ISO có múi giờ +04:00), badge{text}|null, shortCode, urlSlug, media{...}, viewCount}]}}]}.
    Ảnh KHÔNG có trường url của bài: link = https://www.wam.ae/en/article/ + urlSlug là SUY RA theo dạng 'shortCode-slug'
    (chưa mở thử) — `python -m tools.kiem_tra_nguon --mo-link` kiểm tra bước này.
    `subTitle` là đoạn trích đã bị WAM cắt (~200 ký tự, kết thúc '...'), không phải toàn văn.
    `id` trong ảnh trông không đổi theo bài (số kiểu epoch 2021 trong khi articleDate là 2026), nên mã tin dùng
    `shortCode` (có trong urlSlug) và chỉ dùng `id` khi thiếu shortCode.
    """
    source_id = ""
    source_name = "WAM"
    base_url = "https://www.wam.ae"
    hosts = ("wam.ae",)
    nhan_mac_dinh = ""

    def phan_tich(self, raw: Any) -> Tuple[List[TinTho], int]:
        if not isinstance(raw, dict):
            raise NguonLoi("cau_truc", "phản hồi không phải đối tượng JSON")
        cac_phan = raw.get("sections")
        if not isinstance(cac_phan, list):
            raise NguonLoi("cau_truc", "không tìm thấy mảng 'sections'")
        tin: List[TinTho] = []
        bo = 0
        co_mang_items = False
        for ph in cac_phan:
            kq = ph.get("articlesResult") if isinstance(ph, dict) else None
            ds = kq.get("items") if isinstance(kq, dict) else None
            if not isinstance(ds, list):
                continue
            co_mang_items = True
            for b in ds:
                if not isinstance(b, dict):
                    bo += 1
                    continue
                tieu_de = lam_sach_van_ban(_lay(b, "title", "headline"), 300)
                ma_ngan = str(_lay(b, "shortCode") or "").strip()
                url_slug = str(_lay(b, "urlSlug") or "").strip()
                if not url_slug and ma_ngan and _lay(b, "slug"):
                    url_slug = f"{ma_ngan}-{_lay(b, 'slug')}"
                link, suy_ra = self._dung_link(_lay(b, "url", "link"), f"en/article/{url_slug}" if url_slug else "")
                if not tieu_de or not link:
                    bo += 1
                    continue
                iso = doi_thoi_gian(_lay(b, "articleDate", "publishedDate"))
                ma = ma_ngan or _lay(b, "id") or link
                badge = b.get("badge") if isinstance(b.get("badge"), dict) else {}
                nhan = str(_lay(badge, "text", "code") or self.nhan_mac_dinh or "")
                tin.append(TinTho(self.source_id, self.source_name, f"wam:{ma}", tieu_de, link,
                                  cat_mo_ta_bi_cat(_lay(b, "subTitle", "summary")), "", iso, "published",
                                  [nhan] if nhan else [], suy_ra))
        if not co_mang_items:
            raise NguonLoi("cau_truc", "không tìm thấy 'sections[].articlesResult.items'")
        return tin, bo


class WamLatestAdapter(WamAdapter):
    source_id = "uae_wam_latest"
    nhan_mac_dinh = "Latest news"


class WamEmiratesAdapter(WamAdapter):
    source_id = "uae_wam_emirates"
    nhan_mac_dinh = "Emirates news"


_RE_MA_CUOI_URL = re.compile(r"/(\d{3,})/?(?:[?#].*)?$")
_RE_NGAY_DANG = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class Emirates247Adapter(Adapter):
    """Emirates247 (emirates247.com) — hai API JSON mà chính website dùng:
        https://www.emirates247.com/api/trending           -> {"posts": [{title, url, image, section, author, pubDate}]}
        https://www.emirates247.com/api/featured-articles  -> {"articles": [{id, title, image, permalinkPath, sectionId,
                                                               sectionName, subSectionName, publishTime, isBreakingNews, ...}]}
    Cấu trúc CHỈ thấy qua ảnh chụp màn hình người dùng gửi (chưa gọi được từ sandbox). Hai điểm cần biết:
      * Cả hai feed KHÔNG có đoạn mô tả -> `summary` rỗng; tóm tắt tiếng Việt chỉ dựa vào tiêu đề (prompt xử lý trường hợp này).
      * `pubDate` của feed trending có thể KHÔNG kèm múi giờ (vd. "2026-12-20T08:31:00").
        Không tự gán UTC+4 cho giá trị thiếu múi giờ; chỉ chấp nhận ngày đăng khi trường nguồn rõ ràng.
        `publishTime` của feed featured có "+04:00" nên đáng tin hơn.
    Link: feed trending có `url` đầy đủ; feed featured chỉ có `permalinkPath` -> ghép https://www.emirates247.com/ + path
    (SUY RA, cùng dạng với url của feed trending). Mã tin = số cuối đường dẫn (vd. .../9007) để khử trùng chéo hai feed.
    """
    source_id = ""
    source_name = "Emirates247"
    base_url = "https://www.emirates247.com"
    hosts = ("emirates247.com",)
    khoa_danh_sach = ("posts", "articles", "data", "items")

    @staticmethod
    def _doi_gio(v: Any) -> str:
        """Chỉ trả timestamp đã có múi giờ; không suy UTC+4 cho giá trị naive."""
        return doi_thoi_gian(v)

    def phan_tich(self, raw: Any) -> Tuple[List[TinTho], int]:
        if not isinstance(raw, dict):
            raise NguonLoi("cau_truc", "phản hồi không phải đối tượng JSON")
        ds = next((raw[k] for k in self.khoa_danh_sach if isinstance(raw.get(k), list)), None)
        if ds is None:
            raise NguonLoi("cau_truc", "không tìm thấy mảng 'posts'/'articles'")
        tin: List[TinTho] = []
        bo = 0
        for b in ds:
            if not isinstance(b, dict):
                bo += 1
                continue
            tieu_de = lam_sach_van_ban(_lay(b, "title", "headline"), 300)
            url_nguon = _lay(b, "url", "link")
            duong = str(_lay(b, "permalinkPath", "path", "slug") or "").strip()
            link, suy_ra = self._dung_link(url_nguon, duong)
            if not tieu_de or not link:
                bo += 1
                continue
            m = _RE_MA_CUOI_URL.search(link)
            ma = m.group(1) if m else (_lay(b, "id") or link)
            raw_gio = _lay(b, "publishTime", "pubDate", "publishedAt")
            iso = self._doi_gio(raw_gio)
            ngay_dang = str(raw_gio or "").strip() if _RE_NGAY_DANG.fullmatch(str(raw_gio or "").strip()) else ""
            if ngay_dang:
                try:
                    datetime.strptime(ngay_dang, "%Y-%m-%d")
                except ValueError:
                    ngay_dang = ""
            basis = "published" if iso or ngay_dang else "unknown"
            muc = [str(x) for x in (_lay(b, "sectionName", "section"), _lay(b, "subSectionName")) if x]
            tin.append(TinTho(
                self.source_id, self.source_name, f"e247:{ma}", tieu_de, link, "",
                lam_sach_van_ban(_lay(b, "author"), 120), iso, basis, muc, suy_ra,
                published_date=ngay_dang, time_precision="date" if ngay_dang else "datetime",
            ))
        return tin, bo


class Emirates247TrendingAdapter(Emirates247Adapter):
    source_id = "uae_emirates247_trending"


class Emirates247FeaturedAdapter(Emirates247Adapter):
    source_id = "uae_emirates247_featured"


# ----------------------------------------------------------------------
# Google News RSS — offline adapter (không bật trong production)
# ----------------------------------------------------------------------
GOOGLE_NEWS_RSS = "https://news.google.com/rss"
GOOGLE_NEWS_RSS_SEARCH = GOOGLE_NEWS_RSS + "/search"
UAE_GOOGLE_NEWS_LOCALE = {"hl": "en-AE", "gl": "AE", "ceid": "AE:en"}


def xay_url_google_news(truy_van: str, hl: str = "en-AE", gl: str = "AE", ceid: str = "AE:en",
                        gio: Optional[int] = 24, endpoint: str = GOOGLE_NEWS_RSS_SEARCH) -> str:
    """Dựng URL tìm kiếm Google News RSS; chỉ tạo chuỗi, KHÔNG gọi mạng.

    `gio=24` thêm toán tử `when:24h` tương tự luồng Việt Nam. Để `gio=None` khi không muốn
    thêm bộ lọc thời gian. Tham số locale được giữ nguyên cấu hình; việc Google có thực sự
    hỗ trợ ấn bản UAE tiếng Anh hay không vẫn phải kiểm chứng riêng (hiện `verified: false`).
    """
    p = urlsplit(endpoint or GOOGLE_NEWS_RSS_SEARCH)
    tham_so = dict(parse_qsl(p.query, keep_blank_values=True))
    q = str(truy_van or "").strip()
    if q:
        if gio is not None:
            gio_int = int(gio)
            if gio_int <= 0:
                raise ValueError("gio phải dương hoặc None")
            if not re.search(r"\bwhen:\d+[hd]\b", q, re.IGNORECASE):
                q = f"({q}) when:{gio_int}h"
            else:
                q = f"({q})"
        tham_so["q"] = q
    else:
        tham_so.pop("q", None)
        if p.path.rstrip("/") == "/rss/search":
            p = p._replace(path=urlsplit(GOOGLE_NEWS_RSS).path)
    tham_so.update({"hl": hl, "gl": gl, "ceid": ceid})
    return urlunsplit((p.scheme, p.netloc, p.path, urlencode(tham_so), p.fragment))


# Bí danh tiếng Anh cho người dùng code mới; tên chính vẫn theo conventions của project.
google_news_rss_url = xay_url_google_news


def _ma_story_google(link: str) -> str:
    """Mã ổn định từ path của link chuyển tiếp Google, bỏ query theo dõi/locale."""
    p = urlsplit(link)
    khoa = p.path or link
    return "gnr:" + hashlib.sha1(("google-news|" + khoa).encode("utf-8")).hexdigest()[:16]


def _mo_ta_google_rss(entry: Any) -> str:
    """Chỉ lấy mô tả ngắn, loại bỏ related-links/HTML danh sách của Google News.

    Feed Google thật thường có description dạng <ol><li><a ...>; đó không phải mô tả
    bài gốc nên trả rỗng. Với description thật là một đoạn văn ngắn, vẫn làm sạch HTML
    và giới hạn 300 ký tự như các adapter UAE khác.
    """
    raw = html.unescape(str(entry.get("summary") or entry.get("description") or ""))
    if re.search(r"<(?:ol|ul|li|a|font)\b|news\.google\.com/rss/articles", raw, re.IGNORECASE):
        return ""
    sach = lam_sach_van_ban(raw)
    return re.sub(r"\s+([.,;:!?])", r"\1", sach)


class GoogleNewsRssAdapter(Adapter):
    """Đọc nội dung RSS Google News đã được HTTP layer tải về (test luôn là mock).

    Điểm khác với adapter JSON: mỗi nguồn có thể gồm nhiều truy vấn, nên `urls()` trả danh
    sách URL và `thu_thap` gọi từng URL. Parser chỉ nhận bytes/text đã có hoặc FeedParserDict;
    nó không gọi `feedparser.parse(url)`, nhờ vậy không thể vô tình thực hiện request khi test.

    Google RSS chỉ cung cấp tiêu đề, nhà xuất bản, giờ và link chuyển tiếp Google. Description
    thường là danh sách bài liên quan, nên chỉ giữ khi là một đoạn văn ngắn không related-links.
    Không resolve link chuyển tiếp hoặc đoán URL báo gốc trong adapter offline này.
    """

    source_id = "uae_google_news"
    source_name = "Google News RSS (UAE)"
    base_url = GOOGLE_NEWS_RSS
    hosts = ("news.google.com",)

    def __init__(self, endpoint: str = "", queries: Optional[List[str]] = None,
                 params: Optional[Dict[str, Any]] = None):
        super().__init__(endpoint or GOOGLE_NEWS_RSS_SEARCH)
        self.queries = [str(q).strip() for q in (queries or []) if str(q).strip()]
        self.params = dict(params or {})
        self.hl = str(self.params.get("hl") or UAE_GOOGLE_NEWS_LOCALE["hl"])
        self.gl = str(self.params.get("gl") or UAE_GOOGLE_NEWS_LOCALE["gl"])
        self.ceid = str(self.params.get("ceid") or UAE_GOOGLE_NEWS_LOCALE["ceid"])
        self.gio = self.params.get("when_hours", self.params.get("gio", 24))
        self.so_tin_moi_feed = max(1, int(self.params.get("max_items_per_feed", 5)))

    def urls(self) -> List[str]:
        """Danh sách URL cần đọc; không thực hiện request."""
        endpoint = self.endpoint
        if self.queries and urlsplit(endpoint).path.rstrip("/") in ("", "/rss"):
            endpoint = GOOGLE_NEWS_RSS_SEARCH
        if not self.queries:
            return [xay_url_google_news("", self.hl, self.gl, self.ceid, None, endpoint)]
        return [xay_url_google_news(q, self.hl, self.gl, self.ceid, self.gio, endpoint) for q in self.queries]

    def phan_tich(self, raw: Any) -> Tuple[List[TinTho], int]:
        import feedparser

        try:
            if isinstance(raw, (bytes, bytearray)):
                if not raw:
                    raise NguonLoi("cau_truc", "nội dung RSS rỗng")
                feed = feedparser.parse(io.BytesIO(bytes(raw)))
            elif isinstance(raw, str):
                if not raw.strip():
                    raise NguonLoi("cau_truc", "nội dung RSS rỗng")
                feed = feedparser.parse(io.BytesIO(raw.encode("utf-8")))
            elif hasattr(raw, "get") and raw.get("entries") is not None:
                feed = raw
            else:
                raise NguonLoi("cau_truc", "phản hồi không phải nội dung RSS/XML")
        except NguonLoi:
            raise
        except Exception as e:  # feedparser có thể ném lỗi giải mã XML
            raise NguonLoi("cau_truc", f"không đọc được RSS/XML: {str(e)[:160]}") from e

        entries = feed.get("entries") if hasattr(feed, "get") else getattr(feed, "entries", None)
        if not isinstance(entries, (list, tuple)):
            raise NguonLoi("cau_truc", "RSS không có mảng entries")
        thong_tin_feed = feed.get("feed") if hasattr(feed, "get") else getattr(feed, "feed", None)
        if not entries and (getattr(feed, "bozo", False) or not thong_tin_feed):
            raise NguonLoi("cau_truc", "không đọc được cấu trúc RSS/XML")

        tin: List[TinTho] = []
        bo = 0
        for entry in entries[:self.so_tin_moi_feed]:
            if not hasattr(entry, "get"):
                bo += 1
                continue
            tieu_de = lam_sach_van_ban(entry.get("title"), 300)
            link = str(entry.get("link") or "").strip()
            try:
                link_hop_le = (urlsplit(link).scheme in ("http", "https") and _host_hop_le(link, self.hosts))
            except ValueError:
                link_hop_le = False
            if not tieu_de or not link or not link_hop_le:
                bo += 1
                continue
            iso, co_so = doi_gio_rss(entry)
            nguon = entry.get("source")
            if hasattr(nguon, "get"):
                ten_bao = nguon.get("title") or ""
            else:
                ten_bao = nguon or ""
            ten_bao = lam_sach_van_ban(ten_bao, 120) or self.source_name
            tin.append(TinTho(
                source_id=self.source_id,
                source_name=ten_bao,
                story_id=_ma_story_google(link),
                title=tieu_de,
                link=link,
                summary=_mo_ta_google_rss(entry),  # bỏ related-links; chỉ giữ mô tả ngắn nếu có
                author=lam_sach_van_ban(entry.get("author"), 120),
                published_at=iso,
                time_basis=co_so if iso else "published",
                sections=[],
                link_suy_ra=False,
            ))
        return tin, bo


# Tên ngắn hơn cho code gọi adapter; cả hai đều là cùng implementation.
GoogleNewsAdapter = GoogleNewsRssAdapter


ADAPTERS: Dict[str, type] = {GulfNewsAdapter.source_id: GulfNewsAdapter, KhaleejTimesAdapter.source_id: KhaleejTimesAdapter,
                             WamLatestAdapter.source_id: WamLatestAdapter, WamEmiratesAdapter.source_id: WamEmiratesAdapter,
                             Emirates247TrendingAdapter.source_id: Emirates247TrendingAdapter,
                             Emirates247FeaturedAdapter.source_id: Emirates247FeaturedAdapter,
                             GoogleNewsRssAdapter.source_id: GoogleNewsRssAdapter}


# ----------------------------------------------------------------------
# Gọi HTTP (có thể thay bằng giả lập trong test)
# ----------------------------------------------------------------------
HttpGet = Callable[[str], Tuple[int, Any]]


def http_get_json(url: str, timeout: int = TIMEOUT_GIAY, thu_lai: int = 1, ngu: Callable[[float], None] = time.sleep) -> Tuple[int, Any]:
    """GET JSON. Chỉ thử lại khi lỗi mạng/5xx (1 lần). KHÔNG thử lại và KHÔNG tìm cách lách khi 401/403/429."""
    import requests
    loi = None
    for lan in range(thu_lai + 1):
        try:
            r = requests.get(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}, timeout=timeout)
        except requests.RequestException as e:
            loi = NguonLoi("mang", str(e)[:200])
        else:
            if r.status_code >= 500:
                loi = NguonLoi("http", f"HTTP {r.status_code}")
            else:
                try:
                    return r.status_code, r.json()
                except ValueError:
                    return r.status_code, None
        if lan < thu_lai:
            ngu(2.0)
    raise loi  # type: ignore[misc]


def http_get_rss(url: str, timeout: int = TIMEOUT_GIAY, thu_lai: int = 1,
                 ngu: Callable[[float], None] = time.sleep) -> Tuple[int, Any]:
    """GET nội dung RSS/XML và trả `(status, bytes)`; test thay hàm này bằng mock.

    Không dùng `feedparser.parse(url)`: tách HTTP khỏi parser giúp kiểm soát request và
    bảo đảm bộ đọc offline không tự gọi mạng. Không thử lại 401/403/429.
    """
    import requests
    loi = None
    for lan in range(thu_lai + 1):
        try:
            r = requests.get(
                url,
                headers={"User-Agent": USER_AGENT, "Accept": "application/rss+xml, application/xml, text/xml"},
                timeout=timeout,
            )
        except requests.RequestException as e:
            loi = NguonLoi("mang", str(e)[:200])
        else:
            if r.status_code >= 500:
                loi = NguonLoi("http", f"HTTP {r.status_code}")
            else:
                noi_dung = getattr(r, "content", None)
                if noi_dung is None:
                    noi_dung = r.text
                return r.status_code, noi_dung
        if lan < thu_lai:
            ngu(2.0)
    raise loi  # type: ignore[misc]


# ----------------------------------------------------------------------
# Điều phối một lần thu thập
# ----------------------------------------------------------------------
def nguon_bi_tat_khan_cap(env: Optional[Dict[str, str]] = None) -> set:
    import os
    env = os.environ if env is None else env
    return {x.strip() for x in (env.get("NEWS_SOURCES_DISABLED") or "").split(",") if x.strip()}


def api_bi_robots_chan(source: sr.Source) -> bool:
    """True khi registry đánh dấu endpoint API bị robots.txt disallow.

    Metadata sitemap/RSS vẫn có thể được dùng nếu cấu hình cho phép; không bao
    giờ gọi API chỉ vì source đang enabled.
    """
    return bool((source.params or {}).get("api_robots_disallowed", False))


def _dem_tin(tin: List[TinTho]) -> int:
    return len(tin)


def tim_chuyen_muc_bi_loai(t: TinTho, loai_muc: set) -> str:
    """Tìm chuyên mục bị loại theo tên hoặc đường dẫn do nhà xuất bản cung cấp.

    Một số API chỉ gán tên hẹp như ``IPL`` trong khi URL đã có tiền tố
    ``/sport/cricket/ipl``.  Chỉ đọc đường dẫn từ link đã được adapter kiểm
    tra host, không suy ra chuyên mục từ tiêu đề hoặc toàn văn bài.
    """
    for chuyen_muc in t.sections:
        if str(chuyen_muc).strip().lower() in loai_muc:
            return str(chuyen_muc)
    duong_dan = [x.lower() for x in urlsplit(t.link).path.strip("/").split("/") if x]
    return next((x for x in duong_dan if x in loai_muc), "")


def co_ngay_dang_luu(t: TinTho) -> bool:
    """Kiểm tra ngày đăng có thể dùng trong luồng thu thập thường.

    Luồng thường vẫn chấp nhận trường hợp legacy `time_basis='updated'` có một
    timestamp hợp lệ.  Ngược lại, backfill lịch sử chỉ chấp nhận `published`.
    Giá trị naive, rỗng hoặc `unknown` không được biến thành ngày đăng.
    """
    if t.time_precision == "date" and t.published_date:
        try:
            datetime.strptime(t.published_date, "%Y-%m-%d")
            return True
        except (TypeError, ValueError):
            return False
    if t.time_basis not in ("published", "updated") or not t.published_at:
        return False
    return bool(doi_thoi_gian(t.published_at))


def _thanh_tin_kho(t: TinTho, source_type: Optional[str] = None) -> Dict[str, Any]:
    """TinTho -> dict kiểu kho (+ các trường cộng thêm). Chưa có bản tóm tắt tiếng Việt."""
    source_type = source_type or ("google_news" if t.source_id == GoogleNewsRssAdapter.source_id else "api")
    category = next((s for s in t.sections if s.strip().lower() not in ("uae", "news")), "") or "UAE"
    if t.time_precision == "date" and t.published_date:
        try:
            hien_thi = datetime.strptime(t.published_date, "%Y-%m-%d").strftime("%d/%m/%Y")
        except ValueError:
            hien_thi = ""
    else:
        hien_thi = sang_gio_vn(t.published_at)
    it: Dict[str, Any] = {
        "time": hien_thi,
        "category": category,
        "title": t.title,
        "source": t.source_name,
        "summary": "",
        "summary_en": t.summary,
        "title_en": t.title,
        "link": t.link,
        "story_id": t.story_id,
        "market": "UAE",
        "country": "UAE",
        "published_at": t.published_at,
        "source_type": source_type,
        "content_rights": "metadata_only",
    }
    if t.published_date:
        it["published_date"] = t.published_date
    if t.time_precision != "datetime":
        it["time_precision"] = t.time_precision
    if t.updated_at:
        it["updated_at"] = t.updated_at
    # Chỉ Google cần source_id nội bộ để chọn filter_policy theo registry;
    # không thay schema/dict của các adapter JSON hiện có.
    if t.source_id == GoogleNewsRssAdapter.source_id:
        it["source_id"] = t.source_id
    if t.author:
        it["author"] = t.author
    if t.time_basis != "published":
        it["time_basis"] = t.time_basis
    if t.link_suy_ra:
        it["link_suy_ra"] = 1
    return it


def _doc_mot_nguon(ad: Adapter, fetcher: HttpGet) -> Tuple[List[TinTho], int, List[str], int]:
    """Đọc một nguồn và trả `(tin, bỏ_qua, cảnh_báo, số_feed)`.

    Adapter JSON giữ nguyên một request. Google News RSS có thể có nhiều query: một feed
    lỗi được ghi cảnh báo và các feed khác vẫn được xử lý; nếu tất cả feed lỗi thì ném lỗi
    đầu tiên để điều phối ghi trạng thái nguồn như các nguồn hiện có.
    """
    if not isinstance(ad, GoogleNewsRssAdapter):
        ma, raw = fetcher(ad.endpoint)
        if ma != 200:
            raise NguonLoi("http", f"HTTP {ma} (không thử lách; kiểm tra điều khoản/quyền truy cập của nguồn)")
        if raw is None:
            raise NguonLoi("json", "phản hồi không phải JSON")
        tin, bo = ad.phan_tich(raw)
        return tin, bo, [], 1

    tin: List[TinTho] = []
    bo = 0
    canh_bao: List[str] = []
    so_feed = 0
    loi_dau: Optional[NguonLoi] = None
    for url in ad.urls():
        try:
            ma, raw = fetcher(url)
            if ma != 200:
                raise NguonLoi("http", f"HTTP {ma} (không thử lách; kiểm tra điều khoản/quyền truy cập của nguồn)")
            if raw is None:
                raise NguonLoi("rss", "phản hồi không phải RSS/XML")
            tin_moi, bo_moi = ad.phan_tich(raw)
            so_feed += 1
            bo += bo_moi
            if not tin_moi:
                canh_bao.append(f"{url}: không đọc ra bài nào")
            tin.extend(tin_moi)
        except NguonLoi as e:
            loi_dau = loi_dau or e
            canh_bao.append(f"{url}: {e}")
        except Exception as e:  # noqa: BLE001 - một feed lỗi không làm mất feed khác
            loi_dau = loi_dau or NguonLoi("mang", str(e)[:200])
            canh_bao.append(f"{url}: [khac] {e}")
    if not so_feed:
        raise loi_dau or NguonLoi("cau_truc", "không có feed RSS nào được đọc")
    if not tin:
        raise NguonLoi("cau_truc", f"không đọc ra bài nào từ {so_feed} feed RSS")
    return tin, bo, canh_bao, so_feed


def thu_thap(
    env: Optional[Dict[str, str]] = None,
    http_get: Optional[HttpGet] = None,
    nguon: Optional[List[sr.Source]] = None,
    lich_su: Optional[dedup.LichSu] = None,
    cau_hinh_loc: Optional[Dict[str, Any]] = None,
    duong_dan_trang_thai: Optional[str] = None,
    bay_gio: Optional[datetime] = None,
    in_log: Callable[[str], None] = print,
    http_get_xml: Optional[HttpGet] = None,
    den_ngay: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    """Thu thập tin từ các nguồn UAE đang ACTIVE. Trả về (tin_giữ_lại, sổ_loại, thống_kê).

    Không bao giờ ném lỗi ra ngoài vì một nguồn lỗi: lỗi được ghi vào thống kê và trạng thái nguồn.
    Khi chạy bù, `den_ngay` (hoặc `NGAY_XUAT_BAN` trong env) phải là ngày target:
    kho của các ngày sau không được dùng để loại tin của phiên đang bù.
    """
    import os
    from signal_filter import giu_theo_chinh_sach, phan_loai, tai_cau_hinh

    env = dict(os.environ) if env is None else env
    den_ngay = den_ngay or str(env.get("NGAY_XUAT_BAN", "") or "").strip() or None
    http_get_mo = http_get
    bay_gio = bay_gio or datetime.now(timezone.utc)
    ds_nguon = nguon if nguon is not None else sr.tai_nguon()
    tat = nguon_bi_tat_khan_cap(env)
    tk: Dict[str, Any] = {
        "nguon": {}, "tai_ve": 0, "qua_cu": 0, "trung_lo": 0, "trung_kho": 0,
        "bi_loc": 0, "giu": 0, "thieu_tieu_de": 0, "thieu_ngay_dang": 0,
        "bo_qua_robots": 0,
    }
    so_loai: List[Dict[str, Any]] = []
    tho: List[Dict[str, Any]] = []

    def ghi_loai(it: Dict[str, Any], ly_do: str) -> None:
        so_loai.append({"muc": "uae-news", "time": it.get("time", ""), "title": it.get("title", ""),
                        "source": it.get("source", ""), "link": it.get("link", ""), "ly_do": ly_do})

    def xu_ly_tin(s: sr.Source, tin: List[TinTho]) -> None:
        """Áp dụng bộ lọc và chỉ giữ tin có metadata ngày đăng hợp lệ."""
        max_h = (s.params or {}).get("max_age_hours")
        loai_muc = {str(x).strip().lower() for x in (s.params or {}).get("exclude_sections", []) or []}
        for t in tin:
            it = _thanh_tin_kho(t, source_type=s.source_type)
            if not t.title.strip():
                tk["thieu_tieu_de"] += 1
                ghi_loai(it, "thieu_tieu_de")
                continue
            if not co_ngay_dang_luu(t):
                tk["thieu_ngay_dang"] += 1
                ghi_loai(it, "thieu_ngay_dang")
                continue
            # Tầng 0 (theo chuyên mục do chính báo gán): bỏ thể thao/giải trí/lối sống trước mọi xử lý khác
            trung_muc = tim_chuyen_muc_bi_loai(t, loai_muc)
            if trung_muc:
                tk["bi_loc"] += 1
                ghi_loai(it, f"loai_muc_nguon:{trung_muc}")
                continue
            # Google RSS đôi khi chỉ có updated; vẫn áp dụng cửa sổ tuổi để tránh giữ tin cũ.
            if (t.time_basis == "published" or s.source_type == "google_news") and dedup.qua_cu(t.published_at, max_h, bay_gio):
                tk["qua_cu"] += 1
                ghi_loai(it, "qua_cu")
                continue
            tho.append(it)

    # `None` nghĩa là nguồn chỉ có metadata RSS/sitemap; API đã bị robots chặn.
    cac_nguon: List[Tuple[sr.Source, Optional[Adapter]]] = []
    for s in ds_nguon:
        lop = ADAPTERS.get(s.source_id)
        if lop is None:
            continue
        if s.source_id in tat:
            tk["nguon"][s.source_id] = {"trang_thai": "TAT_KHAN_CAP"}
            in_log(f"  ⏸️ {s.source_name}: đã tắt bằng NEWS_SOURCES_DISABLED.")
            continue
        if not sr.duoc_phep_thu_thap(s, env):
            tk["nguon"][s.source_id] = {"trang_thai": s.trang_thai(env)}
            continue
        if api_bi_robots_chan(s):
            tk["nguon"][s.source_id] = {
                "trang_thai": "ROBOTS_DISALLOWED", "api_skipped": True, "doc": 0,
            }
            tk["bo_qua_robots"] += 1
            # Không gọi API, nhưng vẫn cho phép RSS được publisher công bố.
            # Sitemap chỉ dùng ở backfill vì không có khoảng ngày ở luồng thường.
            cac_nguon.append((s, None))
            in_log(f"  ⏸️ {s.source_name}: robots.txt disallow API; chỉ đọc RSS được phép.")
            continue
        if lop is GoogleNewsRssAdapter:
            ad = lop(s.api_endpoint, queries=s.queries, params=s.params)
        else:
            ad = lop(s.api_endpoint)
        cac_nguon.append((s, ad))

    # Với lời gọi production (không inject API mock), RSS mặc định dùng HTTP
    # layer riêng.  Khi inject API mock mà không inject XML mock, ta không âm
    # thầm gọi mạng thật trong test; caller có thể truyền http_get_xml rõ ràng.
    if http_get_xml is None and http_get_mo is None:
        http_get_xml = http_get_rss

    for s, ad in cac_nguon:
        if ad is None:
            tt = tk["nguon"].setdefault(s.source_id, {
                "trang_thai": "ROBOTS_DISALLOWED", "api_skipped": True, "doc": 0,
            })
            tin: List[TinTho] = []
            rss_urls = list((s.params or {}).get("rss") or [])
            if http_get_xml is not None and rss_urls:
                try:
                    # Import lazy để uae_metadata có thể dùng TinTho/HTTP của
                    # uae_sources mà không tạo vòng import lúc tải module.
                    from uae_metadata import thu_thap_rss
                    tin, st = thu_thap_rss(s, http_get_xml, in_log=in_log)
                    tt.update(
                        doc=len(tin), rss=st, bo_qua_thieu_truong=st.get("bo_qua", 0),
                        link_suy_ra=sum(1 for x in tin if x.link_suy_ra), so_feed=len(st.get("urls") or []),
                    )
                    if st.get("loi"):
                        tt["canh_bao"] = [f"{x.get('url')}: {x.get('loi')}" for x in st["loi"]]
                except Exception as e:  # noqa: BLE001 - một feed lỗi không chặn nguồn khác
                    tt["loi"] = str(e)[:300]
                    in_log(f"  ❌ {s.source_name} RSS: {e}")
            else:
                tt["metadata_skipped"] = "không có RSS cấu hình" if not rss_urls else "chưa có http_get_xml"
            tk["tai_ve"] += len(tin)
            xu_ly_tin(s, tin)
            continue

        tt = {"trang_thai": sr.ACTIVE}
        tk["nguon"][s.source_id] = tt
        fetcher = http_get_mo or (http_get_rss if isinstance(ad, GoogleNewsRssAdapter) else http_get_json)
        try:
            tin, bo, canh_bao, so_feed = _doc_mot_nguon(ad, fetcher)
            if not tin:
                raise NguonLoi("cau_truc", f"không đọc ra bài nào (bỏ qua {bo}); cấu trúc nguồn có thể đã đổi")
        except NguonLoi as e:
            tt.update(trang_thai="LOI", loi=str(e))
            in_log(f"  ❌ {s.source_name}: {e}")
            sr.ghi_ket_qua(s.source_id, False, str(e), duong_dan_trang_thai)
            continue
        except Exception as e:  # noqa: BLE001
            tt.update(trang_thai="LOI", loi=f"[khac] {e}")
            in_log(f"  ❌ {s.source_name}: {e}")
            sr.ghi_ket_qua(s.source_id, False, f"[khac] {e}", duong_dan_trang_thai)
            continue
        sr.ghi_ket_qua(s.source_id, True, "", duong_dan_trang_thai)
        tt.update(doc=len(tin), bo_qua_thieu_truong=bo, link_suy_ra=sum(1 for x in tin if x.link_suy_ra),
                  so_feed=so_feed)
        if canh_bao:
            tt["canh_bao"] = canh_bao
            in_log(f"  ⚠️ {s.source_name}: {len(canh_bao)} feed/cảnh báo; đang giữ các bài đọc được.")
        tk["tai_ve"] += len(tin)
        xu_ly_tin(s, tin)

    # 1) Khử trùng trong lần thu thập (Gulf News vs Khaleej Times, trùng id/URL)
    giu, bo_lo = dedup.khu_trung_trong_lo(tho)
    for b in bo_lo:
        tk["trung_lo"] += 1
        ghi_loai(b["it"], f"{b['lop']}:{b['ly_do']}")

    # 2) Đối chiếu kho các ngày gần nhất, nhưng không dùng file của ngày sau
    # khi đang chạy bù một phiên lịch sử. Nếu không, tin đã bị đặt nhầm vào
    # bản ngày sau sẽ làm phiên target bị rỗng và bị ghi nhầm là trùng kho.
    ls = lich_su if lich_su is not None else dedup.doc_lich_su(den_ngay=den_ngay)
    chinh_sach_cap_nhat = any((s.params or {}).get("giu_ban_cap_nhat") for s, _ in cac_nguon)
    sau_kho: List[Dict[str, Any]] = []
    for it in giu:
        lop, ly_do, ref = dedup.doi_chieu_kho(it, ls, giu_ban_cap_nhat=chinh_sach_cap_nhat)
        if lop in ("duplicate", "syndicated", "update_bo"):
            tk["trung_kho"] += 1
            ghi_loai(it, f"{lop}:{ly_do}" + (f":{ref}" if ref else ""))
            continue
        if lop == "update":
            it["dup_class"], it["update_of"] = "update", ref
        elif lop == "related" and ref:
            it.setdefault("related_ids", []).append(ref)
        sau_kho.append(it)

    # 3) Lọc theo tín hiệu đầu tư (chính sách theo từng nguồn; mặc định keep_only)
    cfg = cau_hinh_loc or tai_cau_hinh()
    chinh_sach: Dict[str, str] = {}
    for s, _ in cac_nguon:
        chinh_sach[s.source_id] = (s.params or {}).get("filter_policy", "keep_only")
        chinh_sach[s.source_name] = (s.params or {}).get("filter_policy", "keep_only")
    ket_qua: List[Dict[str, Any]] = []
    for it in sau_kho:
        cs = chinh_sach.get(it.get("source_id"), chinh_sach.get(it["source"], "keep_only"))
        r = phan_loai(it, cfg)
        it["loc"], it["loc_ly_do"] = r["decision"], r["reason"]
        if r.get("lane"):
            it["lane"] = r["lane"]
        giu_tin = giu_theo_chinh_sach(cs, r)
        if not giu_tin:
            tk["bi_loc"] += 1
            ghi_loai(it, f"loc_{r['decision']}:{r['reason']}")
            continue
        ket_qua.append(it)
    tk["giu"] = len(ket_qua)
    # Tin mới nhất trước
    ket_qua.sort(key=lambda x: x.get("published_at") or "", reverse=True)
    return ket_qua, so_loai, tk

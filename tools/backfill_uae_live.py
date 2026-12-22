# -*- coding: utf-8 -*-
"""Backfill tin UAE thật theo ngày, chỉ chạy khi có xác nhận quyền sử dụng nguồn.

Công cụ dùng các adapter/source registry hiện có, KHÔNG dùng và KHÔNG bật
`uae_google_news`. Chỉ lưu metadata + link gốc; không lưu toàn văn bài báo.

Chế độ `--dry-run` gọi nguồn thật nhưng không gọi AI và không ghi kho/PDF.
Chế độ ghi kho dùng `archive.luu_ban_tin(..., df_uae=...)` để giữ tin cũ.
Sitemap/RSS chỉ bổ sung metadata của cùng nhà xuất bản; `lastmod` và ngày của
URL sitemap không tự động trở thành ngày đăng. Không dùng Google News.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

import pandas as pd

GOC = Path(__file__).resolve().parents[1]
if str(GOC) not in sys.path:
    sys.path.insert(0, str(GOC))

import archive  # noqa: E402
import dedup  # noqa: E402
import source_registry as sr  # noqa: E402
import uae_sources as us  # noqa: E402
import uae_metadata as um  # noqa: E402
from tools import uae_review_apply  # noqa: E402
from signal_filter import giu_theo_chinh_sach, phan_loai, tai_cau_hinh  # noqa: E402

MUI_GIO_VN = ZoneInfo("Asia/Ho_Chi_Minh")
GOOGLE_NEWS_ID = "uae_google_news"
GULF_NEWS_ID = "uae_gulf_news"
EMIRATES_TRENDING_ID = "uae_emirates247_trending"
HttpGet = Callable[[str], Tuple[int, Any]]
GoiGemini = Callable[[str], Any]
Log = Callable[[str], None]


def _ngay(giatri: str) -> Any:
    return datetime.strptime(giatri, "%Y-%m-%d").date()


def _ngay_vn(iso: str) -> Any:
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(str(iso).strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return None
        return dt.astimezone(MUI_GIO_VN).date()
    except (TypeError, ValueError, OverflowError):
        return None


def _cac_ngay(tu_ngay: Any, den_ngay: Any) -> List[str]:
    if tu_ngay > den_ngay:
        raise ValueError("tu_ngay phải nhỏ hơn hoặc bằng den_ngay")
    return [(tu_ngay + timedelta(days=i)).isoformat() for i in range((den_ngay - tu_ngay).days + 1)]


GULF_NEWS_API_FIELDS = ",".join((
    "id", "headline", "slug", "first-published-at", "published-at",
    "last-published-at", "updated-at", "content-created-at", "subheadline",
    "author-name", "sections", "url", "story-content-id",
))


def _url_phan_trang(
    endpoint: str, offset: int, limit: int = 100, fields: Optional[str] = None
) -> str:
    # Gulf latest-stories đã được kiểm tra với limit=1000.  Giới hạn này
    # chỉ áp dụng cho builder live; các adapter khác vẫn dùng giá trị riêng.
    if offset < 0 or not 1 <= limit <= 1000:
        raise ValueError("offset/limit không hợp lệ")
    p = urlsplit(endpoint)
    q = dict(parse_qsl(p.query, keep_blank_values=True))
    q.update({"limit": str(limit), "offset": str(offset)})
    if fields:
        # Không phụ thuộc vào projection mặc định của API.  Đặc biệt cần
        # first-published-at để phân biệt ngày đăng đầu tiên với lần xuất bản lại.
        q["fields"] = fields
    return urlunsplit((p.scheme, p.netloc, p.path, urlencode(q), p.fragment))


def _raw_items(raw: Any) -> List[Any]:
    if not isinstance(raw, dict):
        return []
    ds = raw.get("items")
    if isinstance(ds, list):
        return ds
    collection = raw.get("collection")
    if isinstance(collection, dict) and isinstance(collection.get("items"), list):
        return collection["items"]
    return []


def _dau_trang(raw_items: List[Any]) -> str:
    ma = []
    for x in raw_items[:2] + raw_items[-2:]:
        story = x.get("story") if isinstance(x, dict) and isinstance(x.get("story"), dict) else x
        if isinstance(story, dict):
            ma.append(str(story.get("id") or story.get("story-content-id") or story.get("slug") or ""))
    return "|".join(ma)


def _nguon_live(env: Dict[str, str]) -> List[sr.Source]:
    """Chỉ chọn nguồn UAE ACTIVE hiện có; tuyệt đối không chọn Google News."""
    tat = us.nguon_bi_tat_khan_cap(env)
    ket_qua = []
    for s in sr.tai_nguon():
        if s.market != "UAE" or s.source_id not in us.ADAPTERS:
            continue
        if s.source_id == GOOGLE_NEWS_ID or s.source_type == "google_news" or s.source_id in tat:
            continue
        if sr.duoc_phep_thu_thap(s, env):
            ket_qua.append(s)
    return ket_qua


def _doc_gulf_trang(ad: us.GulfNewsAdapter, raw: Any) -> Tuple[List[us.TinTho], int]:
    """Đọc Gulf cho backfill lịch sử, chỉ nhận ngày đăng đầu tiên.

    ``published-at`` có thể là lần xuất bản lại của một live-blog; không được
    dùng nó thay thế ``first-published-at`` khi trường đầu tiên bị thiếu.  Các
    timestamp cập nhật chỉ đi vào ``updated_at`` và không tạo ngày đăng.
    """
    ket_qua: List[us.TinTho] = []
    bo = 0
    for ph in _raw_items(raw):
        story = ph.get("story") if isinstance(ph, dict) and isinstance(ph.get("story"), dict) else ph
        tin, bo_moi = ad.phan_tich({"items": [ph]})
        bo += bo_moi
        if isinstance(story, dict):
            iso, co_so, updated = us.gulf_news_times(story, require_first=True)
        else:
            iso, co_so, updated = "", "unknown", ""
        for t in tin:
            t.published_at = iso
            t.time_basis = co_so
            t.updated_at = updated
            ket_qua.append(t)
    return ket_qua, bo


def _doc_gulf(
    source: sr.Source,
    http_get: HttpGet,
    so_trang_toi_da: int,
    in_log: Log,
    raw_tat_ca: Optional[List[Any]] = None,
) -> Tuple[List[us.TinTho], Dict[str, Any]]:
    ad = us.GulfNewsAdapter(source.api_endpoint)
    ket_qua: List[us.TinTho] = []
    da_thay = set()
    # latest-stories hỗ trợ limit=1000.  Đọc limit từ endpoint thay vì giả
    # định 100; nếu server chỉ trả ít hơn, offset vẫn tăng theo số mục thật.
    try:
        page_size = int(dict(parse_qsl(urlsplit(source.api_endpoint).query)).get("limit", "100"))
    except (TypeError, ValueError) as e:
        raise ValueError("limit Gulf News không hợp lệ") from e
    if not 1 <= page_size <= 1000:
        raise ValueError("limit Gulf News phải từ 1 đến 1000")
    offset = 0
    tk: Dict[str, Any] = {
        "trang": 0, "muc": 0, "bo_qua": 0, "dung_vi_trang_lap": False,
        "page_size": page_size, "offset_cuoi": 0,
    }
    for so_trang in range(so_trang_toi_da):
        url = _url_phan_trang(
            source.api_endpoint, offset, page_size, fields=GULF_NEWS_API_FIELDS
        )
        ma_http, raw = http_get(url)
        if ma_http != 200:
            raise us.NguonLoi("http", f"HTTP {ma_http} tại offset={offset}; không thử lách")
        if raw_tat_ca is not None:
            raw_tat_ca.append(raw)
        raw_items = _raw_items(raw)
        if not raw_items:
            in_log(f"  -> {source.source_id}: hết trang tại offset={offset}.")
            break
        dau = _dau_trang(raw_items)
        if dau and dau in da_thay:
            tk["dung_vi_trang_lap"] = True
            in_log(f"  ⚠️ {source.source_id}: trang lặp tại offset={offset}; dừng.")
            break
        da_thay.add(dau)
        tin, bo = _doc_gulf_trang(ad, raw)
        ket_qua.extend(tin)
        tk["trang"] += 1
        tk["muc"] += len(raw_items)
        tk["bo_qua"] += bo
        tk["offset_cuoi"] = offset + len(raw_items)
        in_log(f"  -> {source.source_id}: trang {so_trang + 1}, offset={offset}, "
               f"{len(raw_items)} mục/{len(tin)} tin hợp lệ (limit={page_size}).")
        offset += len(raw_items)
        # Với page size nhỏ, trang ngắn là dấu hiệu hết lịch sử như trước.
        # Với page size lớn, có thể server giới hạn số mục trả về; tiếp tục
        # cho tới khi gặp trang rỗng/lặp hoặc hết số trang cho phép.
        if len(raw_items) < page_size and page_size <= 100:
            break
        time.sleep(0.35)
    return ket_qua, tk


def _co_mui_gio(giatri: Any) -> bool:
    # Epoch seconds/milliseconds là timestamp tuyệt đối, không phải chuỗi naive.
    if isinstance(giatri, (int, float)) or re.fullmatch(r"\d{9,14}", str(giatri or "").strip()):
        return True
    t = str(giatri or "").strip()
    return bool(re.search(r"(?:Z|[+-]\d{2}:?\d{2})$", t, re.IGNORECASE))


def _doc_mot_nguon(
    source: sr.Source, http_get: HttpGet, raw_out: Optional[List[Any]] = None
) -> Tuple[List[us.TinTho], Dict[str, Any]]:
    ad = us.ADAPTERS[source.source_id](source.api_endpoint)
    ma_http, raw = http_get(source.api_endpoint)
    if ma_http != 200:
        raise us.NguonLoi("http", f"HTTP {ma_http}; không thử lách")
    if raw is None:
        raise us.NguonLoi("json", "phản hồi không phải JSON")
    if raw_out is not None:
        raw_out.append(raw)
    # pubDate của Emirates trending không có múi giờ; không suy ra lịch sử
    # từ giả định giờ UAE khi cần backfill chính xác.
    if source.source_id == EMIRATES_TRENDING_ID:
        ds = raw.get("posts") if isinstance(raw, dict) else None
        if isinstance(ds, list):
            tin_tat_ca: List[us.TinTho] = []
            bo = 0
            for b in ds:
                tin, bo_moi = ad.phan_tich({"posts": [b]})
                bo += bo_moi
                raw_gio = (b.get("pubDate") or b.get("publishTime") or b.get("publishedAt")) if isinstance(b, dict) else None
                for t in tin:
                    if raw_gio and not _co_mui_gio(raw_gio) and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(raw_gio).strip()):
                        # Không biến giá trị naive thành giờ cập nhật/giờ đăng.
                        t.published_at = ""
                        t.time_basis = "unknown"
                    tin_tat_ca.append(t)
            return tin_tat_ca, {"trang": 1, "muc": len(ds), "bo_qua": bo, "khong_du_mui_gio": True}
    tin, bo = ad.phan_tich(raw)
    return tin, {"trang": 1, "muc": len(tin) + bo, "bo_qua": bo, "pagination": "chua_xac_minh"}


def thu_thap_live(
    tu_ngay: str,
    den_ngay: str,
    http_get: Optional[HttpGet] = None,
    nguon: Optional[List[sr.Source]] = None,
    env: Optional[Dict[str, str]] = None,
    so_trang_toi_da: int = 12,
    in_log: Log = print,
    ngay_duoc_phep: Optional[set] = None,
    http_get_xml: Optional[HttpGet] = None,
    review_plan: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, List[Dict[str, Any]]], Dict[str, Any]]:
    """Thu thập live, lọc đúng tập ngày VN và chỉ giữ ngày đăng hợp lệ.

    API vẫn là đường chính.  Các sitemap/RSS được cấu hình cho cùng nguồn
    chỉ bổ sung metadata; chúng không làm thay đổi Google News hoặc các nguồn
    đang disabled.  Khử trùng kho được thực hiện riêng cho từng ngày UAE.
    """
    bat_dau, ket_thuc = _ngay(tu_ngay), _ngay(den_ngay)
    _cac_ngay(bat_dau, ket_thuc)
    if so_trang_toi_da < 1:
        raise ValueError("so_trang_toi_da phải >= 1")
    http_get = http_get or us.http_get_json
    http_get_xml = http_get_xml or us.http_get_rss
    env = dict(os.environ) if env is None else dict(env)
    ds_nguon = _nguon_live(env) if nguon is None else nguon
    cfg = tai_cau_hinh()
    review_rows_by_day: Dict[str, List[Dict[str, Any]]] = {}
    if review_plan is not None:
        for row in uae_review_apply.approved_rows(review_plan):
            review_rows_by_day.setdefault(row["day"], []).append(row)
    ung_vien: List[Dict[str, Any]] = []
    tk: Dict[str, Any] = {
        "nguon": {}, "loi_nguon": [], "doc": 0, "thieu_ngay_dang": 0,
        "thieu_tieu_de": 0, "ngoai_khoang": 0, "loai_muc": 0, "bi_loc": 0,
        "trung_lo": 0, "trung_kho": 0, "bo_qua_robots": 0,
    }
    def xu_ly_tin(source: sr.Source, tin: List[us.TinTho]) -> None:
        loai_muc = {str(x).strip().lower() for x in (source.params or {}).get("exclude_sections", []) or []}
        chinh_sach = (source.params or {}).get("filter_policy", "keep_only")
        for t in tin:
            tk["doc"] += 1
            co_tieu_de = bool((t.title or "").strip())
            if not co_tieu_de:
                tk["thieu_tieu_de"] += 1
            if t.time_precision == "date" and t.published_date:
                # Only an explicit publication-date field reaches this branch;
                # lastmod/sitemap discovery dates never do so by default.
                try:
                    ngay = _ngay(t.published_date)
                except (TypeError, ValueError):
                    ngay = None
            elif t.time_basis == "published" and t.published_at:
                ngay = _ngay_vn(t.published_at)
            else:
                ngay = None
            if ngay is None:
                tk["thieu_ngay_dang"] += 1
                continue
            if not co_tieu_de:
                continue
            if ngay_duoc_phep is not None:
                if ngay.isoformat() not in ngay_duoc_phep:
                    tk["ngoai_khoang"] += 1
                    continue
            elif not (bat_dau <= ngay <= ket_thuc):
                tk["ngoai_khoang"] += 1
                continue
            if review_plan is not None:
                # Review mode is an exact allow-list.  Do not let the ordinary
                # section/editorial policy or fuzzy dedup discard an approved
                # key before reconciliation has a chance to see it.
                it = us._thanh_tin_kho(t, source_type=source.source_type)
                it["_source_id"] = source.source_id
                it["_ngay_muc"] = ngay.isoformat()
                matches = uae_review_apply.matching_rows(it, review_rows_by_day)
                if not matches:
                    tk["ngoai_review"] = tk.get("ngoai_review", 0) + 1
                    continue
                it["_review_index"] = matches[0]["review_index"]
                ung_vien.append(it)
                continue
            trung_muc = us.tim_chuyen_muc_bi_loai(t, loai_muc)
            if trung_muc:
                tk["loai_muc"] += 1
                continue
            it = us._thanh_tin_kho(t, source_type=source.source_type)
            it["_source_id"] = source.source_id
            it["_ngay_muc"] = ngay.isoformat()
            try:
                danh_gia = phan_loai(it, cfg)
            except Exception as e:
                in_log(f"  ⚠️ Không phân loại được {it.get('title', '')[:80]!r}: {e}")
                danh_gia = {"decision": "review", "reason": "loi_bo_loc", "lane": None}
            giu = giu_theo_chinh_sach(chinh_sach, danh_gia)
            if not giu:
                tk["bi_loc"] += 1
                continue
            it["loc"] = danh_gia.get("decision", "review")
            it["loc_ly_do"] = danh_gia.get("reason", "")
            if danh_gia.get("lane"):
                it["lane"] = danh_gia["lane"]
            ung_vien.append(it)

    # Thu API trước, rồi mới đọc sitemap/RSS.  Như vậy WAM latest và WAM
    # Emirates cùng một sitemap có thể dùng metadata từ cả hai endpoint, mà
    # vẫn không đưa linked stories vào pipeline bình thường.
    api_theo_nhom: Dict[str, List[us.TinTho]] = {}
    nguon_sitemap: Dict[str, sr.Source] = {}
    for s in ds_nguon:
        if s.source_id == GOOGLE_NEWS_ID or s.source_type == "google_news":
            continue
        raw_api: List[Any] = []
        tin: List[us.TinTho] = []
        tk_nguon: Dict[str, Any] = {}
        if us.api_bi_robots_chan(s):
            # Không gọi endpoint /api bị robots.txt disallow.  Sitemap/RSS
            # phía dưới vẫn được xử lý nếu nhà xuất bản cho phép.
            tk["nguon"][s.source_id] = {
                "trang_thai": "ROBOTS_DISALLOWED", "api_skipped": True, "doc": 0,
            }
            tk["bo_qua_robots"] = tk.get("bo_qua_robots", 0) + 1
            in_log(f"  ⏸️ {s.source_name}: robots.txt disallow API; bỏ qua API.")
        else:
            try:
                if s.source_id == GULF_NEWS_ID:
                    tin, tk_nguon = _doc_gulf(s, http_get, so_trang_toi_da, in_log, raw_tat_ca=raw_api)
                else:
                    tin, tk_nguon = _doc_mot_nguon(s, http_get, raw_out=raw_api)
            except Exception as e:
                # API lỗi không được chặn sitemap/RSS của cùng nhà xuất bản.
                tk["loi_nguon"].append({"source_id": s.source_id, "loi": str(e)[:300]})
                in_log(f"  ❌ {s.source_name} API: {e}")
            tk["nguon"][s.source_id] = dict(tk_nguon, doc=len(tin))
        api_tin = um.tin_json_de_quy(s, raw_api) if raw_api else list(tin)
        group = um.SITEMAP_GROUPS.get(s.source_id, s.source_id)
        api_theo_nhom.setdefault(group, []).extend(api_tin)
        if (s.params or {}).get("sitemap"):
            nguon_sitemap.setdefault(group, s)
        xu_ly_tin(s, tin)

        if (s.params or {}).get("rss"):
            stin, st = um.thu_thap_rss(
                s, http_get_xml, api_tin=api_theo_nhom.get(group, []), in_log=in_log,
            )
            tk["nguon"][s.source_id]["rss"] = st
            tk["nguon"][s.source_id]["doc"] += len(stin)
            xu_ly_tin(s, stin)

    for group, s in nguon_sitemap.items():
        stin, st = um.thu_thap_sitemap(
            s, tu_ngay, den_ngay, http_get_xml,
            api_tin=api_theo_nhom.get(group, []), in_log=in_log,
        )
        tk["nguon"][s.source_id]["sitemap"] = st
        tk["nguon"][s.source_id]["doc"] += len(stin)
        xu_ly_tin(s, stin)

    if review_plan is not None:
        # Keep all exact review matches, including duplicates from API and
        # sitemap.  reconcile() chooses one canonical item per approved row;
        # no fuzzy or stored-history deletion happens in this collector.
        theo_ngay: Dict[str, List[Dict[str, Any]]] = {}
        for it in ung_vien:
            theo_ngay.setdefault(it["_ngay_muc"], []).append(it)
        for ds in theo_ngay.values():
            ds.sort(key=lambda x: (x.get("published_at") or x.get("published_date") or ""), reverse=True)
        tk["review_matched"] = sum(len(ds) for ds in theo_ngay.values())
        return theo_ngay, tk

    # Khử trùng trong lần thu thập theo từng ngày, không để một bài ở ngày
    # khác làm mất bài lịch sử cần bù.  Sau đó chỉ so với kho của đúng ngày.
    nhom: Dict[str, List[Dict[str, Any]]] = {}
    for it in ung_vien:
        nhom.setdefault(it["_ngay_muc"], []).append(it)
    theo_ngay: Dict[str, List[Dict[str, Any]]] = {}
    for ngay_str, ds in nhom.items():
        giu, bo = dedup.khu_trung_trong_lo(ds)
        tk["trung_lo"] += len(bo)
        ls = dedup.LichSu()
        goi_cu = archive._doc_json(os.path.join(archive.DATA_DIR, f"{ngay_str}.json"), None)
        for muc in (goi_cu or {}).get("sections", []) or []:
            for old in muc.get("items", []) or []:
                if isinstance(old, dict):
                    ls.them(old)
        for it in giu:
            h = dedup.ho_so(it)
            if (h["story_id"] and h["story_id"] in ls.theo_story) or (
                h["canonical"] and h["canonical"] in ls.theo_canon
            ):
                tk["trung_kho"] += 1
                continue
            it.pop("_ngay_muc", None)
            theo_ngay.setdefault(ngay_str, []).append(it)
            ls.them(it)
    for ds in theo_ngay.values():
        ds.sort(key=lambda x: (x.get("published_at") or x.get("published_date") or ""), reverse=True)
    return theo_ngay, tk


def _xay_prompt_tom_tat(items: List[Dict[str, Any]]) -> str:
    duong_dan = GOC / "config" / "prompts" / "uae_summary.md"
    try:
        prompt = duong_dan.read_text(encoding="utf-8")
    except OSError:
        prompt = ""
    if "{{DANH_SACH_TIN}}" in prompt and '"ket_qua"' in prompt and "tom_tat_vn" in prompt:
        khoi = []
        for i, it in enumerate(items):
            khoi.append(
                f"ID: {i}\nTitle: {it.get('title') or ''}\n"
                f"Description: {it.get('summary_en') or '(trống)'}\n"
                f"Source: {it.get('source') or ''}\nPublished: {it.get('published_at') or ''}\n"
            )
        return prompt.replace("{{DANH_SACH_TIN}}", "\n".join(khoi))
    from tom_tat_lai import _xay_prompt
    return _xay_prompt(list(enumerate(items)))


def _tom_tat_ai(items: List[Dict[str, Any]], goi_gemini: Optional[GoiGemini], in_log: Log) -> int:
    if goi_gemini is None:
        for it in items:
            it["tt_loi"] = 1
        return 0
    da_lam = 0
    for bat_dau in range(0, len(items), 15):
        lo = items[bat_dau:bat_dau + 15]
        try:
            kq = goi_gemini(_xay_prompt_tom_tat(lo))
        except Exception as e:
            in_log(f"  ⚠️ Lỗi Gemini khi tóm tắt UAE: {e}")
            kq = None
        if not isinstance(kq, dict) or not isinstance(kq.get("ket_qua"), list):
            for it in lo:
                it["tt_loi"] = 1
            continue
        for r in kq["ket_qua"]:
            if not isinstance(r, dict):
                continue
            try:
                i = int(r.get("id", r.get("ID")))
            except (TypeError, ValueError):
                continue
            if not 0 <= i < len(lo):
                continue
            tt = r.get("tom_tat_vn") or r.get("tom_tat") or r.get("tóm_tắt") or ""
            if isinstance(tt, str) and tt.strip():
                lo[i]["summary"] = tt.strip()
                lo[i].pop("tt_loi", None)
                da_lam += 1
        for it in lo:
            if not (it.get("summary") or "").strip():
                it["tt_loi"] = 1
    return da_lam


def _dong_uae(it: Dict[str, Any]) -> Dict[str, Any]:
    lien_quan = {}
    if it.get("related_articles"):
        lien_quan["articles"] = it["related_articles"]
    if it.get("related_ids"):
        lien_quan["ids"] = it["related_ids"]
    return {
        "Thời gian": it.get("time", ""),
        "Chuyên mục": it.get("category", ""),
        "Tiêu đề": it.get("title", ""),
        "Tóm tắt AI": it.get("summary") or "Lỗi xử lý AI đa ngôn ngữ.",
        "Link": it.get("link", ""),
        "Nguồn báo": it.get("source", ""),
        "Tiêu đề EN": it.get("title_en", it.get("title", "")),
        "Tóm tắt EN": it.get("summary_en", ""),
        "Story ID": it.get("story_id", ""),
        "Tác giả": it.get("author", ""),
        "Giờ đăng ISO": it.get("published_at", ""),
        "Giờ cập nhật ISO": it.get("updated_at", ""),
        "Thị trường": "UAE",
        "Quyền nội dung": it.get("content_rights", "metadata_only"),
        "Loại nguồn": it.get("source_type", "api"),
        "Link suy ra": "1" if it.get("link_suy_ra") else "",
        "Cơ sở giờ": it.get("time_basis", "published"),
        "Độ chính xác giờ": it.get("time_precision", "datetime"),
        "Ngày đăng": it.get("published_date", ""),
        "Thời điểm bù": it.get("backfilled_at", ""),
        "Liên quan": json.dumps(lien_quan, ensure_ascii=False) if lien_quan else "",
    }


def _goi_gemini_mac_dinh() -> Optional[GoiGemini]:
    if not os.environ.get("GEMINI_API_KEY"):
        return None
    from main import goi_gemini
    return goi_gemini


def _goi_gemini_en_mac_dinh() -> Optional[GoiGemini]:
    if not os.environ.get("GEMINI_API_KEY"):
        return None
    from main import goi_gemini_en
    return goi_gemini_en


def _phien_cho_ngay(ngay: str, phien_yeu_cau: Optional[str] = None) -> str:
    """Chọn phiên mà không gán nhãn lịch sử theo giờ giả của bài.

    File cũ không có `editions` được suy từ generated_at thật của file.  Nếu
    kho đã có cả hai phiên, auto chọn phiên chiều (phiên gần nhất), không phụ
    thuộc giờ máy; có thể truyền `phien_yeu_cau` để chọn rõ sáng/chiều.  File
    chưa tồn tại dùng phiên của lần chạy hiện tại, và `backfilled_at` ghi riêng
    thời điểm đó.  Không dùng giờ đăng của tin để chọn phiên.
    """
    if phien_yeu_cau in archive.TEN_PHIEN:
        return phien_yeu_cau
    goi = archive._doc_json(os.path.join(archive.DATA_DIR, f"{ngay}.json"), None)
    editions = (goi or {}).get("editions") or {}
    hien_tai = archive.phien_hien_tai()
    if editions:
        return "chieu" if "chieu" in editions else "sang"
    if goi:
        return archive.phien_tu_gio(goi.get("generated_at", ""))
    return hien_tai


def _dem_tin_ngay(ngay: str) -> int:
    goi = archive._doc_json(os.path.join(archive.DATA_DIR, f"{ngay}.json"), None)
    return sum(len(m.get("items", []) or []) for m in (goi or {}).get("sections", []) or [])


def _gio_hien_thi_cho_ngay(ngay: str) -> str:
    """Giờ hiển thị của lần chạy thật, không bịa giờ của ngày lịch sử.

    Với file/phiên cũ, archive còn giữ nguyên `generated_at`; giá trị này chỉ
    dùng khi tạo một file/phiên mới.  `backfilled_at` riêng sẽ lưu UTC thật.
    """
    return datetime.now(MUI_GIO_VN).strftime("%H:%M ngày %d/%m/%Y")


def _xuat_pdf_cho_ngay(ngay: str, in_log: Log, phien: Optional[str] = None) -> int:
    """Dựng PDF cho phiên chieu (hoặc sang nếu ngày chỉ có sang)."""
    from pdf_report import tao_pdf, tao_pdf_song_ngu
    goi = archive._doc_json(os.path.join(archive.DATA_DIR, f"{ngay}.json"), None)
    if not goi:
        return 0
    ed = _phien_cho_ngay(ngay, phien)
    so = 0
    for lang in ("vi", "en", "bilingual"):
        duong_dan = archive._file_pdf(ngay, ed, lang)
        try:
            if lang == "bilingual":
                tao_pdf_song_ngu(goi, duong_dan, ten_file=os.path.basename(duong_dan), ed=ed)
            else:
                tao_pdf(goi, lang, duong_dan, ten_file=os.path.basename(duong_dan), ed=ed)
            so += 1
            in_log(f"  ✅ PDF {os.path.basename(duong_dan)}")
        except Exception as e:
            in_log(f"  ❌ PDF {os.path.basename(duong_dan)}: {e}")
    return so


def _mau_ung_vien(x: Dict[str, Any]) -> Dict[str, Any]:
    """Metadata tối thiểu đủ để rà soát từng ứng viên trong log dry-run."""
    return {
        "title": x.get("title", ""), "published_at": x.get("published_at", ""),
        "published_date": x.get("published_date", ""), "time_basis": x.get("time_basis", ""),
        "updated_at": x.get("updated_at", ""), "source": x.get("source", ""),
        "story_id": x.get("story_id", ""), "link": x.get("link", ""),
        "loc": x.get("loc", ""), "loc_ly_do": x.get("loc_ly_do", ""),
    }


def _bao_cao(tk: Dict[str, Any]) -> Dict[str, Any]:
    theo_ngay = tk.get("theo_ngay", {})
    return {
        "che_do": tk.get("che_do"),
        "backfilled_at": tk.get("backfilled_at", ""),
        "ngay_cap_nhat": tk.get("ngay_cap_nhat"),
        "tu_ngay": tk.get("tu_ngay"),
        "den_ngay": tk.get("den_ngay"),
        "nguon": tk.get("nguon", {}),
        "loi_nguon": tk.get("loi_nguon", []),
        "doc": tk.get("doc", 0),
        "thieu_ngay_dang": tk.get("thieu_ngay_dang", 0),
        "thieu_tieu_de": tk.get("thieu_tieu_de", 0),
        "ngoai_khoang": tk.get("ngoai_khoang", 0),
        "loai_muc": tk.get("loai_muc", 0),
        "bi_loc": tk.get("bi_loc", 0),
        "trung_lo": tk.get("trung_lo", 0),
        "trung_kho": tk.get("trung_kho", 0),
        "bo_qua_robots": tk.get("bo_qua_robots", 0),
        "ung_dung": tk.get("ung_dung", 0),
        "da_them": tk.get("da_them", 0),
        "ngay_thay_doi": tk.get("ngay_thay_doi", []),
        "ngay_thieu": tk.get("ngay_thieu", []),
        "pdf_da_tao": tk.get("pdf_da_tao", 0),
        "loi_pdf": tk.get("loi_pdf", []),
        "review": tk.get("review"),
        "review_preserve_days": tk.get("review_preserve_days", []),
        "review_write": tk.get("review_write"),
        "ngay": {
            d: {
                "so_tin": len(ds),
                "mau": [_mau_ung_vien(x) for x in ds[:3]],
                # Không cắt danh sách ở 3 tin: đây là danh sách cần diff-review
                # trước khi ghi kho/PDF.  Log/artifact vẫn chỉ chứa metadata.
                "cac_ung_vien": [_mau_ung_vien(x) for x in ds],
            } for d, ds in sorted(theo_ngay.items())
        },
    }


def chay_live(
    ngay_cap_nhat: str,
    tu_ngay: str = "",
    den_ngay: str = "",
    dry_run: bool = False,
    toi_da_moi_ngay: int = 0,
    so_trang_toi_da: int = 12,
    http_get: Optional[HttpGet] = None,
    goi_gemini: Optional[GoiGemini] = None,
    nguon: Optional[List[sr.Source]] = None,
    env: Optional[Dict[str, str]] = None,
    lich_su: Optional[dedup.LichSu] = None,
    in_log: Log = print,
    http_get_xml: Optional[HttpGet] = None,
    backfilled_at: Optional[str] = None,
    phien: Optional[str] = None,
    review_file: str = "",
    goi_gemini_en: Optional[GoiGemini] = None,
) -> Dict[str, Any]:
    """Chạy backfill thật; dry_run chỉ đọc nguồn và in báo cáo.

    Khi ``review_file`` được chỉ định, phạm vi thu thập là phạm vi của dry-run
    gốc trong review.  Phạm vi Dec 1–21 vẫn được ghi nhận riêng; ngày ngoài
    review (như Dec 21) không được thêm tin mới.
    """
    hom_nay = _ngay(ngay_cap_nhat)
    review_plan = uae_review_apply.load_review(review_file) if review_file else None
    if review_plan is not None:
        source_range = review_plan["source"]["range"]
        requested_range = review_plan["scope"]["requested_range"]
        tu = _ngay(tu_ngay) if tu_ngay else _ngay(source_range[0])
        den = _ngay(den_ngay) if den_ngay else _ngay(source_range[1])
        requested = [tu.isoformat(), den.isoformat()]
        if requested not in (source_range, requested_range):
            raise ValueError(
                f"reviewed range must be {source_range} or {requested_range}; got {requested}"
            )
        loc_tu, loc_den = _ngay(source_range[0]), _ngay(source_range[1])
        cac_ngay = _cac_ngay(loc_tu, loc_den)
        preserve_days = [
            (tu + timedelta(days=i)).isoformat()
            for i in range((den - tu).days + 1)
            if not (loc_tu <= (tu + timedelta(days=i)) <= loc_den)
        ]
    else:
        tu = _ngay(tu_ngay) if tu_ngay else hom_nay
        den = _ngay(den_ngay) if den_ngay else tu
        _cac_ngay(tu, den)
        loc_tu, loc_den = tu, den
        cac_ngay = _cac_ngay(tu, den)
        preserve_days = []
    if toi_da_moi_ngay < 0:
        raise ValueError("toi_da_moi_ngay phải >= 0")
    if review_plan is not None and toi_da_moi_ngay:
        raise ValueError("reviewed apply phải giữ đủ mọi keep; không dùng giới hạn tối đa/ngày")
    if phien is not None and phien not in archive.TEN_PHIEN:
        raise ValueError("phien phải là sang hoặc chieu")
    backfilled_at = backfilled_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    # Khi có khoảng lịch sử tường minh, ngay_cap_nhat chỉ là nhãn của lần chạy;
    # nó không được mở rộng phạm vi sang một ngày ngoài yêu cầu.  Nếu không có
    # khoảng nào, tu/den đều mặc định bằng ngay_cap_nhat nên hành vi thường ngày
    # vẫn được giữ nguyên.
    # Lọc theo đúng khoảng rồi chỉ giữ đúng tập ngày được yêu cầu.
    theo_ngay, tk = thu_thap_live(
        loc_tu.isoformat(), loc_den.isoformat(), http_get=http_get, nguon=nguon,
        env=env, so_trang_toi_da=so_trang_toi_da, in_log=in_log, ngay_duoc_phep=set(cac_ngay),
        http_get_xml=http_get_xml, review_plan=review_plan,
    )
    theo_ngay = {d: ds for d, ds in theo_ngay.items() if d in cac_ngay}
    review_result = None
    items_for_write = theo_ngay
    if review_plan is not None:
        review_result = uae_review_apply.reconcile(review_plan, theo_ngay, archive.DATA_DIR)
        tk["review"] = review_result["report"]
        theo_ngay = review_result["selected_by_day"]
        items_for_write = review_result["write_by_day"]
        if not review_result["report"]["complete"]:
            raise RuntimeError(
                "Review reconciliation incomplete; no data/PDF write: "
                f"{len(review_result['report']['missing'])} missing, "
                f"{len(review_result['report']['invalid'])} invalid"
            )
    tk.update({
        "che_do": "LIVE_DRY_RUN" if dry_run else "LIVE_GHI_KHO",
        "backfilled_at": backfilled_at,
        "ngay_cap_nhat": hom_nay.isoformat(), "tu_ngay": tu.isoformat(), "den_ngay": den.isoformat(),
        "theo_ngay": theo_ngay, "ung_dung": sum(len(ds) for ds in theo_ngay.values()),
        "da_them": 0, "ngay_thay_doi": [], "ngay_thieu": [d for d in cac_ngay if not theo_ngay.get(d)],
        "pdf_da_tao": 0, "loi_pdf": [],
        "review_preserve_days": preserve_days,
    })
    if dry_run:
        in_log("\nBÁO CÁO LIVE DRY-RUN — KHÔNG GỌI AI, KHÔNG GHI KHO/PDF")
        in_log(json.dumps(_bao_cao(tk), ensure_ascii=False, indent=2))
        return tk
    if not theo_ngay:
        raise RuntimeError("Không có tin UAE có ngày đăng hợp lệ trong khoảng yêu cầu; không ghi kho.")
    if goi_gemini is None:
        goi_gemini = _goi_gemini_mac_dinh()
        if goi_gemini_en is None:
            goi_gemini_en = _goi_gemini_en_mac_dinh()
    elif goi_gemini_en is None:
        # Khi test/người gọi tiêm một fake Gemini, dùng nó cho cả hai luồng thay vì
        # vô tình gọi API thật; production mặc định nhận wrapper EN riêng ở trên.
        goi_gemini_en = goi_gemini
    if goi_gemini is None and goi_gemini_en is None:
        in_log("  ⚠️ Thiếu GEMINI_API_KEY: vẫn lưu metadata, tóm tắt VN sẽ được sửa ở lần sau.")
    if review_result is not None:
        # Only missing approved records are summarized/written.  In particular,
        # do not run the whole-store translation pass: it can modify old items.
        for ngay, items in sorted(items_for_write.items()):
            if items:
                _tom_tat_ai(items, goi_gemini, in_log)
                if goi_gemini_en is not None:
                    from translate_en import tao_tom_tat_en_cho_tin
                    tao_tom_tat_en_cho_tin(items, goi_gemini_en)
        write_result = uae_review_apply.apply_reviewed(
            review_plan, review_result, archive.DATA_DIR, backfilled_at,
            edition=phien, preserve_days=preserve_days,
        )
        tk["da_them"] = write_result["added"]
        tk["ngay_thay_doi"] = write_result["days"]
        tk["review_write"] = write_result
    else:
        for ngay in cac_ngay:
            items = list(theo_ngay.get(ngay, []))
            if not items:
                continue
            items.sort(key=lambda x: (x.get("published_at") or x.get("published_date") or ""), reverse=True)
            if toi_da_moi_ngay and len(items) > toi_da_moi_ngay:
                tk.setdefault("vuot_gioi_han", 0)
                tk["vuot_gioi_han"] += len(items) - toi_da_moi_ngay
                items = items[:toi_da_moi_ngay]
            _tom_tat_ai(items, goi_gemini, in_log)
            df_uae = pd.DataFrame([_dong_uae(it) for it in items])
            rong = pd.DataFrame()
            truoc = _dem_tin_ngay(ngay)
            archive.luu_ban_tin(
                rong, rong, rong, rong, rong, df_uae=df_uae,
                gio_hien_thi=_gio_hien_thi_cho_ngay(ngay), ngay=ngay, phien=_phien_cho_ngay(ngay, phien),
                gio_mediastack_la_vn=True, cap_nhat_gio=False, backfilled_at=backfilled_at,
            )
            them = max(0, _dem_tin_ngay(ngay) - truoc)
            tk["da_them"] += them
            if them:
                tk["ngay_thay_doi"].append(ngay)
    if tk["ngay_thay_doi"]:
        if goi_gemini_en is not None and review_result is None:
            try:
                from translate_en import dich_kho_luu_tru
                dich_kho_luu_tru(
                    goi_gemini_en, toi_da=max(200, len(tk["ngay_thay_doi"]) * 100),
                    thu_muc=archive.DATA_DIR, ngay_chi_dinh=tk["ngay_thay_doi"],
                )
            except Exception as e:
                in_log(f"  ⚠️ Bỏ qua bước dịch sau bù: {e}")
        for ngay in tk["ngay_thay_doi"]:
            try:
                pdf_phien = phien
                if review_result is not None:
                    pdf_phien = write_result["editions"].get(ngay)
                if pdf_phien is None:
                    tk["pdf_da_tao"] += _xuat_pdf_cho_ngay(ngay, in_log)
                else:
                    tk["pdf_da_tao"] += _xuat_pdf_cho_ngay(ngay, in_log, phien=pdf_phien)
            except Exception as e:
                tk["loi_pdf"].append({"ngay": ngay, "loi": str(e)[:300]})
                in_log(f"  ❌ Không dựng được PDF {ngay}: {e}")
        archive.xay_lai_index(migrar_pdf=False)
    in_log("\nKẾT QUẢ BACKFILL UAE THẬT: "
           f"{tk['ung_dung']} tin đủ điều kiện, đã thêm {tk['da_them']} tin; "
           f"{len(tk['loi_nguon'])} nguồn lỗi, {len(tk['ngay_thieu'])} ngày chưa có tin.")
    return tk


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ngay-cap-nhat", required=True, help="Ngày cập nhật, YYYY-MM-DD")
    p.add_argument("--tu-ngay", default="", help="Ngày bắt đầu bù lịch sử, YYYY-MM-DD")
    p.add_argument("--den-ngay", default="", help="Ngày kết thúc bù lịch sử, YYYY-MM-DD")
    p.add_argument("--dry-run", action="store_true", help="Gọi nguồn thật nhưng không AI/ghi kho/PDF")
    p.add_argument("--toi-da-moi-ngay", type=int, default=0, help="Tối đa tin mới/ngày; 0 = không giới hạn")
    p.add_argument("--so-trang-toi-da", type=int, default=12, help="Số trang Gulf News tối đa, theo limit cấu hình")
    p.add_argument("--phien", choices=("sang", "chieu"), default="", help="Chọn rõ phiên sáng/chiều khi ghi kho")
    p.add_argument(
        "--review-file", default="",
        help="Review JSON allow-list; chỉ ghi các keep đã đối chiếu metadata mới",
    )
    args = p.parse_args(argv)
    try:
        tk = chay_live(
            args.ngay_cap_nhat, args.tu_ngay, args.den_ngay, dry_run=args.dry_run,
            toi_da_moi_ngay=args.toi_da_moi_ngay, so_trang_toi_da=args.so_trang_toi_da,
            phien=args.phien or None, review_file=args.review_file,
        )
    except Exception as e:
        print(f"❌ {e}", file=sys.stderr)
        return 1
    if not args.dry_run and tk.get("da_them", 0) == 0:
        print("⚠️ Không có tin mới nào được thêm; không có thay đổi kho.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

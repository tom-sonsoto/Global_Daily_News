# -*- coding: utf-8 -*-
"""Kiểm thử nguồn WAM (Emirates News Agency) và prompt tóm tắt tin UAE. TOÀN BỘ dữ liệu là GIẢ LẬP, không gọi mạng.

Fixture WAM dựng từ các trường thấy trên ảnh chụp phản hồi thật của hai endpoint (url, sections[].articlesResult.
{paging, items[]{id, title, subTitle, slug, articleDate, badge, media, shortCode, urlSlug}}). Ảnh không cho thấy link
bài, nên test chỉ chứng minh bộ đọc xử lý đúng các dạng đó và ghép link theo urlSlug (đánh dấu SUY RA)."""
import copy
import os
import sys
from datetime import datetime, timezone

import pytest

GOC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, GOC)
os.environ.setdefault("GEMINI_API_KEY", "khoa-gia-lap-cho-kiem-thu")

import dedup  # noqa: E402
import main  # noqa: E402
import source_registry as sr  # noqa: E402
import uae_sources as us  # noqa: E402

BAY_GIO = datetime(2026, 12, 21, 3, 0, tzinfo=timezone.utc)


def wam_bai(ma, title, sub="", gio="2026-12-20T23:47:35.566+04:00", badge=None, **kw):
    b = {"id": 1639334072654776, "title": title, "subTitle": sub, "slug": "x", "articleDate": gio,
         "formattedArticleDate": "6 hours ago", "badge": badge, "media": {"coverPath": "a.jpeg"},
         "shortCode": ma, "urlSlug": f"{ma}-{title.lower().replace(' ', '-')[:30]}", "serial": 0, "viewCount": 52}
    b.update(kw)
    return b


def wam_phan_hoi(*bai, kieu="list"):
    return {"url": "en/list/latest-news", "templatekey": kieu, "language": "en",
            "sections": [{"id": 0, "code": "AVS", "articlesResult": {"paging": {"pageSize": 20, "hasNext": True}, "items": list(bai)}}]}


LATEST = wam_phan_hoi(
    wam_bai("c3ui5rz", "International Charity Organisation sponsors 20,000 orphans in Jordan",
            "The International Charity Organisation (ICO) is sponsoring 20,000 orphans in Jordan and implementing "
            "humanitarian projects for vulnerable families.Sheikh Dr. Mohammed bin Abdullah Al Nuaimi, Chairman of the ICO "
            "Board of Trustees, highlighted the importan...", badge={"text": "General", "color": "#aaaaaa", "code": "General"}),
    wam_bai("d4vj8aa", "UAE central bank holds base rate at 4.40 percent",
            "The Central Bank of the UAE kept its base rate unchanged, following the US Federal Reserve decision."),
    wam_bai("e5kk9bb", "Old story", "x", gio="2026-12-10T10:00:00+04:00"),
)
EMIRATES = wam_phan_hoi(
    wam_bai("d4vj8aa", "UAE central bank holds base rate at 4.40 percent", "Same story, other list."),
    wam_bai("f6ll0cc", "Abu Dhabi non-oil exports rise 12 percent in Q3", "", badge=None), kieu="category")


def nguon_wam():
    return [s for s in sr.tai_nguon() if s.source_id in ("uae_wam_latest", "uae_wam_emirates")]


def http_wam(url):
    if "latest-news" in url:
        return 200, LATEST
    if "emirates-news" in url:
        return 200, EMIRATES
    raise AssertionError(url)


# ---------- Bộ đọc ----------
def test_wam_doc_dung_truong_va_ghep_link_suy_ra():
    tin, bo = us.WamLatestAdapter("x").phan_tich(LATEST)
    assert bo == 0 and len(tin) == 3
    t = tin[0]
    assert t.source_name == "WAM" and t.story_id == "wam:c3ui5rz"
    assert t.link == "https://www.wam.ae/en/article/c3ui5rz-international-charity-organisa" and t.link_suy_ra
    assert t.published_at == "2026-12-20T19:47:35+00:00" and t.sections == ["General"]
    # mô tả: bỏ phần đứt giữa chữ + tách câu dính liền, thêm …
    assert "families. Sheikh" in t.summary and t.summary.endswith("…") and "importan" not in t.summary


def test_wam_nhan_mac_dinh_khi_khong_co_badge():
    tin, _ = us.WamEmiratesAdapter("x").phan_tich(EMIRATES)
    assert tin[1].sections == ["Emirates news"] and tin[1].summary == ""


def test_wam_bo_bai_thieu_tieu_de_hoac_link_va_bao_loi_cau_truc():
    hong = wam_phan_hoi({"title": "", "shortCode": "a", "urlSlug": "a-b"}, {"title": "Không link"}, "rac")
    tin, bo = us.WamLatestAdapter("x").phan_tich(hong)
    assert tin == [] and bo == 3
    with pytest.raises(us.NguonLoi):
        us.WamLatestAdapter("x").phan_tich({"sections": []})
    with pytest.raises(us.NguonLoi):
        us.WamLatestAdapter("x").phan_tich([])


def test_cat_mo_ta_bi_cat():
    assert us.cat_mo_ta_bi_cat("Full sentence here.") == "Full sentence here."
    assert us.cat_mo_ta_bi_cat("The ministry said revenues rose sharply in the quart...") == "The ministry said revenues rose sharply in the…"
    assert us.cat_mo_ta_bi_cat(None) == ""


def test_link_wam_chi_nhan_host_wam():
    ad = us.WamLatestAdapter("x")
    assert ad._dung_link("https://evil.example.com/x", "")[0] == ""


# ---------- Cấu hình & thu thập ----------
def test_hai_nguon_wam_duoc_bat_dung_endpoint_nguoi_dung_cung_cap():
    ds = {s.source_id: s for s in nguon_wam()}
    assert ds["uae_wam_latest"].api_endpoint == "https://www.wam.ae/api/app/views/GetViewByUrl?url=en/list/latest-news"
    assert ds["uae_wam_emirates"].api_endpoint == "https://www.wam.ae/api/app/views/GetViewByUrl?url=en/category/emirates-news"
    for s in ds.values():
        assert s.enabled and s.trang_thai({}) == sr.ACTIVE and s.params["verified"] is False
    assert not any(s.source_id == "uae_wam" for s in sr.tai_nguon()), "mục giữ chỗ cũ phải được thay"


def test_thu_thap_khu_trung_giua_hai_danh_sach_wam_va_loc_tin_hieu(tmp_path):
    giu, loai, tk = us.thu_thap(env={}, http_get=http_wam, nguon=nguon_wam(), lich_su=dedup.LichSu(),
                                duong_dan_trang_thai=str(tmp_path / "tt.json"), bay_gio=BAY_GIO, in_log=lambda *_: None)
    tieu_de = [x["title"] for x in giu]
    assert tieu_de.count("UAE central bank holds base rate at 4.40 percent") == 1, "trùng giữa hai danh sách WAM"
    assert "Old story" not in tieu_de and any(x["ly_do"] == "qua_cu" for x in loai)
    assert tk["nguon"]["uae_wam_latest"]["trang_thai"] == sr.ACTIVE and tk["nguon"]["uae_wam_emirates"]["doc"] == 2
    assert all(x["source"] == "WAM" and x["content_rights"] == "metadata_only" for x in giu)


def test_wam_loi_http_khong_lam_hong_nguon_con_lai(tmp_path):
    def f(url):
        return (403, None) if "latest-news" in url else (200, EMIRATES)
    giu, _, tk = us.thu_thap(env={}, http_get=f, nguon=nguon_wam(), lich_su=dedup.LichSu(),
                             duong_dan_trang_thai=str(tmp_path / "tt.json"), bay_gio=BAY_GIO, in_log=lambda *_: None)
    assert tk["nguon"]["uae_wam_latest"]["trang_thai"] == "LOI" and "403" in tk["nguon"]["uae_wam_latest"]["loi"]
    assert tk["nguon"]["uae_wam_emirates"]["trang_thai"] == sr.ACTIVE


def test_tat_khan_cap_wam():
    _, _, tk = us.thu_thap(env={"NEWS_SOURCES_DISABLED": "uae_wam_latest,uae_wam_emirates"},
                           http_get=lambda u: (_ for _ in ()).throw(AssertionError("không được gọi")),
                           nguon=nguon_wam(), lich_su=dedup.LichSu(), bay_gio=BAY_GIO, in_log=lambda *_: None)
    assert {v["trang_thai"] for v in tk["nguon"].values()} == {"TAT_KHAN_CAP"}


# ---------- Prompt tóm tắt ----------
def test_file_prompt_co_day_du_yeu_cau():
    txt = open(main.DUONG_DAN_PROMPT_UAE, encoding="utf-8").read()
    assert "{{DANH_SACH_TIN}}" in txt and '"ket_qua"' in txt and "tom_tat_vn" in txt
    assert "2-3 câu" in txt
    assert "KHÔNG thêm số liệu" in txt          # quy tắc trung thực
    assert "1-2 câu" in txt                      # không độn câu khi mô tả trống


def test_dung_prompt_chen_tin_va_danh_dau_mo_ta_trong():
    p = main._dung_prompt_tom_tat_uae([(0, {"title": "A", "summary_en": "Desc A"}), (7, {"title": "B", "summary_en": ""})])
    assert "{{DANH_SACH_TIN}}" not in p
    assert "ID: 0\nTitle: A\nDescription: Desc A" in p and "ID: 7\nTitle: B\nDescription: (trống)" in p


@pytest.mark.parametrize("noi_dung", [None, "không có chỗ đặt danh sách"])
def test_prompt_du_phong_khi_thieu_hoac_hong_file(tmp_path, monkeypatch, noi_dung):
    f = tmp_path / "p.md"
    if noi_dung is not None:
        f.write_text(noi_dung, encoding="utf-8")
    monkeypatch.setattr(main, "DUONG_DAN_PROMPT_UAE", str(f))
    p = main._dung_prompt_tom_tat_uae([(0, {"title": "A", "summary_en": "Desc"})])
    assert "ID: 0" in p and "tom_tat_vn" in p and "2-3 câu" in p


def test_chia_lo_goi_gemini_va_id_dang_chuoi(monkeypatch, tmp_path):
    """Hơn 15 tin -> nhiều lần gọi; mỗi lô chỉ có id của lô đó; id trả về dạng chuỗi vẫn khớp."""
    items = [{"time": "t", "category": "c", "title": f"T{i}", "source": "WAM", "summary_en": "d", "link": f"https://www.wam.ae/en/article/{i}",
              "story_id": f"wam:{i}", "published_at": ""} for i in range(20)]
    items[0].update({"updated_at": "2026-12-21T01:00:00+00:00", "published_date": "2026-12-21", "time_precision": "date"})
    import uae_sources
    monkeypatch.setattr(uae_sources, "thu_thap", lambda **k: (items, [], {"nguon": {}, "tai_ve": 20, "qua_cu": 0, "trung_lo": 0,
                                                                          "trung_kho": 0, "bi_loc": 0, "giu": 20}))
    import signal_filter
    monkeypatch.setattr(signal_filter, "ghi_so_loai", lambda *a, **k: None)
    monkeypatch.setattr(main, "ngay_xuat_ban", lambda: "2026-12-21")
    monkeypatch.setattr(main, "WORKDIR", str(tmp_path))
    cac_lo = []

    def gia(prompt):
        ids = [int(x) for x in __import__("re").findall(r"^ID: (\d+)$", prompt, flags=__import__("re").M)]
        cac_lo.append(ids)
        return {"ket_qua": [{"id": str(i), "tom_tat_vn": f"Tóm tắt {i}"} for i in ids]}
    monkeypatch.setattr(main, "goi_gemini", gia)
    df = main.lay_tin_uae()
    assert [len(x) for x in cac_lo] == [15, 5] and cac_lo[1][0] == 15
    assert list(df["Tóm tắt AI"]) == [f"Tóm tắt {i}" for i in range(20)]
    assert df.iloc[0]["Giờ cập nhật ISO"] == "2026-12-21T01:00:00+00:00"
    assert df.iloc[0]["Ngày đăng"] == "2026-12-21"
    assert df.iloc[0]["Độ chính xác giờ"] == "date"


# ---------- Emirates247 ----------
TRENDING = {"posts": [
    {"title": "Dubai gold prices fall for second straight week, boosting jewellery and bullion sales",
     "url": "https://www.emirates247.com/business/dubai-gold-prices-fall-for-second-straight-week-boosting-jewellery-and-bullion-sales/8999",
     "image": "https://api.emirates247.com/x.webp", "section": "Business", "author": "Ahmed El Sherbiny", "pubDate": "2026-12-20T08:31:00"},
    {"title": "Dubai introduces Dh500 photography permit for weddings from January 2027",
     "url": "https://www.emirates247.com/uae/dubai-introduces-dh500-photography-permit-for-weddings-and-social-events-from-january-2027/9007",
     "section": "UAE", "author": "Staff", "pubDate": "2026-12-20T12:49:00"},
    {"title": "Old", "url": "https://www.emirates247.com/uae/old/8000", "section": "UAE", "pubDate": "2026-12-10T12:49:00"},
]}
FEATURED = {"articles": [
    {"id": 270969, "title": "Dubai introduces Dh500 photography permit for weddings from January 2027",
     "permalinkPath": "uae/dubai-introduces-dh500-photography-permit-for-weddings-and-social-events-from-january-2027/9007",
     "sectionId": 18, "sectionName": "UAE", "subSectionName": "", "publishTime": "2026-12-20T12:49:00+04:00", "isBreakingNews": False},
    {"id": 270970, "title": "UAE non-oil trade rises 14 percent in nine months", "permalinkPath": "business/uae-non-oil-trade-rises/9020",
     "sectionName": "Business", "subSectionName": "Economy", "publishTime": "2026-12-21T01:10:00+04:00"},
]}


def nguon_e247():
    return [s for s in sr.tai_nguon() if s.source_id.startswith("uae_emirates247")]


def http_e247(url):
    return (200, TRENDING) if "trending" in url else (200, FEATURED)


def test_e247_trending_khong_suy_gio_uae_cho_pubdate_thieu_mui_gio():
    tin, bo = us.Emirates247TrendingAdapter("x").phan_tich(TRENDING)
    assert bo == 0 and len(tin) == 3
    t = tin[0]
    assert t.story_id == "e247:8999" and not t.link_suy_ra and t.summary == ""
    assert t.published_at == "" and t.time_basis == "unknown"
    assert t.sections == ["Business"] and t.author == "Ahmed El Sherbiny" and t.source_name == "Emirates247"


def test_e247_date_only_is_kept_without_inventing_midnight():
    raw = {"posts": [dict(TRENDING["posts"][0], pubDate="2026-12-01")]}
    tin, _ = us.Emirates247TrendingAdapter("x").phan_tich(raw)
    assert tin[0].published_at == ""
    assert tin[0].published_date == "2026-12-01"
    assert tin[0].time_basis == "published" and tin[0].time_precision == "date"
    assert us._thanh_tin_kho(tin[0])["time"] == "01/12/2026"


def test_e247_epoch_timestamp_is_not_treated_as_naive():
    epoch = int(datetime(2026, 12, 1, 6, 0, tzinfo=timezone.utc).timestamp())
    raw = {"posts": [dict(TRENDING["posts"][0], pubDate=epoch)]}
    tin, _ = us.Emirates247TrendingAdapter("x").phan_tich(raw)
    assert tin[0].published_at == "2026-12-01T06:00:00+00:00"
    assert tin[0].time_basis == "published"


def test_e247_featured_ghep_link_tu_permalink_va_doc_muc_phu():
    tin, _ = us.Emirates247FeaturedAdapter("x").phan_tich(FEATURED)
    assert tin[1].link == "https://www.emirates247.com/business/uae-non-oil-trade-rises/9020" and tin[1].link_suy_ra
    assert tin[1].sections == ["Business", "Economy"] and tin[1].published_at == "2026-12-20T21:10:00+00:00"
    assert tin[0].story_id == "e247:9007"


def test_e247_bao_loi_cau_truc_va_chan_host_la():
    with pytest.raises(us.NguonLoi):
        us.Emirates247TrendingAdapter("x").phan_tich({"khac": 1})
    tin, bo = us.Emirates247TrendingAdapter("x").phan_tich({"posts": [{"title": "A", "url": "https://evil.example.com/a/123"}, "rac"]})
    assert tin == [] and bo == 2


def test_hai_nguon_e247_duoc_bat_dung_endpoint():
    ds = {s.source_id: s for s in nguon_e247()}
    assert ds["uae_emirates247_trending"].api_endpoint == "https://www.emirates247.com/api/trending"
    assert ds["uae_emirates247_featured"].api_endpoint == "https://www.emirates247.com/api/featured-articles"
    assert all(s.enabled and s.trang_thai({}) == sr.ACTIVE and s.params["verified"] is False for s in ds.values())


def test_e247_khu_trung_cheo_hai_feed_theo_ma_tin(tmp_path):
    # Đây là unit test của adapter/khử trùng, không phải chạy mạng thật.
    # Tắt cờ robots chỉ trong mock để vẫn kiểm tra được hai payload API.
    nguon = nguon_e247()
    for s in nguon:
        s.params = dict(s.params or {})
        s.params["api_robots_disallowed"] = False
    trending_co_mui_gio = copy.deepcopy(TRENDING)
    for post in trending_co_mui_gio["posts"]:
        post["pubDate"] += "+04:00"

    def http_co_mui_gio(url):
        return (200, trending_co_mui_gio) if "trending" in url else (200, FEATURED)

    giu, loai, tk = us.thu_thap(env={}, http_get=http_co_mui_gio, nguon=nguon, lich_su=dedup.LichSu(),
                                duong_dan_trang_thai=str(tmp_path / "tt.json"), bay_gio=BAY_GIO, in_log=lambda *_: None)
    assert tk["tai_ve"] == 5 and tk["trung_lo"] >= 1, "tin 9007 xuất hiện ở cả hai feed phải chỉ còn một"
    ma = [x["story_id"] for x in giu]
    assert len(ma) == len(set(ma)) and ma.count("e247:9007") <= 1
    assert all(x["source"] == "Emirates247" and x["content_rights"] == "metadata_only" and x["summary_en"] == "" for x in giu)


def test_e247_api_bi_robots_khong_duoc_goi(tmp_path):
    called = []

    def http_khong_duoc(_url):
        called.append(_url)
        raise AssertionError("API /api bị robots.txt disallow")

    giu, _loai, tk = us.thu_thap(
        env={}, http_get=http_khong_duoc, nguon=nguon_e247(), lich_su=dedup.LichSu(),
        duong_dan_trang_thai=str(tmp_path / "tt.json"), bay_gio=BAY_GIO, in_log=lambda *_: None,
    )
    assert called == []
    assert giu == []
    assert all(tk["nguon"][s.source_id]["api_skipped"] for s in nguon_e247())


def test_e247_api_bi_robots_van_dung_rss_khong_goi_api(tmp_path, monkeypatch):
    source = next(s for s in nguon_e247() if s.source_id == "uae_emirates247_trending")
    source.params = dict(source.params or {})
    source.params.update({"filter_policy": "off", "exclude_sections": [], "max_age_hours": None})
    source.params["rss"] = source.params["rss"][:1]
    api_called = []
    xml_called = []

    def http_api(_url):
        api_called.append(_url)
        raise AssertionError("không được gọi API")

    rss = b"""<rss version='2.0'><channel><title>UAE</title>
      <item><title>Tin UAE co ngay dang</title>
      <link>https://www.emirates247.com/uae/example/8311</link>
      <pubDate>Mon, 21 Dec 2026 10:00:00 GMT</pubDate></item>
      </channel></rss>"""

    def http_xml(url):
        xml_called.append(url)
        return 200, rss

    monkeypatch.setattr(us, "http_get_json", http_api)
    monkeypatch.setattr(us, "http_get_rss", http_xml)
    giu, _loai, tk = us.thu_thap(
        env={}, nguon=[source], lich_su=dedup.LichSu(),
        duong_dan_trang_thai=str(tmp_path / "tt.json"), bay_gio=BAY_GIO, in_log=lambda *_: None,
    )
    assert api_called == []
    assert xml_called == source.params["rss"]
    assert [x["story_id"] for x in giu] == ["e247:8311"]
    assert tk["bo_qua_robots"] == 1
    assert tk["nguon"][source.source_id]["api_skipped"] is True
    assert tk["nguon"][source.source_id]["doc"] == 1

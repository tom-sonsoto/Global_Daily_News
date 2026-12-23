# -*- coding: utf-8 -*-
"""Kiểm thử nguồn UAE (Gulf News, Khaleej Times). TOÀN BỘ dữ liệu ở đây là GIẢ LẬP (mock), không gọi mạng.

Fixture Khaleej Times dựng từ các trường đã thấy trong phản hồi thật (status, message, data[].id/headline/slug/seo/
author_name/first_published_at/last_published_at/sections). Fixture Gulf News chỉ dựng từ cấu trúc thấy trên ảnh chụp
(items[].story.{seo, author-name, updated-at}) cộng các tên trường Quintype phổ biến (headline, slug, url,
first-published-at) — các trường đó CHƯA được xác minh với phản hồi thật, nên test chỉ chứng minh bộ đọc xử lý đúng
các dạng đó, không chứng minh API thật trả đúng như vậy (xem tools/kiem_tra_nguon.py).
"""
import json
from datetime import datetime, timezone

import pytest

import dedup
import source_registry as sr
import uae_sources as us

BAY_GIO = datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc)
MS = lambda iso: int(datetime.fromisoformat(iso).timestamp() * 1000)    # noqa: E731


def kt_bai(i, headline, slug, desc="", gio="2026-12-19T06:00:00+00:00", **kw):
    b = {"id": i, "headline": headline, "slug": f"{slug}?utm_source=article&utm_campaign=infinite",
         "seo": {"meta_description": desc}, "author_name": "Staff Reporter", "tags": [],
         "first_published_at": MS(gio), "last_published_at": MS(gio),
         "sections": [{"slug": "uae", "name": "UAE"}, {"slug": "business", "name": "Business"}]}
    b.update(kw)
    return b


def gn_bai(i, headline, slug, desc="", gio="2026-12-19T05:00:00+00:00", **kw):
    st = {"id": i, "headline": headline, "slug": slug, "first-published-at": MS(gio), "updated-at": MS(gio),
          "author-name": "Desk", "seo": {"meta-title": headline, "meta-description": desc, "meta-keywords": "uae"}, "tags": []}
    st.update(kw)
    return {"id": i, "type": "story", "story": st}


KT = {"status": "success", "message": "ok", "data": [
    kt_bai("k1", "UAE central bank cuts interest rates by 25 basis points", "business/uae-central-bank-cuts-rates",
           "The Central Bank of the UAE lowered its base rate, tracking the US Federal Reserve."),
    kt_bai("k2", "Six suspected gang members arrested in Dubai over bank card fraud", "uae/crime/six-suspected",
           "Police said the suspects..."),
    kt_bai("k3", "Dubai air taxis, cars and Metro: what residents can expect in 2027", "uae/transport/air-taxis"),
    kt_bai("k4", "Old budget story", "business/old", "x", gio="2026-12-10T06:00:00+00:00"),
]}

# Mẫu phản hồi searchadvancestories do người dùng cung cấp: data là object,
# stories là mảng và mỗi story đã có url/subheadline thay vì chỉ có slug.
KT_SEARCH = {
    "status": True,
    "message": "Data Fetched",
    "data": {
        "total": 1,
        "stories": [{
            "id": "963d4bb0-6766-4b45-a8c4-dbea6901be07",
            "headline": "Dubai's DIFC tightens AI data protection rules, sets 2028 deadline",
            "slug": "business/dubais-difc-tightens-ai-data-protection-rules-sets-2028-deadline",
            "url": "https://www.khaleejtimes.com/business/dubais-difc-tightens-ai-data-protection-rules-sets-2028-deadline",
            "seo": {"meta_description": ""},
            "subheadline": "New regulations clarify responsibilities for developers and users of advanced systems.",
            "first_published_at": MS("2026-12-19T06:00:00+00:00"),
            "last_published_at": MS("2026-12-19T06:00:00+00:00"),
            "sections": [],
        }],
    },
}

GN = {"items": [
    gn_bai("g1", "Dubai property transactions hit record high as foreign investors return", "business/property/dubai-record",
           "Real estate deals rose sharply in November."),
    gn_bai("g2", "UAE central bank cuts interest rates by 25 basis points", "business/banking/uae-cbuae-cuts", "Rate cut explained."),
    gn_bai("g3", "Celebrity wedding stuns Dubai", "entertainment/celeb-wedding"),
], "config": {"trending-duration-hours": "24"}}


def nguon_thu():
    return [s for s in sr.tai_nguon() if s.source_id in ("uae_gulf_news", "uae_khaleej_times")]


def http_gia(map_url):
    def f(url):
        for k, v in map_url.items():
            if k in url:
                if isinstance(v, Exception):
                    raise v
                return v
        raise AssertionError(f"URL không dự kiến: {url}")
    return f


def chay(tmp_path, kt=(200, KT), gn=(200, GN), ls=None, env=None):
    return us.thu_thap(env=env if env is not None else {}, http_get=http_gia({"khaleejtimes": kt, "gulfnews": gn}),
                       nguon=nguon_thu(), lich_su=ls if ls is not None else dedup.LichSu(),
                       duong_dan_trang_thai=str(tmp_path / "tt.json"), bay_gio=BAY_GIO, in_log=lambda *_: None)


# ---------- Bộ đọc ----------
def test_khaleej_doc_dung_truong_va_bo_utm():
    tin, bo = us.KhaleejTimesAdapter("x").phan_tich(KT)
    assert bo == 0 and len(tin) == 4
    t = tin[0]
    assert t.link == "https://www.khaleejtimes.com/business/uae-central-bank-cuts-rates" and "utm" not in t.link
    assert t.link_suy_ra is True and t.story_id == "kt:k1" and t.author == "Staff Reporter"
    assert t.published_at == "2026-12-19T06:00:00+00:00" and t.sections == ["UAE", "Business"]


def test_khaleej_doc_data_stories_va_subheadline():
    tin, bo = us.KhaleejTimesAdapter("x").phan_tich(KT_SEARCH)
    assert bo == 0 and len(tin) == 1
    t = tin[0]
    assert t.link == KT_SEARCH["data"]["stories"][0]["url"] and t.link_suy_ra is False
    assert t.summary == "New regulations clarify responsibilities for developers and users of advanced systems."
    assert t.published_at == "2026-12-19T06:00:00+00:00" and t.time_basis == "published"
    assert t.story_id == "kt:963d4bb0-6766-4b45-a8c4-dbea6901be07" and t.sections == []


def test_gulf_news_doc_cau_truc_items_story():
    tin, bo = us.GulfNewsAdapter("x").phan_tich(GN)
    assert bo == 0 and len(tin) == 3
    assert tin[0].link == "https://gulfnews.com/business/property/dubai-record" and tin[0].story_id == "gn:g1"
    assert tin[0].time_basis == "published" and tin[0].summary.startswith("Real estate")


def test_gulf_news_uu_tien_truong_url_cua_nguon_va_chi_nhan_dung_host():
    ok = gn_bai("a", "A headline here", "s", url="https://gulfnews.com/business/x?utm_source=z")
    xau = gn_bai("b", "Another headline", "s", url="https://evil.example.com/x")
    tin, bo = us.GulfNewsAdapter("x").phan_tich({"items": [ok, xau]})
    assert [t.link for t in tin] == ["https://gulfnews.com/business/x"] and bo == 1 and tin[0].link_suy_ra is False


def test_gulf_news_first_published_beats_later_publication_and_update():
    b = gn_bai("a", "Original publication", "x/y", gio="2026-12-19T05:00:00+00:00")
    b["story"]["published-at"] = MS("2026-12-20T02:25:10+00:00")
    b["story"]["last-published-at"] = MS("2026-12-20T02:25:10+00:00")
    b["story"]["updated-at"] = MS("2026-12-21T09:00:00+00:00")
    tin, _ = us.GulfNewsAdapter("x").phan_tich({"items": [b]})
    assert tin[0].published_at == "2026-12-19T05:00:00+00:00"
    assert tin[0].time_basis == "published"
    assert tin[0].updated_at == "2026-12-20T02:25:10+00:00"


def test_gulf_news_chi_co_updated_at_danh_dau_co_so_gio():
    b = gn_bai("a", "Some headline text", "x/y")
    del b["story"]["first-published-at"]
    tin, _ = us.GulfNewsAdapter("x").phan_tich({"items": [b]})
    assert tin[0].time_basis == "updated"
    # Luồng thường giữ fallback legacy; backfill có test riêng chặn fallback này.
    assert tin[0].published_at == "2026-12-19T05:00:00+00:00"
    assert tin[0].updated_at == "2026-12-19T05:00:00+00:00"


def test_gulf_news_tieu_de_du_phong_tu_seo_meta_title():
    b = gn_bai("a", "ignored", "x/y")
    del b["story"]["headline"]
    b["story"]["seo"]["meta-title"] = "SEO title used"
    tin, _ = us.GulfNewsAdapter("x").phan_tich({"items": [b]})
    assert tin[0].title == "SEO title used"


def test_bai_thieu_tieu_de_hoac_link_bi_bo_va_duoc_dem():
    kem = [{"id": 1, "headline": "", "slug": "a/b"}, {"id": 2, "headline": "Has title", "slug": ""}, "rác", kt_bai("3", "Good headline", "a/c")]
    tin, bo = us.KhaleejTimesAdapter("x").phan_tich({"status": "success", "data": kem})
    assert len(tin) == 1 and bo == 3


def test_cau_truc_la_nem_loi_cau_truc():
    for ad, raw in ((us.GulfNewsAdapter("x"), {"unexpected": 1}), (us.KhaleejTimesAdapter("x"), {"status": "success"}),
                    (us.KhaleejTimesAdapter("x"), {"status": "success", "data": {"total": 0}}),
                    (us.KhaleejTimesAdapter("x"), {"status": "error", "message": "nope"}), (us.GulfNewsAdapter("x"), [])):
        with pytest.raises(us.NguonLoi) as e:
            ad.phan_tich(raw)
        assert e.value.loai == "cau_truc"


def test_lam_sach_van_ban_bo_html_va_cat_o_ranh_gioi_tu():
    s = us.lam_sach_van_ban("<p>Hello &amp; <b>welcome</b></p>  to   UAE")
    assert s == "Hello & welcome to UAE"
    dai = us.lam_sach_van_ban("word " * 200)
    assert len(dai) <= us.TOI_DA_MO_TA + 1 and dai.endswith("…") and not dai.endswith(" …")


def test_doi_thoi_gian_cac_dang():
    assert us.doi_thoi_gian(1797675327596) == us.doi_thoi_gian(1797675327)          # ms và giây
    assert us.doi_thoi_gian("2026-12-19T06:00:00Z") == "2026-12-19T06:00:00+00:00"
    assert us.doi_thoi_gian("2026-12-19T06:00:00") == "" and us.doi_thoi_gian("rác") == "" and us.doi_thoi_gian(None) == ""
    assert us.sang_gio_vn("2026-12-19T06:00:00+00:00") == "19/12/2026 13:00"


# ---------- Điều phối ----------
def test_thu_thap_loc_trung_va_cu(tmp_path):
    items, loai, tk = chay(tmp_path)
    titles = [i["title"] for i in items]
    # Gulf News g2 và Khaleej k1 là cùng một tin (tiêu đề y hệt, khác nguồn): chỉ giữ MỘT và ghi nguồn còn lại
    assert sum("central bank cuts interest rates" in t for t in titles) == 1
    giu = next(i for i in items if "central bank cuts" in i["title"])
    assert len(giu["related_articles"]) == 1 and giu["related_articles"][0]["source"] in ("Gulf News", "Khaleej Times")
    assert any("property transactions" in t for t in titles)
    # tin tội phạm / giải trí / không có tín hiệu / quá cũ không được giữ, nhưng có trong sổ loại kèm lý do
    ly_do = {l["title"]: l["ly_do"] for l in loai}
    assert "Six suspected gang members arrested in Dubai over bank card fraud" in ly_do
    assert ly_do["Old budget story"] == "qua_cu"
    assert all(l["ly_do"] for l in loai) and all(l["muc"] == "uae-news" for l in loai)
    assert tk["tai_ve"] == 7 and tk["qua_cu"] == 1 and tk["trung_lo"] == 1 and tk["giu"] == len(items) == 2
    for i in items:
        assert i["market"] == "UAE" and i["content_rights"] == "metadata_only" and i["link"].startswith("https://")
        assert i["source"] in ("Gulf News", "Khaleej Times") and i["loc"] == "keep"


def test_thu_thap_doc_response_data_stories(tmp_path):
    ds = [s for s in nguon_thu() if s.source_id == "uae_khaleej_times"]
    for s in ds:
        s.params = dict(s.params, filter_policy="off")
    items, _, tk = us.thu_thap(
        env={}, http_get=http_gia({"khaleejtimes": (200, KT_SEARCH)}), nguon=ds,
        lich_su=dedup.LichSu(), duong_dan_trang_thai=str(tmp_path / "tt.json"),
        bay_gio=BAY_GIO, in_log=lambda *_: None,
    )
    assert len(items) == 1
    assert items[0]["source"] == "Khaleej Times"
    assert items[0]["link"] == KT_SEARCH["data"]["stories"][0]["url"]
    assert items[0]["summary_en"] == "New regulations clarify responsibilities for developers and users of advanced systems."
    assert tk["nguon"]["uae_khaleej_times"]["doc"] == 1


def test_thu_thap_khong_luu_toan_van_chi_mo_ta_ngan(tmp_path):
    dai = kt_bai("kx", "UAE banks report record profit this quarter", "business/banks", "word " * 400)
    items, _, _ = chay(tmp_path, kt=(200, {"status": "success", "data": [dai]}), gn=(200, {"items": []}))
    # Gulf News trả mảng rỗng -> lỗi cấu trúc (không đọc ra bài nào), nguồn kia vẫn chạy
    assert len(items) == 1 and len(items[0]["summary_en"]) <= us.TOI_DA_MO_TA + 1
    assert not any(k in items[0] for k in ("body", "content", "text", "full_text"))


def test_thu_thap_khong_lap_lai_bai_da_co_trong_kho(tmp_path):
    items, _, _ = chay(tmp_path)
    # Mô phỏng: các tin đã giữ đã được lưu vào kho ở lần chạy trước
    ls = dedup.LichSu()
    for i in items:
        ls.them(dict(i, id="x" + i["story_id"]))
    items2, loai2, tk2 = chay(tmp_path, ls=ls)
    assert items2 == [] and tk2["trung_kho"] >= 2
    assert any(l["ly_do"].startswith("duplicate:da_co_trong_kho") for l in loai2)


def test_thu_thap_kho_ngay_sau_khong_loai_tin_cua_target(tmp_path, monkeypatch):
    monkeypatch.setattr(dedup, "DATA_DIR", str(tmp_path))
    nguon = [s for s in nguon_thu() if s.source_id == "uae_gulf_news"]
    env = {"NGAY_XUAT_BAN": "2026-12-19"}
    http = http_gia({"gulfnews": (200, GN)})

    # Lấy metadata mẫu trước, sau đó đặt chính tin đó vào kho ngày sau target.
    dau_tien, _, _ = us.thu_thap(
        env=env, http_get=http, nguon=nguon, lich_su=dedup.LichSu(),
        duong_dan_trang_thai=str(tmp_path / "tt-dau.json"), bay_gio=BAY_GIO,
        in_log=lambda *_: None,
    )
    target = next(i for i in dau_tien if "property transactions" in i["title"])
    (tmp_path / "2026-12-20.json").write_text(json.dumps({
        "date": "2026-12-20",
        "sections": [{"id": "uae-news", "items": [target]}],
    }), encoding="utf-8")

    # Không truyền lich_su: collector phải tự đọc kho, nhưng chỉ đến target.
    # Nếu đọc file 2026-12-20, tin này sẽ bị đánh duplicate và mất khỏi kết quả.
    lai, loai, _ = us.thu_thap(
        env=env, http_get=http, nguon=nguon,
        duong_dan_trang_thai=str(tmp_path / "tt-sau.json"), bay_gio=BAY_GIO,
        in_log=lambda *_: None,
    )
    assert target["story_id"] in {i["story_id"] for i in lai}
    assert not any(x["link"] == target["link"] for x in loai)


def test_mot_nguon_loi_khong_lam_hong_nguon_kia_va_ghi_trang_thai(tmp_path):
    items, _, tk = chay(tmp_path, gn=(403, {"error": "forbidden"}))
    assert tk["nguon"]["uae_gulf_news"]["trang_thai"] == "LOI" and "403" in tk["nguon"]["uae_gulf_news"]["loi"]
    assert tk["nguon"]["uae_khaleej_times"]["trang_thai"] == sr.ACTIVE and len(items) >= 1
    tt = json.loads((tmp_path / "tt.json").read_text(encoding="utf-8"))
    assert tt["uae_gulf_news"]["last_error"]["message"].startswith("[http]")
    assert tt["uae_khaleej_times"]["last_success_at"]


def test_loi_mang_va_json_hong_va_cau_truc_doi(tmp_path):
    _, _, tk = chay(tmp_path, gn=us.NguonLoi("mang", "timeout"), kt=(200, None))
    assert "[mang]" in tk["nguon"]["uae_gulf_news"]["loi"] and "[json]" in tk["nguon"]["uae_khaleej_times"]["loi"]
    _, _, tk = chay(tmp_path, kt=(200, {"status": "success", "data": [{"x": 1}]}), gn=(200, {"items": [{"y": 2}]}))
    assert "cấu trúc" in tk["nguon"]["uae_khaleej_times"]["loi"] and "cấu trúc" in tk["nguon"]["uae_gulf_news"]["loi"]


def test_tat_khan_cap_bang_bien_moi_truong_khong_goi_mang(tmp_path):
    def khong_duoc_goi(url):
        raise AssertionError("không được gọi mạng khi nguồn bị tắt")
    items, _, tk = us.thu_thap(env={"NEWS_SOURCES_DISABLED": "uae_gulf_news, uae_khaleej_times"}, http_get=khong_duoc_goi,
                               nguon=nguon_thu(), lich_su=dedup.LichSu(), duong_dan_trang_thai=str(tmp_path / "tt.json"),
                               bay_gio=BAY_GIO, in_log=lambda *_: None)
    assert items == [] and all(v["trang_thai"] == "TAT_KHAN_CAP" for v in tk["nguon"].values())


def test_nguon_disabled_trong_registry_khong_duoc_goi(tmp_path):
    ds = nguon_thu()
    for s in ds:
        s.enabled = False
    items, _, tk = us.thu_thap(env={}, http_get=lambda u: (_ for _ in ()).throw(AssertionError("không được gọi")),
                               nguon=ds, lich_su=dedup.LichSu(), duong_dan_trang_thai=str(tmp_path / "tt.json"),
                               bay_gio=BAY_GIO, in_log=lambda *_: None)
    assert items == [] and all(v["trang_thai"] == sr.DISABLED for v in tk["nguon"].values())


def test_chinh_sach_loc_off_giu_het_va_keep_only_mac_dinh_loai_tin_khong_tin_hieu(tmp_path):
    ds = nguon_thu()
    for s in ds:
        s.params = dict(s.params, filter_policy="off")
    items, _, _ = us.thu_thap(env={}, http_get=http_gia({"khaleejtimes": (200, KT), "gulfnews": (200, GN)}), nguon=ds,
                              lich_su=dedup.LichSu(), duong_dan_trang_thai=str(tmp_path / "tt.json"), bay_gio=BAY_GIO,
                              in_log=lambda *_: None)
    assert any("Six suspected gang" in i["title"] for i in items)        # off: giữ cả tin tội phạm (chỉ để so sánh)


def test_dang_ky_hai_nguon_dung_endpoint_nguoi_dung_cung_cap():
    ds = {s.source_id: s for s in nguon_thu()}
    assert ds["uae_gulf_news"].api_endpoint == "https://gulfnews.com/api/v1/collections/latest-stories?limit=1000"
    assert ds["uae_khaleej_times"].api_endpoint == "https://www.khaleejtimes.com/contentapi/v1/searchadvancestories?section-name=Business&sort=latest-published&limit=14&offset=0"
    for s in ds.values():
        assert s.api_key_env == "" and s.params["verified"] is False and s.params["filter_policy"] == "keep_relevant"
        assert "ĐIỀU KHOẢN" in s.note


def test_http_get_json_khong_thu_lai_khi_403(monkeypatch):
    import requests
    so_goi = []

    class R:
        status_code = 403
        def json(self): return {"e": 1}
    monkeypatch.setattr(requests, "get", lambda *a, **k: so_goi.append(1) or R())
    assert us.http_get_json("https://x.test", ngu=lambda s: None)[0] == 403
    assert len(so_goi) == 1


def test_http_get_json_thu_lai_mot_lan_khi_5xx_roi_bao_loi(monkeypatch):
    import requests
    so_goi = []

    class R:
        status_code = 503
        def json(self): return {}
    monkeypatch.setattr(requests, "get", lambda *a, **k: so_goi.append(1) or R())
    with pytest.raises(us.NguonLoi):
        us.http_get_json("https://x.test", ngu=lambda s: None)
    assert len(so_goi) == 2


# ---------- Công cụ kiểm tra trực tiếp (mock) ----------
def test_kiem_tra_nguon_bao_cao_va_khong_ghi_kho():
    from tools import kiem_tra_nguon as kn
    s = next(x for x in nguon_thu() if x.source_id == "uae_khaleej_times")
    robots = "User-agent: *\nDisallow: /contentapi/\n"
    kq = kn.kiem_tra_mot_nguon(s, http_get=lambda u: (200, KT),
                               http_text=lambda u: (200, robots) if u.endswith("robots.txt") else (200, "<html>"), mo_link=True)
    assert kq["doc"] == 4 and kq["link_suy_ra"] == 4 and len(kq["mo_link"]) == 3
    assert kq["robots"]["bot_cua_ban_duoc_phep_goi_endpoint"] is False       # robots.txt giả lập CẤM -> công cụ phải báo đúng
    kq2 = kn.kiem_tra_mot_nguon(s, http_get=lambda u: (403, {"e": 1}), http_text=lambda u: (404, ""))
    assert "KHÔNG ĐỌC ĐƯỢC" in kq2["ket_luan"] and "doc" not in kq2


def test_loai_theo_chuyen_muc_cua_bao_truoc_khi_xet_noi_dung(tmp_path):
    """Ca thật 20/12/2026: tin cricket 'Gulf Giants ... Dubai Capitals' lọt bộ lọc từ khoá vì tên đội chứa từ 'capitals'.
    Tiêu đề không nói 'cricket', nhưng báo gán chuyên mục CRICKET -> bị loại ở tầng 0."""
    tieu_de = "Alzarri Joseph makes history as Gulf Giants enter final after dominating Dubai Capitals"
    b = gn_bai("c1", tieu_de, "sport/cricket/x", "Gulf Giants beat Dubai Capitals.")
    b["story"]["sections"] = [{"name": "Cricket"}]
    items, loai, tk = chay(tmp_path, kt=(200, {"status": "success", "data": []}), gn=(200, {"items": [b, gn_bai("g1", "UAE central bank cuts interest rates by 25 basis points", "b/x", "Rate cut.")]}))
    assert tieu_de not in [i["title"] for i in items]
    assert any(l["title"] == tieu_de and l["ly_do"] == "loai_muc_nguon:Cricket" for l in loai)
    assert any("central bank" in i["title"] for i in items)


def test_loai_theo_duong_dan_chuyen_muc_khi_ten_chi_la_ipl(tmp_path):
    """API thật có thể trả sections=[IPL] nhưng URL mang /sport/cricket/ipl."""
    tieu_de = "Delhi Capitals name KL Rahul captain for IPL 2027"
    b = gn_bai("c2", tieu_de, "sport/cricket/ipl/delhi-capitals")
    b["story"]["sections"] = [{"name": "IPL", "section-url": "https://gulfnews.com/sport/cricket/ipl"}]
    items, loai, _ = chay(
        tmp_path,
        kt=(200, {"status": "success", "data": []}),
        gn=(200, {"items": [b]}),
    )
    assert items == []
    assert [(x["title"], x["ly_do"]) for x in loai] == [(tieu_de, "loai_muc_nguon:sport")]

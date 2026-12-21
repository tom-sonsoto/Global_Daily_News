# -*- coding: utf-8 -*-
"""Đầu-cuối OFFLINE cho nguồn UAE: lấy tin (API giả lập) -> khử trùng/lọc -> kho -> PDF; chạy lại phiên sau không lặp tin.
Không gọi mạng, Gemini hay email thật. Dữ liệu API là mock (xem tests/test_uae_sources.py)."""
import json
import os
import sys

import pandas as pd
import pytest

GOC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, GOC)
sys.path.insert(0, os.path.join(GOC, "tests"))

os.environ.setdefault("GEMINI_API_KEY", "khoa-gia-lap-cho-kiem-thu")   # khoá giả, không gọi mạng

import archive  # noqa: E402
import dedup  # noqa: E402
import main  # noqa: E402
import signal_filter  # noqa: E402
import source_registry  # noqa: E402
import uae_sources  # noqa: E402
from test_uae_sources import GN, KT, http_gia  # noqa: E402

NGAY = "2026-12-19"


@pytest.fixture
def kho(tmp_path, monkeypatch):
    docs = tmp_path / "docs"
    (docs / "data").mkdir(parents=True)
    (docs / "pdf").mkdir(parents=True)
    for mod, ten, gt in ((archive, "DOCS_DIR", docs), (archive, "DATA_DIR", docs / "data"), (archive, "PDF_DIR", docs / "pdf"),
                         (dedup, "DATA_DIR", docs / "data"), (signal_filter, "THU_MUC_LOAI", docs / "data" / "_loai"),
                         (source_registry, "DUONG_DAN_TRANG_THAI", docs / "data" / "_nguon_trang_thai.json")):
        monkeypatch.setattr(mod, ten, str(gt))
    monkeypatch.setattr(main, "WORKDIR", str(tmp_path))
    monkeypatch.setattr(main, "ngay_xuat_ban", lambda: NGAY)
    monkeypatch.setenv("PHIEN", "sang")
    # Fixture này chỉ mock Gulf/Khaleej; tắt các nguồn khác để fallback RSS
    # không âm thầm gọi mạng thật trong test offline.
    monkeypatch.setenv("NEWS_SOURCES_DISABLED", "uae_wam_latest,uae_wam_emirates,uae_emirates247_trending,uae_emirates247_featured")
    monkeypatch.setattr(uae_sources, "http_get_json", http_gia({"khaleejtimes": (200, KT), "gulfnews": (200, GN)}))
    # Giả lập thời điểm chạy để bài "quá cũ" có nghĩa ổn định
    from datetime import datetime, timezone
    real = uae_sources.thu_thap
    monkeypatch.setattr(uae_sources, "thu_thap",
                        lambda **k: real(bay_gio=datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc), **k))
    # Gemini giả: tóm tắt tiếng Việt cố định
    monkeypatch.setattr(main, "goi_gemini", lambda prompt: {"ket_qua": [{"id": i, "tom_tat_vn": f"Tóm tắt VN {i}"} for i in range(10)]})
    return tmp_path


def test_lay_tin_uae_ghi_kho_dung_cau_truc_va_phien_sau_khong_lap(kho):
    df = main.lay_tin_uae()
    assert len(df) == 2 and set(df["Nguồn báo"]) <= {"Gulf News", "Khaleej Times"}
    assert all(s.startswith("Tóm tắt VN") for s in df["Tóm tắt AI"])

    archive.luu_ban_tin(None, None, None, None, None, df_uae=df, gio_hien_thi="07:31 ngày 19/12/2026", ngay=NGAY, phien="sang")
    goi = json.loads((kho / "docs" / "data" / f"{NGAY}.json").read_text(encoding="utf-8"))
    muc = next(m for m in goi["sections"] if m["id"] == "uae-news")
    assert muc["group"] == "Quốc tế" and len(muc["items"]) == 2
    it = muc["items"][0]
    for k in ("time", "category", "title", "source", "summary", "link", "ed"):          # trường cũ vẫn đủ
        assert k in it
    assert it["market"] == "UAE" and it["content_rights"] == "metadata_only" and it["story_id"][:3] in ("gn:", "kt:")
    assert it["id"] and it["canonical_url"] and it["title_en"] == it["title"] and it["summary_en"]
    assert "utm" not in it["link"]
    # Sổ loại có lý do cho từng tin bị bỏ
    loai = json.loads((kho / "docs" / "data" / "_loai" / f"{NGAY}.json").read_text(encoding="utf-8"))["items"]
    assert loai and all(x["ly_do"] for x in loai)

    # Phiên chiều: API trả đúng danh sách cũ -> không thêm tin nào, không gọi Gemini, không để lại CSV cũ
    monkeypatch_goi = main.goi_gemini
    main.goi_gemini = lambda p: (_ for _ in ()).throw(AssertionError("không được gọi Gemini khi không còn tin mới"))
    try:
        df2 = main.lay_tin_uae()
    finally:
        main.goi_gemini = monkeypatch_goi
    assert df2.empty and not (kho / "uae_tin_noi_bat.csv").exists()
    archive.luu_ban_tin(None, None, None, None, None, df_uae=df2, gio_hien_thi="16:31 ngày 19/12/2026", ngay=NGAY, phien="chieu")   # không tin -> không đụng kho


def test_luu_ban_tin_khong_df_uae_khong_doi_hanh_vi_cu(kho):
    df = pd.DataFrame([{"Thời gian": "19/12/2026 06:00", "Chuyên mục": "Kinh tế Vĩ mô", "Tiêu đề gốc": "Tin vĩ mô",
                        "Link": "https://vidu.vn/1", "Tóm tắt AI (Đã xác minh)": "Tóm tắt."}])
    archive.luu_ban_tin(df, None, None, None, None, gio_hien_thi="07:31 ngày 19/12/2026", ngay=NGAY, phien="sang")
    goi = json.loads((kho / "docs" / "data" / f"{NGAY}.json").read_text(encoding="utf-8"))
    assert [m["id"] for m in goi["sections"]] == ["trong-nuoc"]


def test_pdf_ba_ngon_ngu_co_muc_uae(kho):
    df = main.lay_tin_uae()
    archive.luu_ban_tin(None, None, None, None, None, df_uae=df, gio_hien_thi="07:31 ngày 19/12/2026", ngay=NGAY, phien="sang")
    kq, _ = main.xuat_bao_cao_pdf(None, None, None, None, None, ngay=NGAY, df_uae=df)
    assert set(kq) == {"vi", "en", "bilingual"}
    assert all(os.path.getsize(m["path"]) > 1000 for m in kq.values())


def test_lay_tin_uae_giu_source_type_google(kho, monkeypatch):
    item = {
        "time": "19/12/2026 13:00", "category": "UAE", "title": "UAE markets update",
        "source": "Market Desk", "summary": "", "summary_en": "", "title_en": "UAE markets update",
        "link": "https://news.google.com/rss/articles/MOCK1", "story_id": "gnr:mock",
        "source_id": "uae_google_news", "market": "UAE", "country": "UAE",
        "published_at": "2026-12-19T06:00:00+00:00", "source_type": "google_news",
        "content_rights": "metadata_only",
    }
    tk = {"nguon": {"uae_google_news": {"trang_thai": "ACTIVE", "doc": 1}}, "tai_ve": 1,
          "qua_cu": 0, "trung_lo": 0, "trung_kho": 0, "bi_loc": 0, "giu": 1}
    monkeypatch.setattr(uae_sources, "thu_thap", lambda: ([item], [], tk))
    monkeypatch.setattr(main, "goi_gemini", lambda prompt: {"ket_qua": [{"id": 0, "tom_tat_vn": "Tóm tắt mock"}]})
    df = main.lay_tin_uae()
    assert len(df) == 1
    assert df.iloc[0]["Loại nguồn"] == "google_news"
    assert df.iloc[0]["Nguồn báo"] == "Market Desk"

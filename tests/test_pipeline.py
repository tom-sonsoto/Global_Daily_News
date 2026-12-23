# -*- coding: utf-8 -*-
"""
Kiểm thử quy trình xuất bản (main.py) với API và mạng được giả lập.
==================================================================
Chạy:  pytest -q tests/test_pipeline.py

Không gọi Gemini, không gọi mạng, không gửi email, không đụng docs/ thật.
"""
import json
import os
import sys

import pandas as pd
import pytest

GOC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, GOC)

os.environ.setdefault("GEMINI_API_KEY", "khoa-gia-lap-cho-kiem-thu")

import archive  # noqa: E402
import main  # noqa: E402
import pdf_report  # noqa: E402
import translate_en  # noqa: E402


# ----------------------------------------------------------------------
# Dữ liệu mẫu (giống DataFrame mà --build ghi ra CSV)
# ----------------------------------------------------------------------
def df_trong_nuoc():
    return pd.DataFrame([
        {"Thời gian": "07/12/2026 06:00", "Chuyên mục": "Kinh tế Vĩ mô",
         "Tiêu đề gốc": "Tin vĩ mô A - Báo A", "Link": "https://a.vn/1",
         "Tóm tắt AI (Đã xác minh)": "Tóm tắt tiếng Việt của tin vĩ mô A, đủ dài để dùng được."},
        {"Thời gian": "07/12/2026 06:30", "Chuyên mục": "Trái phiếu",
         "Tiêu đề gốc": "Tin trái phiếu - Báo B", "Link": "https://b.vn/2",
         "Tóm tắt AI (Đã xác minh)": "Tóm tắt tiếng Việt của tin trái phiếu."},
    ])


def df_quoc_te():
    return pd.DataFrame([
        {"Thời gian": "07/12/2026 05:00", "Chuyên mục": "Vĩ Mô & Phố Wall",
         "Tiêu đề gốc": "Fed holds rates - Reuters", "Link": "https://reuters.com/1",
         "Tóm tắt AI (Đã xác minh)": "Tóm tắt tiếng Việt về việc Fed giữ nguyên lãi suất."},
    ])


@pytest.fixture
def kho_tam(tmp_path, monkeypatch):
    docs = tmp_path / "docs"
    (docs / "data").mkdir(parents=True)
    (docs / "pdf").mkdir(parents=True)
    monkeypatch.setattr(archive, "DOCS_DIR", str(docs))
    monkeypatch.setattr(archive, "DATA_DIR", str(docs / "data"))
    monkeypatch.setattr(archive, "PDF_DIR", str(docs / "pdf"))
    monkeypatch.setattr(main, "WORKDIR", str(tmp_path))
    monkeypatch.setenv("PHIEN", "sang")
    monkeypatch.setattr(main, "EMAIL_BAT", False)
    # Không gọi AI, không gọi mạng, không upload Drive trong kiểm thử
    monkeypatch.setattr(main, "chua_tom_tat_kho", lambda *a, **k: {"da_sua": 0})
    monkeypatch.setattr(main, "dich_kho_luu_tru", lambda *a, **k: {"da_dich": 0, "con_lai": 0})
    monkeypatch.setattr(main, "upload_len_drive", lambda *a, **k: 0)
    monkeypatch.setattr(main, "gui_email", lambda *a, **k: None)
    return tmp_path


# ----------------------------------------------------------------------
# Xuất PDF từ kho
# ----------------------------------------------------------------------
def test_xuat_pdf_ba_ngon_ngu_tu_kho(kho_tam):
    archive.luu_ban_tin(df_trong_nuoc(), None, None, df_quoc_te(), None,
                        gio_hien_thi="07:31 ngày 07/12/2026", ngay="2026-12-07", phien="sang")
    ket_qua, gio = main.xuat_bao_cao_pdf(df_trong_nuoc(), None, None, df_quoc_te(), None, ngay="2026-12-07")
    assert set(ket_qua) == {"vi", "en", "bilingual"}
    for meta in ket_qua.values():
        assert os.path.exists(meta["path"])
        assert os.path.basename(meta["path"]).startswith("Daily_News_")
    assert ket_qua["vi"]["included"] >= 1


def test_chua_co_du_lieu_thi_khong_sap(kho_tam):
    ket_qua, _ = main.xuat_bao_cao_pdf(df_trong_nuoc(), None, None, None, None, ngay="2020-01-01")
    assert ket_qua == {}


def test_khong_co_tin_nao_thi_khong_xuat_pdf(kho_tam, tmp_path):
    ket_qua, _ = main.xuat_bao_cao_pdf(pd.DataFrame(), pd.DataFrame(), None, None, None)
    assert ket_qua == {}
    assert not list(tmp_path.glob("*.pdf"))


def test_mot_ngon_ngu_loi_khong_lam_mat_ngon_ngu_khac(kho_tam, monkeypatch):
    archive.luu_ban_tin(df_trong_nuoc(), None, None, None, None,
                        gio_hien_thi="07:31 ngày 07/12/2026", ngay="2026-12-07", phien="sang")
    that = pdf_report.tao_bo_pdf

    def hong_khi_en(goi, ngon_ngu, *a, **k):
        if ngon_ngu == "en":
            raise RuntimeError("giả lập lỗi dựng PDF tiếng Anh")
        return that(goi, ngon_ngu, *a, **k)

    monkeypatch.setattr(pdf_report, "tao_bo_pdf", hong_khi_en)
    ket_qua, _ = main.xuat_bao_cao_pdf(df_trong_nuoc(), None, None, None, None, ngay="2026-12-07")
    assert "vi" in ket_qua            # bản tiếng Việt vẫn được tạo
    assert "en" not in ket_qua


# ----------------------------------------------------------------------
# Toàn bộ quy trình xuất bản
# ----------------------------------------------------------------------
def test_dang_ban_tin_luu_du_ba_pdf_va_index(kho_tam):
    main.dang_ban_tin(df_trong_nuoc(), None, None, df_quoc_te(), None)
    pdf_dir = os.path.join(str(kho_tam), "docs", "pdf")
    ten = sorted(os.listdir(pdf_dir))
    assert len(ten) == 3
    assert any(t.endswith("-sang.pdf") for t in ten)
    assert any(t.endswith("-sang-en.pdf") for t in ten)
    assert any(t.endswith("-sang-bi.pdf") for t in ten)
    idx = json.load(open(os.path.join(str(kho_tam), "docs", "data", "index.json"), encoding="utf-8"))
    assert set(idx["days"][0]["reports"]["sang"]) == {"vi", "en", "bilingual"}


def test_loc_tin_theo_target_khong_gop_tin_ngay_phien_khac():
    df = pd.DataFrame([
        {"Thời gian": "23/12/2026 08:00", "Tiêu đề": "Sáng 23"},
        {"Thời gian": "23/12/2026 16:00", "Tiêu đề": "Chiều 23"},
        {"Thời gian": "24/12/2026 01:00", "Tiêu đề": "Sáng 24"},
        {"Thời gian": "23/12/2026 07:00", "Tiêu đề": "Tin đăng trước giờ chiều"},
        {"Thời gian": "22/12/2026 21:00", "Tiêu đề": "Tin hôm trước còn hợp lệ"},
        {"Thời gian": "2 giờ trước", "Tiêu đề": "Không rõ giờ"},
    ])
    bay_gio = pd.Timestamp("2026-12-24 01:00", tz="Asia/Ho_Chi_Minh")
    chieu = main.loc_tin_theo_target(df, "2026-12-23", "chieu", bay_gio=bay_gio)
    assert chieu["Tiêu đề"].tolist() == [
        "Sáng 23", "Chiều 23", "Tin đăng trước giờ chiều", "Tin hôm trước còn hợp lệ",
    ]
    sang = main.loc_tin_theo_target(df, "2026-12-23", "sang", bay_gio=bay_gio)
    assert sang["Tiêu đề"].tolist() == ["Sáng 23", "Tin đăng trước giờ chiều", "Tin hôm trước còn hợp lệ"]
    assert main.loc_tin_theo_target(df, "2026-12-23", "chieu", bay_gio=bay_gio, chay_bu=False) is df


def test_publish_khong_tin_khong_sua_kho(kho_tam):
    with pytest.raises(RuntimeError, match="Không có dữ liệu"):
        main.dang_ban_tin(None, None, None, None, None)
    assert not (kho_tam / "docs" / "data" / "index.json").exists()


def test_ghi_csv_da_loc_xoa_nguon_rong(kho_tam):
    ten = "tin_trong_nuoc_rss_chuan.csv"
    (kho_tam / ten).write_text("du lieu cu", encoding="utf-8")
    df = pd.DataFrame([{"Tiêu đề": "Tin da loc"}])
    main.ghi_csv_da_loc({ten: df, "cafebiz_tin_moi.csv": pd.DataFrame()})
    assert pd.read_csv(kho_tam / ten, sep=";")["Tiêu đề"].tolist() == ["Tin da loc"]
    assert not (kho_tam / "cafebiz_tin_moi.csv").exists()


def test_phien_sang_khong_bi_ghi_de_khi_xuat_ban_chieu(kho_tam):
    main.dang_ban_tin(
        df_trong_nuoc(), None, None, None, None,
        ngay="2026-12-23", phien="sang",
    )
    pdf_sang = kho_tam / "docs" / "pdf" / "2026-12-23-sang.pdf"
    truoc = pdf_sang.read_bytes()
    main.dang_ban_tin(
        None, None, None, df_quoc_te(), None,
        ngay="2026-12-23", phien="chieu",
    )
    assert pdf_sang.read_bytes() == truoc, "PDF sáng phải được giữ nguyên"
    goi = json.load(open(kho_tam / "docs" / "data" / "2026-12-23.json", encoding="utf-8"))
    bao_sang = pdf_report.du_lieu_bao_cao(goi, "vi", ed="sang")
    bao_chieu = pdf_report.du_lieu_bao_cao(goi, "vi", ed="chieu")
    assert bao_sang["edition"] == "sang"
    assert bao_chieu["edition"] == "chieu"
    assert {m["items"][0]["title"] for m in bao_sang["sections"]} != {
        m["items"][0]["title"] for m in bao_chieu["sections"]
    }


def test_run_chieu_binh_thuong_giu_pdf_cu(kho_tam, monkeypatch):
    archive.luu_ban_tin(
        df_trong_nuoc(), None, None, None, None,
        gio_hien_thi="07:31 ngày 23/12/2026", ngay="2026-12-23", phien="sang",
    )
    original = main.xuat_bao_cao_pdf
    seen = {}

    def wrapper(*args, **kwargs):
        seen.update(kwargs)
        return original(*args, **kwargs)

    monkeypatch.setattr(main, "xuat_bao_cao_pdf", wrapper)
    main.dang_ban_tin(
        None, None, None, df_quoc_te(), None,
        ngay="2026-12-23", phien="chieu", chay_bu=False,
    )
    assert "phien" not in seen, "run chiều bình thường phải giữ cách dựng PDF cũ"
    assert "gio_hien_thi" not in seen, "chỉ chạy bù mới dùng giờ cutoff làm footer"


def test_feed_loi_khong_lam_mat_cac_feed_khac(kho_tam, monkeypatch):
    """Một feed Google bị lỗi chỉ bị bỏ qua, các feed còn lại vẫn được dùng."""
    from types import SimpleNamespace

    class Entry(dict):
        __getattr__ = dict.get

    entry = Entry({
        "published": "2026-12-23T01:00:00Z", "title": "Tin còn lại",
        "link": "https://a.vn/1", "summary": "Mô tả",
    })

    def parse(url):
        if "kinh" in url:
            raise OSError("feed tạm thời lỗi")
        return SimpleNamespace(entries=[entry], status=200)

    monkeypatch.setattr(main.feedparser, "parse", parse)
    monkeypatch.setattr(main, "NGUON_CHU_DE_TRONG_NUOC", {})
    monkeypatch.setattr(main, "goi_gemini", lambda prompt: {"ket_qua": []})
    df = main.lay_tin_trong_nuoc()
    assert not df.empty
    assert (df["Tiêu đề gốc"] == "Tin còn lại").all()


def test_xoa_csv_cua_build_khong_de_dong_cu(kho_tam):
    for ten in main.CSV_CUA_BUILD:
        (kho_tam / ten).write_text("cu", encoding="utf-8")
    main.xoa_csv_cua_build()
    assert not any((kho_tam / ten).exists() for ten in main.CSV_CUA_BUILD)


def test_dang_ban_tin_chi_dinh_ngay_va_phien(kho_tam, monkeypatch):
    """Run bù phải ghi và dựng PDF đúng target, không theo giờ máy."""
    seen = {}
    original = main.xuat_bao_cao_pdf

    def wrapper(*args, **kwargs):
        seen.update(kwargs)
        return original(*args, **kwargs)

    monkeypatch.setattr(main, "xuat_bao_cao_pdf", wrapper)
    main.dang_ban_tin(
        df_trong_nuoc(), None, None, df_quoc_te(), None,
        ngay="2026-12-23", phien="chieu", chay_bu=True,
    )
    duong_dan = os.path.join(str(kho_tam), "docs", "data", "2026-12-23.json")
    goi = json.load(open(duong_dan, encoding="utf-8"))
    assert goi["date"] == "2026-12-23"
    assert set(goi["editions"]) == {"chieu"}
    assert goi["editions"]["chieu"]["generated_at"] == "17:00 ngày 23/12/2026"
    assert goi["generated_at"] == "17:00 ngày 23/12/2026"
    assert goi["editions"]["chieu"]["backfilled_at"].endswith("+00:00")
    assert seen["phien"] == "chieu"
    assert seen["gio_hien_thi"] == "17:00 ngày 23/12/2026"
    ten_pdf = set(os.listdir(os.path.join(str(kho_tam), "docs", "pdf")))
    assert "2026-12-23-chieu.pdf" in ten_pdf
    assert "2026-12-23-chieu-en.pdf" in ten_pdf
    assert "2026-12-23-chieu-bi.pdf" in ten_pdf


def test_chay_bu_lap_lai_khong_nhan_doi_tin_va_ghi_de_pdf_dung_phien(kho_tam, monkeypatch):
    calls = []
    original = main.luu_pdf

    def wrapper(path, ngay, ed, lang, **kwargs):
        calls.append((ngay, ed, lang, kwargs))
        return original(path, ngay, ed, lang, **kwargs)

    monkeypatch.setattr(main, "luu_pdf", wrapper)
    for _ in range(2):
        main.dang_ban_tin(
            None, None, None, df_quoc_te(), None,
            ngay="2026-12-23", phien="chieu", chay_bu=True,
        )
    assert len(calls) == 6  # 3 ngôn ngữ × 2 lần chạy
    assert all(ngay == "2026-12-23" and ed == "chieu" for ngay, ed, _, _ in calls)
    assert all(kwargs.get("migrar_pdf") is False for _, _, _, kwargs in calls)
    goi = json.load(open(kho_tam / "docs" / "data" / "2026-12-23.json", encoding="utf-8"))
    assert sum(len(m["items"]) for m in goi["sections"]) == 1
    assert (kho_tam / "docs" / "pdf" / "2026-12-23-chieu.pdf").exists()


def test_pdf_tieng_anh_co_noi_dung_tieng_anh(kho_tam):
    """Tin đã có bản dịch -> PDF tiếng Anh phải in bản dịch, không in tiếng Việt."""
    main.dang_ban_tin(df_trong_nuoc(), None, None, None, None)
    # Ngày do pipeline tự chọn (hôm nay, giờ VN) — không gán cứng để test không
    # hỏng khi sang ngày mới.
    duong_dan = os.path.join(str(kho_tam), "docs", "data", main.ngay_xuat_ban() + ".json")
    ngay = os.path.basename(duong_dan)[:-5]
    goi = json.load(open(duong_dan, encoding="utf-8"))
    for muc in goi["sections"]:
        for it in muc["items"]:
            it["title_en"] = "Macro news A: policy rate cut - News A"
            it["summary_en"] = "English summary of this item for the English edition."
    json.dump(goi, open(duong_dan, "w", encoding="utf-8"), ensure_ascii=False)

    meta = main.xuat_pdf_theo_ngon_ngu(ngay, "en")
    from pypdf import PdfReader
    chu = " ".join(p.extract_text() for p in PdfReader(meta["path"]).pages[1:])   # trang 1 là bìa
    assert "Macro news A: policy rate cut" in " ".join(chu.split())
    assert "Tin vĩ mô A" not in chu


def test_loi_luu_pdf_khong_pha_du_lieu(kho_tam, monkeypatch):
    monkeypatch.setattr(archive, "luu_pdf", lambda *a, **k: (_ for _ in ()).throw(OSError("đĩa đầy")))
    main.dang_ban_tin(df_trong_nuoc(), None, None, None, None)
    # Dữ liệu ngày vẫn được ghi nguyên vẹn
    duong_dan = os.path.join(str(kho_tam), "docs", "data", main.ngay_xuat_ban() + ".json")
    assert os.path.exists(duong_dan)
    assert len(json.load(open(duong_dan, encoding="utf-8"))["sections"]) >= 1


def test_khong_phu_thuoc_ngay_hom_nay(kho_tam, monkeypatch):
    """Test không được gán cứng ngày: đổi ngày hệ thống vẫn phải đọc đúng tệp.

    Lỗi từng gặp: test đọc 2026-12-07.json trong khi pipeline ghi theo ngày hôm
    nay -> workflow hằng ngày đỏ ngay khi sang ngày mới.
    """
    import pandas as pd
    monkeypatch.setattr(pd.Timestamp, "now", classmethod(
        lambda cls, tz=None: pd.Timestamp("2031-03-04 09:00", tz=tz or "UTC")))
    assert main.ngay_xuat_ban() == "2031-03-04"
    main.dang_ban_tin(df_trong_nuoc(), None, None, None, None)
    duong_dan = os.path.join(str(kho_tam), "docs", "data", "2031-03-04.json")
    assert os.path.exists(duong_dan), "pipeline phải ghi theo ngày do ngay_xuat_ban() trả về"
    assert os.path.exists(os.path.join(str(kho_tam), "docs", "data", "index.json"))


def test_loi_drive_khong_chan_xuat_ban(kho_tam, monkeypatch):
    monkeypatch.setattr(main, "upload_len_drive", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("Drive lỗi")))
    main.dang_ban_tin(df_trong_nuoc(), None, None, None, None)
    assert os.path.exists(os.path.join(str(kho_tam), "docs", "pdf"))


def test_email_khong_bat_thi_bo_qua(monkeypatch):
    da_goi = {"n": 0}
    monkeypatch.setattr(main, "EMAIL_BAT", False)
    # gui_email thật (không giả lập) phải tự thoát khi ENABLE_EMAIL=false
    main.gui_email(["khong_ton_tai.pdf"], "07:31 ngày 07/12/2026")
    assert da_goi["n"] == 0


def test_gui_email_thieu_cau_hinh_thi_bo_qua(monkeypatch):
    monkeypatch.setattr(main, "EMAIL_BAT", True)
    monkeypatch.delenv("GMAIL_ADDRESS", raising=False)
    monkeypatch.delenv("GMAIL_APP_PASSWORD", raising=False)
    monkeypatch.delenv("RECIPIENT_EMAILS", raising=False)
    main.gui_email(["khong_ton_tai.pdf"], "07:31 ngày 07/12/2026")   # không được ném lỗi


# ----------------------------------------------------------------------
# Dịch tiếng Anh: chỉ dịch phần còn thiếu, lỗi API không làm hỏng dữ liệu
# ----------------------------------------------------------------------
def _kho_2_tin(tmp_path):
    duong_dan = tmp_path / "docs" / "data" / "2026-12-07.json"
    goi = {
        "date": "2026-12-07",
        "editions": {"sang": {"generated_at": "07:31 ngày 07/12/2026"}},
        "sections": [{"id": "trong-nuoc", "group": "Trong nước", "title": "Điểm tin", "items": [
            {"time": "07/12/2026 06:00", "category": "", "title": "Tin chưa dịch",
             "source": "Báo A", "summary": "Tóm tắt tiếng Việt cần dịch sang tiếng Anh.", "link": "https://a.vn/1"},
            {"time": "07/12/2026 06:10", "category": "", "title": "Tin đã dịch",
             "title_en": "Already translated", "source": "Báo B",
             "summary": "Tóm tắt khác.", "summary_en": "Already translated summary.", "link": "https://b.vn/2"},
        ]}],
    }
    json.dump(goi, open(duong_dan, "w", encoding="utf-8"), ensure_ascii=False)
    return duong_dan


def test_dich_chi_dich_tin_chua_co(kho_tam):
    duong_dan = _kho_2_tin(kho_tam)
    goi_prompt = []

    def gemini_gia(prompt):
        goi_prompt.append(prompt)
        return {"ket_qua": [{"id": 0, "title_en": "Untranslated item",
                             "summary_en": "Vietnamese summary that needs translating into English."}]}

    st = translate_en.dich_kho_luu_tru(gemini_gia, thu_muc=os.path.join(str(kho_tam), "docs", "data"))
    assert st["da_dich"] >= 1
    goi = json.load(open(duong_dan, encoding="utf-8"))
    tin = {it["title"]: it for it in goi["sections"][0]["items"]}
    assert tin["Tin chưa dịch"]["title_en"] == "Untranslated item"
    assert tin["Tin đã dịch"]["title_en"] == "Already translated"     # không dịch lại
    assert len(goi_prompt) == 1


def test_dich_loi_api_khong_lam_hong_du_lieu(kho_tam):
    duong_dan = _kho_2_tin(kho_tam)
    truoc = json.load(open(duong_dan, encoding="utf-8"))
    st = translate_en.dich_kho_luu_tru(lambda p: None, thu_muc=os.path.join(str(kho_tam), "docs", "data"))
    assert st["da_dich"] == 0
    sau = json.load(open(duong_dan, encoding="utf-8"))
    assert sau["sections"][0]["items"][0]["title"] == truoc["sections"][0]["items"][0]["title"]
    assert "title_en" not in sau["sections"][0]["items"][0]


def test_dich_tra_ve_tieng_viet_thi_bo_qua(kho_tam):
    duong_dan = _kho_2_tin(kho_tam)
    st = translate_en.dich_kho_luu_tru(
        lambda p: {"ket_qua": [{"id": 0, "title_en": "Tin vẫn là tiếng Việt", "summary_en": "Tóm tắt vẫn tiếng Việt"}]},
        thu_muc=os.path.join(str(kho_tam), "docs", "data"))
    assert st["da_dich"] == 0
    goi = json.load(open(duong_dan, encoding="utf-8"))
    assert "title_en" not in goi["sections"][0]["items"][0]


# ----------------------------------------------------------------------
# An toàn: không có khóa bí mật trong mã nguồn
# ----------------------------------------------------------------------
def test_khong_hardcode_khoa_bi_mat():
    import re
    mau = re.compile(r"(AIza[0-9A-Za-z_-]{20,}|sk-[A-Za-z0-9]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)")
    for ten in ("main.py", "archive.py", "pdf_report.py", "translate_en.py", "tom_tat_lai.py", "dich_bu.py"):
        noi_dung = open(os.path.join(GOC, ten), encoding="utf-8").read()
        assert not mau.search(noi_dung), f"{ten} có vẻ chứa khóa bí mật"


def test_khong_in_gia_tri_secret_ra_log():
    import re
    for ten in ("main.py", "dich_bu.py"):
        noi_dung = open(os.path.join(GOC, ten), encoding="utf-8").read()
        # Không có dòng print nào in trực tiếp biến môi trường
        # (bỏ qua các dòng chỉ nhắc TÊN biến trong thông báo "thiếu cấu hình")
        assert not re.search(r"print\([^\n]*(os\.environ\.get|os\.getenv|f\"{?\s*(GEMINI_API_KEY|GMAIL_APP_PASSWORD))",
                             noi_dung), f"{ten} in secret ra log"


def test_tin_goc_tieng_anh_khong_bi_coi_la_chua_dich(kho_tam):
    """Tin quốc tế vốn đã có tiêu đề tiếng Anh: chép sang title_en, không gọi AI, không bịa bản dịch."""
    duong_dan = os.path.join(str(kho_tam), "docs", "data", "2026-12-01.json")
    os.makedirs(os.path.dirname(duong_dan), exist_ok=True)
    goi = {"date": "2026-12-01", "sections": [{"id": "quoc-te", "group": "Quốc tế", "title": "Điểm tin", "items": [
        {"time": "01/12/2026 06:00", "category": "Quốc tế", "title": "Fed keeps rates steady",
         "source": "BBC", "summary": "Tóm tắt tiếng Việt.", "link": "https://bbc.example/1"},
    ]}]}
    json.dump(goi, open(duong_dan, "w", encoding="utf-8"), ensure_ascii=False)

    da_goi = []

    def gemini_gia(prompt):
        da_goi.append(prompt)
        return {"ket_qua": [{"id": 0, "summary_en": "A Vietnamese summary in English."}]}

    translate_en.dich_kho_luu_tru(gemini_gia, thu_muc=os.path.join(str(kho_tam), "docs", "data"))
    it = json.load(open(duong_dan, encoding="utf-8"))["sections"][0]["items"][0]
    assert it["title_en"] == "Fed keeps rates steady"      # chép nguyên văn, không dịch lại
    assert "summary_en" in it                               # tóm tắt tiếng Việt vẫn được dịch
    assert all("TITLE_VI" not in p for p in da_goi)          # không gửi tiêu đề tiếng Anh cho AI


def test_summary_en_con_tieng_viet_thi_dich_lai(kho_tam):
    """Bản dịch hỏng (vẫn là tiếng Việt) phải bị thay, không được giữ mãi."""
    duong_dan = os.path.join(str(kho_tam), "docs", "data", "2026-12-02.json")
    os.makedirs(os.path.dirname(duong_dan), exist_ok=True)
    goi = {"date": "2026-12-02", "sections": [{"id": "trong-nuoc", "group": "Trong nước", "title": "Điểm tin", "items": [
        {"time": "02/12/2026 06:00", "category": "Vĩ mô", "title": "Ngân hàng giảm lãi suất",
         "title_en": "Banks cut lending rates", "source": "CafeF",
         "summary": "Tóm tắt tiếng Việt.", "summary_en": "Đây vẫn là câu tiếng Việt chưa dịch.",
         "link": "https://cafef.example/1"},
    ]}]}
    json.dump(goi, open(duong_dan, "w", encoding="utf-8"), ensure_ascii=False)

    translate_en.dich_kho_luu_tru(
        lambda p: {"ket_qua": [{"id": 0, "summary_en": "Banks lowered their lending rates."}]},
        thu_muc=os.path.join(str(kho_tam), "docs", "data"))
    it = json.load(open(duong_dan, encoding="utf-8"))["sections"][0]["items"][0]
    assert it["summary_en"] == "Banks lowered their lending rates."
    assert it["title_en"] == "Banks cut lending rates"


def test_ban_dich_rong_hoac_tieng_viet_duoc_dich_lai(kho_tam):
    """'Đã có key' chưa đủ: bản dịch rỗng hoặc vẫn là tiếng Việt phải được coi là chưa dịch."""
    duong_dan = os.path.join(str(kho_tam), "docs", "data", "2026-12-03.json")
    os.makedirs(os.path.dirname(duong_dan), exist_ok=True)
    goi = {"date": "2026-12-03", "sections": [{"id": "trong-nuoc", "group": "Trong nước", "title": "Điểm tin", "items": [
        {"time": "03/12/2026 06:00", "category": "Vĩ mô", "title": "Tiêu đề tiếng Việt",
         "title_en": "   ", "source": "CafeF", "summary": "Tóm tắt tiếng Việt.",
         "summary_en": "", "link": "https://cafef.example/3"},
        {"time": "03/12/2026 06:10", "category": "Vĩ mô", "title": "Tiêu đề khác",
         "title_en": "Another headline", "source": "CafeF", "summary": "Tóm tắt khác.",
         "summary_en": "Bản dịch này vẫn là tiếng Việt nên phải dịch lại.", "link": "https://cafef.example/4"},
    ]}]}
    json.dump(goi, open(duong_dan, "w", encoding="utf-8"), ensure_ascii=False)

    translate_en.dich_kho_luu_tru(
        lambda p: {"ket_qua": [{"id": 0, "title_en": "Vietnamese headline", "summary_en": "Vietnamese summary."},
                               {"id": 1, "summary_en": "This translation is now English."}]},
        thu_muc=os.path.join(str(kho_tam), "docs", "data"))
    tin = json.load(open(duong_dan, encoding="utf-8"))["sections"][0]["items"]
    assert tin[0]["title_en"] == "Vietnamese headline"
    assert tin[0]["summary_en"] == "Vietnamese summary."
    assert tin[1]["summary_en"] == "This translation is now English."   # bản tiếng Việt bị thay
    assert tin[1]["title_en"] == "Another headline"                      # bản tốt giữ nguyên


def test_ngay_con_cho_dich_duoc_uu_tien_lan_sau(kho_tam):
    """Lần chạy lỗi API: ngày còn thiếu bản dịch phải được ghi lại và xử lý trước ở lần sau."""
    thu_muc = os.path.join(str(kho_tam), "docs", "data")
    os.makedirs(thu_muc, exist_ok=True)
    for ngay, tieu_de in (("2026-12-01", "Tin cũ cần dịch"), ("2026-12-02", "Tin mới cần dịch")):
        goi = {"date": ngay, "sections": [{"id": "trong-nuoc", "group": "Trong nước", "title": "Điểm tin", "items": [
            {"time": "01/12/2026 06:00", "category": "Vĩ mô", "title": tieu_de,
             "source": "CafeF", "summary": "Tóm tắt.", "link": "https://cafef.example/x"}]}]}
        json.dump(goi, open(os.path.join(thu_muc, ngay + ".json"), "w", encoding="utf-8"), ensure_ascii=False)

    # Lần 1: API hỏng -> không dịch được tin nào, phải ghi lại danh sách chờ
    st = translate_en.dich_kho_luu_tru(lambda p: None, thu_muc=thu_muc)
    assert st["da_dich"] == 0 and st["con_lai"] == 2
    cho = json.load(open(os.path.join(thu_muc, translate_en.TEN_FILE_CHO_DICH), encoding="utf-8"))
    assert cho["ngay"] == ["2026-12-01", "2026-12-02"]   # xếp từ cũ đến mới

    # Lần 2: ngân sách chỉ 1 tin; tin của NGÀY CŨ NHẤT trong danh sách chờ phải được xử lý trước
    da_hoi = []

    def gemini_chi_ngay_cu(prompt):
        da_hoi.append(prompt)
        return {"ket_qua": [{"id": 0, "title_en": "Old item needs translating", "summary_en": "A summary."}]}

    translate_en.dich_kho_luu_tru(gemini_chi_ngay_cu, thu_muc=thu_muc, toi_da=1)
    cu = json.load(open(os.path.join(thu_muc, "2026-12-01.json"), encoding="utf-8"))
    moi = json.load(open(os.path.join(thu_muc, "2026-12-02.json"), encoding="utf-8"))
    assert "title_en" in cu["sections"][0]["items"][0], "ngày cũ phải được dịch trước"
    assert "title_en" not in moi["sections"][0]["items"][0]

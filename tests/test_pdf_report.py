# -*- coding: utf-8 -*-
"""
Kiểm thử mô hình dữ liệu và xuất PDF (pdf_report.py)
====================================================
Chạy:  pytest -q tests/test_pdf_report.py

Không gọi mạng, không gọi AI, không cần API key.
"""
import json
import os
import re
import sys
import datetime

import pytest

GOC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, GOC)

import pdf_report as pr  # noqa: E402
from tools import soat_du_lieu as soat  # noqa: E402


def _co_cau_tieng_viet(text):
    """Nhận diện câu tiếng Việt, cho phép tên riêng/địa danh có ít dấu.

    Giữ cùng ngưỡng với `tools.soat_du_lieu`: một tiêu đề EN như
    “Sun Group develops 170m-tall Thủ Thiêm landmark” là hợp lệ, không phải
    bản dịch chưa hoàn thành.
    """
    so_dau = soat.dem_dau_tieng_viet(text)
    ty_le = soat.ty_le_tieng_viet(text)
    return (
        (so_dau >= soat.NGUONG_DAU_TUYET_DOI and ty_le > soat.NGUONG_DAU_TY_LE / 3)
        or ty_le >= soat.NGUONG_DAU_TY_LE
    )


# ----------------------------------------------------------------------
# Dữ liệu mẫu
# ----------------------------------------------------------------------
def _tin(title, summary, link="https://vidu.vn/a", category="Kinh tế Vĩ mô", source="Ví Dụ", **them):
    it = {"time": "07/12/2026 06:00", "category": category, "title": title, "source": source,
          "summary": summary, "link": link}
    it.update(them)
    return it


def kho_mau():
    return {
        "date": "2026-12-07",
        "generated_at": "07:31 ngày 07/12/2026",
        "editions": {"sang": {"generated_at": "07:31 ngày 07/12/2026"}},
        "tz_mediastack": "vn",
        "sections": [
            {"id": "trong-nuoc", "group": "Trong nước", "title": "Điểm tin vĩ mô & doanh nghiệp", "items": [
                _tin("Lãi suất điều hành giảm", "Ngân hàng Nhà nước giảm lãi suất điều hành thêm 0,5 điểm phần trăm.",
                     title_en="Policy interest rate cut",
                     summary_en="The State Bank of Vietnam cut its policy interest rates by another 0.5 percentage points."),
                _tin("Tin chưa có bản dịch", "Tóm tắt tiếng Việt của tin chưa được dịch.",
                     link="https://vidu.vn/b"),
                _tin("Tin lỗi API", "Lỗi kết nối và xử lý dữ liệu từ API.", link="https://vidu.vn/c"),
            ]},
            {"id": "quoc-te", "group": "Quốc tế", "title": "Điểm tin vĩ mô toàn cầu", "items": [
                _tin("Fed holds rates steady", "The Federal Reserve kept its benchmark rate unchanged.",
                     category="Tin Nổi Bật Toàn Cầu", source="Reuters",
                     summary_en="The Federal Reserve kept its benchmark rate unchanged at its December meeting.",
                     link="https://vidu.vn/fed"),
                _tin("ECB signals patience", "The ECB signalled patience on further cuts.",
                     category="", source="ECB", link=""),
            ]},
            {"id": "cafef", "group": "Trong nước", "title": "Timeline CafeF: nhịp đập thị trường", "items": [
                _tin("VN-Index tăng điểm", "", category="", source="CafeF", link="javascript:alert(1)"),
            ]},
        ],
    }


# ----------------------------------------------------------------------
# Mô hình dữ liệu
# ----------------------------------------------------------------------
def test_tach_noi_dung_viet_va_anh():
    goi = kho_mau()
    vi = pr.du_lieu_bao_cao(goi, "vi")
    en = pr.du_lieu_bao_cao(goi, "en")
    tieu_de_vi = [it["title"] for m in vi["sections"] for it in m["items"]]
    tieu_de_en = [it["title"] for m in en["sections"] for it in m["items"]]
    assert "Lãi suất điều hành giảm" in tieu_de_vi
    assert "Policy interest rate cut" in tieu_de_en
    # Không có câu tiếng Việt nào lọt vào báo cáo tiếng Anh; tên riêng được giữ dấu.
    assert not [t for t in tieu_de_en if _co_cau_tieng_viet(t)]


def test_ban_anh_bo_qua_tin_chua_dich():
    en = pr.du_lieu_bao_cao(kho_mau(), "en")
    tieu_de = [it["title"] for m in en["sections"] for it in m["items"]]
    assert "Tin chưa có bản dịch" not in tieu_de
    assert en["stats"]["skipped"] >= 1       # có tin bị bỏ và được đếm minh bạch


def test_khong_in_chuoi_loi_api():
    for lang in ("vi", "en"):
        bao_cao = pr.du_lieu_bao_cao(kho_mau(), lang)
        for m in bao_cao["sections"]:
            for it in m["items"]:
                assert "Lỗi kết nối" not in it["summary"]
                assert "Không thể dịch" not in it["summary"]


def test_tin_thieu_tom_tat_khong_lam_sap():
    bao_cao = pr.du_lieu_bao_cao(kho_mau(), "vi")
    muc_cafef = [m for m in bao_cao["sections"] if m["id"] == "cafef"][0]
    assert muc_cafef["items"][0]["summary"] == ""      # để trống, không bịa nội dung


def test_url_khong_hop_le_bi_loai():
    bao_cao = pr.du_lieu_bao_cao(kho_mau(), "vi")
    muc = [m for m in bao_cao["sections"] if m["id"] == "cafef"][0]
    assert muc["items"][0]["link"] == ""               # javascript: -> bỏ


def test_chuyen_muc_chi_dang_web_khong_vao_pdf():
    goi = kho_mau()
    goi["sections"][0]["items"].append(_tin("Tin trái phiếu", "Nội dung.", category="Trái phiếu"))
    bao_cao = pr.du_lieu_bao_cao(goi, "vi")
    tieu_de = [it["title"] for m in bao_cao["sections"] for it in m["items"]]
    assert "Tin trái phiếu" not in tieu_de


def test_nhan_chuyen_muc_tieng_anh():
    en = pr.du_lieu_bao_cao(kho_mau(), "en")
    nhom = {it["category"] for m in en["sections"] for it in m["items"] if it["category"]}
    assert "Macroeconomy" in nhom
    assert "Kinh tế Vĩ mô" not in nhom


def test_tom_tat_yeu_va_rong():
    assert pr.tom_tat_yeu("")
    assert pr.tom_tat_yeu("Lỗi xử lý API.")
    assert pr.tom_tat_yeu("Không đủ dữ liệu tóm tắt.")
    assert not pr.tom_tat_yeu("Ngân hàng Nhà nước giảm lãi suất điều hành thêm 0,5 điểm phần trăm trong tuần này.")


def test_kho_rong_khong_sap():
    bao_cao = pr.du_lieu_bao_cao({"date": "2026-01-01", "sections": []}, "en")
    assert bao_cao["sections"] == []
    assert bao_cao["stats"]["included"] == 0


def test_kho_thieu_truong_khong_sap():
    bao_cao = pr.du_lieu_bao_cao({}, "vi")
    assert bao_cao["sections"] == []
    assert bao_cao["stats"]["total"] == 0


def test_ngon_ngu_khong_hop_le():
    with pytest.raises(ValueError):
        pr.du_lieu_bao_cao(kho_mau(), "fr")


def test_ten_file_theo_ngon_ngu():
    thoi_diem = datetime.datetime(2026, 12, 7, 7, 31, 5)
    assert pr.ten_file_pdf("vi", thoi_diem) == "Daily_News_Vietnamese_2026-12-07_073105.pdf"
    assert pr.ten_file_pdf("en", thoi_diem) == "Daily_News_English_2026-12-07_073105.pdf"
    assert pr.ten_file_pdf("bilingual", thoi_diem) == "Daily_News_Bilingual_2026-12-07_073105.pdf"


def test_html_thoat_ky_tu_nguy_hiem():
    goi = kho_mau()
    goi["sections"][0]["items"][0]["title"] = '<script>alert("x")</script>'
    html = pr.xay_html(pr.du_lieu_bao_cao(goi, "vi"), "vi")
    assert "<script>alert" not in html
    assert "&lt;script&gt;" in html


def test_bia_dung_navy_dac_khong_gradient():
    """Bìa PDF dùng navy đặc của nhận diện (không gradient trang trí)."""
    html = pr.xay_html(pr.du_lieu_bao_cao(kho_mau(), "vi"), "vi")
    assert "linear-gradient" not in html
    assert "background-color: #0c2340" in html


def test_mau_nhan_chuyen_muc_dong_bo_voi_website():
    """Màu nhận diện chuyên mục trong PDF khớp hệ màu của website."""
    assert pr.MAU["trong-nuoc"] == "#0c2340"
    assert pr.MAU["quoc-te"] == "#1f6f5c"
    assert "gradient" not in pr._CSS_CO_CHUNG.lower()


# ----------------------------------------------------------------------
# Xuất PDF thật
# ----------------------------------------------------------------------
@pytest.fixture(scope="module")
def pdf_vi(tmp_path_factory):
    duong_dan = str(tmp_path_factory.mktemp("pdf") / "vi.pdf")
    return pr.tao_pdf(kho_mau(), "vi", duong_dan)


@pytest.fixture(scope="module")
def pdf_en(tmp_path_factory):
    duong_dan = str(tmp_path_factory.mktemp("pdf") / "en.pdf")
    return pr.tao_pdf(kho_mau(), "en", duong_dan)


@pytest.fixture(scope="module")
def pdf_bi(tmp_path_factory):
    duong_dan = str(tmp_path_factory.mktemp("pdf") / "bi.pdf")
    return pr.tao_pdf_song_ngu(kho_mau(), duong_dan)


def _thu_cong_cu_pdf():
    try:
        from pypdf import PdfReader
        return PdfReader
    except ImportError:            # pragma: no cover
        pytest.skip("Cần thư viện pypdf để đọc nội dung PDF trong kiểm thử")


def test_pdf_hop_le(pdf_vi, pdf_en, pdf_bi):
    for meta in (pdf_vi, pdf_en, pdf_bi):
        with open(meta["path"], "rb") as f:
            assert f.read(5) == b"%PDF-"
        assert meta["bytes"] > 2000


def test_pdf_tieng_viet_giu_dau(pdf_vi):
    PdfReader = _thu_cong_cu_pdf()
    chu = PdfReader(pdf_vi["path"]).pages[0].extract_text()
    assert "BÁO CÁO PHÂN TÍCH TIN TỨC THỊ TRƯỜNG" in re.sub(r"\s+", " ", chu)
    tat_ca = " ".join(p.extract_text() for p in PdfReader(pdf_vi["path"]).pages)
    assert "Lãi suất điều hành giảm" in tat_ca


def test_pdf_tieng_anh_co_noi_dung_tieng_anh(pdf_en):
    PdfReader = _thu_cong_cu_pdf()
    doc = PdfReader(pdf_en["path"])
    tat_ca = " ".join(p.extract_text() for p in doc.pages)
    assert "DAILY GLOBAL NEWS BRIEFING" in re.sub(r"\s+", " ", doc.pages[0].extract_text())
    assert "Policy interest rate cut" in tat_ca
    assert "The State Bank of Vietnam cut" in tat_ca
    # Không có tiêu đề tiếng Việt nào trong báo cáo tiếng Anh
    assert "Lãi suất điều hành giảm" not in tat_ca
    assert "Tin chưa có bản dịch" not in tat_ca


def test_pdf_song_ngu_co_ca_hai_phan(pdf_bi):
    PdfReader = _thu_cong_cu_pdf()
    doc = PdfReader(pdf_bi["path"])
    tat_ca = " ".join(p.extract_text() for p in doc.pages)
    assert "DAILY GLOBAL NEWS BRIEFING" in re.sub(r"\s+", " ", tat_ca)
    assert "BÁO CÁO PHÂN TÍCH TIN TỨC THỊ TRƯỜNG" in re.sub(r"\s+", " ", tat_ca)
    assert len(doc.pages) > 2


def test_pdf_co_lien_ket_goc(pdf_vi):
    PdfReader = _thu_cong_cu_pdf()
    doc = PdfReader(pdf_vi["path"])
    so_link = 0
    for p in doc.pages:
        annots = p.get("/Annots") or []
        for a in annots:
            uri = a.get_object().get("/A", {}).get("/URI")
            if uri:
                so_link += 1
    assert so_link >= 1
    assert any("vidu.vn" in str(a.get_object().get("/A", {}).get("/URI", ""))
               for p in doc.pages for a in (p.get("/Annots") or []))


def test_bao_cao_lon_khong_sap():
    """300 tin dài (mô phỏng ngày cao điểm) vẫn xuất được PDF và không tràn trang."""
    goi = {"date": "2026-12-07", "editions": {"sang": {"generated_at": "07:31 ngày 07/12/2026"}}, "sections": []}
    items = []
    for i in range(300):
        items.append(_tin(f"Tiêu đề rất dài số {i} " + "nội dung " * 12,
                          "Tóm tắt dài " + "mô tả chi tiết " * 20,
                          link=f"https://vidu.vn/{i}",
                          title_en=f"Very long headline number {i} " + "content " * 10,
                          summary_en="Long summary " + "detail " * 25))
    goi["sections"].append({"id": "trong-nuoc", "group": "Trong nước", "title": "Điểm tin", "items": items})
    import tempfile
    with tempfile.TemporaryDirectory() as thu_muc:
        duong_dan = os.path.join(thu_muc, "lon.pdf")
        meta = pr.tao_pdf(goi, "en", duong_dan)
        assert meta["included"] == 300
        PdfReader = _thu_cong_cu_pdf()
        doc = PdfReader(duong_dan)
        assert len(doc.pages) > 10
        # Trang cuối phải chứa phần thông tin tạo báo cáo (không bị cắt cụt)
        cuoi = doc.pages[-1].extract_text()
        assert "REPORT GENERATION INFORMATION" in re.sub(r"\s+", " ", cuoi) or "TIMEZONE" in cuoi.upper()


def test_tao_bo_pdf_ten_duy_nhat(tmp_path):
    meta1 = pr.tao_bo_pdf(kho_mau(), "en", str(tmp_path),
                          thoi_diem=datetime.datetime(2026, 12, 7, 7, 31, 5))[0]
    meta2 = pr.tao_bo_pdf(kho_mau(), "en", str(tmp_path),
                          thoi_diem=datetime.datetime(2026, 12, 7, 16, 31, 5))[0]
    assert meta1["path"] != meta2["path"]
    assert os.path.basename(meta1["path"]) == "Daily_News_English_2026-12-07_073105.pdf"
    assert os.path.exists(meta1["path"]) and os.path.exists(meta2["path"])


def test_tao_bo_pdf_ten_tuy_chinh(tmp_path):
    meta = pr.tao_bo_pdf(kho_mau(), "vi", str(tmp_path), tien_to="bao_cao_thu")[0]
    assert os.path.basename(meta["path"]) == "bao_cao_thu.pdf"


def test_du_lieu_that_trong_repo_van_xuat_duoc(tmp_path):
    """Ngày thật trong kho của dự án phải xuất được cả 3 bản (bảo vệ dữ liệu thật)."""
    thu_muc = os.path.join(GOC, "docs", "data")
    if not os.path.isdir(thu_muc):
        pytest.skip("Repo mới chưa có docs/data (chưa chạy lần nào)")
    cac_ngay = sorted(f[:-5] for f in os.listdir(thu_muc) if re.match(r"^\d{4}-\d{2}-\d{2}\.json$", f))
    if not cac_ngay:
        pytest.skip("Kho dữ liệu trống")
    ngay = cac_ngay[-1]
    with open(os.path.join(thu_muc, f"{ngay}.json"), encoding="utf-8") as f:
        goi = json.load(f)
    for lang in ("vi", "en"):
        meta = pr.tao_pdf(goi, lang, str(tmp_path / f"{lang}.pdf"))
        assert meta["bytes"] > 1000
    # Bản tiếng Anh của dữ liệu thật không đưa câu tiếng Việt vào.
    # Tên riêng/địa danh có dấu được xử lý bằng cùng ngưỡng của soát kho.
    bao_cao = pr.du_lieu_bao_cao(goi, "en")
    assert all(not _co_cau_tieng_viet(it["title"]) for m in bao_cao["sections"] for it in m["items"])


def test_tieu_de_en_cho_phep_ten_rang_viet_nam():
    tieu_de = "Sun Group develops 170m-tall Thủ Thiêm landmark"
    assert not _co_cau_tieng_viet(tieu_de)
    # Một câu tiếng Việt thật vẫn phải bị chặn, không chỉ vì có tên riêng.
    assert _co_cau_tieng_viet(
        "Công trình cao hơn 170m ở Thủ Thiêm đang được xây dựng với thiết kế 4 tòa tháp"
    )


# ----------------------------------------------------------------------
# Tóm tắt điều hành: tách trong nước / thế giới + lọc tin xã hội
# ----------------------------------------------------------------------
def test_loc_tin_xa_hoi_khoi_tom_tat():
    xa_hoi = [
        _tin("Người hùng cứu người trước mũi tàu nhận Huân chương Dũng cảm",
             "Chủ tịch nước tặng Huân chương Dũng cảm.", category="Tin Thời sự"),
        _tin("Áp thấp nhiệt đới hình thành trên Biển Đông", "Dự báo mưa lớn.", category="Tin Thời sự"),
        _tin("Hoa hậu đăng quang tại chung kết", "Đêm chung kết hoa hậu.", category="Tin Cập nhật"),
        _tin("U.S. military executes Fort Hood shooter by firing squad",
             "The execution took place on Thursday.", category="Tin Nổi Bật Toàn Cầu"),
        _tin("Chinese chef dies after NYC subway attack", "A 12-year-old was among those hurt.",
             category="Tin Nổi Bật Toàn Cầu"),
    ]
    for it in xa_hoi:
        assert not pr.tin_phu_hop(it), it["title"]
    for it in [
        _tin("Lãi suất điều hành giảm 0,5 điểm phần trăm", "Ngân hàng Nhà nước giảm lãi suất."),
        # nhãn xã hội nhưng nội dung là tài chính -> vẫn giữ
        _tin("Cá mập quy mô 22.000 tỷ đồng thua lỗ tháng thứ ba liên tiếp",
             "Quỹ đầu tư báo lỗ.", category="Tin Cập nhật"),
        _tin("Bất động sản phía Nam ra sao sau nhịp điều chỉnh",
             "Thị trường bất động sản.", category="Tin Cập nhật"),
        _tin("Fed holds rates steady", "The Federal Reserve kept rates unchanged.",
             category="Tin Nổi Bật Toàn Cầu"),
    ]:
        assert pr.tin_phu_hop(it), it["title"]


def test_khoa_xa_hoi_khong_bat_oan_ra_sao():
    """'ra sao', 'làm ăn ra sao' không được coi là từ khóa 'sa' (sa thải)."""
    assert pr.tin_phu_hop(_tin("DIC Corp làm ăn ra sao sau biến động",
                               "Doanh nghiệp báo lãi.", category="Tin Cập nhật"))


def test_tom_tat_tach_hai_khoi_trong_nuoc_va_the_gioi():
    goi = kho_mau()
    goi["sections"][0]["items"].append(
        _tin("Áp thấp nhiệt đới trên Biển Đông", "Mưa lớn diện rộng.", category="Tin Thời sự",
             title_en="Tropical depression forms in the East Sea",
             summary_en="Heavy rain is forecast for coastal provinces."))
    for lang, nhan in (("vi", ("Tóm tắt tin trong nước", "Tóm tắt tin thế giới", "Đã lọc khỏi phần tóm tắt")),
                       ("en", ("Domestic news in brief", "World news in brief", "left out of this summary"))):
        bao_cao = pr.du_lieu_bao_cao(goi, lang)
        khoi = pr._khoi_tom_tat(bao_cao, lang)          # chỉ khối tóm tắt
        for cum in nhan:
            assert cum in khoi, (lang, cum)
        # tin xã hội bị loại khỏi tóm tắt nhưng vẫn còn trong bảng chi tiết
        assert "East Sea" not in khoi and "Biển Đông" not in khoi
        # vẫn còn trong bảng chi tiết (đúng ngôn ngữ của bản báo cáo)
        assert ("East Sea" if lang == "en" else "Biển Đông") in pr.xay_html(bao_cao, lang)
    assert pr.du_lieu_bao_cao(goi, "vi")["stats"]["filtered"] == 1


def test_pdf_co_tom_tat_hai_khoi(pdf_vi, pdf_en):
    PdfReader = _thu_cong_cu_pdf()
    for meta, nhan in ((pdf_vi, ("TÓM TẮT TIN TRONG NƯỚC", "TÓM TẮT TIN THẾ GIỚI")),
                       (pdf_en, ("DOMESTIC NEWS IN BRIEF", "WORLD NEWS IN BRIEF"))):
        tat_ca = re.sub(r"\s+", " ", " ".join(p.extract_text() or ""
                                             for p in PdfReader(meta["path"]).pages)).upper()
        for cum in nhan:
            assert cum in tat_ca, cum

# -*- coding: utf-8 -*-
"""Kiểm thử chống trùng lặp (offline, dữ liệu giả lập)."""
import json
import os
from datetime import datetime, timedelta, timezone

import dedup


def _it(title, source="Gulf News", link="", story_id="", **kw):
    d = {"title": title, "source": source, "link": link, "story_id": story_id, "id": kw.pop("id", ""), "summary_en": kw.pop("summary_en", "")}
    d.update(kw)
    return d


def test_chuan_tieu_de_bo_dau_va_ky_tu():
    assert dedup.chuan_tieu_de("UAE’s Central Bank: Rates UNCHANGED!") == "uae s central bank rates unchanged"
    assert dedup.chuan_tieu_de("Đầu tư vào Việt Nam") == "dau tu vao viet nam"


def test_do_giong_tieu_de_qua_ngan_khong_ket_luan():
    a, b = dedup.tap_tu("Dubai rains"), dedup.tap_tu("Dubai storms")
    assert dedup.do_giong(a, b) == 0.0


def test_khu_trung_cung_url_sau_khi_bo_utm():
    a = _it("UAE central bank holds rate steady", link="https://www.khaleejtimes.com/uae/x?utm_source=article&utm_campaign=infinite",
            source="Khaleej Times", story_id="kt:1")
    b = _it("UAE central bank holds rate steady", link="https://www.khaleejtimes.com/uae/x", source="Khaleej Times", story_id="kt:1")
    giu, bo = dedup.khu_trung_trong_lo([a, b])
    assert len(giu) == 1 and len(bo) == 1 and bo[0]["lop"] == "duplicate"


def test_syndicated_khac_nguon_giu_mot_bai_va_ghi_related_articles():
    a = _it("Dubai property prices hit record high as foreign buyers return", source="Gulf News",
            link="https://gulfnews.com/a", story_id="gn:1", summary_en="short")
    b = _it("Dubai property prices hit record high as foreign buyers return", source="Khaleej Times",
            link="https://www.khaleejtimes.com/b", story_id="kt:9", summary_en="a much longer description with more detail")
    giu, bo = dedup.khu_trung_trong_lo([a, b])
    assert len(giu) == 1 and giu[0]["source"] == "Khaleej Times"          # giữ bài đầy đủ hơn
    assert giu[0]["related_articles"] == [{"source": "Gulf News", "title": a["title"], "link": "https://gulfnews.com/a"}]
    assert bo[0]["lop"] == "syndicated"


def test_related_giu_ca_hai_va_gan_related_ids():
    a = _it("Dubai property prices rise sharply in November, report says", source="Gulf News", link="https://gulfnews.com/a", id="A1")
    b = _it("Dubai property prices rise sharply in November as buyers return", source="Khaleej Times", link="https://www.khaleejtimes.com/b")
    giu, bo = dedup.khu_trung_trong_lo([a, b])
    assert len(giu) == 2 and not bo
    assert giu[1]["related_ids"] == ["A1"]


def test_tin_khac_han_khong_bi_gop():
    a = _it("Dubai property prices hit record high", link="https://gulfnews.com/a")
    b = _it("Abu Dhabi central bank raises interest rates", source="Khaleej Times", link="https://www.khaleejtimes.com/b")
    giu, bo = dedup.khu_trung_trong_lo([a, b])
    assert len(giu) == 2 and not bo and "related_ids" not in giu[1]


def _kho(tmp_path, items, ngay="2026-12-18"):
    d = {"date": ngay, "sections": [{"id": "uae-news", "group": "Quốc tế", "title": "x", "items": items}]}
    (tmp_path / f"{ngay}.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")


def test_doi_chieu_kho_cung_story_id_la_duplicate(tmp_path):
    _kho(tmp_path, [{"title": "UAE central bank holds rate steady", "source": "Khaleej Times", "link": "https://www.khaleejtimes.com/uae/x", "story_id": "kt:1", "id": "abc"}])
    ls = dedup.doc_lich_su(thu_muc=str(tmp_path))
    it = _it("UAE central bank holds rate steady", source="Khaleej Times", link="https://www.khaleejtimes.com/uae/x?utm_source=a", story_id="kt:1")
    assert dedup.doi_chieu_kho(it, ls)[:2] == ("duplicate", "da_co_trong_kho")


def test_doi_chieu_kho_cung_url_khac_story_id_van_la_duplicate(tmp_path):
    _kho(tmp_path, [{"title": "A B C D", "source": "Gulf News", "link": "https://gulfnews.com/a/b", "id": "z"}])
    ls = dedup.doc_lich_su(thu_muc=str(tmp_path))
    it = _it("A B C D", link="https://gulfnews.com/a/b?utm_source=x&fbclid=1")
    assert dedup.doi_chieu_kho(it, ls)[0] == "duplicate"


def test_doi_chieu_kho_cap_nhat_mac_dinh_bi_bo_va_co_the_bat(tmp_path):
    _kho(tmp_path, [{"title": "Emirates airline announces profit surge in half year results", "source": "Gulf News",
                     "link": "https://gulfnews.com/a", "story_id": "gn:7", "id": "id7"}])
    ls = dedup.doc_lich_su(thu_muc=str(tmp_path))
    it = _it("Emirates airline posts record dividend after strong profit", link="https://gulfnews.com/a", story_id="gn:7")
    assert dedup.doi_chieu_kho(it, ls)[0] == "update_bo"
    assert dedup.doi_chieu_kho(it, ls, giu_ban_cap_nhat=True)[0] == "update"


def test_doi_chieu_kho_syndicated_so_voi_kho(tmp_path):
    _kho(tmp_path, [{"title": "Dubai property prices hit record high as foreign buyers return", "source": "Gulf News", "link": "https://gulfnews.com/a", "id": "q"}])
    ls = dedup.doc_lich_su(thu_muc=str(tmp_path))
    it = _it("Dubai property prices hit record high as foreign buyers return", source="Khaleej Times", link="https://www.khaleejtimes.com/b", story_id="kt:2")
    assert dedup.doi_chieu_kho(it, ls)[0] == "syndicated"


def test_doi_chieu_kho_bai_moi(tmp_path):
    _kho(tmp_path, [{"title": "Dubai property prices hit record high", "source": "Gulf News", "link": "https://gulfnews.com/a"}])
    ls = dedup.doc_lich_su(thu_muc=str(tmp_path))
    it = _it("ADNOC signs gas supply deal with Asian buyer", link="https://gulfnews.com/n", story_id="gn:5")
    assert dedup.doi_chieu_kho(it, ls) == ("new", "", None)


def test_doc_lich_su_chi_lay_n_ngay_va_bo_qua_file_hong(tmp_path):
    for i in range(1, 6):
        _kho(tmp_path, [{"title": f"unique story number {i} about banks", "source": "x", "link": f"https://e.com/{i}"}], ngay=f"2026-12-0{i}")
    (tmp_path / "2026-12-09.json").write_text("{khong phai json", encoding="utf-8")
    (tmp_path / "index.json").write_text("{}", encoding="utf-8")
    ls = dedup.doc_lich_su(so_ngay=2, thu_muc=str(tmp_path))
    assert len(ls) == 1 and "https://e.com/5" in ls.theo_canon          # 2 file cuối là 12-09 (hỏng) và 12-05


def test_doc_lich_su_den_ngay_khong_dung_kho_tuong_lai(tmp_path):
    _kho(tmp_path, [{"title": "Tin đã có trước target", "source": "Gulf News", "link": "https://e.com/truoc"}], ngay="2026-12-18")
    _kho(tmp_path, [{"title": "Tin bị đặt nhầm ở ngày sau", "source": "Gulf News", "link": "https://e.com/sau"}], ngay="2026-12-19")

    ls = dedup.doc_lich_su(thu_muc=str(tmp_path), den_ngay="2026-12-18")

    assert "https://e.com/truoc" in ls.theo_canon
    assert "https://e.com/sau" not in ls.theo_canon
    # Không truyền den_ngay thì giữ hành vi đọc toàn kho như cũ.
    assert "https://e.com/sau" in dedup.doc_lich_su(thu_muc=str(tmp_path)).theo_canon


def test_doc_lich_su_thu_muc_khong_ton_tai():
    assert len(dedup.doc_lich_su(thu_muc="/khong/ton/tai")) == 0


def test_qua_cu():
    bay_gio = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
    assert dedup.qua_cu((bay_gio - timedelta(hours=49)).isoformat(), 48, bay_gio) is True
    assert dedup.qua_cu((bay_gio - timedelta(hours=47)).isoformat(), 48, bay_gio) is False
    assert dedup.qua_cu("", 48, bay_gio) is False             # không biết giờ -> giữ, không đoán
    assert dedup.qua_cu("2026-12-01T00:00:00", 48, bay_gio) is False   # không có múi giờ -> không kết luận
    assert dedup.qua_cu("2020-01-01T00:00:00+00:00", None, bay_gio) is False

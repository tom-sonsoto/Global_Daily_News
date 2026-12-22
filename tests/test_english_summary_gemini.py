# -*- coding: utf-8 -*-
"""Regression tests for Gemini-generated English summaries."""
import json
import os
import sys
from types import SimpleNamespace

GOC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, GOC)
os.environ.setdefault("GEMINI_API_KEY", "khoa-gia-lap-cho-kiem-thu")

import archive  # noqa: E402
import main  # noqa: E402
import pdf_report  # noqa: E402
import translate_en  # noqa: E402


def _write_day(tmp_path, item):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    document = {
        "date": "2026-12-22",
        "editions": {"sang": {"generated_at": "07:00 ngày 22/12/2026"}},
        "sections": [{"id": "uae-news", "items": [item]}],
    }
    (data_dir / "2026-12-22.json").write_text(
        json.dumps(document, ensure_ascii=False), encoding="utf-8"
    )
    return data_dir


def _read_item(data_dir):
    document = json.loads((data_dir / "2026-12-22.json").read_text(encoding="utf-8"))
    return document["sections"][0]["items"][0]


def _uae_item():
    return {
        "title": "Canadian Finance Minister discusses cooperation",
        "title_en": "Canadian Finance Minister discusses cooperation",
        "summary": "Bộ trưởng Canada đã thảo luận với sinh viên về hợp tác kinh tế và giáo dục.",
        "summary_en": "Publisher description must not be printed as the AI summary.",
        "source": "WAM",
        "market": "UAE",
        "link": "https://www.wam.ae/en/article/canada",
    }


def test_en_wrapper_uses_3_1_without_changing_default_3_5(monkeypatch):
    calls = []

    class Models:
        def generate_content(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(text='{"ket_qua": []}')

    monkeypatch.setattr(main, "client", SimpleNamespace(models=Models()))
    assert main.goi_gemini_en("English prompt") == {"ket_qua": []}
    assert main.goi_gemini("Vietnamese prompt") == {"ket_qua": []}
    assert [call["model"] for call in calls] == [
        "gemini-3.1-flash-lite", "gemini-3.5-flash-lite",
    ]


def test_uae_publisher_summary_is_rewritten_and_marked_as_ai(tmp_path):
    data_dir = _write_day(tmp_path, _uae_item())
    prompts = []

    def fake_gemini(prompt):
        prompts.append(prompt)
        return {"ket_qua": [{"id": 0, "summary_en": "Gemini wrote a complete English summary."}]}

    stats = translate_en.dich_kho_luu_tru(fake_gemini, thu_muc=str(data_dir))
    saved = _read_item(data_dir)
    assert stats["da_dich"] == 1
    assert saved["summary_en"] == "Gemini wrote a complete English summary."
    assert saved["summary_en_ai"] is True
    assert saved["summary_en_source"] == "gemini"
    assert saved["summary_en"] != _uae_item()["summary_en"]
    assert any("SUMMARY_VI:" in prompt for prompt in prompts)
    assert all(_uae_item()["summary_en"] not in prompt for prompt in prompts)
    assert pdf_report._chon_noi_dung(saved, "en")["summary"] == saved["summary_en"]

    # A second pass must not call Gemini again for the verified AI summary.
    translate_en.dich_kho_luu_tru(
        lambda _prompt: (_ for _ in ()).throw(AssertionError("AI summary was regenerated unnecessarily")),
        thu_muc=str(data_dir),
    )


def test_failed_en_generation_does_not_expose_publisher_summary(tmp_path):
    data_dir = _write_day(tmp_path, _uae_item())
    stats = translate_en.dich_kho_luu_tru(lambda _prompt: None, thu_muc=str(data_dir))
    saved = _read_item(data_dir)
    assert stats["da_dich"] == 0
    assert not saved.get("summary_en")
    assert saved["summary_en_ai"] is False
    selected = pdf_report._chon_noi_dung(saved, "en")
    assert selected["summary"] == ""
    assert "Publisher description" not in selected["summary"]


def test_ai_summary_with_an_internal_ellipsis_is_rejected():
    assert archive.chuan_hoa_tom_tat_en("A complete sentence. An unfinished… fragment.") == ""


def test_pdf_does_not_fall_back_to_source_english_summary():
    item = {
        "title": "Source headline",
        "title_en": "Source headline",
        "summary": "This is a source English description, not an AI summary.",
        "summary_en": "",
    }
    assert pdf_report._chon_noi_dung(item, "en")["summary"] == ""


def test_targeted_generation_marks_reviewed_uae_item_as_ai():
    item = _uae_item()
    item["summary_en_ai"] = False
    item["summary_en_source"] = "publisher"
    stats = translate_en.tao_tom_tat_en_cho_tin(
        [item],
        lambda _prompt: {"ket_qua": [{"id": 0, "summary_en": "A newly generated English summary."}]},
    )
    assert stats["da_dich"] == 1
    assert item["summary_en"] == "A newly generated English summary."
    assert item["summary_en_ai"] is True
    assert item["summary_en_source"] == "gemini"


def test_uae_response_identical_to_publisher_text_is_not_marked_as_ai():
    item = _uae_item()
    item["summary_en_ai"] = False
    item["summary_en_source"] = "publisher"
    stats = translate_en.tao_tom_tat_en_cho_tin(
        [item], lambda _prompt: {"ket_qua": [{"id": 0, "summary_en": item["summary_en"]}]},
    )
    assert stats["da_dich"] == 0
    assert item["summary_en_ai"] is False
    assert item["summary_en_source"] == "publisher"
    assert pdf_report._chon_noi_dung(item, "en")["summary"] == ""


def test_lay_tin_uae_uses_injected_english_wrapper_and_preserves_provenance(tmp_path, monkeypatch):
    import archive
    import signal_filter
    import uae_sources

    source_item = {
        "time": "22/12/2026 05:15", "category": "Economy",
        "title": "Canadian Finance Minister discusses cooperation", "source": "WAM",
        "summary_en": "Publisher description must not be printed as the AI summary.",
        "link": "https://www.wam.ae/en/article/canada", "story_id": "wam:canada",
        "published_at": "2026-12-21T16:33:52+00:00",
    }
    stats = {
        "nguon": {}, "tai_ve": 1, "qua_cu": 0, "trung_lo": 0,
        "trung_kho": 0, "bi_loc": 0, "giu": 1,
    }
    monkeypatch.setattr(uae_sources, "thu_thap", lambda: ([source_item], [], stats))
    monkeypatch.setattr(signal_filter, "ghi_so_loai", lambda *args: None)
    monkeypatch.setattr(main, "ngay_xuat_ban", lambda: "2026-12-22")
    monkeypatch.setattr(main, "WORKDIR", str(tmp_path))
    monkeypatch.setattr(
        main, "goi_gemini",
        lambda _prompt: {"ket_qua": [{"id": 0, "tom_tat_vn": "Bộ trưởng Canada đã thảo luận về hợp tác."}]},
    )
    en_prompts = []

    def fake_en(prompt):
        en_prompts.append(prompt)
        return {"ket_qua": [{"id": "0", "summary_en": "Gemini wrote the UAE English summary."}]}

    frame = main.lay_tin_uae(goi_gemini_en=fake_en)
    assert len(en_prompts) == 1
    assert source_item["summary_en"] not in en_prompts[0]
    assert frame.iloc[0]["Tóm tắt EN"] == "Gemini wrote the UAE English summary."
    assert str(frame.iloc[0]["Tóm tắt EN AI"]) == "1"
    # --build -> --publish đọc lại CSV; nhãn AI phải còn nguyên sau vòng này.
    frame = main.doc_csv_an_toan("uae_tin_noi_bat.csv")
    normalized = archive._chuan_hoa(
        frame, ["Tiêu đề"], ["Tóm tắt AI"], nguon_mac_dinh="UAE",
    )[0]
    normalized = archive.chuan_hoa_tin_uae_khi_ghi(normalized)
    assert normalized["summary_en_ai"] is True
    assert normalized["summary_en_source"] == "gemini"
    assert normalized["summary_en"] == "Gemini wrote the UAE English summary."
    merged = archive.gop_ban_tin(
        None, {"uae-news": [normalized]}, "sang", "07:00 ngày 22/12/2026", "2026-12-22",
    )
    saved = next(m for m in merged["sections"] if m["id"] == "uae-news")["items"][0]
    assert saved["summary_en_ai"] is True
    assert saved["summary_en"] == "Gemini wrote the UAE English summary."

# -*- coding: utf-8 -*-
"""Regression coverage for the two UAE cards flagged in the screenshot."""
import json

import archive
import translate_en
import uae_sources as us


OIL_BEFORE = "How the world averted a record oil price spike amid the war-driven 2026 supply crunch"
OIL_AFTER = OIL_BEFORE + "."
WAM_BEFORE = (
    "François-Philippe Champagne, Canada's Minister of Finance and National Revenue, discussed with students "
    "at Canadian University Dubai (CUD) prospects for strengthening cooperation between the UAE and Canada "
    "in the fields of economy, education, innovation and the exchange of talent and expertise. The…"
)
WAM_AFTER = (
    "François-Philippe Champagne discussed economic and educational cooperation with students at "
    "Canadian University Dubai."
)


def _uae_item(story_id, title, summary_en, link):
    return {
        "time": "22/12/2026 05:15",
        "category": "Economy",
        "title": title,
        "title_en": title,
        "summary": "Bộ trưởng Canada đã thảo luận với sinh viên về hợp tác kinh tế và giáo dục.",
        "summary_en": summary_en,
        "source": "WAM",
        "market": "UAE",
        "link": link,
        "story_id": story_id,
        "ed": "sang",
    }


def test_summary_normalization_covers_both_annotated_cards():
    assert archive.chuan_hoa_tom_tat_en(OIL_BEFORE) == OIL_AFTER
    assert archive.chuan_hoa_tom_tat_en(WAM_BEFORE) == ""
    assert archive.chuan_hoa_tom_tat_en("A complete sentence. The...") == ""
    assert archive.chuan_hoa_tom_tat_en(WAM_AFTER) == WAM_AFTER
    assert len(WAM_AFTER) <= archive.TOI_DA_TOM_TAT_EN
    assert archive.chuan_hoa_tom_tat_en("A complete question?") == "A complete question?"
    assert archive.chuan_hoa_tom_tat_en("A complete exclamation!") == "A complete exclamation!"


def test_archive_write_never_stores_a_truncated_uae_summary():
    items = [
        _uae_item("gn:oil", "2026 oil supply shock", OIL_BEFORE, "https://gulfnews.com/oil"),
        _uae_item("wam:canada", "Canadian Finance Minister discusses cooperation", WAM_BEFORE,
                  "https://www.wam.ae/en/article/canada"),
    ]
    result = archive.gop_ban_tin(
        None, {"uae-news": items}, "sang", "05:15 ngày 22/12/2026", "2026-12-22"
    )
    saved = next(m for m in result["sections"] if m["id"] == "uae-news")["items"]
    by_id = {item["story_id"]: item for item in saved}
    assert by_id["gn:oil"]["summary_en"] == OIL_AFTER
    assert by_id["wam:canada"]["summary_en"] == ""
    # The write path works on a copy and does not rewrite the caller's metadata.
    assert items[0]["summary_en"] == OIL_BEFORE
    assert items[1]["summary_en"] == WAM_BEFORE


def test_wam_adapter_truncation_is_neutralized_at_archive_boundary():
    raw = {
        "sections": [{"articlesResult": {"items": [{
            "title": "Canadian Finance Minister discusses cooperation",
            "subTitle": WAM_BEFORE,
            "shortCode": "c3v3l5q",
            "urlSlug": "c3v3l5q-canadian-finance-minister",
            "articleDate": "2026-12-21T16:33:52+00:00",
        }]}}],
    }
    parsed, skipped = us.WamLatestAdapter("x").phan_tich(raw)
    assert skipped == 0 and len(parsed) == 1
    item = us._thanh_tin_kho(parsed[0])
    assert item["summary_en"], "fixture phải mô phỏng mô tả bị nguồn cắt"
    assert archive.chuan_hoa_tom_tat_en(item["summary_en"]) == ""

    result = archive.gop_ban_tin(
        None, {"uae-news": [item]}, "sang", "23:33 ngày 21/12/2026", "2026-12-22"
    )
    saved = next(m for m in result["sections"] if m["id"] == "uae-news")["items"][0]
    assert saved["summary_en"] == ""


def _write_day(tmp_path, item):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    document = {
        "date": "2026-12-22",
        "sections": [{"id": "uae-news", "items": [item]}],
    }
    (data_dir / "2026-12-22.json").write_text(
        json.dumps(document, ensure_ascii=False), encoding="utf-8"
    )
    return data_dir


def _read_item(data_dir):
    document = json.loads((data_dir / "2026-12-22.json").read_text(encoding="utf-8"))
    return document["sections"][0]["items"][0]


def test_translation_replaces_a_truncated_uae_summary(tmp_path):
    data_dir = _write_day(tmp_path, _uae_item(
        "wam:canada", "Canadian Finance Minister discusses cooperation", WAM_BEFORE,
        "https://www.wam.ae/en/article/canada",
    ))
    prompts = []

    def fake_gemini(prompt):
        prompts.append(prompt)
        return {"ket_qua": [{"id": 0, "summary_en": WAM_AFTER}]}

    stats = translate_en.dich_kho_luu_tru(fake_gemini, thu_muc=str(data_dir))
    saved = _read_item(data_dir)
    assert stats["da_dich"] == 1
    assert saved["summary_en"] == WAM_AFTER
    assert saved["summary_en"].endswith(".")
    assert "The…" not in saved["summary_en"]
    assert any("SUMMARY_VI:" in prompt for prompt in prompts)


def test_translation_does_not_save_a_new_truncated_response(tmp_path):
    data_dir = _write_day(tmp_path, _uae_item(
        "wam:canada", "Canadian Finance Minister discusses cooperation", "",
        "https://www.wam.ae/en/article/canada",
    ))

    def fake_gemini(_prompt):
        return {"ket_qua": [{"id": 0, "summary_en": "A complete sentence. The…"}]}

    stats = translate_en.dich_kho_luu_tru(fake_gemini, thu_muc=str(data_dir))
    saved = _read_item(data_dir)
    assert stats["da_dich"] == 0
    assert stats["con_lai"] == 1
    assert not saved.get("summary_en")

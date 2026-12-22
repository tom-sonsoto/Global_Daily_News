# -*- coding: utf-8 -*-
"""Offline safety tests for the reviewed UAE metadata apply path."""
import copy
import json
from pathlib import Path

import pytest

from tools import backfill_uae_live as live
from tools import uae_review_apply as review


ROOT = Path(__file__).resolve().parents[1]
REVIEW_PATH = ROOT / "review" / "uae_original_255_review.json"


def _plan():
    return review.load_review(REVIEW_PATH)


def _fresh(plan):
    result = {}
    for row in review.approved_rows(plan):
        result.setdefault(row["day"], []).append({
            "story_id": row["story_id"],
            "link": row["link"],
            "source": row["source"],
            "title": "fresh title must not replace reviewed title",
            "summary_en": "Publisher metadata summary",
            "published_at": row["published_at"],
            "updated_at": row["updated_at"],
            "_ngay_muc": row["day"],
            "_source_id": "uae_gulf_news" if row["source"] == "Gulf News" else "uae_wam_latest",
        })
    return result


def _old_document(day="2026-12-01"):
    old_item = {
        "time": "01/12/2026 08:00", "category": "UAE", "title": "Old record",
        "source": "WAM", "summary": "keep this exact summary",
        "link": "https://www.wam.ae/en/article/old-record", "story_id": "wam:old-record",
        "published_at": "2026-12-01T01:00:00+00:00", "ed": "sang",
        "custom_old_field": {"do": "not change"},
    }
    return {
        "date": day, "generated_at": "00:00 ngày 01/12/2026",
        "editions": {"sang": {"generated_at": "00:00 ngày 01/12/2026"}},
        "sections": [
            {"id": "uae-news", "group": "Quốc tế", "title": "Tin nổi bật UAE", "items": [old_item]},
            {"id": "quoc-te", "group": "Quốc tế", "title": "Khác", "items": []},
        ],
    }


def test_reconcile_requires_every_approved_key_and_never_writes(tmp_path):
    plan = _plan()
    fresh = _fresh(plan)
    removed = fresh["2026-12-01"].pop()
    result = review.reconcile(plan, fresh, tmp_path)
    assert not result["report"]["complete"]
    assert len(result["report"]["missing"]) == 1
    assert result["report"]["missing"][0]["story_id"] == removed["story_id"]
    assert not list(tmp_path.iterdir())
    with pytest.raises(review.ReviewError):
        review.apply_reviewed(plan, result, tmp_path, "2026-12-21T12:00:00+00:00")
    assert not list(tmp_path.iterdir())


def test_changed_link_or_original_timestamp_is_not_repaired(tmp_path):
    plan = _plan()
    fresh = _fresh(plan)
    row = review.approved_rows(plan)[0]
    fresh[row["day"]][0]["link"] = row["link"] + "-changed"
    result = review.reconcile(plan, fresh, tmp_path)
    assert not result["report"]["complete"]
    assert any(x["review_index"] == row["review_index"] for x in result["report"]["missing"])
    assert not list(tmp_path.iterdir())


def test_apply_preserves_old_items_and_dec21_and_is_idempotent(tmp_path):
    plan = _plan()
    fresh = _fresh(plan)
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    old_day = "2026-12-01"
    old = _old_document(old_day)
    (data_dir / f"{old_day}.json").write_text(json.dumps(old), encoding="utf-8")
    dec21 = _old_document("2026-12-21")
    (data_dir / "2026-12-21.json").write_text(json.dumps(dec21), encoding="utf-8")
    dec21_before = (data_dir / "2026-12-21.json").read_bytes()

    result = review.reconcile(plan, fresh, data_dir)
    assert result["report"]["complete"]
    assert result["report"]["matched_keep"] == 189
    written = review.apply_reviewed(
        plan, result, data_dir, "2026-12-21T12:00:00+00:00",
        preserve_days=["2026-12-21"],
    )
    assert written["added"] == 189
    assert written["days"] == sorted({row["day"] for row in review.approved_rows(plan)})
    assert (data_dir / "2026-12-21.json").read_bytes() == dec21_before

    after = json.loads((data_dir / f"{old_day}.json").read_text(encoding="utf-8"))
    uae = next(x for x in after["sections"] if x["id"] == "uae-news")
    assert uae["items"][0] == old["sections"][0]["items"][0]
    assert len(uae["items"]) == 1 + len(fresh[old_day])
    added = [x for x in uae["items"] if x.get("review_decision") == "keep"]
    assert all(x["content_rights"] == "metadata_only" for x in added)
    assert all(x["link"] and x["published_at"] for x in added)
    target_doc = json.loads((data_dir / "2026-12-08.json").read_text(encoding="utf-8"))
    target_items = next(x for x in target_doc["sections"] if x["id"] == "uae-news")["items"]
    target = next(x for x in target_items if x["story_id"] == "gn:36dab1d7-d5f9-4a67-9162-eeed4cf0d707")
    assert target["published_at"] == "2026-12-08T16:35:31.045Z"
    assert target["verified_first_published_at"] == "2026-12-08T16:35:31.045Z"
    assert target["report_published_at"] == "2026-12-08T16:35:31+00:00"
    assert not any(x["story_id"] == "gn:34107ac3-79e7-4d88-af75-a117553588b2" for x in uae["items"])

    # A second reconciliation sees exact stored keys and writes nothing.
    second = review.reconcile(plan, fresh, data_dir)
    assert second["report"]["complete"]
    assert len(second["report"]["already_present"]) == 189
    assert second["report"]["to_add"] == 0
    before_second = {p.name: p.read_bytes() for p in data_dir.glob("*.json")}
    assert review.apply_reviewed(
        plan, second, data_dir, "2026-12-21T12:00:00+00:00",
        preserve_days=["2026-12-21"],
    )["added"] == 0
    assert before_second == {p.name: p.read_bytes() for p in data_dir.glob("*.json")}


def test_sitemap_style_id_can_reconcile_by_exact_link_but_not_by_title():
    plan = _plan()
    row = review.approved_rows(plan)[0]
    fresh = {
        row["day"]: [{
            "story_id": "gn:1.500000000", "link": row["link"], "source": row["source"],
            "title": "completely different title", "published_at": row["published_at"],
            "_ngay_muc": row["day"],
        }]
    }
    rows_by_day = {row["day"]: [row]}
    assert review.matching_rows(fresh[row["day"]][0], rows_by_day) == [row]
    # Title-only similarity is deliberately not a key.
    fresh[row["day"]][0]["link"] = "https://example.com/not-the-reviewed-link"
    fresh[row["day"]][0]["story_id"] = "gn:different"
    assert review.matching_rows(fresh[row["day"]][0], rows_by_day) == []


def test_review_manifest_rejects_an_edit_that_would_be_included(tmp_path):
    plan = _plan()
    changed = copy.deepcopy(plan)
    edit = next(row for row in changed["rows"] if row["decision"] == "edit")
    edit["edit"]["include_before_edit"] = True
    path = tmp_path / "bad-review.json"
    path.write_text(json.dumps(changed), encoding="utf-8")
    with pytest.raises(review.ReviewError):
        review.load_review(path)


def test_live_incomplete_review_aborts_before_ai_or_writes(tmp_path, monkeypatch):
    plan = _plan()
    monkeypatch.setattr(live.uae_review_apply, "load_review", lambda _: plan)
    monkeypatch.setattr(live.archive, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(live, "thu_thap_live", lambda *args, **kwargs: ({}, {
        "nguon": {}, "loi_nguon": [], "doc": 0,
    }))

    def forbidden_ai(_):
        raise AssertionError("AI must not be called after incomplete reconciliation")

    with pytest.raises(RuntimeError, match="reconciliation incomplete"):
        live.chay_live(
            "2026-12-21", "2026-12-01", "2026-12-21", dry_run=False,
            review_file="unused", goi_gemini=forbidden_ai, in_log=lambda _: None,
        )
    with pytest.raises(RuntimeError, match="reconciliation incomplete"):
        live.chay_live(
            "2026-12-21", "2026-12-01", "2026-12-21", dry_run=True,
            review_file="unused", goi_gemini=forbidden_ai, in_log=lambda _: None,
        )
    assert not list(tmp_path.iterdir())


def test_live_review_rejects_expanding_collection_beyond_manifest(tmp_path, monkeypatch):
    plan = _plan()
    monkeypatch.setattr(live.uae_review_apply, "load_review", lambda _: plan)
    with pytest.raises(ValueError, match="reviewed range"):
        live.chay_live(
            "2026-12-21", "2026-12-01", "2026-12-22", dry_run=True,
            review_file="unused", in_log=lambda _: None,
        )
    assert not list(tmp_path.iterdir())

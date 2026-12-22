# -*- coding: utf-8 -*-
"""Regression tests for non-destructive historical backfill and editions."""
import copy

import pandas as pd
import pytest

import archive
import pdf_report


def _empty_sections():
    return {mid: [] for mid, _group, _title in archive.CAC_MUC}


def test_backfill_preserves_existing_generated_at_and_adds_run_timestamp():
    old = {
        "date": "2026-12-01",
        "generated_at": "08:03 ngày 01/12/2026",
        "editions": {
            "sang": {"generated_at": "08:03 ngày 01/12/2026"},
            "chieu": {"generated_at": "17:03 ngày 01/12/2026"},
        },
        "sections": [{"id": "uae-news", "group": "Quốc tế", "title": "UAE", "items": [{
            "title": "Old", "link": "https://example.com/old", "ed": "chieu",
            "summary": "Old summary that is long enough to remain unchanged.",
        }]}],
    }
    new = _empty_sections()
    new["uae-news"] = [{
        "title": "New", "link": "https://example.com/new", "summary": "New metadata",
        "published_at": "2026-12-01T06:00:00+00:00", "market": "UAE",
    }]
    before = copy.deepcopy(old)
    result = archive.gop_ban_tin(
        old, new, "chieu", "19:00 ngày 21/12/2026", "2026-12-01",
        cap_nhat_gio=False, backfilled_at="2026-12-21T12:00:00Z",
    )
    assert result["generated_at"] == before["generated_at"]
    assert result["editions"]["sang"]["generated_at"] == before["editions"]["sang"]["generated_at"]
    assert result["editions"]["chieu"]["generated_at"] == before["editions"]["chieu"]["generated_at"]
    assert result["backfilled_at"] == "2026-12-21T12:00:00+00:00"
    items = next(m for m in result["sections"] if m["id"] == "uae-news")["items"]
    added = next(x for x in items if x["title"] == "New")
    assert added["backfilled_at"] == "2026-12-21T12:00:00+00:00"
    old_item = next(x for x in items if x["title"] == "Old")
    assert old_item["summary"] == before["sections"][0]["items"][0]["summary"]


def test_backfill_rejects_naive_run_timestamp():
    with pytest.raises(ValueError):
        archive.gop_ban_tin({}, _empty_sections(), "chieu", "", "2026-12-01",
                            cap_nhat_gio=False, backfilled_at="2026-12-21 12:00:00")


def test_pdf_edition_filter_and_legacy_file():
    goi = {
        "date": "2026-12-01",
        "generated_at": "17:03 ngày 01/12/2026",
        "editions": {
            "sang": {"generated_at": "08:03 ngày 01/12/2026"},
            "chieu": {"generated_at": "17:03 ngày 01/12/2026"},
        },
        "sections": [{"id": "uae-news", "group": "Quốc tế", "title": "UAE", "items": [
            {"title": "Morning", "summary": "Morning summary", "ed": "sang", "link": "https://example.com/m"},
            {"title": "Evening", "summary": "Evening summary", "ed": "chieu", "link": "https://example.com/e"},
        ]}],
    }
    morning = pdf_report.du_lieu_bao_cao(goi, "vi", ed="sang")
    evening = pdf_report.du_lieu_bao_cao(goi, "vi", ed="chieu")
    assert [x["title"] for m in morning["sections"] for x in m["items"]] == ["Morning"]
    assert [x["title"] for m in evening["sections"] for x in m["items"]] == ["Evening"]
    assert morning["edition"] == "sang"
    only_morning = copy.deepcopy(goi)
    only_morning["editions"] = {"sang": only_morning["editions"]["sang"]}
    with pytest.raises(ValueError):
        pdf_report.du_lieu_bao_cao(only_morning, "vi", ed="chieu")
    # A legacy file without editions still produces its original edition.
    legacy = {"date": "2026-12-01", "generated_at": "17:03 ngày 01/12/2026",
              "sections": [{"id": "uae-news", "items": [{"title": "Old", "summary": "Old summary"}]}]}
    report = pdf_report.du_lieu_bao_cao(legacy, "vi", ed="chieu")
    assert report["edition"] == "chieu"
    assert [x["title"] for m in report["sections"] for x in m["items"]] == ["Old"]


def test_backfill_does_not_run_global_legacy_migrations(tmp_path, monkeypatch):
    data = tmp_path / "data"
    pdf = tmp_path / "pdf"
    monkeypatch.setattr(archive, "DATA_DIR", str(data))
    monkeypatch.setattr(archive, "PDF_DIR", str(pdf))
    monkeypatch.setattr(archive, "sua_gio_mediastack_cu", lambda: (_ for _ in ()).throw(AssertionError("global migration")))
    monkeypatch.setattr(archive, "_migrar_pdf_cu", lambda *_: (_ for _ in ()).throw(AssertionError("pdf migration")))
    df = pd.DataFrame([{
        "Tiêu đề": "New UAE", "Tóm tắt AI": "New UAE summary",
        "Link": "https://example.com/new", "Nguồn báo": "Test",
        "Giờ đăng ISO": "2026-12-01T06:00:00+00:00", "Thị trường": "UAE",
    }])
    result = archive.luu_ban_tin(
        None, None, None, None, None, df_uae=df, ngay="2026-12-01", phien="chieu",
        gio_hien_thi="19:00 ngày 21/12/2026", cap_nhat_gio=False,
        backfilled_at="2026-12-21T12:00:00+00:00",
    )
    assert result is not None
    assert (data / "2026-12-01.json").exists()

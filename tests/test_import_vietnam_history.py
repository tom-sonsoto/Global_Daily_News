# -*- coding: utf-8 -*-
"""Kiểm thử offline cho importer lịch sử Vietnam; không đụng docs/ thật."""
import copy
import json
import sys
from pathlib import Path

import pytest

GOC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOC))

from tools import import_vietnam_history as ih  # noqa: E402


def _item(title, link, source="CafeF", ed=None, time="01/12/2026 08:00"):
    value = {
        "time": time,
        "category": "Kinh tế Vĩ mô",
        "title": title,
        "source": source,
        "summary": "Tóm tắt Việt Nam đủ dài để giữ nguyên nội dung nguồn.",
        "link": link,
        "title_en": title + " EN",
        "summary_en": "English summary for the historical story.",
    }
    if ed is not None:
        value["ed"] = ed
    return value


def _section(mid, items):
    meta = next(x for x in ih.archive.CAC_MUC if x[0] == mid)
    return {"id": mid, "group": meta[1], "title": meta[2], "items": items}


def _write(root, day, sections, generated="08:00 ngày 01/12/2026", editions=True):
    root.mkdir(parents=True, exist_ok=True)
    value = {
        "date": day,
        "generated_at": generated,
        "sections": sections,
        "tz_mediastack": "vn",
    }
    if editions:
        value["editions"] = {"sang": {"generated_at": generated}}
    (root / f"{day}.json").write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def _fixture(tmp_path):
    ref = tmp_path / "reference" / "docs" / "data"
    current = tmp_path / "current" / "docs" / "data"
    pdf = tmp_path / "current" / "docs" / "pdf"
    pdf.mkdir(parents=True)
    uae = _item("UAE curated story", "https://gulfnews.com/a", source="Gulf News", ed="sang")
    _write(current, "2026-12-01", [_section("uae-news", [uae])])
    # Legacy reference file: không editions và không ed trên tin.
    _write(ref, "2026-12-01", [
        _section("trong-nuoc", [_item("Tin Việt Nam mới", "https://vnexpress.net/a?utm_source=x")]),
        _section("quoc-te", [_item("Không nhập mục quốc tế", "https://example.com/global")]),
    ], generated="14:49 ngày 01/12/2026", editions=False)
    # Một ngày hoàn toàn mới chỉ được tạo với các mục Vietnam.
    _write(ref, "2026-11-30", [
        _section("cafef", [_item("Tin CafeF lịch sử", "https://cafef.vn/a", ed="chieu")]),
        _section("mediastack", [_item("Không nhập Mediastack", "https://example.com/m", ed="sang")]),
    ], generated="16:00 ngày 30/11/2026")
    return ref.parent.parent, current, pdf, uae


def test_dry_run_adds_only_vietnam_and_preserves_non_vn(tmp_path):
    ref_repo, current, pdf, uae = _fixture(tmp_path)
    before = {p.name: p.read_bytes() for p in current.glob("*.json")}
    stats = ih.nhap_kho(ref_repo, data_dir=current, pdf_dir=pdf, ghi=False)
    assert stats["mode"] == "dry_run"
    assert stats["source_items"] == 2
    assert stats["added"] == 2
    assert stats["new_files"] == 1
    assert stats["legacy_ed_inferred"] == 1
    assert stats["pdf_copied"] == 0
    assert before == {p.name: p.read_bytes() for p in current.glob("*.json")}
    assert not (current / "2026-11-30.json").exists()
    # Dry-run cũng không tạo index.
    assert not (current / "index.json").exists()


def test_apply_preserves_uae_and_is_idempotent(tmp_path):
    ref_repo, current, pdf, uae = _fixture(tmp_path)
    pdf_file = pdf / "2026-12-01-sang.pdf"
    pdf_file.write_bytes(b"existing curated pdf")
    ref_pdf = ref_repo / "docs" / "pdf"
    ref_pdf.mkdir(parents=True)
    (ref_pdf / "2026-11-30-chieu.pdf").write_bytes(b"must not be copied")

    first = ih.nhap_kho(ref_repo, data_dir=current, pdf_dir=pdf, ghi=True)
    assert first["files_written"] == 2
    day = json.loads((current / "2026-12-01.json").read_text(encoding="utf-8"))
    sections = {s["id"]: s for s in day["sections"]}
    assert sections["uae-news"]["items"] == [uae]
    assert "quoc-te" not in sections and "mediastack" not in sections
    vn = sections["trong-nuoc"]["items"][0]
    assert vn["ed"] == "chieu"  # suy từ generated_at của file legacy
    assert vn["market"] == "VN" and vn["id"] and vn["published_at"]
    assert vn["canonical_url"] == "https://vnexpress.net/a"
    assert vn["loc"] in {"keep", "review", "drop"}
    assert day["editions"]["sang"] == {"generated_at": "08:00 ngày 01/12/2026"}
    assert day["editions"]["chieu"]["generated_at"] == "14:49 ngày 01/12/2026"
    new_day = json.loads((current / "2026-11-30.json").read_text(encoding="utf-8"))
    assert [s["id"] for s in new_day["sections"]] == ["cafef"]
    assert pdf_file.read_bytes() == b"existing curated pdf"
    assert not (pdf / "2026-11-30-chieu.pdf").exists()
    assert (current / "index.json").exists()

    snapshot = {p.name: p.read_bytes() for p in current.glob("*.json")}
    second = ih.nhap_kho(ref_repo, data_dir=current, pdf_dir=pdf, ghi=True)
    assert second["added"] == 0
    assert second["duplicate_link"] + second["duplicate_title"] == 2
    assert second["files_written"] == 0 and second["index_written"] == 0
    assert snapshot == {p.name: p.read_bytes() for p in current.glob("*.json")}


def test_link_and_exact_title_dedup_even_with_different_links(tmp_path):
    ref = tmp_path / "ref" / "docs" / "data"
    current = tmp_path / "current" / "docs" / "data"
    pdf = tmp_path / "current" / "docs" / "pdf"
    current.mkdir(parents=True)
    pdf.mkdir(parents=True)
    google = "https://news.google.com/rss/articles/same?oc=5"
    _write(current, "2026-12-01", [_section("trong-nuoc", [
        _item("Bài Google", google, ed="sang"),
        _item("Cùng tiêu đề", "https://a.example/story", source="A", ed="sang"),
    ])])
    _write(ref, "2026-12-01", [_section("trong-nuoc", [
        _item("Bài Google", "https://news.google.com/rss/articles/same", ed="sang"),
        _item("Cùng tiêu đề", "https://b.example/story", source="A", ed="sang"),
        _item("Cùng tiêu đề", "https://c.example/story", source="B", ed="sang"),
        _item("Google khác link", "https://news.google.com/rss/articles/other", source="A", ed="sang"),
        _item("Google khác link", "https://news.google.com/rss/articles/third", source="A", ed="sang"),
    ])], editions=False)
    stats = ih.nhap_kho(ref.parent.parent, data_dir=current, pdf_dir=pdf, ghi=False)
    # Link Google trùng được bắt theo link; fallback tiêu đề chính xác cũng
    # bắt hai bản CafeF/CafeBiz-style có link và nguồn khác nhau.
    assert stats["duplicate_link"] == 1
    assert stats["duplicate_title"] == 3
    assert stats["added"] == 1
    day = json.loads((current / "2026-12-01.json").read_text(encoding="utf-8"))
    # dry-run không ghi, nên kiểm tra kế hoạch qua một lần apply trên bản sao
    applied = ih.nhap_kho(ref.parent.parent, data_dir=current, pdf_dir=pdf, ghi=True)
    assert applied["added"] == 1
    items = json.loads((current / "2026-12-01.json").read_text(encoding="utf-8"))["sections"][0]["items"]
    titles = [x["title"] for x in items]
    assert titles.count("Cùng tiêu đề") == 1
    assert titles.count("Google khác link") == 1


def test_invalid_reference_stops_before_writing(tmp_path):
    ref_repo, current, pdf, _ = _fixture(tmp_path)
    bad = ref_repo / "docs" / "data" / "2026-11-29.json"
    _write(bad.parent, "2026-11-29", [_section("cafef", [_item("", "https://cafef.vn/bad")])])
    before = {p.name: p.read_bytes() for p in current.glob("*.json")}
    with pytest.raises(ih.ImportErrorData):
        ih.nhap_kho(ref_repo, data_dir=current, pdf_dir=pdf, ghi=True)
    assert before == {p.name: p.read_bytes() for p in current.glob("*.json")}

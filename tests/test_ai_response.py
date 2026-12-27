# -*- coding: utf-8 -*-
"""Kiểm thử các phản hồi tóm tắt AI không làm sập bước build."""

import os
import sys
from types import SimpleNamespace

GOC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, GOC)
os.environ.setdefault("GEMINI_API_KEY", "khoa-gia-lap-cho-kiem-thu")

import main  # noqa: E402


def test_map_tom_tat_ai_bo_qua_muc_khong_hop_le():
    phan_hoi = {
        "ket_qua": [
            {"id": 0, "tom_tat": "  Tóm tắt hợp lệ  "},
            {"id": 1},  # Cùng dạng phản hồi đã gây KeyError trong run #32.
            "không phải object",
            {"id": "2", "tom_tat": "ID dạng chuỗi"},
            {"tom_tat": "Thiếu ID"},
            {"id": 3, "tom_tat": "   "},
        ]
    }

    assert main._map_tom_tat_ai(phan_hoi) == {0: "Tóm tắt hợp lệ", 2: "ID dạng chuỗi"}
    assert main._map_tom_tat_ai(None) == {}
    assert main._map_tom_tat_ai({"ket_qua": None}) == {}


def test_lay_tin_quoc_te_dung_fallback_khi_mot_muc_thieu_tom_tat(tmp_path, monkeypatch):
    class Entry(dict):
        __getattr__ = dict.get

    entry = Entry({
        "published": "2026-12-27T01:00:00Z",
        "title": "Tin quốc tế cần tóm tắt",
        "link": "https://example.com/tin",
        "summary": "Mô tả nguồn",
    })
    monkeypatch.setattr(main, "WORKDIR", str(tmp_path))
    monkeypatch.setattr(
        main.feedparser, "parse",
        lambda _url: SimpleNamespace(entries=[entry], status=200),
    )
    monkeypatch.setattr(main, "lay_tin_ngan_hang_trung_uong", lambda _id: [])
    monkeypatch.setattr(main, "goi_gemini", lambda _prompt: {
        "ket_qua": [
            {"id": 0, "tom_tat": "Tóm tắt bài số 0"},
            {"id": 1},  # Thiếu tom_tat: không được ném KeyError.
            {"id": "2", "tom_tat": "Tóm tắt bài số 2"},
        ]
    })

    df = main.lay_tin_quoc_te()

    assert len(df) == 3
    assert df["Tóm tắt AI"].tolist() == [
        "Tóm tắt bài số 0",
        "Thông tin gốc từ RSS không đủ cơ sở để tóm tắt.",
        "Tóm tắt bài số 2",
    ]

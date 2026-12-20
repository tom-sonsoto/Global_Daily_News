"""Kiểm thử cấu hình thị trường (docs/config/markets.json) — chạy offline, không cần ảnh nền.

Mục tiêu dài hạn: khi thêm thị trường mới (Singapore, Thái Lan…) mà khai báo thiếu/sai thì CI báo ngay,
thay vì để trang web hiện nút hỏng hoặc chuyên mục biến mất.
"""
import json
import os
import re
import sys

import pytest

GOC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, GOC)
DOCS = os.path.join(GOC, "docs")
CFG = os.path.join(DOCS, "config", "markets.json")
RE_HEX = re.compile(r"^#[0-9a-fA-F]{3,8}$")
RE_ID = re.compile(r"^[a-z0-9_-]{1,24}$")


@pytest.fixture(scope="module")
def cfg():
    with open(CFG, encoding="utf-8") as f:
        return json.load(f)


def test_cau_truc_co_ban(cfg):
    ms = cfg["markets"]
    assert ms, "phải có ít nhất một thị trường"
    ids = [m["id"] for m in ms]
    assert len(set(ids)) == len(ids), "id thị trường bị trùng"
    assert cfg["default"] in ids, "default phải là một thị trường có thật"
    for m in ms:
        assert RE_ID.match(m["id"]), "id chỉ gồm chữ thường, số, - và _: " + m["id"]
        for k in ("label", "name"):
            assert m[k].get("en") and m[k].get("vi"), f"{m['id']}: thiếu {k} en/vi"
        assert m["sections"] and all(isinstance(x, str) for x in m["sections"]), f"{m['id']}: thiếu sections"
        if m.get("accent"):
            assert RE_HEX.match(m["accent"]), f"{m['id']}: màu nhấn không hợp lệ"
    orders = [m.get("order", 0) for m in ms]
    assert len(set(orders)) == len(orders), "order bị trùng -> thứ tự nút không xác định"


def test_chuyen_muc_khai_bao_co_that_va_khong_thuoc_hai_thi_truong(cfg):
    import archive
    co_that = {c[0] for c in archive.CAC_MUC}
    thuoc = {}
    for m in cfg["markets"]:
        for sec in m["sections"]:
            assert sec in co_that, f"{m['id']}: chuyên mục '{sec}' không có trong archive.CAC_MUC"
            assert sec not in thuoc, f"chuyên mục '{sec}' thuộc cả {thuoc[sec]} và {m['id']}"
            thuoc[sec] = m["id"]


def test_legacy_region_khong_trung(cfg):
    cu = [m["legacy_region"] for m in cfg["markets"] if m.get("legacy_region")]
    assert len(set(cu)) == len(cu), "legacy_region (liên kết cũ ?r=) bị trùng"
    assert set(cu) <= {"dom", "intl"}, "chỉ có hai giá trị cũ là dom và intl"


def test_co_svg_ton_tai_va_an_toan(cfg):
    for m in cfg["markets"]:
        assert m.get("flag"), f"{m['id']}: thiếu cờ"
        f = os.path.join(DOCS, m["flag"])
        assert os.path.isfile(f), f"{m['id']}: thiếu tệp cờ {m['flag']}"
        svg = open(f, encoding="utf-8").read()
        assert svg.lstrip().startswith("<svg") and "viewBox" in svg
        assert not re.search(r"<script|onload=|href=\"http|<image", svg, re.I), "SVG chỉ được chứa hình vẽ"
        assert os.path.getsize(f) < 20_000, f"{m['flag']} quá nặng cho một lá cờ"


def test_cau_hinh_nen(cfg):
    for m in cfg["markets"]:
        b = m.get("background")
        assert b, f"{m['id']}: thiếu khối background"
        for k in ("image", "image_mobile"):
            if b.get(k):
                assert b[k].startswith("assets/backgrounds/"), f"{m['id']}.{k}: ảnh nền phải nằm trong docs/assets/backgrounds/"
                assert b[k].lower().endswith((".jpg", ".jpeg", ".webp", ".png", ".avif")), f"{m['id']}.{k}: định dạng ảnh lạ"
                assert ".." not in b[k] and " " not in b[k], f"{m['id']}.{k}: đường dẫn không hợp lệ"
        assert 0.3 <= b.get("scrim", 0.82) <= 0.95, f"{m['id']}: scrim phải trong 0.3–0.95 để chữ luôn đọc được"
        fb = b.get("fallback", [])
        assert len(fb) >= 2 and all(RE_HEX.match(c) for c in fb), f"{m['id']}: cần ≥2 màu hex dự phòng khi chưa có ảnh"
        assert re.match(r"^[a-z0-9% .-]{1,40}$", b.get("position", "center"), re.I), f"{m['id']}: position không hợp lệ"
        c = b.get("credit")
        if c:
            assert c.get("text"), f"{m['id']}: credit phải có text"
            assert not c.get("url") or c["url"].startswith("https://"), f"{m['id']}: link ghi nguồn ảnh phải là https"


def test_anh_nen_neu_da_upload_thi_du_nhe():
    """Chỉ kiểm khi bạn đã upload ảnh: ảnh nặng làm chậm trang, nhất là trên điện thoại."""
    thu_muc = os.path.join(DOCS, "assets", "backgrounds")
    if not os.path.isdir(thu_muc):
        pytest.skip("chưa có thư mục ảnh nền")
    nang = [(f, os.path.getsize(os.path.join(thu_muc, f))) for f in os.listdir(thu_muc)
            if f.lower().endswith((".jpg", ".jpeg", ".webp", ".png", ".avif"))
            and os.path.getsize(os.path.join(thu_muc, f)) > 800_000]
    assert not nang, "ảnh nền > 800 KB, hãy nén lại (khuyến nghị ≤ 300 KB): " + ", ".join(f"{f} ({n // 1024} KB)" for f, n in nang)

# -*- coding: utf-8 -*-
"""
BỘ LỌC TÍN HIỆU CHO NHÀ ĐẦU TƯ VÀ CHUYÊN GIA PHÂN TÍCH (tầng 1, tất định, không gọi AI)
======================================================================================
Mỗi tin được gắn ba nhãn:

  lane      "A" tín hiệu lõi (vĩ mô, thị trường, doanh nghiệp, năng lượng...)
            "B" bối cảnh địa chính trị, chỉ vào bản tin khi tầng AI (Phase 4) điền được kênh tác động
            None: chưa phân loại được
  loc       "keep" | "drop" | "review"   ("review" = chưa chắc, KHÔNG bao giờ bị loại ở tầng này)
  loc_ly_do mã lý do (vd. "the_thao", "khong_phai_tin", "tin_hieu_loi", "khong_co_tin_hieu")

Chế độ chạy lấy từ config/editorial_filter.yaml:
  off | shadow (mặc định: chỉ gắn nhãn) | enforce (loại tin "drop" và ghi sổ vào docs/data/_loai/).

Nguyên tắc an toàn: mọi lỗi ở module này chỉ được ghi log, tin vẫn đi tiếp nguyên vẹn.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata
from typing import Any, Dict, Iterable, List, Optional, Tuple

try:
    import yaml
except ImportError:  # pragma: no cover - requirements.txt có pyyaml; nhánh này chỉ để không sập pipeline
    yaml = None

GOC = os.path.dirname(os.path.abspath(__file__))
DUONG_DAN_CAU_HINH = os.path.join(GOC, "config", "editorial_filter.yaml")
THU_MUC_LOAI = os.path.join(GOC, "docs", "data", "_loai")

CHE_DO_HOP_LE = ("off", "shadow", "enforce")

_cache_cau_hinh: Dict[str, Any] = {}


# ----------------------------------------------------------------------
# Cấu hình
# ----------------------------------------------------------------------
def tai_cau_hinh(duong_dan: Optional[str] = None, dung_cache: bool = True) -> Dict[str, Any]:
    """Đọc config/editorial_filter.yaml. Thiếu file hoặc thiếu pyyaml -> chế độ 'off' (an toàn)."""
    duong_dan = duong_dan or DUONG_DAN_CAU_HINH
    if dung_cache and duong_dan in _cache_cau_hinh:
        return _cache_cau_hinh[duong_dan]
    cau_hinh: Dict[str, Any] = {"mode": "off"}
    if yaml is not None and os.path.exists(duong_dan):
        with open(duong_dan, encoding="utf-8") as f:
            cau_hinh = yaml.safe_load(f) or {"mode": "off"}
    if cau_hinh.get("mode") not in CHE_DO_HOP_LE:
        raise ValueError(f"mode không hợp lệ: {cau_hinh.get('mode')!r}; chọn trong {CHE_DO_HOP_LE}")
    cau_hinh = _bien_dich(cau_hinh)
    if dung_cache:
        _cache_cau_hinh[duong_dan] = cau_hinh
    return cau_hinh


def _chuan(s: Any) -> str:
    return unicodedata.normalize("NFC", str(s or "")).lower()


def _tao_regex(tu_khoa: Iterable[str]) -> Optional["re.Pattern[str]"]:
    """Ghép danh sách từ khóa thành một regex theo ranh giới từ. Từ ASCII chữ cái nhận thêm hậu tố s/es."""
    mau = []
    for t in sorted({_chuan(x) for x in tu_khoa if x}, key=len, reverse=True):
        goc = re.escape(t)
        if re.fullmatch(r"[a-z ]+", t):
            goc += r"(?:s|es)?"
        mau.append(goc)
    if not mau:
        return None
    return re.compile(r"(?<!\w)(?:" + "|".join(mau) + r")(?!\w)", re.IGNORECASE)


def _gop(muc: Optional[Dict[str, List[str]]]) -> List[str]:
    muc = muc or {}
    return list(muc.get("vi", []) or []) + list(muc.get("en", []) or [])


def _bien_dich(cau_hinh: Dict[str, Any]) -> Dict[str, Any]:
    """Biên dịch các danh sách từ khóa thành regex một lần, lưu trong khóa '_re'."""
    cau_hinh = dict(cau_hinh)
    cau_hinh["_re"] = {
        "noise": _tao_regex(_gop(cau_hinh.get("noise"))),
        "core": _tao_regex(_gop(cau_hinh.get("core"))),
        "geo": _tao_regex(_gop(cau_hinh.get("geo_context"))),
        "uae": _tao_regex(_gop((cau_hinh.get("entities") or {}).get("uae"))),
        "gulf": _tao_regex(_gop((cau_hinh.get("entities") or {}).get("gulf"))),
        "drop": {nhom: _tao_regex(_gop(tu)) for nhom, tu in (cau_hinh.get("drop_groups") or {}).items()},
    }
    cau_hinh["_topical"] = set(cau_hinh.get("topical_categories") or [])
    return cau_hinh


# ----------------------------------------------------------------------
# Phân loại một tin
# ----------------------------------------------------------------------
def _tim(regex: Optional["re.Pattern[str]"], van_ban: str) -> List[str]:
    if regex is None or not van_ban:
        return []
    return sorted({m.group(0).lower() for m in regex.finditer(van_ban)})


def _tieu_de(it: Dict[str, Any]) -> str:
    return _chuan(" ".join([str(it.get("title") or ""), str(it.get("title_en") or "")]))


def _tom_tat(it: Dict[str, Any]) -> str:
    return _chuan(" ".join([str(it.get("summary") or ""), str(it.get("summary_en") or "")]))


def phan_loai(it: Dict[str, Any], cau_hinh: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Phân loại một tin. Không sửa `it`. Trả về dict: lane, decision, reason, confidence, core, uae, gulf."""
    cfg = cau_hinh or tai_cau_hinh()
    re_ = cfg["_re"]
    tieu_de, tom_tat = _tieu_de(it), _tom_tat(it)
    tat_ca = tieu_de + " " + tom_tat

    core_td = _tim(re_["core"], tieu_de)
    core_tt = _tim(re_["core"], tom_tat)
    geo = _tim(re_["geo"], tat_ca)
    uae = _tim(re_["uae"], tat_ca)
    gulf = _tim(re_["gulf"], tat_ca)
    nhom_loai = [n for n, rx in re_["drop"].items() if _tim(rx, tieu_de)]
    ghi_chu = {"core": core_td or core_tt, "uae": bool(uae), "gulf": bool(gulf)}

    def kq(lane, decision, reason, confidence):
        return {"lane": lane, "decision": decision, "reason": reason, "confidence": confidence, **ghi_chu}

    if _tim(re_["noise"], tieu_de):
        return kq(None, "drop", "khong_phai_tin", "cao")
    if nhom_loai:
        if core_td:                                    # ví dụ: doanh nghiệp niêm yết bị kiện, nhà máy cháy
            return kq("A", "review", "xung_dot_tin_hieu", "thap")
        return kq(None, "drop", nhom_loai[0], "cao")
    if core_td:
        return kq("B" if geo else "A", "keep", "tin_hieu_loi", "cao")
    if geo:
        if core_tt:
            return kq("B", "keep", "boi_canh_co_tin_hieu", "trung_binh")
        return kq("B", "review", "boi_canh_thieu_kenh_tac_dong", "thap")
    if core_tt:
        return kq("A", "keep", "tin_hieu_o_tom_tat", "thap")
    if str(it.get("category") or "") in cfg["_topical"]:
        return kq("A", "keep", "feed_chu_de", "thap")
    return kq(None, "review", "khong_co_tin_hieu", "thap")


def diem_noi_dung(it: Dict[str, Any], cau_hinh: Optional[Dict[str, Any]] = None) -> float:
    """Điểm ưu tiên theo NỘI DUNG (cao hơn = đáng chú ý hơn). Nhãn feed chỉ cộng điểm theo scoring.category_bonus (mặc định 0)."""
    cfg = cau_hinh or tai_cau_hinh()
    w = cfg.get("scoring") or {}
    r = phan_loai(it, cfg)
    diem = 0.0
    if r["reason"] == "khong_phai_tin":
        diem += w.get("noise_penalty", -3.0)
    elif r["decision"] == "drop":
        diem += w.get("drop_penalty", -5.0)
    else:
        if r["core"]:
            diem += w.get("core_in_title", 4.0) if r["reason"] in ("tin_hieu_loi", "xung_dot_tin_hieu") else w.get("core_in_summary_only", 1.5)
        if r["lane"] == "B":
            diem += w.get("geo_context", 1.0)
    if str(it.get("summary") or "").strip():
        diem += w.get("has_summary", 0.5)
    if str(it.get("category") or "") in cfg["_topical"]:
        diem += w.get("category_bonus", 0.0)
    return diem


# ----------------------------------------------------------------------
# Áp dụng vào một lần thu thập
# ----------------------------------------------------------------------
def gan_nhan(it: Dict[str, Any], cau_hinh: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Gắn lane / loc / loc_ly_do vào tin (thêm trường, không đổi trường cũ). Trả về kết quả phân loại."""
    r = phan_loai(it, cau_hinh)
    if r["lane"]:
        it["lane"] = r["lane"]
    it["loc"] = r["decision"]
    it["loc_ly_do"] = r["reason"]
    return r


def giu_theo_chinh_sach(chinh_sach: str, danh_gia: Dict[str, Any]) -> bool:
    """Quyết định giữ một tin theo chính sách của từng nguồn.

    ``keep_relevant`` là chính sách dành cho các feed UAE rộng: vẫn giữ mọi
    tín hiệu lõi và bối cảnh địa chính trị, nhưng không tự giữ tin ``review``
    chung hoặc tin có xung đột với nhóm drop (ví dụ hình sự có từ khoá ngân hàng).
    ``keep_and_review`` được giữ nguyên để tương thích với caller cũ.
    """
    decision = danh_gia.get("decision")
    if chinh_sach == "off" or decision == "keep":
        return True
    if chinh_sach == "keep_and_review" and decision == "review":
        return True
    if chinh_sach == "keep_relevant" and decision == "review":
        return bool(
            danh_gia.get("lane") == "B"
            and danh_gia.get("reason") == "boi_canh_thieu_kenh_tac_dong"
        )
    return False


def _khoa_loai(b: Dict[str, Any]) -> Tuple[str, str]:
    return (str(b.get("link") or ""), str(b.get("title") or ""))


def ghi_so_loai(ngay: str, ban_ghi: List[Dict[str, Any]], thu_muc: Optional[str] = None) -> Optional[str]:
    """Gộp các bản ghi tin bị loại vào docs/data/_loai/<ngay>.json (không trùng, không mất bản ghi cũ)."""
    if not ban_ghi:
        return None
    thu_muc = thu_muc or THU_MUC_LOAI
    os.makedirs(thu_muc, exist_ok=True)
    duong_dan = os.path.join(thu_muc, f"{ngay}.json")
    cu: List[Dict[str, Any]] = []
    if os.path.exists(duong_dan):
        try:
            with open(duong_dan, encoding="utf-8") as f:
                cu = (json.load(f) or {}).get("items", [])
        except (OSError, ValueError):
            cu = []
    da_co = {_khoa_loai(b) for b in cu}
    cu.extend(b for b in ban_ghi if _khoa_loai(b) not in da_co)
    tmp = duong_dan + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"date": ngay, "items": cu}, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, duong_dan)
    return duong_dan


def ap_dung(moi_theo_muc: Dict[str, List[Dict[str, Any]]], ngay: str,
            cau_hinh: Optional[Dict[str, Any]] = None, thu_muc_loai: Optional[str] = None
            ) -> Tuple[Dict[str, List[Dict[str, Any]]], Dict[str, int]]:
    """Áp dụng bộ lọc cho tin vừa thu thập (theo mục). Trả về (tin sau lọc, thống kê).

    Mọi lỗi -> trả về nguyên bản đầu vào (không bao giờ làm sập pipeline).
    """
    thong_ke = {"tong": 0, "keep": 0, "drop": 0, "review": 0, "da_loai": 0}
    try:
        cfg = cau_hinh or tai_cau_hinh()
        che_do = cfg.get("mode", "off")
        if che_do == "off":
            return moi_theo_muc, thong_ke
        ket_qua: Dict[str, List[Dict[str, Any]]] = {}
        so_loai: List[Dict[str, Any]] = []
        for id_muc, items in moi_theo_muc.items():
            giu = []
            for it in items:
                r = gan_nhan(it, cfg)
                thong_ke["tong"] += 1
                thong_ke[r["decision"]] += 1
                if che_do == "enforce" and r["decision"] == "drop":
                    thong_ke["da_loai"] += 1
                    so_loai.append({"muc": id_muc, "time": it.get("time", ""), "title": it.get("title", ""),
                                    "source": it.get("source", ""), "link": it.get("link", ""),
                                    "ly_do": r["reason"]})
                    continue
                giu.append(it)
            ket_qua[id_muc] = giu
        if so_loai:
            ghi_so_loai(ngay, so_loai, thu_muc_loai)
        return ket_qua, thong_ke
    except Exception as e:  # noqa: BLE001 - lọc lỗi không được làm hỏng bản tin
        print(f"  ⚠️ Bộ lọc tín hiệu bị bỏ qua do lỗi: {e}")
        return moi_theo_muc, {"tong": 0, "keep": 0, "drop": 0, "review": 0, "da_loai": 0}

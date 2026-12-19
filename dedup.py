# -*- coding: utf-8 -*-
"""
CHỐNG TRÙNG LẶP TIN (không dùng AI, chỉ thư viện chuẩn)
=======================================================
Danh sách "trending" của một tờ báo lặp lại gần như nguyên vẹn qua từng lần gọi, nên nếu chỉ gộp theo link
trong cùng một ngày thì cùng một bài sẽ hiện lại ở phiên sau và ngày sau. Module này chặn ở 3 tầng:

  1. TRONG MỘT LẦN THU THẬP:  cùng id bài / cùng canonical_url / tiêu đề gần giống nhau (từ hai báo khác nhau)
  2. SO VỚI KHO ĐÃ LƯU:       quét các file docs/data/YYYY-MM-DD.json của N ngày gần nhất (mặc định 14)
  3. ĐỘ MỚI:                  bỏ bài đăng cách đây quá `max_age_hours`

Phân loại (theo master prompt, mục "Duplicate / Syndicated / Related / Update"):
  new         không thấy bài tương tự                     -> GIỮ
  duplicate   cùng id bài hoặc cùng canonical_url          -> BỎ (ghi vào sổ loại, có lý do)
  syndicated  tiêu đề gần như y hệt, KHÁC nguồn            -> trong cùng lần thu thập: GIỮ một bài, nguồn kia ghi
                                                              vào related_articles (không mất thông tin);
                                                              so với kho: BỎ và ghi lý do
  related     tiêu đề giống một phần, khác nguồn           -> GIỮ cả hai, gắn related_ids
  update      cùng id bài nhưng tiêu đề đã đổi đáng kể      -> mặc định BỎ (ghi lý do); bật `giu_ban_cap_nhat` để giữ

Nguyên tắc: không bao giờ xoá tin đã lưu; module chỉ quyết định tin MỚI có được thêm hay không.
Mọi tin bị bỏ đều trả về kèm lý do để ghi vào docs/data/_loai/ (kiểm tra được, không mất âm thầm).
"""
from __future__ import annotations

import glob
import json
import os
import re
import unicodedata
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from schema_migration import chuan_hoa_url

GOC = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(GOC, "docs", "data")

NGUONG_GAN_NHU_Y_HET = 0.85     # Jaccard token tiêu đề: >= mức này coi là cùng một bài (syndicated)
NGUONG_LIEN_QUAN = 0.55         # >= mức này (và < trên) coi là liên quan
SO_NGAY_LICH_SU = 14

_TU_DUNG = frozenset("""a an the of in on at to for and or but with as by from is are was were be been will
 has have had after before over amid says say said new its it this that these those into up out""".split())
_RE_NGAY = re.compile(r"^\d{4}-\d{2}-\d{2}\.json$")


# ----------------------------------------------------------------------
# Chuẩn hoá tiêu đề
# ----------------------------------------------------------------------
def chuan_tieu_de(s: Any) -> str:
    """Chữ thường, bỏ dấu, bỏ ký tự không phải chữ/số, gộp khoảng trắng. Dùng để so khớp, không để hiển thị."""
    t = unicodedata.normalize("NFKD", str(s or "")).replace("đ", "d").replace("Đ", "D")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return " ".join(t.split())


def tap_tu(s: Any) -> frozenset:
    """Tập từ có nghĩa của tiêu đề (bỏ từ rất ngắn và từ dừng tiếng Anh)."""
    return frozenset(w for w in chuan_tieu_de(s).split() if len(w) > 2 and w not in _TU_DUNG)


def do_giong(a: frozenset, b: frozenset) -> float:
    """Jaccard giữa hai tập từ; 0.0 nếu một bên quá ít từ để kết luận (< 3 từ có nghĩa)."""
    if len(a) < 3 or len(b) < 3:
        return 1.0 if (a and a == b) else 0.0
    giao = len(a & b)
    return giao / float(len(a | b))


# ----------------------------------------------------------------------
# Hồ sơ nhận diện của một tin
# ----------------------------------------------------------------------
def ho_so(it: Dict[str, Any]) -> Dict[str, Any]:
    """Trích các khoá dùng để so khớp từ một tin (dict kiểu kho hoặc tin vừa thu thập)."""
    link = str(it.get("link") or it.get("source_url") or "")
    canon = str(it.get("canonical_url") or "") or chuan_hoa_url(link)
    return {
        "story_id": str(it.get("story_id") or ""),
        "canonical": canon,
        "tap_tu": tap_tu(it.get("title")),
        "nguon": str(it.get("source") or "").strip().lower(),
        "id": str(it.get("id") or ""),
        "title": str(it.get("title") or ""),
    }


class LichSu:
    """Chỉ mục các tin đã lưu: tra theo story_id, canonical_url và tiêu đề."""

    def __init__(self) -> None:
        self.theo_story: Dict[str, Dict[str, Any]] = {}
        self.theo_canon: Dict[str, Dict[str, Any]] = {}
        self.ds: List[Dict[str, Any]] = []

    def them(self, it: Dict[str, Any]) -> None:
        h = ho_so(it)
        if h["story_id"]:
            self.theo_story.setdefault(h["story_id"], h)
        if h["canonical"]:
            self.theo_canon.setdefault(h["canonical"], h)
        if h["tap_tu"]:
            self.ds.append(h)

    def __len__(self) -> int:
        return len(self.ds)


def doc_lich_su(so_ngay: int = SO_NGAY_LICH_SU, thu_muc: Optional[str] = None,
                den_ngay: Optional[str] = None) -> LichSu:
    """Đọc các file ngày gần nhất trong kho (chỉ đọc). File hỏng bị bỏ qua, không làm lỗi pipeline."""
    thu_muc = thu_muc or DATA_DIR
    ls = LichSu()
    ten = sorted(os.path.basename(p) for p in glob.glob(os.path.join(thu_muc, "*.json")) if _RE_NGAY.match(os.path.basename(p)))
    if den_ngay:
        ten = [t for t in ten if t[:10] <= den_ngay]
    for t in ten[-max(1, so_ngay):]:
        try:
            with open(os.path.join(thu_muc, t), encoding="utf-8") as f:
                goi = json.load(f)
        except (OSError, ValueError):
            continue
        for muc in goi.get("sections", []) or []:
            for it in muc.get("items", []) or []:
                if isinstance(it, dict):
                    ls.them(it)
    return ls


# ----------------------------------------------------------------------
# Phân loại một tin so với kho
# ----------------------------------------------------------------------
def doi_chieu_kho(it: Dict[str, Any], ls: LichSu, giu_ban_cap_nhat: bool = False) -> Tuple[str, str, Optional[str]]:
    """So một tin MỚI với kho đã lưu. Trả về (lớp, lý do, id_tham_chiếu)."""
    h = ho_so(it)
    cu = (ls.theo_story.get(h["story_id"]) if h["story_id"] else None) or (ls.theo_canon.get(h["canonical"]) if h["canonical"] else None)
    if cu is not None:
        if do_giong(h["tap_tu"], cu["tap_tu"]) < NGUONG_GAN_NHU_Y_HET and cu["tap_tu"]:
            return ("update", "cap_nhat_cua_bai_da_luu", cu["id"] or None) if giu_ban_cap_nhat else \
                   ("update_bo", "cap_nhat_cua_bai_da_luu", cu["id"] or None)
        return "duplicate", "da_co_trong_kho", cu["id"] or None
    tot = ("new", "", None)
    diem_tot = 0.0
    for c in ls.ds:
        d = do_giong(h["tap_tu"], c["tap_tu"])
        if d > diem_tot:
            diem_tot = d
            if d >= NGUONG_GAN_NHU_Y_HET:
                if c["nguon"] and h["nguon"] and c["nguon"] != h["nguon"]:
                    tot = ("syndicated", "tieu_de_gan_nhu_y_het_nguon_khac", c["id"] or None)
                else:
                    tot = ("duplicate", "tieu_de_gan_nhu_y_het", c["id"] or None)
            elif d >= NGUONG_LIEN_QUAN and c["nguon"] != h["nguon"]:
                tot = ("related", "tieu_de_lien_quan", c["id"] or None)
    return tot


# ----------------------------------------------------------------------
# Khử trùng trong một lần thu thập (nhiều nguồn)
# ----------------------------------------------------------------------
def _diem_day_du(it: Dict[str, Any]) -> Tuple[int, int]:
    return (len(str(it.get("summary_en") or it.get("summary") or "")), -int(it.get("uu_tien", 9)))


def khu_trung_trong_lo(items: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Gộp bài trùng trong cùng lần thu thập.

    * Cùng story_id + nguồn, hoặc cùng canonical_url -> duplicate: giữ bài đầy đủ hơn, bỏ bản kia.
    * Tiêu đề gần như y hệt từ NGUỒN KHÁC -> syndicated: giữ bài đầy đủ hơn; bài kia ghi vào `related_articles`
      của bài giữ lại (nguồn, tiêu đề, link) để không mất thông tin.
    * Tiêu đề liên quan -> related: giữ cả hai, ghi `related_ids` hai chiều (nếu có id).
    Trả về (tin giữ lại theo thứ tự đầu vào, danh sách bị bỏ kèm lý do).
    """
    giu: List[Dict[str, Any]] = []
    ho: List[Dict[str, Any]] = []
    bo: List[Dict[str, Any]] = []
    for it in items:
        h = ho_so(it)
        vi_tri = None
        lop = "new"
        for i, g in enumerate(ho):
            cung_id = h["story_id"] and h["story_id"] == g["story_id"] and h["nguon"] == g["nguon"]
            cung_url = h["canonical"] and h["canonical"] == g["canonical"]
            if cung_id or cung_url:
                vi_tri, lop = i, "duplicate"
                break
            d = do_giong(h["tap_tu"], g["tap_tu"])
            if d >= NGUONG_GAN_NHU_Y_HET:
                vi_tri, lop = i, ("syndicated" if h["nguon"] != g["nguon"] else "duplicate")
                break
            if d >= NGUONG_LIEN_QUAN and h["nguon"] != g["nguon"] and lop == "new":
                vi_tri, lop = i, "related"
        if lop == "new" or vi_tri is None:
            giu.append(it)
            ho.append(h)
            continue
        cu = giu[vi_tri]
        if lop == "related":
            it.setdefault("related_ids", [])
            if cu.get("id") and cu["id"] not in it["related_ids"]:
                it["related_ids"].append(cu["id"])
            giu.append(it)
            ho.append(h)
            continue
        # duplicate / syndicated: giữ bài đầy đủ hơn
        if _diem_day_du(it) > _diem_day_du(cu):
            giu[vi_tri], ho[vi_tri] = it, h
            thang, thua = it, cu
        else:
            thang, thua = cu, it
        if lop == "syndicated":
            thang.setdefault("related_articles", []).append(
                {"source": str(thua.get("source") or ""), "title": str(thua.get("title") or ""),
                 "link": str(thua.get("link") or "")})
            for r in thua.get("related_articles", []) or []:
                thang["related_articles"].append(r)
        bo.append({"it": thua, "lop": lop, "ly_do": "trung_trong_lan_thu_thap"})
    return giu, bo


# ----------------------------------------------------------------------
# Độ mới
# ----------------------------------------------------------------------
def qua_cu(published_iso: str, max_age_hours: Optional[float], bay_gio=None) -> bool:
    """True nếu bài đăng cách `bay_gio` quá max_age_hours. Không biết giờ đăng -> False (giữ, không đoán)."""
    if not max_age_hours or not published_iso:
        return False
    from datetime import datetime, timezone
    try:
        t = datetime.fromisoformat(published_iso)
    except ValueError:
        return False
    if t.tzinfo is None:
        return False
    bay_gio = bay_gio or datetime.now(timezone.utc)
    return (bay_gio - t).total_seconds() > max_age_hours * 3600

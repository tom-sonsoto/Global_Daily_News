# -*- coding: utf-8 -*-
"""
archive.py — KHO LƯU TRỮ BẢN TIN (2 phiên mỗi ngày: SÁNG và CHIỀU)
==================================================================
Mỗi lần chạy (khoảng 7h30 và 16h30), module này:

  1. Chuyển 5 bảng dữ liệu thành tin có cấu trúc.
  2. GỘP vào file của ngày hôm đó:  docs/data/YYYY-MM-DD.json
       - Tin đã có (cùng link, cùng mục) được GIỮ NGUYÊN, không bị ghi đè.
       - Tin mới được thêm vào và gắn nhãn phiên đã phát hiện ra nó ("sang" / "chieu").
       - Tin đã có ở bản sáng nhưng biến mất khỏi nguồn lúc chiều vẫn được giữ lại.
  3. Cập nhật danh mục:  docs/data/index.json
  4. Chép PDF của lần chạy này sang docs/pdf/YYYY-MM-DD-sang.pdf (hoặc ...-chieu.pdf).
     Mỗi ngày có tối đa 2 PDF (sáng, chiều) và TẤT CẢ đều được commit để xem lại về sau.
     Chạy lại cùng một phiên trong ngày sẽ ghi đè PDF của phiên đó.

Quy ước phiên (giờ Việt Nam): trước 12:00 = SÁNG, từ 12:00 = CHIỀU.
Có thể ép phiên bằng biến môi trường PHIEN=sang | chieu (dùng khi chạy thử).

Cách dùng thủ công (ít khi cần):
    python archive.py --rebuild-index     # quét lại docs/data/ và dựng lại index.json
"""

import os
import re
import sys
import json
import shutil
from datetime import datetime, timedelta, timezone

import pandas as pd

GOC = os.path.dirname(os.path.abspath(__file__))
DOCS_DIR = os.path.join(GOC, "docs")
DATA_DIR = os.path.join(DOCS_DIR, "data")
PDF_DIR = os.path.join(DOCS_DIR, "pdf")


# Hậu tố tên file theo ngôn ngữ. Tiếng Việt KHÔNG có hậu tố để giữ nguyên đường dẫn
# cũ (docs/pdf/YYYY-MM-DD-sang.pdf) — mọi link PDF đã phát hành vẫn còn dùng được.
HAU_TO_NGON_NGU = {"vi": "", "en": "-en", "bilingual": "-bi"}
NGON_NGU_PDF = ("vi", "en", "bilingual")


def _file_pdf(ngay, ed, lang="vi"):
    """Đường dẫn PDF của một ngày + phiên + ngôn ngữ (mặc định: bản tiếng Việt kiểu cũ)."""
    if lang not in HAU_TO_NGON_NGU:
        raise ValueError(f"Ngôn ngữ PDF không hỗ trợ: {lang!r}")
    return os.path.join(PDF_DIR, f"{ngay}-{ed}{HAU_TO_NGON_NGU[lang]}.pdf")


def duong_dan_tuong_doi_pdf(ngay, ed, lang="vi"):
    """Đường dẫn tương đối dùng trong index.json / trang web."""
    return f"pdf/{ngay}-{ed}{HAU_TO_NGON_NGU[lang]}.pdf"

# (id, nhóm, tên hiển thị) — thứ tự này cũng là thứ tự hiển thị trên web
CAC_MUC = [
    ("trong-nuoc", "Trong nước", "Điểm tin vĩ mô & doanh nghiệp"),
    ("cafef", "Trong nước", "Timeline CafeF: nhịp đập thị trường"),
    ("cafebiz", "Trong nước", "Timeline CafeBiz: tin tài chính đã lọc"),
    ("uae-news", "Quốc tế", "Tin nổi bật UAE"),
    ("quoc-te", "Quốc tế", "Điểm tin vĩ mô toàn cầu"),
    ("mediastack", "Quốc tế", "Dữ liệu tài chính toàn cầu (Mediastack)"),
]

MOC_CHIEU = 12   # từ 12:00 (giờ VN) trở đi là phiên chiều
TEN_PHIEN = {"sang": "Buổi sáng", "chieu": "Buổi chiều"}
THU_TU_PHIEN = ["sang", "chieu"]

RE_NGAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# ----------------------------------------------------------------------
# Phiên sáng / chiều
# ----------------------------------------------------------------------
def phien_hien_tai(bay_gio=None):
    """Trả về 'sang' hoặc 'chieu' theo giờ Việt Nam (hoặc theo biến môi trường PHIEN nếu có)."""
    ep = os.environ.get("PHIEN", "").strip().lower()
    if ep in TEN_PHIEN:
        return ep
    if bay_gio is None:
        bay_gio = pd.Timestamp.now("Asia/Ho_Chi_Minh")
    return "sang" if bay_gio.hour < MOC_CHIEU else "chieu"


def phien_tu_gio(chuoi):
    """'16:35 ngày 14/10/2026' -> 'chieu'. Dùng cho các file cũ chưa có nhãn phiên."""
    m = re.match(r"\s*(\d{1,2}):\d{2}", chuoi or "")
    if not m:
        return "sang"
    return "chieu" if int(m.group(1)) >= MOC_CHIEU else "sang"


# ----------------------------------------------------------------------
# Làm sạch dữ liệu đầu vào
# ----------------------------------------------------------------------
def _s(giatri):
    """Chuyển bất kỳ giá trị nào (kể cả NaN/None) thành chuỗi sạch."""
    if giatri is None:
        return ""
    try:
        if pd.isna(giatri):
            return ""
    except (TypeError, ValueError):
        pass
    return str(giatri).strip()


def _dau_tien(row, cac_cot):
    """Lấy giá trị đầu tiên không rỗng trong danh sách tên cột (mỗi nguồn đặt tên cột khác nhau)."""
    for cot in cac_cot:
        v = _s(row.get(cot))
        if v:
            return v
    return ""


# Mô tả của nguồn tin đôi khi đã bị cắt giữa câu.  Không đưa đoạn cụt đó
# thẳng vào summary_en của trang/PDF: trả về rỗng để luồng dịch/tóm tắt hiện có
# tạo lại một câu ngắn, thay vì hiển thị 'The…' hoặc một câu không có dấu kết.
TOI_DA_TOM_TAT_EN = 240
_RE_TOM_TAT_EN_CAT = re.compile(r"(?:\.{3}|…)")
_RE_TOM_TAT_EN_DONG = re.compile(r"[.!?][\"'”’)\]]*$")
_RE_TU_CUT_EN = re.compile(
    r"\b(?:the|a|an|of|and|or|to|in|on|for|with|by|from|at|as)$", re.IGNORECASE
)
_NGUON_UAE = {"wam", "gulf news", "khaleej times", "emirates247", "google news rss (uae)"}


def chuan_hoa_tom_tat_en(giatri):
    """Trả về tóm tắt EN ngắn và đủ dấu, hoặc ``''`` nếu phải tạo lại.

    Chỉ chấp nhận câu hoàn chỉnh, không chứa dấu ba chấm và không vượt
    ``TOI_DA_TOM_TAT_EN`` ký tự.  Một câu thiếu dấu kết được bổ sung dấu ``.``;
    một đoạn đã bị nguồn cắt hoặc quá dài bị loại để tránh vá bằng cụm cụt.
    """
    s = " ".join(str(giatri or "").split())
    if not s or len(s) > TOI_DA_TOM_TAT_EN or _RE_TOM_TAT_EN_CAT.search(s):
        return ""
    if not _RE_TOM_TAT_EN_DONG.search(s):
        s = s.rstrip(" ,;:-").rstrip()
        if not s or _RE_TU_CUT_EN.search(s):
            return ""
        s += "."
    return s if len(s) <= TOI_DA_TOM_TAT_EN else ""


def la_tin_uae(it):
    """Nhận diện tin UAE để chỉ áp dụng quy tắc chuyên biệt cho thị trường này."""
    thi_truong = str(it.get("market") or it.get("country") or "").strip().lower()
    nguon = str(it.get("source") or "").strip().lower()
    return thi_truong == "uae" or nguon in _NGUON_UAE


def chuan_hoa_tin_uae_khi_ghi(it):
    """Chuẩn hóa `summary_en` và đánh dấu nguồn của bản tóm tắt UAE.

    Mô tả `summary_en` lấy từ báo gốc chỉ là dữ liệu đầu vào, không phải bản tóm tắt
    EN do Gemini viết.  Giữ `summary_en_ai=False` để PDF/giao diện không in nó trước
    khi luồng dịch tạo bản EN mới.  Nếu người gọi đã cung cấp bản AI hợp lệ thì giữ
    dấu xác nhận đó thay vì đánh dấu nhầm thành mô tả của báo.
    """
    if la_tin_uae(it) and "summary_en" in it:
        da_tao_ai = it.get("summary_en_ai") is True
        tom_tat = chuan_hoa_tom_tat_en(it.get("summary_en"))
        it["summary_en"] = tom_tat
        it["summary_en_ai"] = bool(da_tao_ai and tom_tat)
        it["summary_en_source"] = "gemini" if it["summary_en_ai"] else "publisher"
    return it


# Cột tuỳ chọn của bảng nguồn UAE -> trường bổ sung của tin (không đụng tới các trường cũ)
_COT_PHU = [
    ("Tiêu đề EN", "title_en"), ("Tóm tắt EN", "summary_en"),
    ("Tóm tắt EN AI", "summary_en_ai"), ("Nguồn tóm tắt EN", "summary_en_source"),
    ("Story ID", "story_id"), ("Tác giả", "author"),
    ("Giờ đăng ISO", "published_at"), ("Liên quan", "related_json"), ("Thị trường", "market"),
    ("Quyền nội dung", "content_rights"), ("Link suy ra", "link_suy_ra"), ("Loại nguồn", "source_type"),
    ("Cơ sở giờ", "time_basis"), ("Nguồn báo", "source"),
    ("Độ chính xác giờ", "time_precision"), ("Ngày đăng", "published_date"),
    ("Giờ cập nhật ISO", "updated_at"), ("Thời điểm bù", "backfilled_at"),
]


def _chuan_hoa(df, cot_tieu_de, cot_tom_tat, tach_nguon=False, nguon_mac_dinh=""):
    """Đưa 1 bảng (DataFrame) về danh sách tin có cấu trúc thống nhất."""
    if df is None or len(df) == 0:
        return []
    ket_qua = []
    for _, row in df.iterrows():
        tieu_de = _dau_tien(row, cot_tieu_de)
        if not tieu_de:
            continue
        nguon = nguon_mac_dinh
        # Tin RSS của Google News có dạng "Tiêu đề - Tên báo": tách tên báo ra riêng
        if tach_nguon and " - " in tieu_de:
            phan_dau, phan_cuoi = tieu_de.rsplit(" - ", 1)
            tieu_de, nguon = phan_dau.strip(), phan_cuoi.strip()
        tom_tat = _dau_tien(row, cot_tom_tat)
        tin = {
            "time": _s(row.get("Thời gian")),
            "category": _s(row.get("Chuyên mục")),
            "title": tieu_de,
            "source": nguon,
            "summary": tom_tat,
            "link": _s(row.get("Link")),
        }
        for cot, truong in _COT_PHU:          # cột tuỳ chọn (chỉ nguồn UAE có); bảng cũ không có thì bỏ qua
            v = _s(row.get(cot))
            if not v:
                continue
            if truong == "summary_en_ai":
                tin[truong] = v.strip().lower() in {"1", "true", "yes", "on"}
            elif truong == "related_json":
                try:
                    lq = json.loads(v)
                except ValueError:
                    continue
                if isinstance(lq.get("articles"), list) and lq["articles"]:
                    tin["related_articles"] = lq["articles"]
                if isinstance(lq.get("ids"), list) and lq["ids"]:
                    tin["related_ids"] = lq["ids"]
            elif truong == "link_suy_ra":
                tin[truong] = 1
            else:
                tin[truong] = v
        if _tom_tat_loi_api(tom_tat):
            # Không đưa chuỗi báo lỗi lên trang web: để trống và đánh dấu "tt_loi" để lần chạy sau tự tóm tắt lại
            tin["summary"] = ""
            tin["tt_loi"] = 1
        ket_qua.append(tin)
    return ket_qua


# ----------------------------------------------------------------------
# Gộp tin giữa các lần chạy trong ngày
# ----------------------------------------------------------------------
def _tom_tat_yeu(s):
    """Tóm tắt rỗng hoặc là câu báo lỗi / 'không đủ dữ liệu' của lần gọi Gemini."""
    s = (s or "").strip().lower()
    if not s or s.startswith("lỗi") or "không thể dịch" in s:
        return True
    return len(s) < 90 and "không đủ" in s


def _tom_tat_loi_api(s):
    """Chuỗi báo lỗi do code ghi vào khi lần gọi Gemini thất bại (khác với 'không đủ dữ liệu' do Gemini trả lời)."""
    s = (s or "").strip().lower()
    return s.startswith("lỗi") or "không thể dịch" in s


def gop_tin_trung(items):
    """Gộp tin TRÙNG NỘI DUNG trong cùng một mục (thường là cùng tin xuất hiện ở cả hai phiên).

    Giữ tin cũ hơn (đứng trước), bổ sung chỗ trống từ bản sao rồi bỏ bản sao. Không bao giờ gộp
    hai tin có tóm tắt dài mà lệch nhau (xem tools/don_kho._la_ban_sao). Lỗi import không được
    làm hỏng pipeline: khi đó trả về nguyên danh sách.
    """
    if len(items) < 2:
        return items
    try:
        from tools.don_kho import gop_theo_nhom
    except Exception:
        return items
    return gop_theo_nhom(items)[0]


def _khoa_tin(it):
    """Khóa nhận diện 1 tin: ưu tiên link, nếu không có thì dùng tiêu đề."""
    link = (it.get("link") or "").strip()
    if link and link != "#":
        return ("l", link)
    return ("t", " ".join((it.get("title") or "").lower().split()))


# Tiêu đề "rác" do nguồn trả về nguyên mẫu chưa điền, ví dụ Yahoo Finance: "META_TITLE_QUOTE".
# Đặc điểm: MỘT từ duy nhất, toàn chữ HOA/số, nối bằng gạch dưới, không có khoảng trắng. Tiêu đề báo thật
# không bao giờ có dạng này (ngay cả mã như "VN30" cũng không có gạch dưới).
_RE_TIEU_DE_RAC = re.compile(r"^[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+$")


def la_tin_rac(it):
    """Tin có tiêu đề là mẫu giữ chỗ của nguồn (vd. META_TITLE_QUOTE) -> không có nội dung thật, không được đăng."""
    tieu_de = (it.get("title") or "").strip()
    return bool(_RE_TIEU_DE_RAC.match(tieu_de))


def chuan_hoa_ngay_cu(goi):
    """File ngày do phiên bản cũ tạo (chưa có nhãn phiên): suy ra phiên từ giờ tổng hợp.
    Trả về chính đối tượng đã được bổ sung 'editions' và 'ed' cho từng tin."""
    if not goi:
        return goi
    if not goi.get("editions"):
        ed = phien_tu_gio(goi.get("generated_at", ""))
        goi["editions"] = {ed: {"generated_at": goi.get("generated_at", "")}}
    mac_dinh = next(iter(goi["editions"]))
    for muc in goi.get("sections", []):
        for it in muc.get("items", []):
            if it.get("ed") not in TEN_PHIEN:
                it["ed"] = mac_dinh
    return goi


def _chuan_hoa_backfilled_at(giatri):
    """Chỉ chấp nhận thời điểm chạy có múi giờ; không nhận chuỗi giờ bịa."""
    if not giatri:
        return ""
    try:
        dt = datetime.fromisoformat(str(giatri).strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            raise ValueError("backfilled_at phải có múi giờ")
        return dt.astimezone(timezone.utc).isoformat(timespec="seconds")
    except (TypeError, ValueError) as e:
        raise ValueError(f"backfilled_at không hợp lệ: {giatri!r}") from e


def gop_ban_tin(cu, moi_theo_muc, ed, gio_hien_thi, ngay, cap_nhat_gio=True, backfilled_at=""):
    """Gộp tin mới của phiên `ed` vào dữ liệu đã có của ngày (cu có thể là None).

    Không bao giờ làm mất tin đã lưu.  Với bù lịch sử (`cap_nhat_gio=False`),
    `generated_at` của các phiên/file đã tồn tại được giữ nguyên; thời điểm
    chạy thật được ghi riêng vào `backfilled_at` (UTC ISO 8601).
    """
    backfilled_at = _chuan_hoa_backfilled_at(backfilled_at)
    cu = chuan_hoa_ngay_cu(cu) or {}
    cu_theo_muc = {m["id"]: m.get("items", []) for m in cu.get("sections", [])}

    cac_muc = []
    for id_muc, nhom, ten in CAC_MUC:
        da_co = [it for it in cu_theo_muc.get(id_muc, []) if not la_tin_rac(it)]   # tự dọn tin rác đã lỡ lưu
        chi_muc = {_khoa_tin(it): it for it in da_co}
        them = []
        for it in moi_theo_muc.get(id_muc, []):
            # Chỉ làm sạch bản tóm tắt EN của tin UAE mới; mô tả gốc vẫn được
            # giữ trong quá trình AI tóm tắt trước khi gọi hàm này.
            it = chuan_hoa_tin_uae_khi_ghi(dict(it))
            if la_tin_rac(it):
                print(f"  ⚠️ Bỏ tin rác (tiêu đề là mẫu giữ chỗ): {it.get('title')!r} — {it.get('source', '?')}")
                continue
            k = _khoa_tin(it)
            ex = chi_muc.get(k)
            if ex is not None:
                # Tin đã có: giữ nguyên nhãn phiên đầu tiên; chỉ bổ sung chỗ còn thiếu
                if _tom_tat_yeu(ex.get("summary")) and not _tom_tat_yeu(it.get("summary")):
                    ex["summary"] = it["summary"]
                    ex.pop("summary_en", None)      # bản dịch tiếng Anh cũ không còn khớp -> sẽ được dịch lại
                    ex.pop("summary_en_ai", None)
                    ex.pop("summary_en_source", None)
                    ex.pop("tt_loi", None)
                    ex.pop("tt_lan", None)
                # Chỉ bổ sung metadata còn thiếu; không ghi đè giờ/tiêu đề/
                # nhãn phiên của bản ghi đã lưu.  Đặc biệt không coi lastmod
                # mới là published_at của bài cũ.
                for f in (
                    "time", "category", "source", "link", "published_at",
                    "published_date", "time_precision", "time_basis", "updated_at",
                    "story_id", "author",
                ):
                    if not ex.get(f) and it.get(f):
                        ex[f] = it[f]
            else:
                moi = dict(it)
                moi["ed"] = ed
                if backfilled_at and not moi.get("backfilled_at"):
                    moi["backfilled_at"] = backfilled_at
                try:
                    from schema_migration import them_truong as _them_truong
                    _them_truong(moi, nhom)       # thêm market, published_at, id... (không đổi trường cũ)
                except Exception as e:  # noqa: BLE001 - migration lỗi không được làm mất tin
                    print(f"  ⚠️ Không thêm được trường chuẩn hoá: {e}")
                them.append(moi)
                chi_muc[k] = moi
        items = gop_tin_trung(them + da_co)   # tin mới nhất xếp trước, đã gộp bản trùng trong mục
        if items:
            cac_muc.append({"id": id_muc, "group": nhom, "title": ten, "items": items})

    editions = {k: dict(v) for k, v in (cu.get("editions", {}) or {}).items()}
    if cap_nhat_gio:
        editions[ed] = dict(editions.get(ed, {}))
        editions[ed]["generated_at"] = gio_hien_thi
        # Chạy lại phiên sáng trên một ngày đã có chiều không được lùi mốc
        # hiển thị chung về sáng; phiên chiều gần nhất vẫn là bản mới nhất.
        if ed == "chieu" or "chieu" not in editions:
            generated_at = gio_hien_thi
        else:
            generated_at = editions["chieu"].get("generated_at") or cu.get("generated_at") or gio_hien_thi
    else:
        # Không đổi generated_at của phiên/file cũ.  Một phiên mới (ngày chưa
        # có kho) vẫn cần một giá trị hiển thị, nhưng backfilled_at bên dưới
        # là dấu vết thời gian chạy thật, không phải giờ giả của ngày lịch sử.
        editions[ed] = dict(editions.get(ed, {}))
        editions[ed].setdefault("generated_at", gio_hien_thi)
        generated_at = cu.get("generated_at") or gio_hien_thi
    if backfilled_at:
        editions[ed]["backfilled_at"] = backfilled_at
    ket_qua = {
        "date": ngay, "generated_at": generated_at, "editions": editions,
        # Không đánh dấu một file legacy là VN khi backfill đã bỏ qua migration.
        "tz_mediastack": cu.get("tz_mediastack") or ("vn" if not cu else ""),
        "sections": cac_muc,
    }
    if backfilled_at:
        ket_qua["backfilled_at"] = backfilled_at
    return ket_qua


def _migrar_pdf_cu(ngay, goi):
    """PDF kiểu cũ (docs/pdf/YYYY-MM-DD.pdf, mỗi ngày 1 file) -> kiểu mới theo phiên.
    Chỉ áp dụng cho ngày do phiên bản cũ tạo (file ngày chưa có 'editions'). Đổi tên = giữ nguyên nội dung,
    git nhận ra là đổi tên nên không tốn thêm dung lượng."""
    if not goi or goi.get("editions"):
        return
    cu = os.path.join(PDF_DIR, f"{ngay}.pdf")
    if not os.path.exists(cu):
        return
    ed0 = phien_tu_gio(goi.get("generated_at", ""))
    moi = _file_pdf(ngay, ed0)
    if os.path.exists(moi):
        return
    os.replace(cu, moi)
    print(f"  -> Đổi tên PDF cũ {os.path.basename(cu)} -> {os.path.basename(moi)}")


# ----------------------------------------------------------------------
# Đọc / ghi file
# ----------------------------------------------------------------------
def _doc_json(duong_dan, mac_dinh):
    if not os.path.exists(duong_dan):
        return mac_dinh
    try:
        with open(duong_dan, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"  ⚠️ Không đọc được {duong_dan}: {e}")
        return mac_dinh


def _ghi_json(duong_dan, du_lieu):
    os.makedirs(os.path.dirname(duong_dan), exist_ok=True)
    tam = duong_dan + ".tmp"
    with open(tam, "w", encoding="utf-8") as f:
        json.dump(du_lieu, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tam, duong_dan)  # ghi nguyên tử: không bao giờ để lại file dở dang


# ----------------------------------------------------------------------
# Giờ của tin Mediastack: UTC -> giờ Việt Nam (GMT+7)
# ----------------------------------------------------------------------
RE_GIO_TIN = re.compile(r"^(\d{2})/(\d{2})/(\d{4}) (\d{2}):(\d{2})$")


def _utc_sang_vn(chuoi, so_gio=7):
    """'27/10/2026 23:30' (UTC) -> '28/10/2026 06:30' (giờ VN). Chuỗi không đúng dạng thì giữ nguyên."""
    m = RE_GIO_TIN.match((chuoi or "").strip())
    if not m:
        return chuoi
    d, mo, y, h, mi = (int(x) for x in m.groups())
    try:
        return (datetime(y, mo, d, h, mi) + timedelta(hours=so_gio)).strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return chuoi


def _doi_gio_mediastack(goi):
    """Đổi giờ UTC -> giờ VN cho các tin trong mục Mediastack của 1 ngày. Trả về số tin đã đổi."""
    n = 0
    for muc in (goi or {}).get("sections", []):
        if muc.get("id") != "mediastack":
            continue
        for it in muc.get("items", []):
            moi = _utc_sang_vn(it.get("time"))
            if moi != it.get("time"):
                it["time"] = moi
                n += 1
    return n


def sua_gio_mediastack_cu(thu_muc=None):
    """CHUYỂN MỘT LẦN các file ngày cũ: giờ tin Mediastack từng lưu theo UTC -> giờ Việt Nam.
    Mỗi file được đánh dấu "tz_mediastack": "vn" sau khi chuyển nên chạy lại bao nhiêu lần cũng KHÔNG cộng thêm lần hai."""
    thu_muc = thu_muc or DATA_DIR
    thong_ke = {"ngay_da_chuyen": 0, "tin_da_chuyen": 0}
    if not os.path.isdir(thu_muc):
        return thong_ke
    for ten in sorted(os.listdir(thu_muc)):
        ngay = ten[:-5]
        if not ten.endswith(".json") or not RE_NGAY.match(ngay):
            continue
        duong_dan = os.path.join(thu_muc, ten)
        goi = _doc_json(duong_dan, None)
        if not goi or goi.get("tz_mediastack") == "vn":
            continue
        thong_ke["tin_da_chuyen"] += _doi_gio_mediastack(goi)
        goi["tz_mediastack"] = "vn"
        _ghi_json(duong_dan, goi)
        thong_ke["ngay_da_chuyen"] += 1
    if thong_ke["ngay_da_chuyen"]:
        print(f"  -> Đổi giờ Mediastack UTC -> giờ VN: {thong_ke['tin_da_chuyen']} tin trong {thong_ke['ngay_da_chuyen']} ngày.")
    return thong_ke


def xay_lai_index(migrar_pdf=True):
    """Quét docs/data/ và docs/pdf/ rồi dựng lại index.json.

    `migrar_pdf=False` dùng cho backfill: chỉ đọc/đếm, không đổi tên PDF cũ.
    """
    os.makedirs(DATA_DIR, exist_ok=True)
    duong_dan_index = os.path.join(DATA_DIR, "index.json")

    cac_ngay = []
    for ten in sorted(os.listdir(DATA_DIR)):
        ngay = ten[:-5]
        if not ten.endswith(".json") or not RE_NGAY.match(ngay):
            continue
        goi = _doc_json(os.path.join(DATA_DIR, ten), None)
        if not goi:
            continue
        if migrar_pdf:
            _migrar_pdf_cu(ngay, goi)
        so_tin = sum(len(m.get("items", [])) for m in goi.get("sections", []))
        # Số tin theo từng phiên: trang web dùng để chỉ bật nút Sáng/Chiều khi phiên đó có tin thật
        ed_counts = {e: 0 for e in THU_TU_PHIEN}
        for m in goi.get("sections", []):
            for it in m.get("items", []):
                if it.get("ed") in ed_counts:
                    ed_counts[it["ed"]] += 1
        eds = list((goi.get("editions") or {}).keys()) or [phien_tu_gio(goi.get("generated_at", ""))]
        pdfs = {e: f"pdf/{ngay}-{e}.pdf" for e in THU_TU_PHIEN if os.path.exists(_file_pdf(ngay, e))}
        # Báo cáo theo ngôn ngữ: {"sang": {"vi": "pdf/...", "en": "pdf/...", "bilingual": "pdf/..."}}
        reports = {}
        for e in THU_TU_PHIEN:
            co = {lg: duong_dan_tuong_doi_pdf(ngay, e, lg) for lg in NGON_NGU_PDF
                  if os.path.exists(_file_pdf(ngay, e, lg))}
            if co:
                reports[e] = co
        cac_ngay.append(
            {
                "date": ngay,
                "count": so_tin,
                "editions": [e for e in THU_TU_PHIEN if e in eds],
                "generated": goi.get("generated_at", ""),
                "backfilled_at": goi.get("backfilled_at", ""),
                "ed_counts": ed_counts,
                "pdfs": pdfs,          # bản tiếng Việt (giữ nguyên khóa cũ cho trang web cũ)
                "reports": reports,    # đủ 3 ngôn ngữ
            }
        )
    cac_ngay.sort(key=lambda d: d["date"], reverse=True)
    _ghi_json(duong_dan_index, {"days": cac_ngay})
    print(f"  -> index.json: {len(cac_ngay)} ngày.")
    return cac_ngay


def luu_pdf(duong_dan_nguon, ngay, ed, lang="vi", migrar_pdf=True):
    """Chép một file PDF vừa tạo vào docs/pdf/ theo đúng quy ước tên.

    Trả về đường dẫn tuyệt đối trong docs/pdf, hoặc None nếu file nguồn không tồn tại
    (file PDF lỗi không được phép làm hỏng kho lưu trữ).
    """
    if not duong_dan_nguon or not os.path.exists(duong_dan_nguon):
        print(f"  ⚠️ Không có file PDF ({lang}) để lưu -> bỏ qua.")
        return None
    os.makedirs(PDF_DIR, exist_ok=True)
    dich = _file_pdf(ngay, ed, lang)
    shutil.copyfile(duong_dan_nguon, dich)
    print(f"  -> PDF {lang}: {dich}")
    xay_lai_index(migrar_pdf=migrar_pdf)  # để trang web thấy ngay báo cáo mới của ngôn ngữ này
    return dich


def luu_ban_tin(
    df_trong_nuoc,
    df_cafef,
    df_cafebiz,
    df_quoc_te,
    df_mediastack,
    duong_dan_pdf=None,
    gio_hien_thi="",
    ngay=None,
    phien=None,
    gio_mediastack_la_vn=False,
    pdf_theo_ngon_ngu=None,
    df_uae=None,
    cap_nhat_gio=True,
    backfilled_at="",
    chay_migration=None,
):
    """Gộp bản tin của lần chạy này vào file của ngày. Trả về đường dẫn file JSON
    khi kho có dữ liệu, kể cả backfill idempotent không thêm tin mới; trả về None
    nếu lần chạy này không tạo/không có kho dữ liệu hợp lệ để dùng tiếp.
    gio_mediastack_la_vn: True nếu bảng Mediastack truyền vào đã ở giờ Việt Nam (main.py mới).
    Mặc định False = coi như giờ UTC (main.py cũ) và tự đổi, nên hai file cập nhật lệch nhau cũng không làm sai giờ.
    `cap_nhat_gio=False` dùng cho bù lịch sử: giữ generated_at cũ và ghi backfilled_at riêng.
    `chay_migration=False` dành cho chạy bù target đã chốt: không migration toàn kho ngoài phạm vi yêu cầu."""
    if chay_migration is None:
        chay_migration = cap_nhat_gio
    if ngay is None:
        ngay = pd.Timestamp.now("Asia/Ho_Chi_Minh").strftime("%Y-%m-%d")
    if not RE_NGAY.match(ngay):
        raise ValueError(f"Ngày không hợp lệ: {ngay!r} (cần dạng YYYY-MM-DD)")
    ed = phien if phien in TEN_PHIEN else phien_hien_tai()

    print(f"\n[Kho lưu trữ] Đang gộp bản tin {TEN_PHIEN[ed].lower()} ngày {ngay}...")

    moi_theo_muc = {
        "trong-nuoc": _chuan_hoa(df_trong_nuoc, ["Tiêu đề gốc", "Tiêu đề"],
                                 ["Tóm tắt AI (Đã xác minh)", "Tóm tắt AI"], tach_nguon=True),
        "cafef": _chuan_hoa(df_cafef, ["Tiêu đề", "Tiêu đề Bài báo"],
                            ["Tóm tắt AI"], nguon_mac_dinh="CafeF"),
        "cafebiz": _chuan_hoa(df_cafebiz, ["Tiêu đề", "Tiêu đề bài báo"],
                              ["Tóm tắt AI"], nguon_mac_dinh="CafeBiz"),
        "quoc-te": _chuan_hoa(df_quoc_te, ["Tiêu đề gốc", "Tiêu đề"],
                              ["Tóm tắt AI (Đã xác minh)", "Tóm tắt AI"], tach_nguon=True),
        "mediastack": _chuan_hoa(df_mediastack, ["Tiêu đề bài báo", "Tiêu đề Gốc"],
                                 ["Tóm tắt AI"], nguon_mac_dinh="Mediastack"),
        # Nguồn UAE (Gulf News, Khaleej Times): tham số df_uae mới, mặc định None để mọi lời gọi cũ không đổi
        "uae-news": _chuan_hoa(df_uae, ["Tiêu đề"], ["Tóm tắt AI"], nguon_mac_dinh="UAE"),
    }
    if sum(len(v) for v in moi_theo_muc.values()) == 0:
        print("  ⚠️ Lần chạy này không có tin nào -> KHÔNG thay đổi kho lưu trữ.")
        return None

    # Bộ lọc tín hiệu cho nhà đầu tư (config/editorial_filter.yaml). Mặc định chế độ "shadow": chỉ gắn nhãn,
    # không loại tin nào. Lỗi ở đây không bao giờ làm hỏng bản tin (module tự bắt lỗi).
    try:
        from signal_filter import ap_dung as _loc_tin_hieu
        moi_theo_muc, tk_loc = _loc_tin_hieu(moi_theo_muc, ngay)
        if tk_loc.get("tong"):
            print(f"  -> Bộ lọc tín hiệu: giữ {tk_loc['keep']}, chưa chắc {tk_loc['review']}, "
                  f"đề xuất loại {tk_loc['drop']} (đã loại thật: {tk_loc['da_loai']}).")
    except Exception as e:  # noqa: BLE001
        print(f"  ⚠️ Bỏ qua bộ lọc tín hiệu do lỗi: {e}")

    # Run thường giữ migration cũ; chạy bù target đã chốt tắt migration toàn
    # kho/đổi tên PDF cũ để không thay đổi dữ liệu ngoài phạm vi yêu cầu.
    if chay_migration:
        sua_gio_mediastack_cu()             # chuyển một lần các ngày cũ (giờ UTC -> giờ VN)
    if not gio_mediastack_la_vn:            # bảng Mediastack lần này còn ở giờ UTC
        for it in moi_theo_muc["mediastack"]:
            it["time"] = _utc_sang_vn(it["time"])

    duong_dan_json = os.path.join(DATA_DIR, f"{ngay}.json")
    cu = _doc_json(duong_dan_json, None)
    if chay_migration:
        _migrar_pdf_cu(ngay, cu)      # chỉ migration bình thường, không trong backfill
    truoc = sum(len(m.get("items", [])) for m in (cu or {}).get("sections", []))

    goi = gop_ban_tin(
        cu, moi_theo_muc, ed, gio_hien_thi, ngay,
        cap_nhat_gio=cap_nhat_gio, backfilled_at=backfilled_at,
    )
    sau = sum(len(m["items"]) for m in goi["sections"])
    if not cap_nhat_gio and sau == truoc and truoc:
        # Không ghi lại generated_at/backfilled_at hoặc migration khi không có
        # tin mới nào được thêm.  Đây là một backfill idempotent.  Vẫn trả về
        # đường dẫn kho hiện có để caller có thể dựng lại PDF mà không báo lỗi
        # hay ghi đè dữ liệu; None chỉ dành cho trường hợp không có kho hợp lệ.
        print("  -> Không có tin mới; giữ nguyên file kho và dùng lại kho hiện có.")
        return duong_dan_json
    _ghi_json(duong_dan_json, goi)
    print(f"  -> {duong_dan_json}: {truoc} tin cũ + {sau - truoc} tin mới = {sau} tin.")

    # PDF của lần chạy này: giữ lại vĩnh viễn, mỗi phiên + mỗi ngôn ngữ một file
    if pdf_theo_ngon_ngu:
        for lang, duong_dan in pdf_theo_ngon_ngu.items():
            luu_pdf(duong_dan, ngay, ed, lang, migrar_pdf=chay_migration)
    elif duong_dan_pdf and os.path.exists(duong_dan_pdf):
        luu_pdf(duong_dan_pdf, ngay, ed, "vi", migrar_pdf=chay_migration)

    xay_lai_index(migrar_pdf=chay_migration)
    return duong_dan_json


if __name__ == "__main__":
    if "--fix-mediastack" in sys.argv:
        sua_gio_mediastack_cu()
    elif "--rebuild-index" in sys.argv:
        xay_lai_index()
    else:
        print(__doc__)

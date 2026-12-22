# -*- coding: utf-8 -*-
"""
Dọn kho bản tin — công cụ bảo trì (P1).

Hai việc, chạy được cả trên máy cá nhân và trong CI:

  1. `don-pdf`  — giữ PDF của N ngày gần nhất trong docs/pdf, các file cũ hơn được niêm yết
                  vào docs/data/_pdf_luu_tru.json (để lần chạy sau không "quên" là file đã từng có)
                  rồi xoá khỏi Git. Nhờ vậy mỗi lần deploy không còn phải upload ~94 MB.
                  An toàn: chỉ xoá file PDF đã cũ hơn ngưỡng, không đụng tới docs/data.

  2. `khử trùng` — tìm các tin TRÙNG NỘI DUNG trong cùng một mục của một ngày
                  (cùng tiêu đề đã bỏ dấu, hoặc cùng link sau khi chuẩn hoá) và gộp lại:
                  giữ tin của phiên SỚM HƠN, bổ sung chỗ trống (giờ, chuyên mục, bản dịch),
                  rồi xoá bản sao. Không bao giờ làm mất tin: nếu hai tin cùng tiêu đề mà
                  tóm tắt khác nhau rõ rệt thì giữ cả hai và chỉ ghi cảnh báo.

    python -m tools.don_kho --xem-truoc            # chỉ in ra sẽ làm gì
    python -m tools.don_kho --don-pdf --giu-ngay 60
    python -m tools.don_kho --khu-trung-tin
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
import unicodedata
from urllib.parse import urlsplit

NGAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SO_NGAY_GIU_MAC_DINH = 60

DATA_DIR = "docs/data"
PDF_DIR = "docs/pdf"
FILE_LUU_TRU = os.path.join(DATA_DIR, "_pdf_luu_tru.json")


# --------------------------------------------------------------------------- #
# Tiện ích
# --------------------------------------------------------------------------- #
def _doc_json(duong_dan):
    with open(duong_dan, encoding="utf-8") as f:
        return json.load(f)


def _ghi_json(duong_dan, du_lieu):
    os.makedirs(os.path.dirname(duong_dan) or ".", exist_ok=True)
    with open(duong_dan, "w", encoding="utf-8") as f:
        json.dump(du_lieu, f, ensure_ascii=False, indent=1)
        f.write("\n")


def _khong_dau(s):
    """Bỏ dấu tiếng Việt + hạ chữ thường + gom khoảng trắng, để so trùng tiêu đề."""
    s = " ".join((s or "").lower().split())
    s = unicodedata.normalize("NFD", s)
    s = s.replace("đ", "d")
    return s.encode("ascii", "ignore").decode().strip()


RE_BO_DUOI = re.compile(r"\s*[-|–]\s*[^-|–]{2,40}$")


def khoa_tieu_de(tieu_de):
    """Tiêu đề -> khóa so trùng. Bỏ đuôi kiểu ' - VnExpress' mà Google News hay thêm vào."""
    t = _khong_dau(tieu_de)
    t = RE_BO_DUOI.sub("", t)
    return " ".join(t.split())


def link_chuan(link):
    """Chuẩn hoá link: bỏ giao thức, www, query (?oc=5, utm...) và dấu / cuối."""
    if not link:
        return ""
    u = urlsplit(link.strip())
    host = u.netloc.lower()
    for x in ("www.", "amp."):
        if host.startswith(x):
            host = host[len(x):]
    return host + u.path.rstrip("/")


def _ngay_tu_file(p):
    return os.path.basename(p)[:-5]


# --------------------------------------------------------------------------- #
# 1. Dọn PDF
# --------------------------------------------------------------------------- #
def danh_sach_ngay(thu_muc=DATA_DIR):
    return sorted(os.path.basename(p)[:-5] for p in glob.glob(os.path.join(thu_muc, "20*.json"))
                  if NGAY_RE.match(os.path.basename(p)[:-5]))


def don_pdf(giu_ngay=SO_NGAY_GIU_MAC_DINH, thu_muc_data=DATA_DIR, thu_muc_pdf=PDF_DIR,
            xem_truoc=False):
    """Xoá PDF của những ngày cũ hơn `giu_ngay` ngày gần nhất.

    Trả về (danh sách file đã xoá, danh sách file bị giữ).
    """
    cac_ngay = danh_sach_ngay(thu_muc_data)
    if not cac_ngay:
        print("⚠️ Không thấy ngày nào trong", thu_muc_data)
        return [], []

    ngay_giu = set(cac_ngay[-giu_ngay:])            # N ngày mới nhất
    ngay_xoa = [n for n in cac_ngay if n not in ngay_giu]

    da_xoa, da_giu = [], []
    for p in sorted(glob.glob(os.path.join(thu_muc_pdf, "*.pdf"))):
        ten = os.path.basename(p)
        ngay = ten[:10]
        if not NGAY_RE.match(ngay):
            da_giu.append(ten)                       # file lạ: không đụng vào
            continue
        if ngay in ngay_xoa:
            da_xoa.append(ten)
            if not xem_truoc:
                os.remove(p)
        else:
            da_giu.append(ten)

    if xem_truoc:
        print(f"[xem trước] giữ PDF của {len(ngay_giu)} ngày, sẽ xoá {len(da_xoa)} file "
              f"({len(ngay_xoa)} ngày cũ).")
        for t in da_xoa[:10]:
            print("   -", t)
        if len(da_xoa) > 10:
            print(f"   … và {len(da_xoa) - 10} file nữa")
        return da_xoa, da_giu

    # Ghi sổ những file đã dọn để có thể tra cứu về sau (không phải nguồn dữ liệu của trang web).
    so_cu = _doc_json(FILE_LUU_TRU) if os.path.exists(FILE_LUU_TRU) else {}
    so_cu.setdefault("ghi_chu",
                     "PDF cũ đã dọn khỏi Git để repo gọn. Giữ {0} ngày gần nhất trong docs/pdf."
                     .format(giu_ngay))
    ds_cu = set(so_cu.get("da_don", []))
    ds_cu.update(da_xoa)
    so_cu["da_don"] = sorted(ds_cu)
    so_cu["so_file_da_don"] = len(so_cu["da_don"])
    so_cu["cap_nhat"] = __import__("datetime").datetime.now().strftime("%Y-%m-%d %H:%M")
    if da_xoa:
        _ghi_json(FILE_LUU_TRU, so_cu)

    print(f"Đã xoá {len(da_xoa)} PDF cũ, giữ {len(da_giu)} file (N={giu_ngay} ngày).")
    return da_xoa, da_giu


def danh_dau_se_don(giu_ngay=SO_NGAY_GIU_MAC_DINH, thu_muc_data=DATA_DIR, thu_muc_pdf=PDF_DIR):
    """Ghi vào sổ những file PDF SẮP bị dọn, để bước lưu trữ (tools/kho_lanh.py) biết cần
    đưa file nào lên GitHub Release TRƯỚC khi xoá. Trả về danh sách tên file sẽ dọn.

    Không xoá gì. Chạy trước `don_pdf` trong cùng một workflow.
    """
    cac_ngay = danh_sach_ngay(thu_muc_data)
    if not cac_ngay:
        return []
    ngay_giu = set(cac_ngay[-giu_ngay:])
    se_don = []
    for p in sorted(glob.glob(os.path.join(thu_muc_pdf, "*.pdf"))):
        ten = os.path.basename(p)
        if NGAY_RE.match(ten[:10]) and ten[:10] not in ngay_giu:
            se_don.append(ten)
    if not se_don:
        return []
    phieu = _doc_json(FILE_LUU_TRU) if os.path.exists(FILE_LUU_TRU) else {}
    ds_cu = set(phieu.get("da_don", []))
    ds_cu.update(se_don)
    phieu["da_don"] = sorted(ds_cu)
    phieu["so_file_da_don"] = len(phieu["da_don"])
    phieu.setdefault("da_luu_tru", {})
    _ghi_json(FILE_LUU_TRU, phieu)
    print(f"Đã đánh dấu {len(se_don)} file PDF sẽ được dọn (chưa xoá).")
    return se_don


# --------------------------------------------------------------------------- #
# 2. Khử trùng tin
# --------------------------------------------------------------------------- #
def _la_ban_sao(a, b):
    """b có phải là bản sao nội dung của a trong cùng một mục?

    Điều kiện: cùng khóa tiêu đề (đã bỏ dấu, bỏ đuôi nguồn) VÀ tóm tắt không mâu thuẫn:
    hoặc trùng nhau, hoặc một trong hai rỗng/quá ngắn để so. Nếu cả hai đều có tóm tắt dài
    mà lệch nhau nhiều (>60% khác biệt) thì coi là hai tin khác nhau — giữ cả hai.
    """
    ta, tb = khoa_tieu_de(a.get("title")), khoa_tieu_de(b.get("title"))
    if not ta or ta != tb:
        return False
    sa, sb = (a.get("summary") or "").strip(), (b.get("summary") or "").strip()
    if len(sa) < 60 or len(sb) < 60:
        return True
    if sa == sb:
        return True
    # so thô bằng tập từ: trùng >=40% coi như cùng một tin được diễn đạt lại
    wa, wb = set(_khong_dau(sa).split()), set(_khong_dau(sb).split())
    if not wa or not wb:
        return True
    return len(wa & wb) / min(len(wa), len(wb)) >= 0.4


_THU_TU_PHIEN = {"sang": 0, "chieu": 1}


def _uu_tien(a, b):
    """Trong hai bản sao, bản nào nên được giữ? Ưu tiên phiên SỚM HƠN (tin xuất hiện trước),
    cùng phiên thì giữ bản đứng trước. `a` là bản đang giữ, `b` là bản mới gặp."""
    ta = _THU_TU_PHIEN.get(a.get("ed"), 0.5)
    tb = _THU_TU_PHIEN.get(b.get("ed"), 0.5)
    return tb < ta          # True = nên thay: bản mới thuộc phiên sớm hơn


def gop_theo_nhom(items, ca_muc_items=None):
    """Gộp các tin trùng nội dung trong `items` (và tuỳ chọn: với danh sách tin của các mục
    trước trong cùng ngày, khi được bật gộp liên mục).

    Giữ bản của phiên sớm hơn, bổ sung chỗ trống từ bản sao, bỏ bản thừa. Thứ tự hiển thị của
    bản được giữ không đổi. Trả về (danh sách đã gộp, số bản đã bỏ).
    """
    giu = []
    bo = 0
    for it in items:
        trung = None
        for k, khac in enumerate(giu):
            if _la_ban_sao(khac, it):
                trung = k
                break
        if trung is not None:
            if _uu_tien(giu[trung], it):
                _gop(it, giu[trung])
                giu[trung] = it
            else:
                _gop(giu[trung], it)
            bo += 1
            continue
        if ca_muc_items:
            for khac in ca_muc_items:
                lk = link_chuan(it.get("link"))
                if _la_ban_sao(khac, it) or (lk and lk == link_chuan(khac.get("link"))):
                    _gop(khac, it)
                    bo += 1
                    trung = -1
                    break
            if trung is not None:
                continue
        giu.append(it)
    return giu, bo


def _gop(giu, bo):
    """Gộp `bo` vào `giu`: chỉ bổ sung chỗ còn thiếu, ưu tiên giữ nguyên nội dung cũ."""
    for f in ("time", "category", "source", "link", "summary", "summary_en", "title_en"):
        if not (giu.get(f) or "").strip() if isinstance(giu.get(f), str) else not giu.get(f):
            if bo.get(f):
                giu[f] = bo[f]
    # bản dịch chỉ nhận khi bản đang giữ chưa có
    for f in ("title_en", "summary_en"):
        if not (giu.get(f) or "").strip() and (bo.get(f) or "").strip():
            giu[f] = bo[f]
    # Không để một bản mô tả nguồn UAE mới lấn át bản EN do Gemini đã tạo khi
    # gộp trùng.  Nhãn nguồn phải đi cùng summary_en, không được tách rời.
    for f in ("summary_en_ai", "summary_en_source"):
        if f not in giu and f in bo:
            giu[f] = bo[f]
    if giu.get("summary_en_source") == "publisher" and bo.get("summary_en_ai") is True:
        giu["summary_en"] = bo.get("summary_en", "")
        giu["summary_en_ai"] = True
        giu["summary_en_source"] = "gemini"
    return giu


def khu_trung_tin(xem_truoc=False, thu_muc_data=DATA_DIR, ca_muc=False):
    """Gộp các tin trùng nội dung.

    Mặc định chỉ gộp TRONG cùng một mục (an toàn: hai mục CafeF / CafeBiz là hai danh sách
    riêng). Với `ca_muc=True` thì gộp cả giữa các mục — tin xuất hiện ở mục trước được giữ,
    bản sao ở mục sau bị bỏ (chỗ trống được bổ sung vào bản giữ).
    Trả về (số tin bỏ, số ngày có sửa).
    """
    tong_bo = 0
    ngay_sua = []
    for p in sorted(glob.glob(os.path.join(thu_muc_data, "20*.json"))):
        goi = _doc_json(p)
        thay_doi = False
        da_gap = []          # tin của các mục trước trong ngày — chỉ dùng khi ca_muc
        for muc in goi.get("sections", []):
            items = muc.get("items", [])
            giu_lai, da_gop = gop_theo_nhom(items, da_gap if ca_muc else None)
            if da_gop:
                muc["items"] = giu_lai
                thay_doi = True
                tong_bo += da_gop
                print(f"  {os.path.basename(p)[:-5]} · {muc.get('id')}: gộp {da_gop} tin trùng")
            if ca_muc:
                da_gap.extend(giu_lai)
        if thay_doi:
            ngay_sua.append(os.path.basename(p)[:-5])
            if not xem_truoc:
                _ghi_json(p, goi)
    if xem_truoc:
        print(f"[xem trước] sẽ bỏ {tong_bo} tin trùng trong {len(ngay_sua)} ngày.")
    else:
        print(f"Đã bỏ {tong_bo} tin trùng trong {len(ngay_sua)} ngày.")
    return tong_bo, ngay_sua


def loai_tin_rac(xem_truoc=False, thu_muc_data=DATA_DIR):
    """Xoá khỏi kho các tin có tiêu đề là mẫu giữ chỗ của nguồn (vd. "META_TITLE_QUOTE" của Yahoo Finance).

    Chỉ xoá tin khớp CHÍNH XÁC mẫu `archive.la_tin_rac` (một từ HOA_NỐI_GẠCH_DƯỚI); không đụng tin thật.
    Mục nào hết tin sau khi xoá thì bỏ luôn mục đó. Trả về (số tin xoá, danh sách ngày có sửa).
    """
    from archive import la_tin_rac

    tong_bo = 0
    ngay_sua = []
    for p in sorted(glob.glob(os.path.join(thu_muc_data, "20*.json"))):
        goi = _doc_json(p)
        thay_doi = False
        for muc in goi.get("sections", []):
            giu = []
            for it in muc.get("items", []):
                if la_tin_rac(it):
                    tong_bo += 1
                    thay_doi = True
                    print(f"  {os.path.basename(p)[:-5]} · {muc.get('id')}: bỏ tin rác "
                          f"{(it.get('title') or '')!r} ({it.get('source', '?')})")
                else:
                    giu.append(it)
            muc["items"] = giu
        if thay_doi:
            goi["sections"] = [m for m in goi.get("sections", []) if m.get("items")]
            ngay_sua.append(os.path.basename(p)[:-5])
            if not xem_truoc:
                _ghi_json(p, goi)
    print(("[xem trước] sẽ bỏ " if xem_truoc else "Đã bỏ ") + f"{tong_bo} tin rác trong {len(ngay_sua)} ngày.")
    return tong_bo, ngay_sua


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main(argv=None):
    ap = argparse.ArgumentParser(description="Dọn kho bản tin (PDF cũ, tin trùng)")
    ap.add_argument("--don-pdf", action="store_true", help="xoá PDF cũ hơn N ngày")
    ap.add_argument("--giu-ngay", type=int, default=SO_NGAY_GIU_MAC_DINH)
    ap.add_argument("--khu-trung-tin", action="store_true", help="gộp tin trùng nội dung trong mục")
    ap.add_argument("--ca-muc", action="store_true",
                    help="gộp cả tin trùng GIỮA các mục (CafeF vs CafeBiz) — mặc định tắt")
    ap.add_argument("--loai-tin-rac", action="store_true",
                    help="xoá tin có tiêu đề là mẫu giữ chỗ của nguồn (vd. META_TITLE_QUOTE)")
    ap.add_argument("--xem-truoc", action="store_true", help="chỉ in ra, không ghi gì")
    ap.add_argument("--danh-dau-se-don", action="store_true",
                    help="ghi sổ những file PDF sắp bị dọn (để lưu trữ trước khi xoá)")
    args = ap.parse_args(argv)

    if args.danh_dau_se_don:
        danh_dau_se_don(args.giu_ngay)
        return 0

    if not (args.don_pdf or args.khu_trung_tin or args.loai_tin_rac):
        ap.print_help()
        return 0

    if args.loai_tin_rac:
        loai_tin_rac(args.xem_truoc)
    if args.khu_trung_tin:
        khu_trung_tin(args.xem_truoc, ca_muc=args.ca_muc)
    if args.don_pdf:
        don_pdf(args.giu_ngay, xem_truoc=args.xem_truoc)

    if not args.xem_truoc:
        try:
            import archive
            archive.xay_lai_index()
        except Exception as e:                       # không để bước dọn làm hỏng kho
            print("⚠️ Không dựng lại được index.json:", e)
    return 0


if __name__ == "__main__":
    sys.exit(main())

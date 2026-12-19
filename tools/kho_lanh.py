# -*- coding: utf-8 -*-
"""
Kho lạnh cho PDF — đưa PDF cũ lên GitHub Release thay vì xoá hẳn (hướng A).

Vì sao: giữ mọi PDF trong Git làm repo phình ~1,5 MB/ngày (≈540 MB/năm), trong khi GitHub Pages
chỉ cho ~1 GB. Nhưng xoá hẳn thì độc giả mở ngày cũ sẽ thấy "Not available".

Cách làm: trước khi dọn khỏi Git, PDF được đóng gói theo THÁNG và upload thành asset của một
GitHub Release (`pdf-YYYY-MM`). Trang web đọc `docs/data/_pdf_luu_tru.json` để biết ngày nào đã
được lưu trữ, rồi hiện nút tải trỏ thẳng tới Release — độc giả vẫn tải được PDF của ngày cũ,
repo vẫn nhẹ.

Lệnh:
    python -m tools.kho_lanh --danh-sach                 # xem sẽ lưu trữ những ngày nào
    python -m tools.kho_lanh --luu-tru                   # upload (cần gh đã đăng nhập) rồi ghi sổ
    python -m tools.kho_lanh --luu-tru --xa  # chỉ ghi sổ, không upload (chạy trong CI đã có gh)
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

DATA_DIR = "docs/data"
PDF_DIR = "docs/pdf"
FILE_SO = os.path.join(DATA_DIR, "_pdf_luu_tru.json")

NGAY_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})-(sang|chieu)(-(en|bi))?\.pdf$")
REPO_MAC_DINH = "FTU-kudo/Daily_news_updated_and_Email_sent"


def ten_release(thang):
    """2026-10 → pdf-2026-10"""
    return f"pdf-{thang}"


def link_tai(repo, thang, ten_file):
    """URL tải trực tiếp một asset trong Release."""
    return f"https://github.com/{repo}/releases/download/{ten_release(thang)}/{ten_file}"


def doc_so(duong_dan=FILE_SO):
    phieu = {"da_luu_tru": {}, "da_don": [], "ghi_chu": ""}
    if os.path.exists(duong_dan):
        with open(duong_dan, encoding="utf-8") as f:
            phieu.update(json.load(f))
    phieu.setdefault("da_luu_tru", {})
    return phieu


def ghi_so(phieu, duong_dan=FILE_SO):
    os.makedirs(os.path.dirname(duong_dan) or ".", exist_ok=True)
    with open(duong_dan, "w", encoding="utf-8") as f:
        json.dump(phieu, f, ensure_ascii=False, indent=1)
        f.write("\n")


def _thang(ngay):
    return ngay[:7]


def ngay_da_don(thu_muc_data=DATA_DIR):
    """Các ngày đã rời khỏi docs/pdf (ghi trong sổ), nhóm theo tháng.

    Chỉ giữ ngày THẬT SỰ có file dữ liệu trong docs/data — ngày không có dữ liệu thì không thể
    dựng lại PDF, đưa vào chỉ làm nhiễu.
    """
    phieu = doc_so(os.path.join(thu_muc_data, "_pdf_luu_tru.json"))
    theo_thang = {}
    for ten in phieu.get("da_don", []):
        m = NGAY_RE.match(ten)
        if not m:
            continue
        ngay = m.group(1)
        if os.path.exists(os.path.join(thu_muc_data, f"{ngay}.json")):
            theo_thang.setdefault(_thang(ngay), set()).add(ngay)
    return {k: sorted(v) for k, v in sorted(theo_thang.items())}


def danh_sach(so_ngay_giu=60, thu_muc_data=DATA_DIR, thu_muc_pdf=PDF_DIR):
    """Liệt kê: PDF còn trong Git, ngày đã dọn, ngày cần lưu trữ.

    Trả về dict: {"con_trong_git": [...ngày], "da_don": {tháng: [ngày]}, "can_luu_tru": {...}}
    """
    thang_da_don = ngay_da_don(thu_muc_data)
    phieu = doc_so(os.path.join(thu_muc_data, "_pdf_luu_tru.json"))
    da_luu = phieu.get("da_luu_tru", {})

    con_trong_git = sorted({os.path.basename(p)[:10] for p in glob.glob(os.path.join(thu_muc_pdf, "*.pdf"))})
    can = {}
    for thang, ds_ngay in thang_da_don.items():
        thieu = [n for n in ds_ngay if thang not in da_luu or n not in (da_luu[thang].get("ngay") or [])]
        if thieu:
            can[thang] = thieu
    return {"con_trong_git": con_trong_git, "da_don": thang_da_don,
            "da_luu_tru": da_luu, "can_luu_tru": can}


# --------------------------------------------------------------------------- #
# Upload lên GitHub Release
# --------------------------------------------------------------------------- #
def _gh(*args, check=True):
    kq = subprocess.run(["gh", *args], capture_output=True, text=True)
    if check and kq.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args)} lỗi: {kq.stderr.strip()[:400]}")
    return kq


def _release_da_co(repo, thang):
    kq = _gh("release", "view", ten_release(thang), "--repo", repo, check=False)
    return kq.returncode == 0


def tao_release(repo, thang):
    if _release_da_co(repo, thang):
        return
    _gh("release", "create", ten_release(thang), "--repo", repo,
        "--title", f"Báo cáo PDF tháng {thang[5:]}/{thang[:4]} (kho lưu trữ)",
        "--notes", ("Báo cáo PDF đã được chuyển khỏi Git để kho chính gọn nhẹ.\n\n"
                    "Mỗi file là báo cáo của một phiên (sáng/chiều) theo ba ngôn ngữ: "
                    "tiếng Việt, tiếng Anh, song ngữ. Vẫn tải được trực tiếp từ trang web.\n\n"
                    "Dựng lại được bất cứ lúc nào từ docs/data bằng tools/backfill_pdfs.py."))


def dung_lai_pdf(thieu, thu_muc_pdf=PDF_DIR):
    """Dựng lại PDF cho những ngày đã bị dọn khỏi Git, từ dữ liệu trong docs/data.

    Không gọi AI, không gọi mạng — chỉ đọc docs/data và ghi PDF (xem tools/backfill_pdfs.py).
    Trả về danh sách (ngày) đã dựng lại được.
    """
    if not thieu:
        return []
    ngay_tu, ngay_den = min(thieu), max(thieu)
    print(f"  Dựng lại PDF cho {len(thieu)} ngày ({ngay_tu} → {ngay_den}) từ dữ liệu…")
    try:
        from tools.backfill_pdfs import main as backfill_main
    except Exception as e:                       # thiếu lib hệ thống thì bỏ qua, không chặn dọn kho
        print(f"  ⚠️ Không dựng lại được PDF: {e}")
        return []
    try:
        backfill_main(["--from", ngay_tu, "--to", ngay_den, "--lang", "vi,en,bilingual"])
    except SystemExit:
        pass
    return sorted({n for n in thieu})


def dong_goi_thang(thang, cac_ngay, thu_muc_pdf=PDF_DIR, thu_muc_tam=None, dung_lai=True):
    """Gom các file PDF của một tháng vào một thư mục tạm. Trả về (thư mục, danh sách tên file)."""
    tam = thu_muc_tam or tempfile.mkdtemp(prefix=f"pdf-{thang}-")
    # Ngày đã bị dọn khỏi docs/pdf thì dựng lại trước khi đóng gói (dữ liệu vẫn còn trong docs/data)
    thieu = [n for n in cac_ngay
             if not glob.glob(os.path.join(thu_muc_pdf, f"{n}-*.pdf"))]
    da_dung = set()
    if dung_lai and thieu:
        da_dung = set(dung_lai_pdf(thieu, thu_muc_pdf)) | set(thieu)
    ten_file = []
    for ngay in cac_ngay:
        for p in sorted(glob.glob(os.path.join(thu_muc_pdf, f"{ngay}-*.pdf"))):
            dich = os.path.join(tam, os.path.basename(p))
            shutil.copyfile(p, dich)
            ten_file.append(os.path.basename(p))
    return tam, ten_file, da_dung


def luu_tru(repo=REPO_MAC_DINH, thu_muc_data=DATA_DIR, thu_muc_pdf=PDF_DIR, chi_ghi_so=False):
    """Đưa PDF của các ngày đã dọn lên Release, cập nhật sổ để web hiện link tải.

    Với `chi_ghi_so=True`: không upload, chỉ giả định asset đã có (dùng khi chạy tay sau khi
    đã upload bằng workflow, hoặc để sửa sổ).
    """
    thong_tin = danh_sach(thu_muc_data=thu_muc_data, thu_muc_pdf=thu_muc_pdf)
    can = thong_tin["can_luu_tru"]
    if not can:
        print("Không có ngày nào cần lưu trữ — sổ đã đầy đủ.")
        return 0

    phieu = doc_so(os.path.join(thu_muc_data, "_pdf_luu_tru.json"))
    phieu.setdefault("da_luu_tru", {})
    phieu["ghi_chu"] = ("PDF cũ được giữ trong GitHub Release (kho lạnh) — trang web vẫn tải được. "
                        "docs/pdf chỉ giữ các ngày gần nhất. Dựng lại được bằng tools/backfill_pdfs.py.")
    tong_file = 0

    for thang, cac_ngay in can.items():
        tam, ten_file, da_dung = dong_goi_thang(thang, cac_ngay, thu_muc_pdf)
        if not ten_file:
            print(f"  ⚠️ {thang}: không tìm thấy file PDF nào (đã bị dọn trước khi lưu trữ?) — bỏ qua.")
            continue
        if not chi_ghi_so:
            tao_release(repo, thang)
            for ten in ten_file:
                # --clobber: upload lặp lại không lỗi
                _gh("release", "upload", ten_release(thang), os.path.join(tam, ten),
                    "--repo", repo, "--clobber")
        phieu["da_luu_tru"][thang] = {
            "ngay": cac_ngay,
            "file": ten_file,
            "release": ten_release(thang),
            "url": link_tai(repo, thang, "{file}"),
        }
        tong_file += len(ten_file)
        print(f"  ✓ {thang}: {len(ten_file)} file ({len(cac_ngay)} ngày)")
        # Dọn file vừa dựng lại tạm trong docs/pdf (chúng chỉ dùng để đóng gói lên Release)
        for ten in ten_file:
            p_tam = os.path.join(thu_muc_pdf, ten)
            if da_dung and os.path.exists(p_tam):
                try:
                    os.remove(p_tam)
                except OSError:
                    pass

    ghi_so(phieu, os.path.join(thu_muc_data, "_pdf_luu_tru.json"))
    print(f"Đã lưu trữ {tong_file} file PDF của {len(can)} tháng.")
    return tong_file


def nap_lai_tu_release(repo=REPO_MAC_DINH, thu_muc_pdf=PDF_DIR):
    """Khôi phục PDF đã lưu trữ về docs/pdf (khi cần dựng lại toàn bộ kho)."""
    phieu = doc_so()
    so = 0
    os.makedirs(thu_muc_pdf, exist_ok=True)
    for thang, muc in phieu.get("da_luu_tru", {}).items():
        for ten in muc.get("file", []):
            dich = os.path.join(thu_muc_pdf, ten)
            if os.path.exists(dich):
                continue
            kq = _gh("release", "download", muc["release"], "--repo", repo,
                     "--pattern", ten, "--dir", thu_muc_pdf, check=False)
            if kq.returncode == 0:
                so += 1
    print(f"Đã khôi phục {so} file PDF từ Release.")
    return so


def kiem_tra_link(repo=REPO_MAC_DINH, so=None):
    """Kiểm chứng: mọi URL trong sổ phải trả về asset có thật trong Release.

    Chạy sau khi upload. Trả về (số URL kiểm tra được, danh sách URL hỏng).
    """
    phieu = so if so is not None else doc_so()
    if not phieu.get("da_luu_tru"):
        print("Sổ kho lạnh còn trống — chưa có gì để kiểm tra.")
        return 0, []

    da_co = {}
    for thang, muc in phieu["da_luu_tru"].items():
        kq = _gh("release", "view", muc["release"], "--repo", repo,
                 "--json", "assets", "--jq", ".assets[].name", check=False)
        da_co[thang] = set(kq.stdout.split()) if kq.returncode == 0 else set()

    so_kiem, hong = 0, []
    for thang, muc in phieu["da_luu_tru"].items():
        for ten in muc.get("file", []):
            so_kiem += 1
            if ten not in da_co.get(thang, set()):
                hong.append(link_tai(repo, thang, ten))
    if hong:
        print(f"✗ {len(hong)}/{so_kiem} file ghi trong sổ KHÔNG có trên Release:")
        for u in hong[:10]:
            print("   -", u)
    else:
        print(f"✓ Cả {so_kiem} file trong sổ đều có thật trên Release.")
    return so_kiem, hong


def main(argv=None):
    ap = argparse.ArgumentParser(description="Kho lạnh cho PDF cũ (GitHub Release)")
    ap.add_argument("--danh-sach", action="store_true", help="liệt kê trạng thái, không ghi gì")
    ap.add_argument("--luu-tru", action="store_true", help="upload lên Release và ghi sổ")
    ap.add_argument("--chi-ghi-so", action="store_true",
                    help="không upload, chỉ ghi sổ (dùng khi asset đã có sẵn)")
    ap.add_argument("--nap-lai", action="store_true", help="tải PDF từ Release về docs/pdf")
    ap.add_argument("--kiem-tra-link", action="store_true",
                    help="kiểm chứng mọi URL trong sổ có asset thật trên Release")
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", REPO_MAC_DINH))
    args = ap.parse_args(argv)

    if args.nap_lai:
        nap_lai_tu_release(args.repo)
        return 0
    if args.kiem_tra_link:
        _, hong = kiem_tra_link(args.repo)
        return 1 if hong else 0
    if args.luu_tru:
        luu_tru(args.repo, chi_ghi_so=args.chi_ghi_so)
        return 0

    thong_tin = danh_sach()
    in_git = thong_tin["con_trong_git"]
    print(f"PDF đang trong Git: {len(in_git)} ngày "
          f"({in_git[0] if in_git else '-'} → {in_git[-1] if in_git else '-'})")
    print(f"Sổ đã lưu trữ: {len(thong_tin['da_luu_tru'])} tháng")
    if thong_tin["can_luu_tru"]:
        for thang, ngay in thong_tin["can_luu_tru"].items():
            print(f"  cần lưu trữ: {thang} → {len(ngay)} ngày ({', '.join(ngay[:4])}…)")
    else:
        print("  không còn ngày nào cần lưu trữ")
    return 0


if __name__ == "__main__":
    sys.exit(main())

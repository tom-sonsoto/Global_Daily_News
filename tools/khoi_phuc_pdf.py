# -*- coding: utf-8 -*-
"""
Khôi phục PDF đã dọn khỏi Git — lấy lại từ lịch sử Git của repo.

Vì sao cần: PDF cũ bị xoá khỏi `docs/pdf` (hướng dọn kho) nhưng **vẫn còn trong lịch sử Git**.
Trước khi đóng gói lên GitHub Release, ta cần lấy lại đúng bản gốc (kèm dấu tiếng Việt, đúng
font, đúng thời điểm) thay vì dựng lại — dựng lại thì nội dung đúng nhưng có thể khác bản đã
phát hành.

Cách làm: với mỗi ngày còn thiếu file, tìm commit gần nhất mà file còn tồn tại
(`git log --diff-filter=D` trên đường dẫn), rồi `git show <commit>^:<path>` để lấy nội dung.

    python -m tools.khoi_phuc_pdf                 # khôi phục mọi file đã dọn còn thiếu
    python -m tools.khoi_phuc_pdf --xem-truoc     # chỉ liệt kê
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

DATA_DIR = "docs/data"
PDF_DIR = "docs/pdf"
FILE_SO = os.path.join(DATA_DIR, "_pdf_luu_tru.json")


def _git(*args, check=True):
    """Chạy git. Mặc định trả về stdout dạng CHUỖI (utf-8, thay ký tự hỏng) để dùng cho log,
    nhưng KHÔNG dùng hàm này để lấy nội dung nhị phân — xem `_git_bytes`."""
    kq = subprocess.run(["git", *args], capture_output=True, text=True,
                        encoding="utf-8", errors="replace")
    if check and kq.returncode != 0:
        return None
    return kq.stdout


def _git_bytes(*args):
    """Chạy git và trả về stdout dạng BYTE thô (dùng cho file PDF).

    PDF là dữ liệu nhị phân: đọc bằng `text=True` sẽ làm Python cố giải mã utf-8 và ném
    UnicodeDecodeError (sự cố workflow ngày 08/12). Ở đây không giải mã gì cả.
    """
    kq = subprocess.run(["git", *args], capture_output=True)
    if kq.returncode != 0:
        return None
    return kq.stdout


def cac_file_can_khoi_phuc(thu_muc_data=DATA_DIR):
    """Danh sách tên file PDF đã dọn (theo sổ) mà hiện không có trong docs/pdf."""
    duong_dan = os.path.join(thu_muc_data, "_pdf_luu_tru.json")
    if not os.path.exists(duong_dan):
        return []
    with open(duong_dan, encoding="utf-8") as f:
        phieu = json.load(f)
    ra = []
    for ten in phieu.get("da_don", []):
        if os.path.exists(os.path.join(PDF_DIR, ten)):
            continue                      # đã có file
        ngay = ten[:10]
        if not os.path.exists(os.path.join(thu_muc_data, f"{ngay}.json")):
            continue                      # ngày không có dữ liệu -> không thể/cần khôi phục
        ra.append(ten)
    return ra


def commit_con_giu(ten_file):
    """Commit cuối cùng mà docs/pdf/<ten_file> còn tồn tại, hoặc None."""
    duong_dan = f"{PDF_DIR}/{ten_file}"
    # Commit đã xoá file này; bản cuối cùng còn file là commit ngay trước đó.
    out = _git("log", "--format=%H", "--diff-filter=D", "-1", "--", duong_dan)
    if not out or not out.strip():
        return None
    return out.strip().splitlines()[0]


def khoi_phuc(ten_file, thu_muc_pdf=PDF_DIR):
    """Lấy lại nội dung file từ lịch sử Git. Trả về True nếu thành công."""
    commit = commit_con_giu(ten_file)
    if not commit:
        return False
    du_lieu = _git_bytes("show", f"{commit}^:{thu_muc_pdf}/{ten_file}")
    if not du_lieu:
        return False
    # Kiểm tra sơ bộ: phải là PDF thật (bắt đầu bằng %PDF-), tránh ghi file rác vào kho
    if not du_lieu.lstrip()[:5] == b"%PDF-":
        print(f"  ⚠️ {ten_file}: nội dung lấy từ Git không phải PDF — bỏ qua.")
        return False
    os.makedirs(thu_muc_pdf, exist_ok=True)
    with open(os.path.join(thu_muc_pdf, ten_file), "wb") as f:      # 'wb': ghi byte thô
        f.write(du_lieu)
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description="Khôi phục PDF đã dọn từ lịch sử Git")
    ap.add_argument("--xem-truoc", action="store_true")
    ap.add_argument("--giu-lai", action="store_true",
                    help="giữ file sau khi khôi phục (mặc định cũng giữ; dùng khi cần kiểm tra tay)")
    args = ap.parse_args(argv)

    can = cac_file_can_khoi_phuc()
    if not can:
        print("Không có file nào cần khôi phục.")
        return 0
    if args.xem_truoc:
        print(f"[xem trước] sẽ khôi phục {len(can)} file:")
        for ten in can[:20]:
            print("   -", ten)
        return 0

    ok = 0
    for ten in can:
        if khoi_phuc(ten):
            ok += 1
        else:
            print(f"  ⚠️ Không lấy lại được {ten} từ lịch sử Git (sẽ dựng lại từ dữ liệu).")
    print(f"Đã khôi phục {ok}/{len(can)} file PDF từ lịch sử Git.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

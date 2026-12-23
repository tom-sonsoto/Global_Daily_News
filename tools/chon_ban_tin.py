# -*- coding: utf-8 -*-
"""Chọn đúng ngày và phiên cho workflow tin tức hằng ngày.

Module chỉ dùng thư viện chuẩn để có thể chạy trước bước cài Python packages.
Hai slot xuất bản theo giờ Việt Nam là 07:50 (sáng) và 16:20 (chiều).  Khi một
run bị trễ, hoặc cron-job.org gọi sau nửa đêm, `auto` chọn slot đã đến lịch
gần nhất thay vì lấy ngày hiện tại của máy.

Ví dụ: lúc 01:19 ngày 24/12, run tay auto sẽ chọn 23/12 chiều, không phải
24/12 sáng.  Người vận hành luôn có thể chỉ định rõ bằng `--date` và `--edition`.
"""

import argparse
import json
import os
import re
import sys
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

MUI_GIO_VN = ZoneInfo("Asia/Ho_Chi_Minh")
PHIENS = ("sang", "chieu")
# Giờ khớp với hai cron trong daily_news.yml (UTC = VN - 7).
LICH_SLOT_VN = {"sang": (7, 50), "chieu": (16, 20)}
CRON_PHIEN = {
    "50 0 * * *": "sang",
    "20 9 * * *": "chieu",
}
RE_NGAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _ngay_hop_le(gia_tri):
    gia_tri = str(gia_tri or "").strip()
    if not RE_NGAY.fullmatch(gia_tri):
        raise ValueError(f"Ngày phải có dạng YYYY-MM-DD, nhận được: {gia_tri!r}")
    try:
        return datetime.strptime(gia_tri, "%Y-%m-%d").date()
    except ValueError as e:
        raise ValueError(f"Ngày không tồn tại: {gia_tri!r}") from e


def _phien_hop_le(gia_tri):
    gia_tri = str(gia_tri or "auto").strip().lower() or "auto"
    if gia_tri not in (*PHIENS, "auto"):
        raise ValueError(f"Phiên phải là auto, sang hoặc chieu, nhận được: {gia_tri!r}")
    return gia_tri


def _bay_gio_vn(bay_gio=None):
    if bay_gio is None:
        return datetime.now(MUI_GIO_VN)
    if bay_gio.tzinfo is None:
        # Giá trị naive trong test/API được hiểu là UTC, không phải giờ máy.
        bay_gio = bay_gio.replace(tzinfo=timezone.utc)
    return bay_gio.astimezone(MUI_GIO_VN)


def _slot(ngay, phien):
    gio, phut = LICH_SLOT_VN[phien]
    return datetime.combine(ngay, time(gio, phut), tzinfo=MUI_GIO_VN)


def _slot_gan_nhat(bay_gio, phien=None):
    """Slot gần nhất đã đến lịch; chỉ cần xét hôm nay và hôm qua."""
    hom_nay = bay_gio.date()
    phien_cac = (phien,) if phien in PHIENS else PHIENS
    ung_vien = []
    for ngay in (hom_nay, hom_nay - timedelta(days=1)):
        for ed in phien_cac:
            moc = _slot(ngay, ed)
            if moc <= bay_gio:
                ung_vien.append((moc, ed))
    if not ung_vien:
        # Không thể xảy ra với hai slot hằng ngày, nhưng giữ fallback rõ ràng.
        ngay = hom_nay - timedelta(days=1)
        ed = phien_cac[-1]
        return _slot(ngay, ed), ed
    moc, ed = max(ung_vien, key=lambda x: x[0])
    return moc, ed


def chon_ban_tin(ngay_yeu_cau="", phien_yeu_cau="auto", su_kien="workflow_dispatch",
                 lich="", bay_gio=None):
    """Trả `(YYYY-MM-DD, sang|chieu)` cho một lần chạy.

    - `schedule` dùng cron expression để biết slot sáng/chiều, kể cả khi run bị
      trễ sang ngày hôm sau.
    - `workflow_dispatch` auto chọn slot đã đến lịch gần nhất.
    - Ngày lịch sử chỉ định mà không chọn phiên sẽ dùng phiên chiều (phiên gần
      nhất của ngày đó); hôm nay auto theo slot hiện tại.
    """
    bay_gio = _bay_gio_vn(bay_gio)
    ngay_req = _ngay_hop_le(ngay_yeu_cau) if str(ngay_yeu_cau or "").strip() else None
    phien_req = _phien_hop_le(phien_yeu_cau)

    # Với schedule, github.event.schedule chứa chính cron expression đã kích
    # hoạt, không phải timestamp.  Tách hai cron riêng giúp không nhầm phiên.
    if su_kien == "schedule" and ngay_req is None and phien_req == "auto":
        phien_req = CRON_PHIEN.get(" ".join(str(lich or "").split()), "auto")

    if ngay_req is not None:
        if ngay_req > bay_gio.date():
            raise ValueError(f"Ngày target {ngay_req.isoformat()} đang ở tương lai so với giờ VN.")
        if phien_req in PHIENS:
            if _slot(ngay_req, phien_req) > bay_gio:
                raise ValueError(f"Phiên {phien_req} của {ngay_req.isoformat()} chưa đến lịch.")
            return ngay_req.isoformat(), phien_req
        if ngay_req < bay_gio.date():
            return ngay_req.isoformat(), "chieu"
        # Ngày hôm nay: chọn slot gần nhất đã tới.  Trước slot sáng đầu tiên
        # thì từ chối thay vì tạo một phiên tương lai.
        ung_vien = [(ed, _slot(ngay_req, ed)) for ed in PHIENS if _slot(ngay_req, ed) <= bay_gio]
        if not ung_vien:
            raise ValueError(f"Ngày {ngay_req.isoformat()} chưa đến slot sáng; hãy chờ hoặc chọn ngày trước.")
        ed, _ = max(ung_vien, key=lambda x: x[1])
        return ngay_req.isoformat(), ed

    moc, ed = _slot_gan_nhat(bay_gio, phien_req if phien_req in PHIENS else None)
    return moc.date().isoformat(), ed


def target_chay_bu(ngay, phien, bay_gio=None):
    """Xác định một lần tại preflight để cả build và publish dùng cùng chế độ."""
    vn = _bay_gio_vn(bay_gio)
    hom_nay = vn.date().isoformat()
    phien_thuc = "sang" if vn.hour < 12 else "chieu"
    if ngay != hom_nay or phien != phien_thuc:
        return True
    return _slot(datetime.strptime(ngay, "%Y-%m-%d").date(), phien) > vn


def da_xuat_ban(ngay, phien, thu_muc_du_lieu):
    """Kiểm tra `editions[phien]` trong file ngày; file thiếu/hỏng là chưa chạy."""
    duong_dan = os.path.join(thu_muc_du_lieu, f"{ngay}.json")
    try:
        with open(duong_dan, encoding="utf-8") as f:
            goi = json.load(f)
        return phien in (goi.get("editions") or {})
    except (OSError, ValueError, AttributeError):
        return False


def _ghi_output(duong_dan, cac_dong):
    if not duong_dan:
        return
    with open(duong_dan, "a", encoding="utf-8") as f:
        f.write("\n".join(cac_dong) + "\n")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--date", default="", help="Ngày dữ liệu YYYY-MM-DD; để trống cho auto")
    # Schedule event có thể để input trống; normalize thành auto bên dưới.
    p.add_argument("--edition", default="auto")
    p.add_argument("--event", default="workflow_dispatch", choices=("workflow_dispatch", "schedule"))
    p.add_argument("--schedule", default="", help="Cron expression của schedule event")
    p.add_argument("--data-dir", default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "data"))
    p.add_argument("--output", default="", help="Ghi kết quả vào GITHUB_OUTPUT")
    p.add_argument("--now", default="", help="Thời điểm ISO để kiểm thử; mặc định là giờ hiện tại")
    args = p.parse_args(argv)

    edition_req = args.edition.strip().lower() or "auto"
    try:
        bay_gio = datetime.fromisoformat(args.now.replace("Z", "+00:00")) if args.now else None
        ngay, phien = chon_ban_tin(args.date, edition_req, args.event, args.schedule, bay_gio)
    except ValueError as e:
        print(f"❌ {e}", file=sys.stderr)
        return 2

    da_co = da_xuat_ban(ngay, phien, args.data_dir)
    # cron-job.org và schedule không được chạy trùng.  Khi người dùng chỉ định
    # rõ ngày/phiên, đó là yêu cầu chạy lại có chủ đích nên vẫn tiếp tục.
    chi_dinh = bool(args.date.strip() or edition_req != "auto")
    bo_qua = da_co and not chi_dinh
    chay_bu = target_chay_bu(ngay, phien, bay_gio)
    dong = [
        f"ngay={ngay}", f"phien={phien}", f"bo_qua={'true' if bo_qua else 'false'}",
        f"chay_bu={'true' if chay_bu else 'false'}",
    ]
    _ghi_output(args.output, dong)
    if bo_qua:
        print(f"⏭️ {ngay} {phien} đã có trong kho; bỏ qua lịch để tránh chạy trùng.")
    else:
        print(f"🎯 Bản tin cần xuất: {ngay} ({phien}); event={args.event}; đã có trong kho={da_co}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
"""
Phiên (sáng/chiều) của ngày hôm nay đã được xuất bản chưa?  (chỉ dùng thư viện chuẩn, chạy được trước khi cài pip)

Workflow daily_news.yml có lịch dự phòng (schedule). Lịch này chỉ nên chạy khi phiên đó CHƯA có bản tin — để không
chạy trùng với cron-job.org (gọi workflow_dispatch) và không tốn thêm lượt gọi Gemini.

    python tools/da_chay_phien.py            # in "true" nếu phiên hiện tại (giờ VN) đã có trong docs/data/<ngày>.json, ngược lại "false"

Phiên theo giờ Việt Nam: trước 12:00 = sáng, từ 12:00 = chiều (khớp archive.MOC_CHIEU). Có thể ép bằng biến PHIEN.
"""
import json
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

GOC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOC_CHIEU = 12


def phien_va_ngay(bay_gio=None, env=None):
    env = os.environ if env is None else env
    t = bay_gio or datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    ep = (env.get("PHIEN") or "").strip().lower()
    phien = ep if ep in ("sang", "chieu") else ("chieu" if t.hour >= MOC_CHIEU else "sang")
    return phien, t.strftime("%Y-%m-%d")


def da_xuat_ban(thu_muc_du_lieu=None, bay_gio=None, env=None):
    """True nếu file ngày đã có `editions[phien]`. File thiếu/hỏng -> False (cứ chạy, an toàn hơn bỏ lỡ phiên)."""
    phien, ngay = phien_va_ngay(bay_gio, env)
    duong_dan = os.path.join(thu_muc_du_lieu or os.path.join(GOC, "docs", "data"), f"{ngay}.json")
    try:
        with open(duong_dan, encoding="utf-8") as f:
            return phien in (json.load(f).get("editions") or {})
    except (OSError, ValueError, AttributeError):
        return False


if __name__ == "__main__":
    print("true" if da_xuat_ban() else "false")
    sys.exit(0)

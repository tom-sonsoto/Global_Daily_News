# -*- coding: utf-8 -*-
"""Kiểm thử cấu hình GitHub Actions — chặn những lỗi chỉ lộ ra khi chạy thật.

Sự cố đã xảy ra (08/12/2026):
  * `kho_lanh.yml` ghi sổ kho lạnh rồi `git push` bằng GITHUB_TOKEN → GitHub KHÔNG kích hoạt
    workflow "Trien khai web khi docs thay doi" (chặn vòng lặp), nên sổ đã đổi trên main mà
    trang web vẫn phục vụ bản cũ. Tương tự với `don_kho.yml`.
  * `tools/khoi_phuc_pdf.py` đọc PDF bằng `text=True` → UnicodeDecodeError.

Test ở đây đọc thẳng file YAML để bắt hai loại lỗi đó trước khi merge.
"""
import os
import re
import sys

import pytest

yaml = pytest.importorskip("yaml")

GOC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WF = os.path.join(GOC, ".github", "workflows")


def _wf(ten):
    with open(os.path.join(WF, ten), encoding="utf-8") as f:
        return yaml.safe_load(f)


def _cac_buoc(bien_phap):
    job = list(bien_phap["jobs"].values())[0]
    return job, [b.get("name", "") for b in job["steps"]], job["steps"]


def _buoc(steps, tu_khoa):
    for b in steps:
        if tu_khoa in (b.get("name") or ""):
            return b
    return None


@pytest.mark.parametrize("ten_file", ["kho_lanh.yml", "don_kho.yml"])
def test_workflow_co_push_thi_phai_tu_deploy(ten_file):
    """Workflow nào `git push` vào main cũng phải tự deploy Pages.

    Vì push bằng GITHUB_TOKEN không kích hoạt workflow khác (GitHub chặn vòng lặp), nên nếu
    không tự deploy thì web sẽ mãi phục vụ bản cũ.
    """
    bp = _wf(ten_file)
    job, ten_buoc, steps = _cac_buoc(bp)

    co_push = any("git push" in (b.get("run") or "") for b in steps)
    if not co_push:
        pytest.skip(f"{ten_file} không push nên không cần tự deploy")

    assert "pages" in job.get("permissions", {}), f"{ten_file}: thiếu quyền pages: write"
    assert "id-token" in job.get("permissions", {}), f"{ten_file}: thiếu quyền id-token: write"
    assert _buoc(steps, "Dong goi lai trang web"), f"{ten_file}: thiếu bước đóng gói trang web"
    deploy = _buoc(steps, "Trien khai len GitHub Pages") or _buoc(steps, "GitHub Pages")
    assert deploy, f"{ten_file}: thiếu bước deploy-pages"
    assert "deploy-pages@" in str(deploy.get("uses") or ""), f"{ten_file}: không dùng actions/deploy-pages"


@pytest.mark.parametrize("ten_file", ["kho_lanh.yml", "don_kho.yml"])
def test_deploy_chi_chay_khi_that_su_co_thay_doi(ten_file):
    """Deploy lại tốn ~1 phút; chỉ chạy khi commit thật sự thay đổi dữ liệu."""
    bp = _wf(ten_file)
    _, _, steps = _cac_buoc(bp)
    goi = _buoc(steps, "Dong goi lai trang web")
    if not goi:
        pytest.skip("workflow này không deploy")
    dieu_kien = goi.get("if") or ""
    assert "co_thay_doi" in dieu_kien, "bước deploy phải có điều kiện 'co_thay_doi'"
    # bước ghi commit phải xuất biến đó ra GITHUB_OUTPUT
    luu = _buoc(steps, "Luu")
    assert luu and "GITHUB_OUTPUT" in (luu.get("run") or ""), "bước lưu phải ghi biến co_thay_doi"


def test_kho_lanh_luu_tru_truoc_khi_don():
    """Thứ tự trong don_kho.yml: lưu trữ + kiểm chứng link PHẢI đứng trước bước xoá file."""
    bp = _wf("don_kho.yml")
    _, ten_buoc, _ = _cac_buoc(bp)
    i_luu_tru = next(i for i, t in enumerate(ten_buoc) if "GitHub Release" in t or "kho lanh" in t.lower())
    i_don = next(i for i, t in enumerate(ten_buoc) if "don PDF cu" in t)
    assert i_luu_tru < i_don, "phải lưu trữ PDF lên Release TRƯỚC khi dọn khỏi Git"


def test_kho_lanh_kiem_chung_link_sau_khi_upload():
    bp = _wf("kho_lanh.yml")
    _, ten_buoc, _ = _cac_buoc(bp)
    i_upload = next(i for i, t in enumerate(ten_buoc) if "Release" in t)
    i_kiem = next(i for i, t in enumerate(ten_buoc) if "Kiem chung link" in t)
    assert i_upload < i_kiem, "phải kiểm chứng link SAU khi upload"


def test_ci_chay_ca_kho_lanh_va_kiem_tra_kho():
    bp = _wf("ci.yml")
    _, _, steps = _cac_buoc(bp)
    lenh = " ".join((b.get("run") or "") for b in steps)
    assert "tests/frontend_test.js" in lenh, "CI chưa chạy kiểm thử giao diện"
    assert "pytest" in lenh, "CI chưa chạy pytest"
    assert "tools.soat_du_lieu" in lenh, "CI chưa soát dữ liệu"


def test_daily_news_deploy_dung_chung_nhom_pages_va_co_thu_lai():
    """Job deploy trong daily_news.yml phải xếp hàng cùng workflow deploy khác.

    Sự cố run 48030085533: job build push commit bằng GITHUB_TOKEN (để lưu bản tin). Push đó
    kích hoạt workflow "Trien khai web khi docs thay doi", chạy deploy Pages SONG SONG với job
    deploy-site trong cùng run -> một lần báo "No artifacts named github-pages were found".
    """
    bp = _wf("daily_news.yml")
    job = bp["jobs"]["deploy-site"]
    assert job.get("concurrency", {}).get("group") == "pages", "deploy-site phải dùng chung nhóm pages"
    ten = [b.get("name", "") for b in job["steps"]]
    assert any("thu lai" in t for t in ten), "thiếu bước deploy thử lại khi Pages báo lỗi nhất thời"
    # lần deploy đầu phải continue-on-error để còn cơ hội thử lại
    dau = [b for b in job["steps"] if (b.get("uses") or "").startswith("actions/deploy-pages")]
    assert dau and dau[0].get("continue-on-error") is True, "lần deploy đầu chưa cho phép thử lại"


def test_workflow_chay_pytest_phai_cai_dat_pytest():
    """Sự cố run 49364878930 (don-kho, 07/12/2026): `No module named pytest`.

    `don_kho.yml` và `xuat_bu_pdf.yml` chỉ cài requirements.txt (không có pytest) rồi chạy
    `python -m pytest` → job chết ngay bước kiểm thử, kho không được dọn.
    Quy tắc: workflow nào chạy pytest thì phải cài pytest TRƯỚC — qua requirements-dev.txt,
    hoặc `pip install ... pytest` đứng trước `python -m pytest` trong cùng lệnh (như kho_lanh.yml).
    """
    for ten in sorted(os.listdir(WF)):
        if not ten.endswith((".yml", ".yaml")):
            continue
        bp = _wf(ten)
        for job in (bp.get("jobs") or {}).values():
            steps = job.get("steps") or []
            # gom lệnh theo thứ tự, cắt ở bước pytest đầu tiên
            vong = []
            for b in steps:
                lenh = b.get("run") or ""
                vong.append(lenh)
                if "pytest" in lenh:
                    break
            vong = "\n".join(vong)
            if "python -m pytest" not in vong:
                continue  # workflow này không chạy pytest
            truoc_lenh_pytest = vong.split("python -m pytest")[0]
            cai_du = "requirements-dev.txt" in truoc_lenh_pytest or re.search(
                r"pip install[^\n&]*pytest", truoc_lenh_pytest
            )
            assert cai_du, (
                f"{ten}: chạy pytest nhưng chưa cài pytest trước đó "
                "(cần pip install -r requirements-dev.txt hoặc pip install ... pytest)"
            )


# ----------------------------------------------------------------------
# Lịch dự phòng 07:50 / 16:20 (giờ VN) của daily_news.yml
# ----------------------------------------------------------------------
def test_daily_news_co_lich_du_phong_dung_gio_va_chi_chay_khi_phien_chua_co():
    bp = _wf("daily_news.yml")
    on = bp.get("on", bp.get(True))          # PyYAML đọc khoá `on` thành True
    assert "workflow_dispatch" in on, "phải giữ workflow_dispatch cho cron-job.org và nút Run workflow"
    cron = sorted(x["cron"] for x in on["schedule"])
    assert cron == ["20 9 * * *", "50 0 * * *"], "16:20 VN = 09:20 UTC; 07:50 VN = 00:50 UTC"
    build = bp["jobs"]["build-and-publish"]
    assert list(bp["jobs"].values())[0] is build, "test_workflows và các test khác đọc job đầu tiên là job build"
    assert build["needs"] == "kiem-tra-phien" and "bo_qua" in build["if"]
    gate = "\n".join(str(b.get("run", "")) for b in bp["jobs"]["kiem-tra-phien"]["steps"])
    assert '"schedule"' in gate, "chỉ lịch dự phòng mới bị chặn khi phiên đã có; bấm nút/cron-job.org luôn chạy"


def test_da_chay_phien(tmp_path):
    import json
    from datetime import datetime
    from zoneinfo import ZoneInfo
    sys.path.insert(0, GOC)
    from tools import da_chay_phien as d
    vn = ZoneInfo("Asia/Ho_Chi_Minh")
    sang, chieu = datetime(2026, 12, 19, 7, 50, tzinfo=vn), datetime(2026, 12, 19, 16, 20, tzinfo=vn)
    assert d.phien_va_ngay(sang, {}) == ("sang", "2026-12-19") and d.phien_va_ngay(chieu, {}) == ("chieu", "2026-12-19")
    assert d.da_xuat_ban(str(tmp_path), sang, {}) is False                       # chưa có file ngày -> chạy
    (tmp_path / "2026-12-19.json").write_text(json.dumps({"editions": {"sang": {"generated_at": "07:33"}}}), encoding="utf-8")
    assert d.da_xuat_ban(str(tmp_path), sang, {}) is True                        # cron-job.org đã chạy phiên sáng -> bỏ qua
    assert d.da_xuat_ban(str(tmp_path), chieu, {}) is False                      # phiên chiều vẫn phải chạy
    (tmp_path / "2026-12-19.json").write_text("{hỏng", encoding="utf-8")
    assert d.da_xuat_ban(str(tmp_path), sang, {}) is False                       # file hỏng -> cứ chạy, không bỏ lỡ phiên

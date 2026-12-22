# -*- coding: utf-8 -*-
"""Nhập lịch sử tin Việt Nam từ một bản sao repo tham chiếu, không ghi đè UAE.

Phạm vi cố ý chỉ gồm ``trong-nuoc``, ``cafef`` và ``cafebiz``.  Các mục
``quoc-te``/``mediastack`` của repo tham chiếu không được nhập: kho hiện tại
đã có dữ liệu quốc tế riêng và UAE là dữ liệu đã được rà soát.

Cách chạy (luôn bắt đầu bằng dry-run):
    python tools/import_vietnam_history.py \
        --reference /tmp/Daily_news_updated_and_Email_sent --dry-run
    python tools/import_vietnam_history.py \
        --reference /tmp/Daily_news_updated_and_Email_sent --apply

``--reference`` có thể là thư mục repo hoặc trực tiếp thư mục ``docs/data``.
Chế độ apply chỉ ghi các file ngày thay đổi và ``index.json``; không chép hoặc
xóa PDF.  PDF của repo tham chiếu chứa các mục không nằm trong phạm vi nhập và
PDF của những ngày đã có UAE được duyệt không được dùng để thay thế PDF hiện
tại.  Hãy dựng lại PDF từ kho đã hợp nhất bằng WeasyPrint nếu cần báo cáo mới.

Bản ghi cũ không bị xóa.  Khi trùng, bản ghi trong kho hiện tại được giữ; chỉ
bổ sung bản ghi tham chiếu chưa có.  Link được so theo URL đã bỏ tracking và
canonical URL; fallback theo tiêu đề đã chuẩn hóa cũng bắt các bản trùng có
link khác nhau (kể cả CafeF/CafeBiz).  Nhãn phiên thiếu được suy ra từ file
legacy hoặc giờ bài viết, không bỏ tin.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlsplit

GOC = Path(__file__).resolve().parents[1]
if str(GOC) not in sys.path:
    sys.path.insert(0, str(GOC))

import archive  # noqa: E402
import dedup  # noqa: E402
import schema_migration as sm  # noqa: E402
import signal_filter  # noqa: E402
from tools.don_kho import khoa_tieu_de  # noqa: E402

VN_MUC = tuple(x[0] for x in archive.CAC_MUC if x[0] in {"trong-nuoc", "cafef", "cafebiz"})
VN_MUC_SET = set(VN_MUC)
RE_NGAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_THAM_SO_THEO_DOI = re.compile(r"^(utm_.*|fbclid|gclid|mc_cid|mc_eid|igshid|ref|ref_src|oc)$", re.IGNORECASE)


class ImportErrorData(ValueError):
    """Dữ liệu đầu vào không đủ an toàn; dừng trước khi ghi kho."""


def _thu_muc_data(duong_dan: Any) -> Path:
    p = Path(duong_dan).expanduser().resolve()
    if (p / "docs" / "data").is_dir():
        return p / "docs" / "data"
    return p


def _doc_files(thu_muc: Path) -> List[Path]:
    if not thu_muc.is_dir():
        raise ImportErrorData(f"Không tìm thấy thư mục dữ liệu: {thu_muc}")
    return sorted(p for p in thu_muc.glob("20*.json") if RE_NGAY.match(p.stem))


def _doc_json(p: Path) -> Dict[str, Any]:
    try:
        with p.open(encoding="utf-8") as f:
            value = json.load(f)
    except (OSError, ValueError) as e:
        raise ImportErrorData(f"Không đọc được {p}: {e}") from e
    if not isinstance(value, dict) or not isinstance(value.get("sections", []), list):
        raise ImportErrorData(f"File ngày không đúng cấu trúc: {p}")
    return value


def _muc_theo_id(goi: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    result = {}
    for muc in goi.get("sections", []) or []:
        if isinstance(muc, dict) and muc.get("id"):
            result[str(muc["id"])] = muc
    return result


def _phien_tu_gio_bai(it: Dict[str, Any]) -> str:
    published = sm.phan_tich_gio_vn(it.get("time"))
    if not published:
        return ""
    try:
        hour = datetime.fromisoformat(published).hour
    except ValueError:
        return ""
    return "sang" if hour < archive.MOC_CHIEU else "chieu"


def _phien_nguon(goi: Dict[str, Any], it: Dict[str, Any]) -> str:
    """Giữ ed có sẵn; với file legacy dùng đúng quy tắc archive hiện có."""
    if it.get("ed") in archive.TEN_PHIEN:
        return str(it["ed"])
    editions = goi.get("editions") or {}
    if not editions:
        # Đây là quy tắc của archive.chuan_hoa_ngay_cu: file cũ chưa có ed
        # được gán theo giờ tổng hợp, không tự ý chia nhỏ theo từng tin.
        return archive.phien_tu_gio(goi.get("generated_at", ""))
    if len(editions) == 1:
        return next(iter(editions))
    # File đã có hai phiên nhưng một tin thiếu nhãn: giờ bài viết là manh mối
    # duy nhất không cần đoán lại toàn bộ file.
    return _phien_tu_gio_bai(it) or archive.phien_tu_gio(goi.get("generated_at", ""))


def _tin_nguon(goi: Dict[str, Any], muc: Dict[str, Any], nguon: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(nguon, dict):
        raise ImportErrorData(f"Tin không phải object trong mục {muc.get('id')!r}")
    if not str(nguon.get("title") or "").strip():
        raise ImportErrorData(f"Tin thiếu title trong mục {muc.get('id')!r}: {nguon!r}"[:500])
    if archive.la_tin_rac(nguon):
        raise ImportErrorData(f"Tin rác placeholder trong mục {muc.get('id')!r}: {nguon.get('title')!r}")
    it = copy.deepcopy(nguon)
    it["ed"] = _phien_nguon(goi, it)
    if it["ed"] not in archive.TEN_PHIEN:
        raise ImportErrorData(f"Không suy ra được phiên cho tin {it.get('title')!r}")

    # Không ghi đè nhãn review đã có trong nguồn; chỉ điền nhãn còn thiếu cho
    # bản nhập mới theo chính sách shadow hiện tại của dự án.
    if not it.get("loc") or not it.get("loc_ly_do"):
        danh_gia = signal_filter.phan_loai(it)
        if not it.get("lane") and danh_gia.get("lane"):
            it["lane"] = danh_gia["lane"]
        if not it.get("loc"):
            it["loc"] = danh_gia["decision"]
        if not it.get("loc_ly_do"):
            it["loc_ly_do"] = danh_gia["reason"]
    sm.them_truong(it, str(muc.get("group") or "Trong nước"))
    return it


def _url_key(raw: Any, canonical_only: bool = False) -> str:
    """Khóa URL không phụ thuộc scheme/www/tracking; Google News có thể rỗng khi canonical."""
    raw = str(raw or "").strip()
    if not raw or raw == "#":
        return ""
    if canonical_only:
        raw = sm.chuan_hoa_url(raw)
        if not raw:
            return ""
    try:
        p = urlsplit(raw)
    except ValueError:
        return ""
    if p.scheme not in ("http", "https") or not p.netloc:
        return ""
    host = p.netloc.lower()
    for prefix in ("www.", "amp."):
        if host.startswith(prefix):
            host = host[len(prefix):]
            break
    if canonical_only and (host == "news.google.com" or host.endswith(".news.google.com")):
        return ""
    query = urlencode(sorted(
        (k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
        if not _THAM_SO_THEO_DOI.match(k)
    ))
    path = p.path.rstrip("/") or "/"
    return host + path + (("?" + query) if query else "")


def _khoa_tin(it: Dict[str, Any]) -> Dict[str, Any]:
    links = {_url_key(it.get(k)) for k in ("link", "source_url", "canonical_url")}
    links.discard("")
    canonical = {_url_key(it.get(k), canonical_only=True) for k in ("canonical_url", "link", "source_url")}
    canonical.discard("")
    title = dedup.chuan_tieu_de(khoa_tieu_de(it.get("title")))
    source = dedup.chuan_tieu_de(it.get("source"))
    return {"links": links, "canonical": canonical, "title": title, "source": source}


class _ChiMuc:
    """Chỉ mục chống trùng trong một ngày, chỉ gồm các mục Vietnam."""

    def __init__(self) -> None:
        self.links: set[str] = set()
        self.canonical: set[str] = set()
        self.titles: Dict[str, List[Dict[str, Any]]] = {}

    def add(self, it: Dict[str, Any]) -> None:
        k = _khoa_tin(it)
        self.links.update(k["links"])
        self.canonical.update(k["canonical"])
        if k["title"]:
            self.titles.setdefault(k["title"], []).append(k)

    def match(self, it: Dict[str, Any]) -> str:
        k = _khoa_tin(it)
        if k["links"] & self.links or k["canonical"] & self.canonical:
            return "link"
        if not k["title"]:
            return ""
        # Tiêu đề đã bỏ dấu/đuôi nguồn là fallback bắt buộc ngay cả khi hai
        # bản có link khác nhau.  Đây là trường hợp CafeF/CafeBiz lặp lại cùng
        # một bài; không dùng fuzzy matching để giữ các tiêu đề gần giống.
        if self.titles.get(k["title"]):
            return "title"
        return ""


def _them_muc(final: Dict[str, Any], muc: Dict[str, Any]) -> None:
    """Chèn mục Vietnam theo CAC_MUC mà không sắp xếp lại các mục hiện có."""
    sections = final.setdefault("sections", [])
    order = {x[0]: i for i, x in enumerate(archive.CAC_MUC)}
    new_order = order[muc["id"]]
    for i, old in enumerate(sections):
        if order.get(old.get("id"), len(order)) > new_order:
            sections.insert(i, muc)
            return
    sections.append(muc)


def _edition_meta(ref: Dict[str, Any], ed: str) -> Dict[str, Any]:
    meta = copy.deepcopy((ref.get("editions") or {}).get(ed, {}) or {})
    meta.setdefault("generated_at", ref.get("generated_at", ""))
    return meta


def _kiem_tra_bao_toan(truoc: Dict[str, Any], sau: Dict[str, Any]) -> List[str]:
    """Chặn mất tin/đổi UAE, quốc tế hoặc trường cũ khi hợp nhất một ngày."""
    if not truoc:
        return []
    loi: List[str] = []
    for k, v in truoc.items():
        if k in {"sections", "editions", "schema_version"}:
            continue
        if sau.get(k) != v:
            loi.append(f"trường cấp ngày {k!r} bị đổi")
    old_editions = truoc.get("editions") or {}
    new_editions = sau.get("editions") or {}
    for ed, meta in old_editions.items():
        if new_editions.get(ed) != meta:
            loi.append(f"phiên hiện có {ed!r} bị đổi")

    old_sections = _muc_theo_id(truoc)
    new_sections = _muc_theo_id(sau)
    for mid, old in old_sections.items():
        new = new_sections.get(mid)
        if new is None:
            loi.append(f"mục {mid} bị mất")
            continue
        if mid not in VN_MUC_SET:
            if new != old:
                loi.append(f"mục không phải Vietnam {mid} bị đổi")
            continue
        old_items = old.get("items", []) or []
        new_items = new.get("items", []) or []
        if len(new_items) < len(old_items):
            loi.append(f"mục Vietnam {mid}: số tin giảm {len(old_items)} -> {len(new_items)}")
            continue
        # Import chỉ append vào cuối từng mục hiện có, nên prefix này bảo đảm
        # từng bản ghi cũ vẫn ở đúng vị trí và không bị ghi đè.
        for i, old_item in enumerate(old_items):
            new_item = new_items[i]
            for k, v in old_item.items():
                if k in sm.CAC_TRUONG_MOI and not v:
                    continue  # migration chỉ được lấp chỗ trống
                if new_item.get(k) != v:
                    loi.append(f"mục {mid} tin #{i}: trường cũ {k!r} bị đổi/mất")
    return loi


def _gop_ngay(
    ngay: str,
    ref: Dict[str, Any],
    cur: Optional[Dict[str, Any]],
    backfilled_at: str = "",
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    is_new = cur is None
    final = copy.deepcopy(cur) if cur is not None else {
        "date": ngay,
        "generated_at": ref.get("generated_at", ""),
        "editions": {},
        "tz_mediastack": ref.get("tz_mediastack", ""),
        "sections": [],
    }
    final_sections = _muc_theo_id(final)
    chi_muc = _ChiMuc()
    existing_vn = 0
    for mid in VN_MUC:
        muc = final_sections.get(mid)
        if not muc:
            continue
        for it in muc.get("items", []) or []:
            chi_muc.add(it)
            existing_vn += 1

    added_by_muc: Dict[str, List[Dict[str, Any]]] = {mid: [] for mid in VN_MUC}
    used_editions: set[str] = set()
    stats: Dict[str, Any] = {
        "date": ngay,
        "new_file": is_new,
        "source": 0,
        "existing_vn": existing_vn,
        "added": 0,
        "duplicate_link": 0,
        "duplicate_title": 0,
        "legacy_ed_inferred": 0,
    }

    ref_sections = _muc_theo_id(ref)
    for mid in VN_MUC:
        muc = ref_sections.get(mid)
        if not muc:
            continue
        for nguon in muc.get("items", []) or []:
            stats["source"] += 1
            if not nguon.get("ed") or nguon.get("ed") not in archive.TEN_PHIEN:
                stats["legacy_ed_inferred"] += 1
            it = _tin_nguon(ref, muc, nguon)
            match = chi_muc.match(it)
            if match:
                stats["duplicate_link" if match == "link" else "duplicate_title"] += 1
                continue
            added_by_muc[mid].append(it)
            chi_muc.add(it)
            used_editions.add(it["ed"])
            stats["added"] += 1

    # Thêm vào cuối mục hiện có để giữ thứ tự/ưu tiên của bản ghi đã duyệt.
    for mid in VN_MUC:
        moi = added_by_muc[mid]
        if not moi:
            continue
        muc = final_sections.get(mid)
        if muc is None:
            ref_muc = ref_sections[mid]
            muc = {
                "id": mid,
                "group": ref_muc.get("group") or "Trong nước",
                "title": ref_muc.get("title") or next(x[2] for x in archive.CAC_MUC if x[0] == mid),
                "items": [],
            }
            _them_muc(final, muc)
            final_sections[mid] = muc
        muc.setdefault("items", []).extend(moi)

    # Với file mới, chỉ tạo phiên thực sự có tin Vietnam.  Với file cũ, giữ
    # nguyên mọi phiên hiện có và chỉ thêm phiên mới từ bản nhập.
    editions = final.setdefault("editions", {})
    for ed in archive.THU_TU_PHIEN:
        if ed not in used_editions:
            continue
        if ed not in editions:
            editions[ed] = _edition_meta(ref, ed)
            if backfilled_at:
                editions[ed]["backfilled_at"] = backfilled_at
    if is_new:
        # Giữ thứ tự sáng -> chiều trong object, không phụ thuộc thứ tự nguồn.
        final["editions"] = {ed: editions[ed] for ed in archive.THU_TU_PHIEN if ed in editions}
        if backfilled_at:
            final["backfilled_at"] = backfilled_at

    # Migration chỉ chạm các mục Vietnam.  Không gọi di_cu_ngay() trên toàn
    # file vì nó có thể thêm trường vào UAE/quốc tế hiện có.
    for mid in VN_MUC:
        muc = final_sections.get(mid)
        if not muc:
            continue
        for it in muc.get("items", []) or []:
            sm.them_truong(it, "Trong nước")
    final["schema_version"] = sm.PHIEN_BAN_SCHEMA

    if cur is not None:
        loi = _kiem_tra_bao_toan(cur, final)
        if loi:
            raise ImportErrorData(f"{ngay}: " + "; ".join(loi[:10]))
    stats["final_vn"] = sum(
        len(m.get("items", []) or []) for m in final.get("sections", []) if m.get("id") in VN_MUC_SET
    )
    stats["final_total"] = sum(len(m.get("items", []) or []) for m in final.get("sections", []) or [])
    stats["current_total"] = sum(len(m.get("items", []) or []) for m in (cur or {}).get("sections", []) or [])
    return final, stats


def _ghi_json_tam(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, separators=(",", ":"))


def _xay_index_tam(
    final_data: Dict[str, Dict[str, Any]], pdf_dir: Path,
) -> Dict[str, Any]:
    """Dựng index từ staging, chỉ đọc PDF thật; dry-run không đụng kho."""
    with tempfile.TemporaryDirectory(prefix="vietnam-history-index-") as tmp:
        stage = Path(tmp) / "data"
        stage.mkdir()
        for ngay, goi in final_data.items():
            _ghi_json_tam(stage / f"{ngay}.json", goi)
        old_data, old_pdf = archive.DATA_DIR, archive.PDF_DIR
        try:
            archive.DATA_DIR = str(stage)
            archive.PDF_DIR = str(pdf_dir)
            archive.xay_lai_index(migrar_pdf=False)
        finally:
            archive.DATA_DIR, archive.PDF_DIR = old_data, old_pdf
        return json.loads((stage / "index.json").read_text(encoding="utf-8"))


def _ghi_ket_qua(
    data_dir: Path,
    original: Dict[str, Dict[str, Any]],
    final_data: Dict[str, Dict[str, Any]],
    index: Dict[str, Any],
) -> Dict[str, int]:
    """Ghi atomic từng file và rollback nếu một lần ghi thất bại."""
    changed = [ngay for ngay in final_data if final_data[ngay] != original.get(ngay)]
    targets: Dict[Path, Any] = {data_dir / f"{ngay}.json": final_data[ngay] for ngay in changed}
    index_path = data_dir / "index.json"
    if not index_path.exists() or json.loads(index_path.read_text(encoding="utf-8")) != index:
        targets[index_path] = index
    backups: Dict[Path, Optional[bytes]] = {}
    written: List[Path] = []
    try:
        for path, value in targets.items():
            backups[path] = path.read_bytes() if path.exists() else None
            tmp = path.with_name(path.name + ".tmp")
            _ghi_json_tam(tmp, value)
            os.replace(tmp, path)
            written.append(path)
    except Exception:
        for path in written:
            old = backups[path]
            if old is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(old)
        raise
    return {"files_written": len(changed), "index_written": int(index_path in targets)}


def _chuan_hoa_backfilled_at(value: str) -> str:
    if not value:
        return ""
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            raise ValueError("cần múi giờ")
        return dt.astimezone(timezone.utc).isoformat(timespec="seconds")
    except ValueError as e:
        raise ImportErrorData(f"--backfilled-at không hợp lệ: {value!r}") from e


def nhap_kho(
    reference: Any,
    data_dir: Any = archive.DATA_DIR,
    pdf_dir: Any = archive.PDF_DIR,
    ghi: bool = False,
    tu_ngay: str = "",
    den_ngay: str = "",
    backfilled_at: str = "",
) -> Dict[str, Any]:
    """Đọc, đối chiếu và tùy chọn ghi kho; trả về thống kê để in/kiểm thử."""
    ref_dir = _thu_muc_data(reference)
    kho_dir = Path(data_dir).expanduser().resolve()
    pdf_path = Path(pdf_dir).expanduser().resolve()
    backfilled_at = _chuan_hoa_backfilled_at(backfilled_at)
    if tu_ngay and den_ngay and tu_ngay > den_ngay:
        raise ImportErrorData("tu_ngay phải nhỏ hơn hoặc bằng den_ngay")

    original: Dict[str, Dict[str, Any]] = {}
    for p in _doc_files(kho_dir) if kho_dir.exists() else []:
        original[p.stem] = _doc_json(p)
    final_data = copy.deepcopy(original)
    theo_ngay: List[Dict[str, Any]] = []
    ref_files = _doc_files(ref_dir)
    for p in ref_files:
        ngay = p.stem
        if tu_ngay and ngay < tu_ngay or den_ngay and ngay > den_ngay:
            continue
        ref = _doc_json(p)
        ref_sections = _muc_theo_id(ref)
        if not any(mid in ref_sections for mid in VN_MUC):
            continue
        final, stats = _gop_ngay(ngay, ref, original.get(ngay), backfilled_at=backfilled_at)
        final_data[ngay] = final
        theo_ngay.append(stats)

    index = _xay_index_tam(final_data, pdf_path)
    current_non_vn = sum(
        len(m.get("items", []) or []) for goi in original.values() for m in goi.get("sections", []) or []
        if m.get("id") not in VN_MUC_SET
    )
    final_non_vn = sum(
        len(m.get("items", []) or []) for goi in final_data.values() for m in goi.get("sections", []) or []
        if m.get("id") not in VN_MUC_SET
    )
    if current_non_vn != final_non_vn:
        raise ImportErrorData(f"Số tin không phải Vietnam changed: {current_non_vn} -> {final_non_vn}")

    stats: Dict[str, Any] = {
        "mode": "apply" if ghi else "dry_run",
        "reference": str(ref_dir),
        "data_dir": str(kho_dir),
        "reference_files": len(ref_files),
        "selected_files": len(theo_ngay),
        "current_files": len(original),
        "new_files": sum(x["new_file"] for x in theo_ngay),
        "source_items": sum(x["source"] for x in theo_ngay),
        "added": sum(x["added"] for x in theo_ngay),
        "duplicate_link": sum(x["duplicate_link"] for x in theo_ngay),
        "duplicate_title": sum(x["duplicate_title"] for x in theo_ngay),
        "legacy_ed_inferred": sum(x["legacy_ed_inferred"] for x in theo_ngay),
        "final_files": len(final_data),
        "final_items": sum(x["final_total"] for x in theo_ngay) + sum(
            sum(len(m.get("items", []) or []) for m in goi.get("sections", []) or [])
            for ngay, goi in final_data.items() if ngay not in {x["date"] for x in theo_ngay}
        ),
        "non_vn_items_preserved": final_non_vn,
        "pdf_copied": 0,
        "pdf_note": "PDF không được chép/xóa; dựng lại từ kho hợp nhất nếu cần.",
        "days": theo_ngay,
    }
    if ghi:
        stats.update(_ghi_ket_qua(kho_dir, original, final_data, index))
    return stats


def _in_bao_cao(stats: Dict[str, Any]) -> None:
    print(f"\n{'APPLY' if stats['mode'] == 'apply' else 'DRY RUN — no files written'}")
    print(f"Reference: {stats['reference']}")
    print(f"Selected reference days: {stats['selected_files']}; new days: {stats['new_files']}")
    print("date        source  existing  added  dup-link  dup-title  legacy-ed  final")
    for d in stats["days"]:
        print(f"{d['date']}  {d['source']:6d}  {d['existing_vn']:8d}  {d['added']:5d}  "
              f"{d['duplicate_link']:8d}  {d['duplicate_title']:9d}  {d['legacy_ed_inferred']:9d}  {d['final_total']:5d}")
    print("\nSummary:")
    for key in ("source_items", "added", "duplicate_link", "duplicate_title", "legacy_ed_inferred",
                "final_files", "final_items", "non_vn_items_preserved", "pdf_copied"):
        print(f"  {key}: {stats[key]}")
    if stats["mode"] == "apply":
        print(f"  files_written: {stats['files_written']}; index_written: {stats['index_written']}")
    else:
        print("  No JSON, index, or PDF was written.")
    print("  " + stats["pdf_note"])


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--reference", required=True, help="Repo tham chiếu hoặc thư mục docs/data")
    ap.add_argument("--data-dir", default=archive.DATA_DIR, help="Kho đích (mặc định docs/data)")
    ap.add_argument("--pdf-dir", default=archive.PDF_DIR, help="Thư mục PDF chỉ đọc khi dựng index")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true", help="Chỉ in kế hoạch, không ghi")
    g.add_argument("--apply", action="store_true", help="Ghi sau khi kiểm tra bất biến")
    ap.add_argument("--tu-ngay", default="", help="Ngày bắt đầu YYYY-MM-DD")
    ap.add_argument("--den-ngay", default="", help="Ngày kết thúc YYYY-MM-DD")
    ap.add_argument("--backfilled-at", default="", help="ISO 8601 có múi giờ cho file mới; mặc định không thêm")
    args = ap.parse_args(argv)
    try:
        stats = nhap_kho(
            args.reference, data_dir=args.data_dir, pdf_dir=args.pdf_dir, ghi=args.apply,
            tu_ngay=args.tu_ngay, den_ngay=args.den_ngay, backfilled_at=args.backfilled_at,
        )
    except (ImportErrorData, OSError, ValueError) as e:
        print(f"LỖI: {e}", file=sys.stderr)
        return 2
    _in_bao_cao(stats)
    return 0


if __name__ == "__main__":
    sys.exit(main())

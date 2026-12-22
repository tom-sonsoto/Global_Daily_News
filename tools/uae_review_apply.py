# -*- coding: utf-8 -*-
"""Reconcile and apply an explicitly reviewed UAE metadata backfill.

This module is deliberately separate from the normal live collector.  A review
file is an allow-list, not a request to run the editorial filter again.  Fresh
publisher metadata must reconcile to every approved ``keep`` row before the
writer is called.  ``remove`` and ``edit`` rows are never write instructions.

The writer appends only missing approved records.  Existing item dictionaries
are kept as prefixes of their sections, so the general archive merge (which can
fill blanks or combine similar records) is not used for a reviewed apply.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from zoneinfo import ZoneInfo

import archive
import uae_sources as us

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
DECISIONS = {"keep", "remove", "edit"}


class ReviewError(ValueError):
    """The review or its fresh-metadata reconciliation is not safe to apply."""


def _iso(value: Any) -> Optional[datetime]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(timezone.utc)


def _day_vn(value: Any) -> str:
    dt = _iso(value)
    return dt.astimezone(VN_TZ).date().isoformat() if dt else ""


def _same_instant(left: Any, right: Any) -> bool:
    a, b = _iso(left), _iso(right)
    return a is not None and b is not None and a == b


def publication_timestamp(row: Dict[str, Any]) -> str:
    """Prefer the review's verified precise first-publication timestamp."""
    return row.get("verified_first_published_at") or row["published_at"]


def _check_range(value: Iterable[str], label: str) -> List[str]:
    days = list(value)
    if len(days) != 2:
        raise ReviewError(f"{label} must contain two ISO dates")
    try:
        start = datetime.strptime(days[0], "%Y-%m-%d").date()
        end = datetime.strptime(days[1], "%Y-%m-%d").date()
    except (TypeError, ValueError) as exc:
        raise ReviewError(f"{label} contains an invalid ISO date") from exc
    if start > end:
        raise ReviewError(f"{label} is reversed")
    return days


def load_review(path: os.PathLike | str) -> Dict[str, Any]:
    """Load and validate the review manifest before any network or write."""
    with open(path, encoding="utf-8") as handle:
        plan = json.load(handle)
    if plan.get("kind") != "uae_original_candidate_review":
        raise ReviewError("not a UAE original-candidate review file")
    rows = plan.get("rows")
    if not isinstance(rows, list) or not rows:
        raise ReviewError("review has no rows")
    coverage = plan.get("coverage") or {}
    if coverage.get("expected") != len(rows) or coverage.get("reviewed") != len(rows):
        raise ReviewError("review coverage is incomplete")
    source_range = _check_range((plan.get("source") or {}).get("range") or [], "source range")
    _check_range((plan.get("scope") or {}).get("requested_range") or [], "requested range")
    if (plan.get("scope") or {}).get("metadata_only") is not True:
        raise ReviewError("review is not metadata-only")
    if (plan.get("scope") or {}).get("full_text_retrieved") is not False:
        raise ReviewError("full-text retrieval is not approved")
    if (plan.get("scope") or {}).get("content_rights") != "metadata_only":
        raise ReviewError("review content rights are not metadata_only")

    seen_indices = set()
    seen_day_ids = set()
    seen_day_links = set()
    counts = {key: 0 for key in DECISIONS}
    for expected_index, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ReviewError(f"row {expected_index} is not an object")
        index = row.get("review_index")
        if index != expected_index or index in seen_indices:
            raise ReviewError(f"invalid review index at row {expected_index}")
        seen_indices.add(index)
        day = row.get("day")
        try:
            datetime.strptime(day, "%Y-%m-%d")
        except (TypeError, ValueError) as exc:
            raise ReviewError(f"row {index} has an invalid day") from exc
        if not source_range[0] <= day <= source_range[1]:
            raise ReviewError(f"row {index} is outside the source range")
        for field in ("story_id", "link", "source", "title", "published_at", "decision", "reason"):
            if not row.get(field):
                raise ReviewError(f"row {index} lacks {field}")
        if row["decision"] not in DECISIONS:
            raise ReviewError(f"row {index} has an unknown decision")
        if row.get("content_rights") != "metadata_only" or row.get("full_text_retrieved") is not False:
            raise ReviewError(f"row {index} is not metadata-only")
        if _day_vn(row["published_at"]) != row.get("first_publication_date_vn"):
            raise ReviewError(f"row {index} has an inconsistent VN publication day")
        if _day_vn(row["published_at"]) != day:
            raise ReviewError(f"row {index} is assigned to the wrong day")
        if not _iso(row["published_at"]):
            raise ReviewError(f"row {index} lacks a verified publication timestamp")
        if row.get("verified_first_published_at"):
            if not _iso(row["verified_first_published_at"]) or _day_vn(row["verified_first_published_at"]) != day:
                raise ReviewError(f"row {index} has an invalid verified first-publication timestamp")
        day_id, day_link = (day, row["story_id"]), (day, row["link"])
        if day_id in seen_day_ids or day_link in seen_day_links:
            raise ReviewError(f"row {index} duplicates an exact day+ID/link key")
        seen_day_ids.add(day_id)
        seen_day_links.add(day_link)
        counts[row["decision"]] += 1
        if row["decision"] == "edit":
            edit = row.get("edit") or {}
            if edit.get("include_before_edit") is not False:
                raise ReviewError(f"row {index} edit must remain excluded before repair")
    expected_counts = coverage.get("decision_counts") or {}
    if any(expected_counts.get(key) != counts[key] for key in DECISIONS):
        raise ReviewError("review decision counts do not match its rows")
    for target in plan.get("target_business_stories") or []:
        matches = [row for row in rows if row["story_id"] == target.get("story_id")]
        if len(matches) != 1 or matches[0]["decision"] != "keep" or target.get("decision") != "keep":
            raise ReviewError("a target business story is not approved keep")
        row = matches[0]
        if target.get("verified_first_published_at") != row.get("verified_first_published_at"):
            raise ReviewError("target business story timestamp does not match its review row")
        if target.get("report_published_at") != row["published_at"]:
            raise ReviewError("target business story report timestamp does not match its review row")
    return plan


def approved_rows(plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [row for row in plan["rows"] if row["decision"] == "keep"]


def item_day(item: Dict[str, Any]) -> str:
    if item.get("_ngay_muc"):
        return str(item["_ngay_muc"])
    if item.get("time_precision") == "date" and item.get("published_date"):
        return str(item["published_date"])
    return _day_vn(item.get("published_at"))


def matching_rows(item: Dict[str, Any], rows_by_day: Dict[str, List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """Match only exact day+story ID or day+link; never fuzzy title matching."""
    day = item_day(item)
    matches = [
        row for row in rows_by_day.get(day, [])
        if (item.get("story_id") and item.get("story_id") == row.get("story_id"))
        or (item.get("link") and item.get("link") == row.get("link"))
    ]
    if len({row["review_index"] for row in matches}) > 1:
        raise ReviewError(f"fresh metadata matches multiple review rows on {day}")
    return matches


def _canonical_item(fresh: Dict[str, Any], row: Dict[str, Any], plan: Dict[str, Any]) -> Dict[str, Any]:
    """Use fresh descriptive metadata but the reviewed identity/time fields."""
    item = {key: copy.deepcopy(value) for key, value in fresh.items() if not key.startswith("_")}
    for field in ("story_id", "link", "source", "title", "published_date", "updated_at"):
        item[field] = row.get(field, "")
    published = publication_timestamp(row)
    item["published_at"] = published
    item["time"] = us.sang_gio_vn(published)
    if row.get("verified_first_published_at"):
        item["verified_first_published_at"] = row["verified_first_published_at"]
        item["report_published_at"] = row["published_at"]
    item["title_en"] = row["title"]
    item["time_basis"] = row.get("effective_time_basis") or "published"
    item["content_rights"] = "metadata_only"
    item["loc"] = "keep"
    item["loc_ly_do"] = "review_file_keep"
    item["review_decision"] = "keep"
    item["review_reason"] = row["reason"]
    item["review_index"] = row["review_index"]
    item["review_source_run_id"] = (plan.get("source") or {}).get("run_id")
    return item


def _stored_matches(document: Optional[Dict[str, Any]], row: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not document:
        return []
    found = []
    for section in document.get("sections") or []:
        for old in section.get("items") or []:
            if not isinstance(old, dict):
                continue
            if (old.get("story_id") and old.get("story_id") == row.get("story_id")) or (
                old.get("link") and old.get("link") == row.get("link")
            ):
                found.append(old)
    return found


def _load_day(data_dir: os.PathLike | str, day: str) -> Optional[Dict[str, Any]]:
    path = Path(data_dir) / f"{day}.json"
    if not path.exists():
        return None
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def reconcile(
    plan: Dict[str, Any],
    collected_by_day: Dict[str, List[Dict[str, Any]]],
    data_dir: os.PathLike | str,
) -> Dict[str, Any]:
    """Return canonical items and a complete/missing audit without writing."""
    rows = approved_rows(plan)
    rows_by_day: Dict[str, List[Dict[str, Any]]] = {}
    for row in rows:
        rows_by_day.setdefault(row["day"], []).append(row)

    selected_by_day: Dict[str, List[Dict[str, Any]]] = {day: [] for day in rows_by_day}
    write_by_day: Dict[str, List[Dict[str, Any]]] = {day: [] for day in rows_by_day}
    row_by_index = {row["review_index"]: row for row in rows}
    selected_indices = set()
    missing: List[Dict[str, Any]] = []
    invalid: List[Dict[str, Any]] = []
    ignored_invalid: List[Dict[str, Any]] = []
    already_present: List[Dict[str, Any]] = []
    documents = {day: _load_day(data_dir, day) for day in rows_by_day}

    for row in rows:
        candidates: List[Dict[str, Any]] = []
        row_invalid: List[Dict[str, Any]] = []
        for fresh in collected_by_day.get(row["day"], []):
            try:
                matches = matching_rows(fresh, rows_by_day)
            except ReviewError as exc:
                row_invalid.append({"review_index": row["review_index"], "reason": str(exc)})
                continue
            if row not in matches:
                continue
            reasons = []
            # A changed URL is not silently repaired: the review's exact link
            # is the allow-list key.  Sitemap IDs may differ, but the link and
            # original publication instant must still agree.
            if fresh.get("link") != row["link"]:
                reasons.append("link_changed")
            fresh_matches_report = _same_instant(fresh.get("published_at"), row["published_at"])
            fresh_matches_verified = bool(row.get("verified_first_published_at")) and _same_instant(
                fresh.get("published_at"), row["verified_first_published_at"]
            )
            if not (fresh_matches_report or fresh_matches_verified):
                reasons.append("original_publication_timestamp_changed_or_missing")
            if fresh.get("source") and fresh.get("source") != row["source"]:
                reasons.append("publisher_changed")
            if reasons:
                row_invalid.append({
                    "review_index": row["review_index"], "story_id": row["story_id"],
                    "reasons": reasons,
                })
            else:
                candidates.append(fresh)
        if not candidates:
            invalid.extend(row_invalid)
            missing.append({
                "review_index": row["review_index"], "day": row["day"],
                "story_id": row["story_id"], "link": row["link"],
                "reason": "no fresh publisher metadata reconciles to the approved key",
            })
            continue
        if row_invalid:
            ignored_invalid.extend(row_invalid)
        # Prefer an exact story-ID/API match and then useful metadata.  The
        # reviewed identity fields are restored by _canonical_item either way.
        fresh = max(candidates, key=lambda item: (
            item.get("story_id") == row["story_id"],
            bool(item.get("summary_en") or item.get("summary")),
        ))
        canonical = _canonical_item(fresh, row, plan)
        selected_by_day[row["day"]].append(canonical)
        selected_indices.add(row["review_index"])
        stored = _stored_matches(documents[row["day"]], row)
        if stored:
            already_present.append({
                "review_index": row["review_index"], "story_id": row["story_id"],
                "stored_story_ids": sorted({str(x.get("story_id") or "") for x in stored}),
            })
        else:
            write_by_day[row["day"]].append(canonical)

    # Every approved row must have exactly one selected canonical item.  This
    # also protects against an accidental duplicate match in future adapters.
    if len(selected_indices) + len(missing) != len(rows):
        raise ReviewError("internal reconciliation did not account for every approved row")
    for day_items in list(selected_by_day.values()) + list(write_by_day.values()):
        day_items.sort(key=lambda item: (item.get("published_at") or "", item.get("story_id") or ""), reverse=True)
    report = {
        "review_file_kind": plan.get("kind"),
        "source_run_id": (plan.get("source") or {}).get("run_id"),
        "source_range": (plan.get("source") or {}).get("range"),
        "requested_range": (plan.get("scope") or {}).get("requested_range"),
        "expected_keep": len(rows),
        "matched_keep": len(selected_indices),
        "complete": not missing and not invalid,
        "missing": missing,
        "invalid": invalid,
        "ignored_invalid": ignored_invalid,
        "already_present": already_present,
        "to_add": sum(len(items) for items in write_by_day.values()),
        "by_day": {
            day: {"approved": len(items), "to_add": len(write_by_day.get(day, []))}
            for day, items in sorted(selected_by_day.items())
        },
        "pending_edit_rows": [
            row["review_index"] for row in plan["rows"] if row["decision"] == "edit"
        ],
        "remove_rows_not_written": sum(row["decision"] == "remove" for row in plan["rows"]),
        "dec_21_policy": "outside the original candidate range; existing records are preserved, not added from fresh metadata",
    }
    return {
        "report": report,
        "selected_by_day": selected_by_day,
        "write_by_day": write_by_day,
        "rows_by_index": row_by_index,
    }


def _empty_document(day: str) -> Dict[str, Any]:
    return {
        "date": day, "generated_at": "", "editions": {}, "tz_mediastack": "",
        "sections": [
            {"id": section_id, "group": group, "title": title, "items": []}
            for section_id, group, title in archive.CAC_MUC
        ],
    }


def _edition(document: Optional[Dict[str, Any]], requested: Optional[str]) -> str:
    if requested in archive.TEN_PHIEN:
        return requested
    editions = (document or {}).get("editions") or {}
    if "chieu" in editions:
        return "chieu"
    if "sang" in editions:
        return "sang"
    if document:
        return archive.phien_tu_gio(document.get("generated_at", ""))
    return archive.phien_hien_tai()


def _sha256(path: Path) -> str:
    if not path.exists():
        return ""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _assert_old_items_preserved(old: Dict[str, Any], new: Dict[str, Any]) -> None:
    old_sections = old.get("sections") or []
    new_sections = {section.get("id"): section for section in new.get("sections") or []}
    for old_section in old_sections:
        new_section = new_sections.get(old_section.get("id"))
        if new_section is None:
            raise ReviewError(f"section {old_section.get('id')} was removed")
        old_items = old_section.get("items") or []
        new_items = new_section.get("items") or []
        if new_items[:len(old_items)] != old_items:
            raise ReviewError(f"existing items in section {old_section.get('id')} were changed")


def apply_reviewed(
    plan: Dict[str, Any],
    reconciliation: Dict[str, Any],
    data_dir: os.PathLike | str,
    backfilled_at: str,
    edition: Optional[str] = None,
    preserve_days: Iterable[str] = (),
) -> Dict[str, Any]:
    """Append reconciled missing items and verify all old items are intact."""
    report = reconciliation["report"]
    if not report["complete"] or report["missing"] or report["invalid"]:
        raise ReviewError("refusing to write before fresh metadata reconciliation is complete")
    # Validate the timestamp independently of the collector's formatting.
    try:
        parsed_backfill = _iso(backfilled_at)
    except Exception as exc:
        raise ReviewError("invalid backfilled_at") from exc
    if parsed_backfill is None:
        raise ReviewError("backfilled_at must include a timezone")

    data_dir = Path(data_dir)
    write_by_day = reconciliation["write_by_day"]
    rows_by_index = reconciliation["rows_by_index"]
    documents: Dict[str, Dict[str, Any]] = {}
    old_documents: Dict[str, Dict[str, Any]] = {}
    editions: Dict[str, str] = {}
    added_by_day: Dict[str, int] = {}
    for day, items in sorted(write_by_day.items()):
        if not items:
            continue
        path = data_dir / f"{day}.json"
        old = _load_day(data_dir, day)
        old_documents[day] = copy.deepcopy(old) if old else {}
        new = copy.deepcopy(old) if old else _empty_document(day)
        ed = _edition(old, edition)
        editions[day] = ed
        section = next((x for x in new.get("sections") or [] if x.get("id") == "uae-news"), None)
        if section is None:
            section = next(
                {"id": sid, "group": group, "title": title, "items": []}
                for sid, group, title in archive.CAC_MUC if sid == "uae-news"
            )
            new.setdefault("sections", []).append(section)
        section.setdefault("items", [])
        for fresh in items:
            row = rows_by_index[fresh["review_index"]]
            new_item = archive.chuan_hoa_tin_uae_khi_ghi(copy.deepcopy(fresh))
            new_item["ed"] = ed
            new_item["backfilled_at"] = backfilled_at
            # schema_migration adds only missing standard fields; it cannot
            # overwrite the reviewed link or original publication timestamp.
            from schema_migration import them_truong
            them_truong(new_item, "Quốc tế")
            new_item["story_id"] = row["story_id"]
            new_item["link"] = row["link"]
            new_item["published_at"] = publication_timestamp(row)
            if row.get("verified_first_published_at"):
                new_item["verified_first_published_at"] = row["verified_first_published_at"]
                new_item["report_published_at"] = row["published_at"]
            new_item["content_rights"] = "metadata_only"
            section["items"].append(new_item)
        if old:
            _assert_old_items_preserved(old, new)
        new.setdefault("editions", {})[ed] = dict(new.get("editions", {}).get(ed) or {})
        new["editions"][ed]["backfilled_at"] = backfilled_at
        new["backfilled_at"] = backfilled_at
        if not new.get("generated_at"):
            new["generated_at"] = backfilled_at
        documents[day] = new
        added_by_day[day] = len(items)

    preserve_days = list(preserve_days)
    preserve_before = {day: _sha256(data_dir / f"{day}.json") for day in preserve_days}
    # Stage every changed document before replacing any original.
    staged: List[Tuple[Path, Path]] = []
    try:
        for day, document in documents.items():
            destination = data_dir / f"{day}.json"
            data_dir.mkdir(parents=True, exist_ok=True)
            temporary = destination.with_suffix(destination.suffix + ".review-tmp")
            with temporary.open("w", encoding="utf-8") as handle:
                json.dump(document, handle, ensure_ascii=False, separators=(",", ":"))
            staged.append((temporary, destination))
        for temporary, destination in staged:
            os.replace(temporary, destination)
    finally:
        for temporary, _ in staged:
            if temporary.exists():
                temporary.unlink()
    preserve_after = {day: _sha256(data_dir / f"{day}.json") for day in preserve_days}
    if preserve_before != preserve_after:
        raise ReviewError("a day outside the reviewed write set changed")
    return {
        "added": sum(added_by_day.values()),
        "added_by_day": added_by_day,
        "days": sorted(added_by_day),
        "editions": editions,
        "already_present": len(report["already_present"]),
        "preserved_days": preserve_days,
    }

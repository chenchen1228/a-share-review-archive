#!/usr/bin/env python3
"""Directly merge a daily A-share review packet into docs/ and publish via GitHub Pages.

Replaces the legacy chatgpt.site mirror sync so T3 Code is the direct publisher of
https://chenchen1228.github.io/a-share-review-archive/.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Shanghai")
SNAPSHOT_RE = re.compile(
    r'(<script\b[^>]*\bid="data-app-reviewed-snapshot"[^>]*>)(.*?)(</script>)',
    re.S,
)
REQUIRED_QUERIES = (
    "reports",
    "industry_flows",
    "indices",
    "market_summary",
    "wolf_evidence",
    "indicator_table",
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def extract_dates(snapshot: dict) -> list[str]:
    rows = snapshot.get("queries", {}).get("reports", {}).get("rows", [])
    return sorted({str(r["review_date"]) for r in rows if r.get("review_date")})


def count_rows(snapshot: dict) -> int:
    return sum(
        len(q.get("rows", []))
        for q in snapshot.get("queries", {}).values()
        if isinstance(q, dict)
    )


def validate_report_visuals(report: dict) -> None:
    date = report.get("review_date", "?")
    v = report.get("visuals")
    if not isinstance(v, dict):
        return
    wt = v.get("wave_trend")
    if wt is not None:
        if not isinstance(wt, dict):
            raise ValueError(f"{date}: visuals.wave_trend must be an object")
        frames = wt.get("frames")
        if not isinstance(frames, list) or not frames:
            raise ValueError(f"{date}: visuals.wave_trend.frames must be a non-empty list")
        if not isinstance(wt.get("phases"), list):
            raise ValueError(f"{date}: visuals.wave_trend.phases must be a list")
        if not isinstance(wt.get("key_levels"), list):
            raise ValueError(f"{date}: visuals.wave_trend.key_levels must be a list")
    sm = v.get("supplemental_market")
    if isinstance(sm, dict):
        ty = sm.get("treasury_yields")
        if isinstance(ty, dict) and ty.get("cards"):
            if not isinstance(ty.get("history"), list):
                raise ValueError(f"{date}: visuals.supplemental_market.treasury_yields.history must be a list")
            if not isinstance(ty.get("conclusion"), dict):
                raise ValueError(f"{date}: visuals.supplemental_market.treasury_yields.conclusion must be an object")
            if not isinstance(ty.get("source"), dict) or not ty["source"].get("url"):
                raise ValueError(f"{date}: visuals.supplemental_market.treasury_yields.source.url is required")
    oi = v.get("opening_impact")
    if isinstance(oi, dict):
        for field in ("drivers", "scenarios", "timeline"):
            if field in oi and not isinstance(oi[field], list):
                raise ValueError(f"{date}: visuals.opening_impact.{field} must be a list")


def validate_docs(docs_dir: Path) -> dict:
    snap_path = docs_dir / "snapshot.json"
    html_path = docs_dir / "index.html"
    if not snap_path.exists() or not html_path.exists():
        raise RuntimeError(f"Missing snapshot.json or index.html in {docs_dir}")
    snap_raw = snap_path.read_bytes()
    snapshot = json.loads(snap_raw.decode("utf-8"))
    html_raw = html_path.read_text(encoding="utf-8")
    m = SNAPSHOT_RE.search(html_raw)
    if not m:
        raise RuntimeError("Missing data-app-reviewed-snapshot script tag in docs/index.html")
    embedded = json.loads(m.group(2))
    if embedded != snapshot:
        raise RuntimeError("Embedded snapshot in docs/index.html does not match docs/snapshot.json")
    for qid in REQUIRED_QUERIES:
        if qid not in snapshot.get("queries", {}):
            raise RuntimeError(f"Missing required query '{qid}' in snapshot.json")
    dates = extract_dates(snapshot)
    return {
        "dates_count": len(dates),
        "first_date": dates[0] if dates else None,
        "latest_date": dates[-1] if dates else None,
        "row_count": count_rows(snapshot),
        "snapshot_sha256": sha256_bytes(snap_raw),
        "html_sha256": sha256_bytes(html_raw.encode("utf-8")),
    }


def merge_packet(docs_dir: Path, packet: dict, allow_replace: bool = True) -> dict:
    review_date = str(packet.get("review_date") or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", review_date):
        raise ValueError("packet.review_date must be YYYY-MM-DD")

    queries_payload = packet.get("queries")
    if not isinstance(queries_payload, dict):
        raise ValueError("packet.queries must be an object")

    for qid in REQUIRED_QUERIES:
        rows = queries_payload.get(qid)
        if not isinstance(rows, list):
            raise ValueError(f"packet.queries.{qid} must be a list")
        if qid == "reports" and len(rows) != 1:
            raise ValueError("packet.queries.reports must contain exactly 1 row for review_date")
        if qid == "reports":
            validate_report_visuals(rows[0])
        if qid == "indicator_table" and len(rows) != 14:
            raise ValueError("packet.queries.indicator_table must contain 14 indicator rows")
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError(f"packet.queries.{qid} rows must be objects")
            row.setdefault("review_date", review_date)
            if row["review_date"] != review_date:
                raise ValueError(
                    f"Row review_date mismatch in {qid}: {row['review_date']} != {review_date}"
                )

    snap_path = docs_dir / "snapshot.json"
    html_path = docs_dir / "index.html"
    manifest_path = docs_dir / "mirror-manifest.json"
    history_dir = docs_dir / "history"
    history_dir.mkdir(parents=True, exist_ok=True)

    snapshot = json.loads(snap_path.read_text(encoding="utf-8"))
    prior_dates = set(extract_dates(snapshot))
    if review_date in prior_dates and not allow_replace:
        raise RuntimeError(f"review_date {review_date} already exists and --no-replace was set")

    now_iso = dt.datetime.now(TZ).replace(microsecond=0).isoformat()
    snapshot["generatedAt"] = now_iso
    snapshot["buildStatus"] = "complete"

    for qid in REQUIRED_QUERIES:
        q_obj = snapshot["queries"][qid]
        existing = [r for r in q_obj.get("rows", []) if r.get("review_date") != review_date]
        existing.extend(queries_payload[qid])
        if qid == "reports":
            existing.sort(key=lambda r: str(r.get("review_date") or ""), reverse=True)
            q_obj["executedAt"] = now_iso
        q_obj["rows"] = existing

    # Ensure no historical date was dropped
    new_dates = extract_dates(snapshot)
    missing = prior_dates - set(new_dates)
    if missing:
        raise RuntimeError(f"Refusing write: historical dates would be lost: {sorted(missing)}")

    # Keep default filter date aligned with latest review_date if filters exist
    for flt in snapshot.get("filters", []):
        if isinstance(flt, dict) and flt.get("id") == "review_date":
            flt["default"] = new_dates[-1]
            flt["defaultValue"] = new_dates[-1]

    # Serialize snapshot (escape </script> defensively for inline HTML embedding)
    snap_json = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))
    snap_json_safe = snap_json.replace("</", "<\\/")
    snap_bytes = snap_json.encode("utf-8")

    html_text = html_path.read_text(encoding="utf-8")
    m = SNAPSHOT_RE.search(html_text)
    if not m:
        raise RuntimeError("Missing data-app-reviewed-snapshot tag in docs/index.html")
    new_html = html_text[: m.start(2)] + snap_json_safe + html_text[m.end(2) :]
    html_bytes = new_html.encode("utf-8")

    snap_sha = sha256_bytes(snap_bytes)
    html_sha = sha256_bytes(html_bytes)

    snap_path.write_bytes(snap_bytes)
    html_path.write_bytes(html_bytes)

    history_file = history_dir / f"snapshot-{review_date}-{snap_sha[:16]}.json"
    if not history_file.exists():
        history_file.write_bytes(snap_bytes)

    manifest = {
        "version": 2,
        "source": "t3-code-github-pages",
        "artifactId": snapshot.get("id", "dashboard:d8650926-9515-42c6-a507-4c9979168165"),
        "snapshotSha256": snap_sha,
        "mirrorHtmlSha256": html_sha,
        "generatedAt": now_iso,
        "reportDates": new_dates,
        "queryCount": len(snapshot.get("queries", {})),
        "rowCount": count_rows(snapshot),
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return {
        "review_date": review_date,
        "dates_count": len(new_dates),
        "latest_date": new_dates[-1],
        "row_count": manifest["rowCount"],
        "history_file": str(history_file),
        "snapshot_sha256": snap_sha,
    }


def git_push(repo_dir: Path, review_date: str) -> None:
    subprocess.run(["git", "-C", str(repo_dir), "add", "docs"], check=True)
    status = subprocess.check_output(
        ["git", "-C", str(repo_dir), "status", "--porcelain", "--", "docs"],
        text=True,
    ).strip()
    if not status:
        print("No changes in docs/ to commit.")
        return
    subprocess.run(
        ["git", "-C", str(repo_dir), "commit", "-m", f"Publish A-share daily review {review_date}"],
        check=True,
    )
    subprocess.run(["git", "-C", str(repo_dir), "push", "origin", "main"], check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Publish daily A-share review to GitHub Pages docs/")
    parser.add_argument("--repo", default=str(Path(__file__).resolve().parent), help="Repository root")
    parser.add_argument("--packet", help="Path to daily review JSON packet")
    parser.add_argument("--check", action="store_true", help="Only validate current docs/ integrity")
    parser.add_argument("--no-replace", action="store_true", help="Fail if review_date already exists")
    parser.add_argument("--push", action="store_true", help="Commit docs/ and push to origin main")
    args = parser.parse_args()

    repo_dir = Path(args.repo).resolve()
    docs_dir = repo_dir / "docs"

    if args.check:
        info = validate_docs(docs_dir)
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0

    if not args.packet:
        parser.error("Provide --packet <file.json> or --check")

    packet = json.loads(Path(args.packet).read_text(encoding="utf-8"))
    result = merge_packet(docs_dir, packet, allow_replace=not args.no_replace)
    verify = validate_docs(docs_dir)
    print(json.dumps({"merged": result, "verified": verify}, ensure_ascii=False, indent=2))

    if args.push:
        git_push(repo_dir, result["review_date"])
    return 0


if __name__ == "__main__":
    sys.exit(main())

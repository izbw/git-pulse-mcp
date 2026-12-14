"""Terminal CLI for previewing Git Pulse health, change impact, and weekly reports."""

from __future__ import annotations

import argparse
import json
import sys
import time

from .analyzer import (
    analyze_bus_factor,
    analyze_change_impact,
    analyze_commit_hygiene,
    analyze_hotspots,
    analyze_logical_coupling,
    analyze_recent_changes,
    get_repo_overview,
)
from .git_runner import GitRepoError, get_commit_history, get_tracked_files, validate_repo


def build_full_report(repo_path: str, days: int, exclude_generated: bool = True) -> dict:
    """Run the five core Git health analyzers once over shared commit and tracked-file data."""
    if days < 1:
        raise GitRepoError(f"Parameter 'days' must be >= 1, got {days}.")
    root = validate_repo(repo_path)
    tracked_files = get_tracked_files(root)
    bus_days = max(days, 180)
    bus_commits = get_commit_history(root, days=bus_days)
    if days < bus_days:
        cutoff = int(time.time()) - days * 86400
        window_commits = [c for c in bus_commits if c.timestamp >= cutoff]
    else:
        window_commits = bus_commits

    return {
        "overview": get_repo_overview(
            repo_path,
            days=days,
            _commits=window_commits,
            _tracked_files=tracked_files,
        ),
        "hotspots": analyze_hotspots(
            repo_path,
            days=days,
            exclude_generated=exclude_generated,
            _commits=window_commits,
            _tracked_files=tracked_files,
        ),
        "logical_coupling": analyze_logical_coupling(
            repo_path,
            days=days,
            exclude_generated=exclude_generated,
            _commits=window_commits,
        ),
        "commit_hygiene": analyze_commit_hygiene(
            repo_path,
            days=days,
            _commits=window_commits,
        ),
        "bus_factor": analyze_bus_factor(
            repo_path,
            days=bus_days,
            _commits=bus_commits,
        ),
    }


def _print_human_report(report: dict) -> None:
    ov = report["overview"]
    hs = report["hotspots"]
    lc = report["logical_coupling"]
    ch = report["commit_hygiene"]
    bf = report["bus_factor"]

    print("=== Git Pulse Health Report ===")
    print(f"Repo:            {ov['repo_path']}")
    print(f"Branch:          {ov['branch']}")
    print(f"Total commits:   {ov['total_commits']} (last {ov['window_days']}d: {ov['recent_commits']})")
    print(f"Active authors:  {ov['active_authors']}")
    print(f"Tracked files:   {ov['tracked_text_files']}")
    print(f"Latest commit:   {ov['latest_commit_at'] or 'N/A'}")
    print()

    print(f"--- Top Hotspots (top {len(hs['hotspots'])}, noise_excluded={hs['excluded_files_count']}) ---")
    if not hs["hotspots"]:
        print("  (no file changes in window)")
    for item in hs["hotspots"][:5]:
        print(
            f"  [{item['risk_score']:5.1f}] {item['path']} "
            f"(commits={item['commit_count']}, churn={item['churn']}, lines={item['current_lines']})"
        )
    print()

    print(
        f"--- Logical Coupling (pairs={lc['total_coupled_pairs']}, "
        f"skipped_bulk={lc['skipped_bulk_commits']}, noise_excluded={lc['excluded_files_count']}) ---"
    )
    if not lc["coupled_pairs"]:
        print("  (no coupled pairs met threshold)")
    for pair in lc["coupled_pairs"][:5]:
        print(
            f"  {pair['file_a']} <-> {pair['file_b']} "
            f"(co={pair['co_changes']}, jaccard={pair['jaccard_score']})"
        )
    print()

    print("--- Commit Hygiene ---")
    print(
        f"  Conventional: {ch['conventional_compliance_rate']}% "
        f"({ch['conventional_compliant']}/{ch['non_merge_commits']}), "
        f"vague={ch['vague_commit_count']}, merge_ratio={ch['merge_ratio']}"
    )
    print()

    print(f"--- Bus Factor (high_risk={bf['high_risk_modules']}, medium_risk={bf['medium_risk_modules']}) ---")
    if not bf["modules"]:
        print("  (no module data)")
    for mod in bf["modules"][:5]:
        print(
            f"  [{mod['risk_level'].upper():6}] {mod['module']} "
            f"(commits={mod['total_commits']}, authors={mod['unique_authors']}, "
            f"top={mod['top_author']} {mod['top_author_share']*100:.0f}%)"
        )


def _print_impact_report(impact: dict) -> None:
    print("=== Git Pulse Change Impact Check ===")
    print(f"Repo:          {impact['repo_path']}")
    print(f"Source:        {impact['source']} ({len(impact['target_files'])} target files)")
    print(f"Risk Level:    {impact['risk_level'].upper()}")
    if impact.get("note"):
        print(f"Note:          {impact['note']}")
        return

    print("\n--- Target Files ---")
    for f in impact["file_risks"]:
        print(
            f"  {f['path']} (history_commits={f['historical_commits']}, "
            f"churn={f['historical_churn']}, lines={f['current_lines']})"
        )

    print(f"\n--- Potentially Missing Coupled Files ({len(impact['potentially_missing_files'])}) ---")
    if not impact["potentially_missing_files"]:
        print("  (none)")
    for item in impact["potentially_missing_files"]:
        print(
            f"  [conf={item['confidence']*100:5.1f}%] {item['path']} "
            f"(co_changes={item['co_changes']}/{item['target_commits']} with {item['triggered_by']})"
        )

    print("\n--- Recommended Reviewers ---")
    if not impact["recommended_reviewers"]:
        print("  (no historical authors found)")
    for rev in impact["recommended_reviewers"]:
        print(f"  {rev['author']} (commits={rev['target_file_commits']}, share={rev['share']*100:.0f}%)")


def _print_weekly_report(weekly: dict) -> None:
    print("=== Git Pulse Recent Changes Summary ===")
    window = f"since {weekly['since_ref']}" if weekly["since_ref"] else f"last {weekly['window_days']}d"
    print(f"Repo:       {weekly['repo_path']} ({window})")
    print(
        f"Commits:    {weekly['total_commits']} non-merge (merges={weekly['merge_commits']}), "
        f"+{weekly['lines_added']} / -{weekly['lines_deleted']} lines"
    )
    if weekly["authors"]:
        authors_str = ", ".join(f"{a['author']}({a['commits']})" for a in weekly["authors"][:5])
        print(f"Authors:    {authors_str}")
    if weekly["top_modules"]:
        mods_str = ", ".join(f"{m['module']}({m['commits']})" for m in weekly["top_modules"][:5])
        print(f"Modules:    {mods_str}")
    print()
    for ctype, items in weekly["changes_by_type"].items():
        print(f"--- {ctype} ({len(items)}) ---")
        for item in items[:8]:
            print(f"  [{item['sha']}] {item['subject']} ({item['author']})")


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = argparse.ArgumentParser(description="Analyze Git repository health from the terminal.")
    parser.add_argument("repo_path", nargs="?", default=".", help="Path to Git repository (default: .)")
    parser.add_argument("--days", type=int, default=90, help="Lookback window in days (default: 90)")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Print full report as JSON")
    parser.add_argument(
        "--no-exclude",
        action="store_true",
        help="Include lockfiles and auto-generated files in hotspot/coupling analysis",
    )
    parser.add_argument(
        "--impact",
        nargs="*",
        default=None,
        metavar="FILE",
        help="Run change impact check (pass files or omit to inspect working tree)",
    )
    parser.add_argument(
        "--weekly",
        action="store_true",
        help="Summarize recent changes by commit type and module",
    )
    parser.add_argument("--author", default=None, help="Filter --weekly summary by author")
    parser.add_argument("--since-ref", default=None, help="Base Git tag/SHA for --weekly summary")
    args = parser.parse_args(argv)

    exclude_generated = not args.no_exclude

    try:
        if args.impact is not None:
            result = analyze_change_impact(
                args.repo_path,
                target_files=args.impact or None,
                days=max(args.days, 180),
                exclude_generated=exclude_generated,
            )
            if args.as_json:
                print(json.dumps(result, indent=2, ensure_ascii=False))
            else:
                _print_impact_report(result)
            return 0

        if args.weekly:
            result = analyze_recent_changes(
                args.repo_path,
                days=args.days,
                author=args.author,
                since_ref=args.since_ref,
            )
            if args.as_json:
                print(json.dumps(result, indent=2, ensure_ascii=False))
            else:
                _print_weekly_report(result)
            return 0

        report = build_full_report(args.repo_path, days=args.days, exclude_generated=exclude_generated)
    except GitRepoError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        _print_human_report(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

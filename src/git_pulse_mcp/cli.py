"""Terminal CLI for previewing Git Pulse repository health reports."""

from __future__ import annotations

import argparse
import json
import sys

from .analyzer import (
    analyze_bus_factor,
    analyze_commit_hygiene,
    analyze_hotspots,
    analyze_logical_coupling,
    get_repo_overview,
)
from .git_runner import GitRepoError


def build_full_report(repo_path: str, days: int) -> dict:
    """Run all five Git health analyzers and return a combined report dict."""
    return {
        "overview": get_repo_overview(repo_path, days=days),
        "hotspots": analyze_hotspots(repo_path, days=days),
        "logical_coupling": analyze_logical_coupling(repo_path, days=days),
        "commit_hygiene": analyze_commit_hygiene(repo_path, days=days),
        "bus_factor": analyze_bus_factor(repo_path, days=max(days, 180)),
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

    print(f"--- Top Hotspots (top {len(hs['hotspots'])}) ---")
    if not hs["hotspots"]:
        print("  (no file changes in window)")
    for item in hs["hotspots"][:5]:
        print(
            f"  [{item['risk_score']:5.1f}] {item['path']} "
            f"(commits={item['commit_count']}, churn={item['churn']}, lines={item['current_lines']})"
        )
    print()

    print(f"--- Logical Coupling (pairs={lc['total_coupled_pairs']}, skipped_bulk={lc['skipped_bulk_commits']}) ---")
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


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = argparse.ArgumentParser(description="Analyze Git repository health from the terminal.")
    parser.add_argument("repo_path", nargs="?", default=".", help="Path to Git repository (default: .)")
    parser.add_argument("--days", type=int, default=90, help="Lookback window in days (default: 90)")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Print full report as JSON")
    args = parser.parse_args(argv)

    try:
        report = build_full_report(args.repo_path, days=args.days)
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

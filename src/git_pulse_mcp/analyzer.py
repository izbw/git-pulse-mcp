"""Pure Git repository health and change analysis functions."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from itertools import combinations

from .git_runner import (
    CommitRecord,
    get_commit_history,
    get_current_branch,
    get_total_commit_count,
    get_tracked_files_line_counts,
    validate_repo,
)

_CONVENTIONAL_RE = re.compile(
    r"^(feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert)"
    r"(\([a-zA-Z0-9_.\-/]+\))?!?:\s+.+"
)

_VAGUE_SUBJECTS = frozenset(
    {
        "wip",
        "fix",
        "update",
        "test",
        "tmp",
        "temp",
        "asdf",
        "111",
        "save",
        "misc",
        "stuff",
        "changes",
        "change",
        "commit",
        "init",
        "修改",
        "更新",
        "测试",
        "调整",
        "提交",
    }
)


def _top_level_module(file_path: str) -> str:
    """Return the first path segment of a repo-relative path, or '(root)'."""
    normalized = file_path.replace("\\", "/").strip("/")
    if "/" not in normalized:
        return "(root)"
    return normalized.split("/", 1)[0]


def _iso_utc(timestamp: int) -> str | None:
    if timestamp <= 0:
        return None
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat()


def get_repo_overview(repo_path: str, days: int = 90) -> dict:
    """Return high-level repository health metadata, activity window stats, and module layout."""
    root = validate_repo(repo_path)
    branch = get_current_branch(root)
    total_commits = get_total_commit_count(root)
    recent_commits = get_commit_history(root, days=days)
    tracked_lines = get_tracked_files_line_counts(root)

    authors = {(c.author_email or c.author_name).lower() for c in recent_commits}
    latest_ts = max((c.timestamp for c in recent_commits), default=0)
    if latest_ts == 0 and total_commits > 0:
        latest_only = get_commit_history(root, max_commits=1)
        if latest_only:
            latest_ts = latest_only[0].timestamp

    dir_counts: Counter[str] = Counter()
    for rel_path in tracked_lines:
        dir_counts[_top_level_module(rel_path)] += 1

    top_directories = [
        {"module": mod, "tracked_text_files": count}
        for mod, count in dir_counts.most_common(10)
    ]

    return {
        "repo_path": str(root),
        "branch": branch,
        "window_days": days,
        "total_commits": total_commits,
        "recent_commits": len(recent_commits),
        "active_authors": len(authors),
        "latest_commit_at": _iso_utc(latest_ts),
        "tracked_text_files": len(tracked_lines),
        "top_directories": top_directories,
    }


def analyze_hotspots(repo_path: str, days: int = 90, limit: int = 15) -> dict:
    """Identify high-churn, frequently modified files ranked by normalized risk score."""
    root = validate_repo(repo_path)
    commits = get_commit_history(root, days=days)
    tracked_lines = get_tracked_files_line_counts(root)

    stats: dict[str, dict[str, int]] = defaultdict(
        lambda: {"commit_count": 0, "lines_added": 0, "lines_deleted": 0}
    )
    non_merge_commits = 0

    for commit in commits:
        if commit.is_merge:
            continue
        non_merge_commits += 1
        seen_in_commit: set[str] = set()
        for fstat in commit.files:
            entry = stats[fstat.path]
            if fstat.path not in seen_in_commit:
                entry["commit_count"] += 1
                seen_in_commit.add(fstat.path)
            entry["lines_added"] += fstat.added
            entry["lines_deleted"] += fstat.deleted

    if not stats:
        return {
            "repo_path": str(root),
            "window_days": days,
            "analyzed_commits": non_merge_commits,
            "total_files_changed": 0,
            "hotspots": [],
        }

    records = []
    max_commits = 0
    max_churn = 0
    max_lines = 0

    for path, entry in stats.items():
        churn = entry["lines_added"] + entry["lines_deleted"]
        current_lines = tracked_lines.get(path, 0)
        max_commits = max(max_commits, entry["commit_count"])
        max_churn = max(max_churn, churn)
        max_lines = max(max_lines, current_lines)
        records.append(
            {
                "path": path,
                "commit_count": entry["commit_count"],
                "lines_added": entry["lines_added"],
                "lines_deleted": entry["lines_deleted"],
                "churn": churn,
                "current_lines": current_lines,
                "exists_currently": path in tracked_lines,
            }
        )

    for rec in records:
        c_norm = rec["commit_count"] / max_commits if max_commits > 0 else 0.0
        ch_norm = rec["churn"] / max_churn if max_churn > 0 else 0.0
        l_norm = rec["current_lines"] / max_lines if max_lines > 0 else 0.0
        rec["risk_score"] = round((0.5 * c_norm + 0.35 * ch_norm + 0.15 * l_norm) * 100.0, 2)

    records.sort(key=lambda r: (r["risk_score"], r["commit_count"], r["churn"]), reverse=True)

    return {
        "repo_path": str(root),
        "window_days": days,
        "analyzed_commits": non_merge_commits,
        "total_files_changed": len(records),
        "hotspots": records[: max(1, limit)],
    }


def analyze_logical_coupling(
    repo_path: str,
    days: int = 90,
    min_co_changes: int = 3,
    max_files_per_commit: int = 20,
    limit: int = 15,
) -> dict:
    """Detect file pairs that frequently change together while filtering noisy bulk commits."""
    root = validate_repo(repo_path)
    commits = get_commit_history(root, days=days)

    file_counts: Counter[str] = Counter()
    pair_counts: Counter[tuple[str, str]] = Counter()
    analyzed_commits = 0
    skipped_bulk_commits = 0

    for commit in commits:
        if commit.is_merge:
            continue
        unique_files = sorted({f.path for f in commit.files})
        if len(unique_files) > max_files_per_commit:
            skipped_bulk_commits += 1
            continue
        analyzed_commits += 1
        for path in unique_files:
            file_counts[path] += 1
        if len(unique_files) >= 2:
            for a, b in combinations(unique_files, 2):
                pair_counts[(a, b)] += 1

    coupled_pairs = []
    for (file_a, file_b), co_changes in pair_counts.items():
        if co_changes < min_co_changes:
            continue
        count_a = file_counts[file_a]
        count_b = file_counts[file_b]
        union = count_a + count_b - co_changes
        jaccard = round(co_changes / union, 3) if union > 0 else 0.0
        min_count = min(count_a, count_b)
        conditional_strength = round(co_changes / min_count, 3) if min_count > 0 else 0.0
        coupled_pairs.append(
            {
                "file_a": file_a,
                "file_b": file_b,
                "co_changes": co_changes,
                "file_a_commits": count_a,
                "file_b_commits": count_b,
                "jaccard_score": jaccard,
                "conditional_strength": conditional_strength,
            }
        )

    coupled_pairs.sort(
        key=lambda p: (p["co_changes"], p["jaccard_score"], p["conditional_strength"]),
        reverse=True,
    )

    return {
        "repo_path": str(root),
        "window_days": days,
        "min_co_changes": min_co_changes,
        "max_files_per_commit": max_files_per_commit,
        "analyzed_commits": analyzed_commits,
        "skipped_bulk_commits": skipped_bulk_commits,
        "total_coupled_pairs": len(coupled_pairs),
        "coupled_pairs": coupled_pairs[: max(1, limit)],
    }


def _is_vague_subject(subject: str) -> bool:
    cleaned = subject.strip()
    if len(cleaned) < 6:
        return True
    return cleaned.lower() in _VAGUE_SUBJECTS


def analyze_commit_hygiene(repo_path: str, days: int = 90, max_commits: int = 500) -> dict:
    """Evaluate Conventional Commits compliance, vague commit messages, and merge ratio."""
    root = validate_repo(repo_path)
    commits: list[CommitRecord] = get_commit_history(root, days=days, max_commits=max_commits)

    total = len(commits)
    if total == 0:
        return {
            "repo_path": str(root),
            "window_days": days,
            "analyzed_commits": 0,
            "non_merge_commits": 0,
            "merge_commits": 0,
            "merge_ratio": 0.0,
            "conventional_compliant": 0,
            "conventional_compliance_rate": 0.0,
            "type_breakdown": {},
            "avg_subject_length": 0.0,
            "vague_commit_count": 0,
            "vague_commit_samples": [],
        }

    merge_commits = sum(1 for c in commits if c.is_merge)
    non_merge = [c for c in commits if not c.is_merge]
    non_merge_count = len(non_merge)

    conventional_count = 0
    type_breakdown: Counter[str] = Counter()
    vague_samples: list[dict[str, str]] = []
    vague_count = 0
    subject_lengths: list[int] = []

    for commit in non_merge:
        subject = commit.subject.strip()
        subject_lengths.append(len(subject))
        match = _CONVENTIONAL_RE.match(subject)
        if match:
            conventional_count += 1
            type_breakdown[match.group(1)] += 1
        elif _is_vague_subject(subject):
            vague_count += 1
            if len(vague_samples) < 10:
                vague_samples.append(
                    {
                        "sha": commit.sha[:7],
                        "author": commit.author_name,
                        "subject": subject,
                    }
                )

    compliance_rate = (
        round((conventional_count / non_merge_count) * 100.0, 2) if non_merge_count > 0 else 0.0
    )
    avg_len = (
        round(sum(subject_lengths) / non_merge_count, 1) if non_merge_count > 0 else 0.0
    )
    merge_ratio = round(merge_commits / total, 3)

    return {
        "repo_path": str(root),
        "window_days": days,
        "analyzed_commits": total,
        "non_merge_commits": non_merge_count,
        "merge_commits": merge_commits,
        "merge_ratio": merge_ratio,
        "conventional_compliant": conventional_count,
        "conventional_compliance_rate": compliance_rate,
        "type_breakdown": dict(type_breakdown.most_common()),
        "avg_subject_length": avg_len,
        "vague_commit_count": vague_count,
        "vague_commit_samples": vague_samples,
    }


def analyze_bus_factor(repo_path: str, days: int = 180, limit: int = 15) -> dict:
    """Assess knowledge concentration and single-author risk across top-level modules."""
    root = validate_repo(repo_path)
    commits = get_commit_history(root, days=days)

    module_authors: dict[str, Counter[str]] = defaultdict(Counter)

    for commit in commits:
        if commit.is_merge:
            continue
        author_label = commit.author_name or commit.author_email or "Unknown"
        touched_modules = {_top_level_module(f.path) for f in commit.files}
        for mod in touched_modules:
            module_authors[mod][author_label] += 1

    risk_order = {"high": 3, "medium": 2, "low": 1}
    modules = []

    for mod, author_counts in module_authors.items():
        total_commits = sum(author_counts.values())
        top_author, top_commits = author_counts.most_common(1)[0]
        top_share = round(top_commits / total_commits, 3) if total_commits > 0 else 0.0

        if total_commits >= 3 and top_share >= 0.8:
            risk_level = "high"
        elif total_commits >= 3 and top_share >= 0.6:
            risk_level = "medium"
        else:
            risk_level = "low"

        modules.append(
            {
                "module": mod,
                "total_commits": total_commits,
                "unique_authors": len(author_counts),
                "top_author": top_author,
                "top_author_commits": top_commits,
                "top_author_share": top_share,
                "risk_level": risk_level,
            }
        )

    modules.sort(
        key=lambda m: (risk_order[m["risk_level"]], m["total_commits"], m["top_author_share"]),
        reverse=True,
    )

    high_risk_count = sum(1 for m in modules if m["risk_level"] == "high")
    medium_risk_count = sum(1 for m in modules if m["risk_level"] == "medium")

    return {
        "repo_path": str(root),
        "window_days": days,
        "total_modules": len(modules),
        "high_risk_modules": high_risk_count,
        "medium_risk_modules": medium_risk_count,
        "modules": modules[: max(1, limit)],
    }

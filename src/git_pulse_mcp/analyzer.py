"""Pure Git repository health and change analysis functions."""

from __future__ import annotations

import fnmatch
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from itertools import combinations

from .git_runner import (
    CommitRecord,
    GitRepoError,
    get_commit_history,
    get_current_branch,
    get_total_commit_count,
    get_tracked_files,
    get_tracked_files_line_counts,
    get_working_tree_changed_files,
    validate_repo,
)

DEFAULT_EXCLUDE_PATTERNS: tuple[str, ...] = (
    "pnpm-lock.yaml",
    "package-lock.json",
    "yarn.lock",
    "uv.lock",
    "poetry.lock",
    "Cargo.lock",
    "go.sum",
    "composer.lock",
    "Gemfile.lock",
    "Pipfile.lock",
    "auto-imports.d.ts",
    "components.d.ts",
    "*.min.js",
    "*.min.css",
    "*.map",
    "*.snap",
    "dist/*",
    "build/*",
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


def _normalize_path(file_path: str) -> str:
    """Normalize repo-relative file path to POSIX style without leading './'."""
    normalized = file_path.strip().replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized.lstrip("/")


def _top_level_module(file_path: str) -> str:
    """Return the first path segment of a repo-relative path, or '(root)'."""
    normalized = _normalize_path(file_path)
    if "/" not in normalized:
        return "(root)"
    return normalized.split("/", 1)[0]


def _validate_positive_int(name: str, value: int, minimum: int = 1) -> None:
    """Validate integer parameters against a minimum threshold."""
    if value < minimum:
        raise GitRepoError(f"Parameter '{name}' must be >= {minimum}, got {value}.")


def _iso_utc(timestamp: int) -> str | None:
    if timestamp <= 0:
        return None
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat()


def _is_excluded(
    file_path: str,
    exclude_generated: bool = True,
    exclude_patterns: list[str] | None = None,
) -> bool:
    """Return True if file_path matches built-in noise patterns or custom exclude_patterns."""
    patterns: list[str] = []
    if exclude_generated:
        patterns.extend(DEFAULT_EXCLUDE_PATTERNS)
    if exclude_patterns:
        patterns.extend(exclude_patterns)
    if not patterns:
        return False

    normalized = _normalize_path(file_path)
    basename = normalized.rsplit("/", 1)[-1]
    for pattern in patterns:
        pat = pattern.strip().replace("\\", "/")
        if not pat:
            continue
        if fnmatch.fnmatch(normalized, pat) or fnmatch.fnmatch(basename, pat):
            return True
    return False


def _collect_co_change_stats(
    commits: list[CommitRecord],
    max_files_per_commit: int,
    exclude_generated: bool,
    exclude_patterns: list[str] | None,
) -> tuple[Counter[str], Counter[tuple[str, str]], int, int, int]:
    """Aggregate per-file counts and file-pair co-changes with noise & bulk filtering."""
    file_counts: Counter[str] = Counter()
    pair_counts: Counter[tuple[str, str]] = Counter()
    analyzed_commits = 0
    skipped_bulk_commits = 0
    excluded_files_seen: set[str] = set()

    for commit in commits:
        if commit.is_merge:
            continue
        filtered_files: set[str] = set()
        for fstat in commit.files:
            norm = _normalize_path(fstat.path)
            if _is_excluded(norm, exclude_generated=exclude_generated, exclude_patterns=exclude_patterns):
                excluded_files_seen.add(norm)
                continue
            filtered_files.add(norm)

        unique_files = sorted(filtered_files)
        if len(unique_files) > max_files_per_commit:
            skipped_bulk_commits += 1
            continue

        analyzed_commits += 1
        for path in unique_files:
            file_counts[path] += 1
        if len(unique_files) >= 2:
            for a, b in combinations(unique_files, 2):
                pair_counts[(a, b)] += 1

    return file_counts, pair_counts, analyzed_commits, skipped_bulk_commits, len(excluded_files_seen)


def get_repo_overview(
    repo_path: str,
    days: int = 90,
    *,
    _commits: list[CommitRecord] | None = None,
    _tracked_files: list[str] | None = None,
) -> dict:
    """Return high-level repository health metadata, activity window stats, and module layout."""
    _validate_positive_int("days", days)
    root = validate_repo(repo_path)
    branch = get_current_branch(root)
    total_commits = get_total_commit_count(root)
    recent_commits = _commits if _commits is not None else get_commit_history(root, days=days)
    tracked_files = _tracked_files if _tracked_files is not None else get_tracked_files(root)

    authors = {(c.author_email or c.author_name).lower() for c in recent_commits}
    latest_ts = max((c.timestamp for c in recent_commits), default=0)
    if latest_ts == 0 and total_commits > 0:
        latest_only = get_commit_history(root, max_commits=1)
        if latest_only:
            latest_ts = latest_only[0].timestamp

    dir_counts: Counter[str] = Counter()
    for rel_path in tracked_files:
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
        "tracked_text_files": len(tracked_files),
        "top_directories": top_directories,
    }


def analyze_hotspots(
    repo_path: str,
    days: int = 90,
    limit: int = 15,
    exclude_generated: bool = True,
    exclude_patterns: list[str] | None = None,
    *,
    _commits: list[CommitRecord] | None = None,
    _tracked_files: list[str] | None = None,
) -> dict:
    """Identify high-churn, frequently modified files ranked by normalized risk score."""
    _validate_positive_int("days", days)
    _validate_positive_int("limit", limit)
    root = validate_repo(repo_path)
    commits = _commits if _commits is not None else get_commit_history(root, days=days)

    stats: dict[str, dict[str, int]] = defaultdict(
        lambda: {"commit_count": 0, "lines_added": 0, "lines_deleted": 0}
    )
    non_merge_commits = 0
    excluded_files_seen: set[str] = set()

    for commit in commits:
        if commit.is_merge:
            continue
        non_merge_commits += 1
        seen_in_commit: set[str] = set()
        for fstat in commit.files:
            norm = _normalize_path(fstat.path)
            if _is_excluded(norm, exclude_generated=exclude_generated, exclude_patterns=exclude_patterns):
                excluded_files_seen.add(norm)
                continue
            entry = stats[norm]
            if norm not in seen_in_commit:
                entry["commit_count"] += 1
                seen_in_commit.add(norm)
            entry["lines_added"] += fstat.added
            entry["lines_deleted"] += fstat.deleted

    if not stats:
        return {
            "repo_path": str(root),
            "window_days": days,
            "analyzed_commits": non_merge_commits,
            "total_files_changed": 0,
            "excluded_files_count": len(excluded_files_seen),
            "hotspots": [],
        }

    tracked_set = set(_tracked_files if _tracked_files is not None else get_tracked_files(root))
    tracked_lines = get_tracked_files_line_counts(
        root,
        paths=[p for p in stats if p in tracked_set],
    )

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
                "exists_currently": path in tracked_set,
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
        "excluded_files_count": len(excluded_files_seen),
        "hotspots": records[: max(1, limit)],
    }


def analyze_logical_coupling(
    repo_path: str,
    days: int = 90,
    min_co_changes: int = 3,
    max_files_per_commit: int = 20,
    limit: int = 15,
    exclude_generated: bool = True,
    exclude_patterns: list[str] | None = None,
    *,
    _commits: list[CommitRecord] | None = None,
) -> dict:
    """Detect file pairs that frequently change together while filtering noise and bulk commits."""
    _validate_positive_int("days", days)
    _validate_positive_int("min_co_changes", min_co_changes)
    _validate_positive_int("max_files_per_commit", max_files_per_commit, minimum=2)
    _validate_positive_int("limit", limit)
    root = validate_repo(repo_path)
    commits = _commits if _commits is not None else get_commit_history(root, days=days)

    file_counts, pair_counts, analyzed_commits, skipped_bulk_commits, excluded_files_count = (
        _collect_co_change_stats(
            commits=commits,
            max_files_per_commit=max_files_per_commit,
            exclude_generated=exclude_generated,
            exclude_patterns=exclude_patterns,
        )
    )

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
        "excluded_files_count": excluded_files_count,
        "total_coupled_pairs": len(coupled_pairs),
        "coupled_pairs": coupled_pairs[: max(1, limit)],
    }


def _is_vague_subject(subject: str) -> bool:
    cleaned = subject.strip()
    if len(cleaned) < 6:
        return True
    return cleaned.lower() in _VAGUE_SUBJECTS


def analyze_commit_hygiene(
    repo_path: str,
    days: int = 90,
    max_commits: int = 500,
    *,
    _commits: list[CommitRecord] | None = None,
) -> dict:
    """Evaluate Conventional Commits compliance, vague commit messages, and merge ratio."""
    _validate_positive_int("days", days)
    _validate_positive_int("max_commits", max_commits)
    root = validate_repo(repo_path)
    if _commits is not None:
        commits = _commits[:max_commits]
    else:
        commits = get_commit_history(root, days=days, max_commits=max_commits)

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
    avg_len = round(sum(subject_lengths) / non_merge_count, 1) if non_merge_count > 0 else 0.0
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


def analyze_bus_factor(
    repo_path: str,
    days: int = 180,
    limit: int = 15,
    *,
    _commits: list[CommitRecord] | None = None,
) -> dict:
    """Assess knowledge concentration and single-author risk across top-level modules."""
    _validate_positive_int("days", days)
    _validate_positive_int("limit", limit)
    root = validate_repo(repo_path)
    commits = _commits if _commits is not None else get_commit_history(root, days=days)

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


def analyze_change_impact(
    repo_path: str,
    target_files: list[str] | None = None,
    days: int = 180,
    min_co_changes: int = 2,
    max_files_per_commit: int = 20,
    exclude_generated: bool = True,
    exclude_patterns: list[str] | None = None,
) -> dict:
    """Predict missing co-changed files, risk level, and best reviewers for pending changes."""
    _validate_positive_int("days", days)
    _validate_positive_int("min_co_changes", min_co_changes)
    _validate_positive_int("max_files_per_commit", max_files_per_commit, minimum=2)
    root = validate_repo(repo_path)
    if target_files:
        source = "explicit"
        normalized_targets = sorted({_normalize_path(f) for f in target_files if f and f.strip()})
    else:
        source = "working_tree"
        normalized_targets = get_working_tree_changed_files(root)

    if not normalized_targets:
        return {
            "repo_path": str(root),
            "source": source,
            "window_days": days,
            "target_files": [],
            "risk_level": "low",
            "file_risks": [],
            "potentially_missing_files": [],
            "recommended_reviewers": [],
            "note": "No changed files detected.",
        }

    commits = get_commit_history(root, days=days)
    tracked_lines = get_tracked_files_line_counts(root, paths=normalized_targets)
    file_counts, pair_counts, analyzed_commits, skipped_bulk_commits, _ = _collect_co_change_stats(
        commits=commits,
        max_files_per_commit=max_files_per_commit,
        exclude_generated=exclude_generated,
        exclude_patterns=exclude_patterns,
    )

    file_churn: Counter[str] = Counter()
    file_authors: dict[str, Counter[str]] = defaultdict(Counter)
    for commit in commits:
        if commit.is_merge:
            continue
        author_label = commit.author_name or commit.author_email or "Unknown"
        seen: set[str] = set()
        for fstat in commit.files:
            norm = _normalize_path(fstat.path)
            file_churn[norm] += fstat.added + fstat.deleted
            if norm not in seen:
                file_authors[norm][author_label] += 1
                seen.add(norm)

    target_set = set(normalized_targets)
    file_risks = []
    reviewer_scores: Counter[str] = Counter()
    missing_candidates: dict[str, dict] = {}

    for target in normalized_targets:
        t_commits = file_counts.get(target, 0)
        file_risks.append(
            {
                "path": target,
                "historical_commits": t_commits,
                "historical_churn": file_churn.get(target, 0),
                "current_lines": tracked_lines.get(target, 0),
            }
        )
        for author_name, count in file_authors.get(target, {}).items():
            reviewer_scores[author_name] += count

        if t_commits <= 0:
            continue

        for (file_a, file_b), co_changes in pair_counts.items():
            if co_changes < min_co_changes:
                continue
            if file_a == target:
                other = file_b
            elif file_b == target:
                other = file_a
            else:
                continue
            if other in target_set:
                continue

            prob = round(co_changes / t_commits, 3)
            existing = missing_candidates.get(other)
            if existing is None or (prob, co_changes) > (existing["confidence"], existing["co_changes"]):
                missing_candidates[other] = {
                    "path": other,
                    "triggered_by": target,
                    "co_changes": co_changes,
                    "target_commits": t_commits,
                    "confidence": prob,
                }

    potentially_missing = sorted(
        missing_candidates.values(),
        key=lambda item: (item["confidence"], item["co_changes"]),
        reverse=True,
    )[:10]

    total_reviewer_touches = sum(reviewer_scores.values())
    recommended_reviewers = [
        {
            "author": author,
            "target_file_commits": count,
            "share": round(count / total_reviewer_touches, 3) if total_reviewer_touches > 0 else 0.0,
        }
        for author, count in reviewer_scores.most_common(5)
    ]

    max_target_commits = max((r["historical_commits"] for r in file_risks), default=0)
    if max_target_commits >= 10 or len(potentially_missing) >= 3 or len(normalized_targets) >= 15:
        risk_level = "high"
    elif max_target_commits >= 4 or len(potentially_missing) >= 1:
        risk_level = "medium"
    else:
        risk_level = "low"

    return {
        "repo_path": str(root),
        "source": source,
        "window_days": days,
        "analyzed_commits": analyzed_commits,
        "skipped_bulk_commits": skipped_bulk_commits,
        "target_files": normalized_targets,
        "risk_level": risk_level,
        "file_risks": file_risks,
        "potentially_missing_files": potentially_missing,
        "recommended_reviewers": recommended_reviewers,
    }


def analyze_recent_changes(
    repo_path: str,
    days: int = 7,
    author: str | None = None,
    since_ref: str | None = None,
    max_commits: int = 200,
) -> dict:
    """Aggregate recent non-merge commits by type and module for weekly reports or changelogs."""
    if not since_ref:
        _validate_positive_int("days", days)
    _validate_positive_int("max_commits", max_commits)
    root = validate_repo(repo_path)
    effective_days = None if since_ref else days
    commits = get_commit_history(
        root,
        days=effective_days,
        max_commits=max_commits,
        since_ref=since_ref,
    )

    author_filter = author.strip().lower() if author else None
    if author_filter:
        commits = [
            c
            for c in commits
            if author_filter in c.author_name.lower() or author_filter in c.author_email.lower()
        ]

    merge_commits = sum(1 for c in commits if c.is_merge)
    non_merge = [c for c in commits if not c.is_merge]

    changes_by_type: dict[str, list[dict]] = defaultdict(list)
    module_counts: Counter[str] = Counter()
    author_counts: Counter[str] = Counter()
    total_added = 0
    total_deleted = 0

    for commit in non_merge:
        author_label = commit.author_name or commit.author_email or "Unknown"
        author_counts[author_label] += 1

        modules = sorted({_top_level_module(f.path) for f in commit.files})
        for mod in modules:
            module_counts[mod] += 1
        for fstat in commit.files:
            total_added += fstat.added
            total_deleted += fstat.deleted

        subject = commit.subject.strip()
        match = _CONVENTIONAL_RE.match(subject)
        commit_type = match.group(1) if match else "other"

        changes_by_type[commit_type].append(
            {
                "sha": commit.sha[:7],
                "author": author_label,
                "date": _iso_utc(commit.timestamp),
                "subject": subject,
                "modules": modules,
            }
        )

    return {
        "repo_path": str(root),
        "window_days": None if since_ref else days,
        "since_ref": since_ref,
        "author_filter": author or None,
        "total_commits": len(non_merge),
        "merge_commits": merge_commits,
        "lines_added": total_added,
        "lines_deleted": total_deleted,
        "authors": [{"author": name, "commits": count} for name, count in author_counts.most_common()],
        "top_modules": [{"module": mod, "commits": count} for mod, count in module_counts.most_common(8)],
        "changes_by_type": dict(changes_by_type),
    }

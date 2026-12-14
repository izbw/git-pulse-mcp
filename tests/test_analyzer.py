"""Unit tests for git_pulse_mcp.analyzer and git_pulse_mcp.git_runner."""

from __future__ import annotations

from pathlib import Path

import pytest

from git_pulse_mcp.analyzer import (
    analyze_bus_factor,
    analyze_change_impact,
    analyze_commit_hygiene,
    analyze_hotspots,
    analyze_logical_coupling,
    analyze_recent_changes,
    get_repo_overview,
)
from git_pulse_mcp.git_runner import GitRepoError


def test_non_git_directory_raises_error(tmp_path: Path) -> None:
    with pytest.raises(GitRepoError):
        get_repo_overview(str(tmp_path))


def test_missing_directory_raises_error(tmp_path: Path) -> None:
    with pytest.raises(GitRepoError):
        analyze_hotspots(str(tmp_path / "does_not_exist"))


def test_empty_repo_handled_gracefully(empty_repo: Path) -> None:
    overview = get_repo_overview(str(empty_repo))
    assert overview["total_commits"] == 0
    assert overview["recent_commits"] == 0
    assert overview["active_authors"] == 0

    assert analyze_hotspots(str(empty_repo))["hotspots"] == []
    assert analyze_logical_coupling(str(empty_repo))["coupled_pairs"] == []
    assert analyze_commit_hygiene(str(empty_repo))["analyzed_commits"] == 0
    assert analyze_bus_factor(str(empty_repo))["modules"] == []
    assert analyze_change_impact(str(empty_repo))["target_files"] == []
    assert analyze_recent_changes(str(empty_repo))["total_commits"] == 0


def test_get_repo_overview(sample_repo: Path) -> None:
    overview = get_repo_overview(str(sample_repo), days=90)
    assert overview["total_commits"] == 9
    assert overview["recent_commits"] == 9
    assert overview["active_authors"] == 3
    assert overview["latest_commit_at"] is not None
    assert overview["tracked_text_files"] >= 30


def test_analyze_hotspots_excludes_lockfiles_by_default(sample_repo: Path) -> None:
    filtered = analyze_hotspots(str(sample_repo), days=90, limit=10)
    assert filtered["excluded_files_count"] == 1
    filtered_paths = [h["path"] for h in filtered["hotspots"]]
    assert "pnpm-lock.yaml" not in filtered_paths
    assert filtered_paths[0] == "src/core.py"

    unfiltered = analyze_hotspots(str(sample_repo), days=90, limit=10, exclude_generated=False)
    assert unfiltered["excluded_files_count"] == 0
    unfiltered_paths = [h["path"] for h in unfiltered["hotspots"]]
    assert "pnpm-lock.yaml" in unfiltered_paths


def test_analyze_logical_coupling_excludes_lockfiles_and_bulk(sample_repo: Path) -> None:
    result = analyze_logical_coupling(
        str(sample_repo),
        days=90,
        min_co_changes=3,
        max_files_per_commit=20,
    )
    assert result["skipped_bulk_commits"] == 1
    assert result["excluded_files_count"] == 1
    pairs = {(p["file_a"], p["file_b"]): p for p in result["coupled_pairs"]}
    assert ("src/api.py", "src/schema.py") in pairs
    assert pairs[("src/api.py", "src/schema.py")]["co_changes"] == 4
    assert not any("pnpm-lock.yaml" in (p["file_a"], p["file_b"]) for p in result["coupled_pairs"])
    assert not any("generated/" in p["file_a"] or "generated/" in p["file_b"] for p in result["coupled_pairs"])


def test_analyze_commit_hygiene(sample_repo: Path) -> None:
    result = analyze_commit_hygiene(str(sample_repo), days=90)
    assert result["analyzed_commits"] == 9
    assert result["non_merge_commits"] == 9
    assert result["conventional_compliant"] == 7
    assert result["vague_commit_count"] == 2
    assert {item["subject"] for item in result["vague_commit_samples"]} == {"wip", "update"}


def test_analyze_bus_factor_flags_single_author_payments(sample_repo: Path) -> None:
    result = analyze_bus_factor(str(sample_repo), days=180)
    modules = {m["module"]: m for m in result["modules"]}
    assert modules["payments"]["risk_level"] == "high"
    assert modules["payments"]["top_author"] == "Charlie"
    assert modules["src"]["risk_level"] == "low"


def test_analyze_change_impact_explicit_and_working_tree(sample_repo: Path) -> None:
    explicit = analyze_change_impact(str(sample_repo), target_files=["src/api.py"], min_co_changes=3)
    assert explicit["source"] == "explicit"
    assert explicit["risk_level"] in {"medium", "high"}
    missing_paths = [m["path"] for m in explicit["potentially_missing_files"]]
    assert "src/schema.py" in missing_paths
    reviewers = {r["author"] for r in explicit["recommended_reviewers"]}
    assert reviewers == {"Alice", "Bob"}

    # Modify src/api.py in working tree without committing -> auto-detected
    (sample_repo / "src" / "api.py").write_text("def get_user():\n    return {'id': 99}\n", encoding="utf-8")
    auto_result = analyze_change_impact(str(sample_repo), target_files=None, min_co_changes=3)
    assert auto_result["source"] == "working_tree"
    assert auto_result["target_files"] == ["src/api.py"]
    assert any(m["path"] == "src/schema.py" for m in auto_result["potentially_missing_files"])


def test_analyze_recent_changes_and_author_filter(sample_repo: Path) -> None:
    all_recent = analyze_recent_changes(str(sample_repo), days=7)
    assert all_recent["total_commits"] == 9
    assert "feat" in all_recent["changes_by_type"]
    assert "fix" in all_recent["changes_by_type"]

    charlie_only = analyze_recent_changes(str(sample_repo), days=7, author="Charlie")
    assert charlie_only["total_commits"] == 4
    assert len(charlie_only["authors"]) == 1
    assert charlie_only["authors"][0]["author"] == "Charlie"


def test_invalid_numeric_parameters_raise_error(sample_repo: Path) -> None:
    repo = str(sample_repo)
    with pytest.raises(GitRepoError, match="days"):
        get_repo_overview(repo, days=0)
    with pytest.raises(GitRepoError, match="limit"):
        analyze_hotspots(repo, limit=0)
    with pytest.raises(GitRepoError, match="min_co_changes"):
        analyze_logical_coupling(repo, min_co_changes=0)

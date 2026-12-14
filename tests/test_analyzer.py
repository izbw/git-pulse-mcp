"""Unit tests for git_pulse_mcp.analyzer and git_pulse_mcp.git_runner."""

from __future__ import annotations

from pathlib import Path

import pytest

from git_pulse_mcp.analyzer import (
    analyze_bus_factor,
    analyze_commit_hygiene,
    analyze_hotspots,
    analyze_logical_coupling,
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

    hotspots = analyze_hotspots(str(empty_repo))
    assert hotspots["hotspots"] == []

    coupling = analyze_logical_coupling(str(empty_repo))
    assert coupling["coupled_pairs"] == []

    hygiene = analyze_commit_hygiene(str(empty_repo))
    assert hygiene["analyzed_commits"] == 0
    assert hygiene["conventional_compliance_rate"] == 0.0

    bus_factor = analyze_bus_factor(str(empty_repo))
    assert bus_factor["modules"] == []


def test_get_repo_overview(sample_repo: Path) -> None:
    overview = get_repo_overview(str(sample_repo), days=90)
    assert overview["total_commits"] == 9
    assert overview["recent_commits"] == 9
    assert overview["active_authors"] == 3
    assert overview["latest_commit_at"] is not None
    assert overview["tracked_text_files"] >= 30


def test_analyze_hotspots_ranks_core_first(sample_repo: Path) -> None:
    result = analyze_hotspots(str(sample_repo), days=90, limit=5)
    assert result["analyzed_commits"] == 9
    assert len(result["hotspots"]) == 5
    top = result["hotspots"][0]
    assert top["path"] == "src/core.py"
    assert top["commit_count"] == 8
    assert top["risk_score"] > 80.0
    assert top["exists_currently"] is True


def test_analyze_logical_coupling_finds_api_schema_and_skips_bulk(sample_repo: Path) -> None:
    result = analyze_logical_coupling(
        str(sample_repo),
        days=90,
        min_co_changes=3,
        max_files_per_commit=20,
    )
    assert result["skipped_bulk_commits"] == 1
    pairs = {(p["file_a"], p["file_b"]): p for p in result["coupled_pairs"]}
    assert ("src/api.py", "src/schema.py") in pairs
    api_schema = pairs[("src/api.py", "src/schema.py")]
    assert api_schema["co_changes"] == 4
    assert api_schema["jaccard_score"] == 1.0
    # Bulk generated files must not appear in coupled pairs
    assert not any("generated/" in p["file_a"] or "generated/" in p["file_b"] for p in result["coupled_pairs"])


def test_analyze_commit_hygiene(sample_repo: Path) -> None:
    result = analyze_commit_hygiene(str(sample_repo), days=90)
    assert result["analyzed_commits"] == 9
    assert result["non_merge_commits"] == 9
    assert result["conventional_compliant"] == 7
    assert result["vague_commit_count"] == 2
    vague_subjects = {item["subject"] for item in result["vague_commit_samples"]}
    assert vague_subjects == {"wip", "update"}
    assert result["type_breakdown"]["feat"] == 5
    assert result["type_breakdown"]["fix"] == 1
    assert result["type_breakdown"]["chore"] == 1


def test_analyze_bus_factor_flags_single_author_payments(sample_repo: Path) -> None:
    result = analyze_bus_factor(str(sample_repo), days=180)
    modules = {m["module"]: m for m in result["modules"]}
    assert "payments" in modules
    assert modules["payments"]["risk_level"] == "high"
    assert modules["payments"]["top_author"] == "Charlie"
    assert modules["payments"]["top_author_share"] == 1.0

    assert "src" in modules
    assert modules["src"]["unique_authors"] == 3
    assert modules["src"]["risk_level"] == "low"

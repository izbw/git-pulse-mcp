"""Unit tests for the MCPServer tool & prompt registration."""

from __future__ import annotations

import asyncio
from pathlib import Path

from git_pulse_mcp.server import (
    mcp,
    pre_commit_risk_check,
    repo_health_audit,
    tool_analyze_bus_factor,
    tool_analyze_change_impact,
    tool_analyze_commit_hygiene,
    tool_analyze_hotspots,
    tool_analyze_logical_coupling,
    tool_analyze_recent_changes,
    tool_get_repo_overview,
    weekly_dev_report,
)


def test_mcp_registers_all_tools_and_prompts() -> None:
    tools = asyncio.run(mcp.list_tools())
    tool_names = {t.name for t in tools}
    assert tool_names == {
        "tool_get_repo_overview",
        "tool_analyze_hotspots",
        "tool_analyze_logical_coupling",
        "tool_analyze_commit_hygiene",
        "tool_analyze_bus_factor",
        "tool_analyze_change_impact",
        "tool_analyze_recent_changes",
    }

    prompts = asyncio.run(mcp.list_prompts())
    prompt_names = {p.name for p in prompts}
    assert prompt_names == {
        "repo_health_audit",
        "pre_commit_risk_check",
        "weekly_dev_report",
    }


def test_mcp_tools_return_structured_dicts(sample_repo: Path) -> None:
    repo = str(sample_repo)
    assert tool_get_repo_overview(repo)["total_commits"] == 9
    assert tool_analyze_hotspots(repo)["hotspots"][0]["path"] == "src/core.py"
    assert tool_analyze_logical_coupling(repo)["skipped_bulk_commits"] == 1
    assert tool_analyze_commit_hygiene(repo)["vague_commit_count"] == 2
    assert tool_analyze_bus_factor(repo)["high_risk_modules"] >= 1
    impact = tool_analyze_change_impact(repo, target_files=["src/api.py"], min_co_changes=3)
    assert any(m["path"] == "src/schema.py" for m in impact["potentially_missing_files"])
    recent = tool_analyze_recent_changes(repo, days=7)
    assert recent["total_commits"] == 9


def test_mcp_tools_return_clean_error_on_invalid_repo(tmp_path: Path) -> None:
    res = tool_get_repo_overview(str(tmp_path))
    assert "error" in res
    assert isinstance(res["error"], str)


def test_prompts_reference_expected_tools() -> None:
    audit = repo_health_audit("/tmp/demo-repo")
    for name in (
        "tool_get_repo_overview",
        "tool_analyze_hotspots",
        "tool_analyze_logical_coupling",
        "tool_analyze_commit_hygiene",
        "tool_analyze_bus_factor",
    ):
        assert name in audit

    assert "tool_analyze_change_impact" in pre_commit_risk_check("/tmp/demo-repo")
    assert "tool_analyze_recent_changes" in weekly_dev_report("/tmp/demo-repo", days=14, author="Alice")

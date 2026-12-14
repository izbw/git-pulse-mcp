"""Unit tests for the FastMCP server tool & prompt registration."""

from __future__ import annotations

import asyncio
from pathlib import Path

from git_pulse_mcp.server import (
    mcp,
    repo_health_audit,
    tool_analyze_bus_factor,
    tool_analyze_commit_hygiene,
    tool_analyze_hotspots,
    tool_analyze_logical_coupling,
    tool_get_repo_overview,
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
    }

    prompts = asyncio.run(mcp.list_prompts())
    prompt_names = {p.name for p in prompts}
    assert "repo_health_audit" in prompt_names


def test_mcp_tools_return_structured_dicts(sample_repo: Path) -> None:
    repo = str(sample_repo)
    assert tool_get_repo_overview(repo)["total_commits"] == 9
    assert tool_analyze_hotspots(repo)["hotspots"][0]["path"] == "src/core.py"
    assert tool_analyze_logical_coupling(repo)["skipped_bulk_commits"] == 1
    assert tool_analyze_commit_hygiene(repo)["vague_commit_count"] == 2
    assert tool_analyze_bus_factor(repo)["high_risk_modules"] >= 1


def test_mcp_tools_return_clean_error_on_invalid_repo(tmp_path: Path) -> None:
    res = tool_get_repo_overview(str(tmp_path))
    assert "error" in res
    assert isinstance(res["error"], str)


def test_repo_health_audit_prompt_mentions_all_tools() -> None:
    prompt_text = repo_health_audit("/tmp/demo-repo")
    for tool_name in (
        "tool_get_repo_overview",
        "tool_analyze_hotspots",
        "tool_analyze_logical_coupling",
        "tool_analyze_commit_hygiene",
        "tool_analyze_bus_factor",
    ):
        assert tool_name in prompt_text

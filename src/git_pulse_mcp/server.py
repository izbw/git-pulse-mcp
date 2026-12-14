"""MCP server entrypoint exposing Git repository health tools and prompts."""

from __future__ import annotations

from typing import Callable, TypeVar

from mcp.server.mcpserver import MCPServer

from .analyzer import (
    analyze_bus_factor,
    analyze_commit_hygiene,
    analyze_hotspots,
    analyze_logical_coupling,
    get_repo_overview,
)
from .git_runner import GitRepoError

mcp = MCPServer("git-pulse-mcp")

_T = TypeVar("_T")


def _safe_call(fn: Callable[..., dict], *args: object, **kwargs: object) -> dict:
    """Execute an analyzer safely and convert GitRepoError to a structured error payload."""
    try:
        return fn(*args, **kwargs)
    except GitRepoError as exc:
        return {"error": str(exc)}


@mcp.tool()
def tool_get_repo_overview(repo_path: str, days: int = 90) -> dict:
    """Get high-level Git repository health metadata, active authors, and layout.

    Args:
        repo_path: Local filesystem path to the Git repository.
        days: Lookback window in days for recent activity metrics (default: 90).
    """
    return _safe_call(get_repo_overview, repo_path=repo_path, days=days)


@mcp.tool()
def tool_analyze_hotspots(repo_path: str, days: int = 90, limit: int = 15) -> dict:
    """Find high-churn, frequently modified files ranked by a normalized risk score.

    Args:
        repo_path: Local filesystem path to the Git repository.
        days: Lookback window in days (default: 90).
        limit: Maximum number of hotspot files to return (default: 15).
    """
    return _safe_call(analyze_hotspots, repo_path=repo_path, days=days, limit=limit)


@mcp.tool()
def tool_analyze_logical_coupling(
    repo_path: str,
    days: int = 90,
    min_co_changes: int = 3,
    max_files_per_commit: int = 20,
    limit: int = 15,
) -> dict:
    """Detect file pairs that frequently change together, filtering bulk commits.

    Args:
        repo_path: Local filesystem path to the Git repository.
        days: Lookback window in days (default: 90).
        min_co_changes: Minimum co-change commit count to include a pair (default: 3).
        max_files_per_commit: Ignore commits touching more than this many files (default: 20).
        limit: Maximum number of coupled file pairs to return (default: 15).
    """
    return _safe_call(
        analyze_logical_coupling,
        repo_path=repo_path,
        days=days,
        min_co_changes=min_co_changes,
        max_files_per_commit=max_files_per_commit,
        limit=limit,
    )


@mcp.tool()
def tool_analyze_commit_hygiene(repo_path: str, days: int = 90, max_commits: int = 500) -> dict:
    """Evaluate Conventional Commits compliance, vague commit messages, and merge ratio.

    Args:
        repo_path: Local filesystem path to the Git repository.
        days: Lookback window in days (default: 90).
        max_commits: Maximum recent commits to inspect (default: 500).
    """
    return _safe_call(analyze_commit_hygiene, repo_path=repo_path, days=days, max_commits=max_commits)


@mcp.tool()
def tool_analyze_bus_factor(repo_path: str, days: int = 180, limit: int = 15) -> dict:
    """Assess knowledge concentration and single-author risk by top-level module.

    Args:
        repo_path: Local filesystem path to the Git repository.
        days: Lookback window in days (default: 180).
        limit: Maximum number of modules to return (default: 15).
    """
    return _safe_call(analyze_bus_factor, repo_path=repo_path, days=days, limit=limit)


@mcp.prompt()
def repo_health_audit(repo_path: str) -> str:
    """Guide an AI assistant to perform a comprehensive Git repository health audit."""
    return (
        f"Perform a comprehensive Git repository health audit for `{repo_path}`.\n\n"
        "Call all five git-pulse-mcp tools in order:\n"
        "1. `tool_get_repo_overview` (repo_path)\n"
        "2. `tool_analyze_hotspots` (repo_path)\n"
        "3. `tool_analyze_logical_coupling` (repo_path)\n"
        "4. `tool_analyze_commit_hygiene` (repo_path)\n"
        "5. `tool_analyze_bus_factor` (repo_path)\n\n"
        "Synthesize the results into a concise Markdown report with:\n"
        "- **Executive Summary**: activity level, contributor count, overall health.\n"
        "- **Top Risk Hotspots**: files with high churn and modification frequency.\n"
        "- **Hidden Architecture Coupling**: strongly coupled file pairs that may need refactoring.\n"
        "- **Engineering Hygiene & Bus Factor**: commit message discipline and single-owner module risks.\n"
        "- **Actionable Recommendations**: 3 prioritized next steps for the team."
    )


def main() -> None:
    """Run the MCP server over stdio."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()

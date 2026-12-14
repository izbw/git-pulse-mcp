from __future__ import annotations

from typing import Callable

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from .analyzer import (
    analyze_bus_factor,
    analyze_change_impact,
    analyze_commit_hygiene,
    analyze_hotspots,
    analyze_logical_coupling,
    analyze_recent_changes,
    get_repo_overview,
)
from .git_runner import GitRepoError

mcp = MCPServer("git-pulse-mcp")

_READ_ONLY_ANNOTATIONS = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)


def _safe_call(fn: Callable[..., dict], *args: object, **kwargs: object) -> dict:
    try:
        return fn(*args, **kwargs)
    except GitRepoError as exc:
        return {"error": str(exc)}


@mcp.tool(
    description="Get high-level Git repository health metadata, active authors, and module layout.",
    annotations=_READ_ONLY_ANNOTATIONS,
)
def tool_get_repo_overview(repo_path: str, days: int = 90) -> dict:
    return _safe_call(get_repo_overview, repo_path=repo_path, days=days)


@mcp.tool(
    description="Find high-churn, frequently modified files ranked by normalized risk score, filtering lockfiles by default.",
    annotations=_READ_ONLY_ANNOTATIONS,
)
def tool_analyze_hotspots(
    repo_path: str,
    days: int = 90,
    limit: int = 15,
    exclude_generated: bool = True,
    exclude_patterns: list[str] | None = None,
) -> dict:
    return _safe_call(
        analyze_hotspots,
        repo_path=repo_path,
        days=days,
        limit=limit,
        exclude_generated=exclude_generated,
        exclude_patterns=exclude_patterns,
    )


@mcp.tool(
    description="Detect file pairs that frequently change together while filtering noise and bulk commits.",
    annotations=_READ_ONLY_ANNOTATIONS,
)
def tool_analyze_logical_coupling(
    repo_path: str,
    days: int = 90,
    min_co_changes: int = 3,
    max_files_per_commit: int = 20,
    limit: int = 15,
    exclude_generated: bool = True,
    exclude_patterns: list[str] | None = None,
) -> dict:
    return _safe_call(
        analyze_logical_coupling,
        repo_path=repo_path,
        days=days,
        min_co_changes=min_co_changes,
        max_files_per_commit=max_files_per_commit,
        limit=limit,
        exclude_generated=exclude_generated,
        exclude_patterns=exclude_patterns,
    )


@mcp.tool(
    description="Evaluate Conventional Commits compliance, vague commit messages, and merge ratio.",
    annotations=_READ_ONLY_ANNOTATIONS,
)
def tool_analyze_commit_hygiene(repo_path: str, days: int = 90, max_commits: int = 500) -> dict:
    return _safe_call(analyze_commit_hygiene, repo_path=repo_path, days=days, max_commits=max_commits)


@mcp.tool(
    description="Assess knowledge concentration and single-author Bus Factor risk by top-level module.",
    annotations=_READ_ONLY_ANNOTATIONS,
)
def tool_analyze_bus_factor(repo_path: str, days: int = 180, limit: int = 15) -> dict:
    return _safe_call(analyze_bus_factor, repo_path=repo_path, days=days, limit=limit)


@mcp.tool(
    description="Predict potentially forgotten coupled files, change risk, and recommended reviewers for pending edits.",
    annotations=_READ_ONLY_ANNOTATIONS,
)
def tool_analyze_change_impact(
    repo_path: str,
    target_files: list[str] | None = None,
    days: int = 180,
    min_co_changes: int = 2,
) -> dict:
    return _safe_call(
        analyze_change_impact,
        repo_path=repo_path,
        target_files=target_files,
        days=days,
        min_co_changes=min_co_changes,
    )


@mcp.tool(
    description="Aggregate recent commits by type and module for weekly dev reports or release changelogs.",
    annotations=_READ_ONLY_ANNOTATIONS,
)
def tool_analyze_recent_changes(
    repo_path: str,
    days: int = 7,
    author: str | None = None,
    since_ref: str | None = None,
) -> dict:
    return _safe_call(
        analyze_recent_changes,
        repo_path=repo_path,
        days=days,
        author=author,
        since_ref=since_ref,
    )


@mcp.prompt(
    description="Guide an AI assistant to perform a comprehensive Git repository health audit.",
)
def repo_health_audit(repo_path: str) -> str:
    return (
        f"Perform a comprehensive Git repository health audit for `{repo_path}`.\n\n"
        "Call all five repository health tools in order:\n"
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


@mcp.prompt(
    description="Guide an AI assistant to check pending edits for forgotten coupled files and reviewers.",
)
def pre_commit_risk_check(repo_path: str) -> str:
    return (
        f"Perform a pre-commit / pre-PR risk check for pending changes in `{repo_path}`.\n\n"
        "1. Call `tool_analyze_change_impact(repo_path)` (leave `target_files` empty so it inspects the working tree).\n"
        "2. Report the overall `risk_level` and highlight which modified files are historical hotspots.\n"
        "3. Explicitly warn about any `potentially_missing_files` (with confidence %) that historically change alongside the modified files.\n"
        "4. List the top `recommended_reviewers` based on commit ownership of the touched files."
    )


@mcp.prompt(
    description="Guide an AI assistant to draft a structured weekly report or release changelog.",
)
def weekly_dev_report(repo_path: str, days: int = 7, author: str = "") -> str:
    author_arg = f", author={author!r}" if author else ""
    return (
        f"Draft a clear engineering weekly report / changelog for `{repo_path}` over the last {days} days.\n\n"
        f"1. Call `tool_analyze_recent_changes(repo_path={repo_path!r}, days={days}{author_arg})`.\n"
        "2. Group highlights into:\n"
        "   - **Features & Improvements** (`feat`, `perf`)\n"
        "   - **Bug Fixes** (`fix`)\n"
        "   - **Refactoring & Maintenance** (`refactor`, `docs`, `test`, `chore`, `other`)\n"
        "3. Summarize active modules, total commits, and net code churn (`lines_added` / `lines_deleted`)."
    )


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()

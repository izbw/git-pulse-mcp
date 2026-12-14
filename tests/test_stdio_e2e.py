"""End-to-end stdio JSON-RPC protocol tests for git-pulse-mcp."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def _run_e2e_session(sample_repo: Path) -> None:
    server_params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "git_pulse_mcp.server"],
    )
    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            init_res = await session.initialize()
            assert init_res.server_info.name == "git-pulse-mcp"

            tools_res = await session.list_tools()
            assert len(tools_res.tools) == 7
            for tool in tools_res.tools:
                assert tool.annotations is not None
                assert tool.annotations.read_only_hint is True
                assert tool.annotations.destructive_hint is False

            prompts_res = await session.list_prompts()
            prompt_names = {p.name for p in prompts_res.prompts}
            assert prompt_names == {
                "repo_health_audit",
                "pre_commit_risk_check",
                "weekly_dev_report",
            }

            call_ok = await session.call_tool(
                "tool_get_repo_overview",
                {"repo_path": str(sample_repo), "days": 90},
            )
            assert call_ok.is_error is not True
            payload = json.loads(call_ok.content[0].text)
            assert payload["total_commits"] == 9
            assert payload["active_authors"] == 3

            call_err = await session.call_tool(
                "tool_analyze_hotspots",
                {"repo_path": str(sample_repo), "days": -1},
            )
            err_payload = json.loads(call_err.content[0].text)
            assert "error" in err_payload
            assert "days" in err_payload["error"]

            prompt_res = await session.get_prompt(
                "pre_commit_risk_check",
                {"repo_path": str(sample_repo)},
            )
            assert len(prompt_res.messages) >= 1
            assert "tool_analyze_change_impact" in prompt_res.messages[0].content.text


def test_stdio_e2e_protocol_handshake_and_tools(sample_repo: Path) -> None:
    asyncio.run(_run_e2e_session(sample_repo))

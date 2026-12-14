# git-pulse-mcp

让 AI 编程助手读懂你本地 Git 历史的小工具：改完代码提交前帮你防漏改、找对人 Review、摸清老项目哪些地方最容易改出问题、顺手整理研发周报。

纯本地只读运行，不联网，不需要 API Key。

## 装上之后能干嘛？

配好之后，在 Cursor / Claude / Antigravity 里直接问 AI 就行：

- “我刚改完代码，帮我看看有没有漏改相关文件？该找谁 Review？”
- “我刚接手这个项目，帮我看看哪些文件改动最频繁、哪些模块只有一个人写过？”
- “帮我总结一下过去 7 天大家改了什么，整理一份周报。”

![MCP Inspector 工具调试效果](docs/inspector-demo.jpg)

## 快速开始

需要 Python >= 3.11 和 [uv](https://docs.astral.sh/uv/)。

**1. 克隆并安装**

```bash
git clone https://github.com/izbw/git-pulse-mcp.git
cd git-pulse-mcp
uv sync
```

**2. 加到你的 MCP 客户端配置里**

```json
{
  "mcpServers": {
    "git-pulse": {
      "command": "uv",
      "args": [
        "--directory",
        "/path/to/git-pulse-mcp",
        "run",
        "git-pulse-mcp"
      ]
    }
  }
}
```

## 也可以直接在终端运行

不想配 MCP 客户端时，直接跑命令行也能看结果：

```bash
# 查看项目整体情况（自动过滤 pnpm-lock.yaml、uv.lock 等锁文件）
uv run git-pulse-cli /path/to/repo

# 检查当前未提交的改动有没有漏改关联文件
uv run git-pulse-cli /path/to/repo --impact

# 总结最近 7 天的提交记录
uv run git-pulse-cli /path/to/repo --weekly --days 7
```

## 内置工具

- `tool_analyze_change_impact`：根据当前改动预测可能漏改的文件，并按历史提交记录推荐 Reviewer
- `tool_get_repo_overview`：查看仓库分支、提交总量、活跃人数和目录分布
- `tool_analyze_hotspots`：找出改动最频繁、代码量变化最大的热点文件
- `tool_analyze_logical_coupling`：找出历史上经常在同一次提交里一起修改的文件对
- `tool_analyze_commit_hygiene`：检查 Commit 信息是否规范
- `tool_analyze_bus_factor`：检查哪些目录只有一个人长期维护
- `tool_analyze_recent_changes`：按提交类型和目录汇总最近一段时间的改动

内置快捷 Prompt：`repo_health_audit`（全面体检）、`pre_commit_risk_check`（提交前检查）、`weekly_dev_report`（生成周报）。

## 测试

```bash
uv run pytest -v
```

## License

[MIT](LICENSE)

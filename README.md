# Git Pulse MCP

一个轻量、零外部 API 依赖的 **Git 仓库健康度与变更演化分析 MCP Server + CLI**（Python / `MCPServer`）。

让 AI 编程助手（Cursor、Claude Desktop、Antigravity 等）不再只看当前静态文件快照，而是直接读懂仓库的**演化历史、风险热点、隐藏耦合、提交规范与知识集中度（Bus Factor）**。

## 核心能力（5 Tools + 1 Prompt）

| MCP Tool / Prompt | 解决什么问题 | 核心指标与工程设计 |
| :--- | :--- | :--- |
| `tool_get_repo_overview` | 快速摸清陌生仓库概况 | 当前分支、总提交数、窗口内活跃度与作者数、顶层目录文件分布 |
| `tool_analyze_hotspots` | 识别最容易改出 Bug 的高危文件 | 结合 `commit_count`、`churn`（增删行数）与当前文件行数计算归一化 `risk_score`（0–100） |
| `tool_analyze_logical_coupling` | 发现“改 A 必改 B”的隐藏架构耦合 | 统计同提交共现次数、Jaccard 耦合度与条件概率，并自动过滤超大规模批量提交（防噪） |
| `tool_analyze_commit_hygiene` | 评估工程规范与提交信息信噪比 | Conventional Commits 合规率、类型分布、模糊提交（如 `wip`/`update`）样本提取 |
| `tool_analyze_bus_factor` | 排查“单人维护”的知识断层风险 | 按顶层模块统计贡献占比，自动标记 `high` / `medium` / `low` 风险模块 |
| `repo_health_audit` (Prompt) | 一键生成结构化体检报告 | 引导 AI 依次调用 5 个工具并输出可执行的重构与治理建议 |

## 架构设计

```mermaid
flowchart LR
    Client["MCP Client (Cursor / Claude / Antigravity)"] -->|stdio JSON-RPC| Server["server.py (MCPServer)"]
    CLI["cli.py (Terminal Preview)"] --> Analyzer
    Server --> Analyzer["analyzer.py (5 Pure Analyzers)"]
    Analyzer --> Runner["git_runner.py (Subprocess + Safe Parser)"]
    Runner -->|git log --numstat / ls-files| Repo["Local Git Repository"]
```

## 快速开始

### 1. 安装依赖

需要 Python >= 3.11 和 [uv](https://docs.astral.sh/uv/)：

```bash
uv sync
```

### 2. 终端直接体验（CLI 模式）

无需配置 MCP 客户端即可本地分析任意 Git 仓库：

```bash
# 分析当前目录（最近 90 天）
uv run git-pulse-cli .

# 分析指定仓库并输出 JSON
uv run git-pulse-cli /path/to/your/repo --days 180 --json
```

### 3. 运行单元测试

```bash
uv run pytest -v
```

## 接入 MCP 客户端

在 Cursor / Claude Desktop / Antigravity 的 MCP 配置文件中添加：

```json
{
  "mcpServers": {
    "git-pulse": {
      "command": "uv",
      "args": [
        "--directory",
        "d:/ai_coding/git-pulse-mcp",
        "run",
        "git-pulse-mcp"
      ]
    }
  }
}
```

配置完成后，可以直接向 AI 提问：
- “帮我分析一下当前仓库过去 90 天的热点文件和隐式耦合关系”
- “检查一下这个项目的 Bus Factor 和 Commit 规范情况”
- “使用 `repo_health_audit` 对当前仓库做一次全面健康体检”

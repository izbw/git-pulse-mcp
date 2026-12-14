# Git Pulse MCP

一个轻量、零外部 API 依赖的 **Git 仓库健康度、变更风险预检与周报聚合 MCP Server + CLI**（Python / `MCPServer` v2）。

让 AI 编程助手（Cursor、Claude Desktop、Antigravity 等）不再只看到当前静态代码快照，而是直接读懂仓库的**演化历史、隐式耦合、提交前漏改风险与知识集中度**。

## 3 个真实高频使用场景

1. **提交 / PR 前防漏改预检（`tool_analyze_change_impact` + `pre_commit_risk_check`）**
   - 自动读取工作区未提交变更（或指定文件），基于历史共现概率提示**“改了 A 但可能漏改了 B”**，并按历史提交占比推荐最适合的 Code Reviewer。
2. **陌生仓库 / 技术债快速体检（`repo_health_audit`）**
   - 自动过滤 `pnpm-lock.yaml`、`uv.lock`、`auto-imports.d.ts` 等构建与锁文件噪声，精准识别真正高风险业务热点、模块隐式耦合、Commit 规范与单人维护（Bus Factor）风险。
3. **研发周报 / 发版 Changelog 生成（`tool_analyze_recent_changes` + `weekly_dev_report`）**
   - 按时间窗口、作者或基准 Tag（`<since_ref>..HEAD`）聚合非 Merge 提交，按 `feat` / `fix` / `refactor` 与所属模块结构化输出，直接用于周报或发版说明。

## 核心能力（7 Tools + 3 Prompts）

| 类型 | 名称 | 核心能力与工程亮点 |
| :--- | :--- | :--- |
| Tool | `tool_get_repo_overview` | 当前分支、总提交数、活跃窗口提交数与作者数、顶层目录文件分布 |
| Tool | `tool_analyze_hotspots` | 结合修改次数、`churn` 与文件行数计算归一化 `risk_score`，默认过滤锁文件与生成产物 |
| Tool | `tool_analyze_logical_coupling` | 统计同提交共现与 Jaccard 耦合度，过滤噪声文件与大批量生成提交（`max_files_per_commit`） |
| Tool | `tool_analyze_commit_hygiene` | Conventional Commits 合规率、类型分布与低信噪比模糊提交样本提取 |
| Tool | `tool_analyze_bus_factor` | 按顶层模块统计贡献集中度，自动标记 `high` / `medium` / `low` 单点风险 |
| Tool | `tool_analyze_change_impact` | **PR/提交前预检**：自动检测工作区改动，预测遗漏的关联文件并推荐 Reviewer |
| Tool | `tool_analyze_recent_changes` | **周报/发版聚合**：支持时间窗口、作者筛选与 `--since-ref` 区间汇总 |
| Prompt | `repo_health_audit` | 串联 5 个健康度工具生成全面仓库诊断报告 |
| Prompt | `pre_commit_risk_check` | 针对当前工作区待提交改动输出漏改预警与 Reviewer 建议 |
| Prompt | `weekly_dev_report` | 将近期提交结构化整理为周报或 Release Changelog |

## 架构设计

```mermaid
flowchart LR
    Client["MCP Client (Cursor / Claude / Antigravity)"] -->|stdio JSON-RPC| Server["server.py (MCPServer)"]
    CLI["cli.py (Terminal Preview)"] --> Analyzer
    Server --> Analyzer["analyzer.py (7 Pure Analyzers + Noise Filter)"]
    Analyzer --> Runner["git_runner.py (Subprocess + Working Tree & Log Parser)"]
    Runner -->|git log / diff / ls-files| Repo["Local Git Repository"]
```

## 快速开始

### 1. 安装依赖

需要 Python >= 3.11 和 [uv](https://docs.astral.sh/uv/)：

```bash
uv sync
```

### 2. 终端直接体验（CLI 模式）

```bash
# 1) 仓库全面健康体检（默认过滤 lockfile 等噪声）
uv run git-pulse-cli /path/to/repo --days 180

# 2) 提交前影响面与防漏改预检（不传文件则自动读取工作区未提交修改）
uv run git-pulse-cli /path/to/repo --impact
uv run git-pulse-cli /path/to/repo --impact src/api.py

# 3) 最近改动周报 / 发版汇总（支持 --author 或 --since-ref v1.0.0）
uv run git-pulse-cli /path/to/repo --weekly --days 7

# 4) 对比关闭噪声过滤前后的差异（或导出 JSON）
uv run git-pulse-cli /path/to/repo --days 180 --no-exclude
uv run git-pulse-cli /path/to/repo --days 180 --json
```

### 3. 运行单元测试与协议端到端测试

包含逻辑单元测试与真实 `stdio` 子进程 JSON-RPC 端到端测试（校验 `ToolAnnotations(readOnlyHint=True)` 与 Schema 契约）：

```bash
uv run pytest -v
```

### 4. 使用官方 MCP Inspector 交互式调试与发布打包校验

```bash
# 浏览器打开 MCP Inspector 验证 Tool Schema 与响应体
npx @modelcontextprotocol/inspector uv --directory d:/ai_coding/git-pulse-mcp run git-pulse-mcp

# 构建 wheel 与源码包
uv build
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

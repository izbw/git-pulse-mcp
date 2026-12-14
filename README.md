# Git Pulse MCP

一个轻量、纯本地运行的 **Git 仓库演化分析、PR 漏改预检与研发周报 MCP Server + CLI**（基于官方 MCP Python SDK v2 `MCPServer`）。

> 让 AI 编程助手不只是看到当前代码的静态快照，而是直接读懂仓库的历史变更风险、跨文件隐式耦合、提交前可能漏改的关联文件与模块知识集中度（Bus Factor）。

## 为什么选择 Git Pulse MCP？

- **纯本地只读，零外网 / 零 Token**：不依赖 GitHub API Key，不上传任何源码，企业内网私有仓库也能直接用；所有工具均声明 `ToolAnnotations(readOnlyHint=True)`。
- **本地预计算，高信噪比**：自动过滤 `pnpm-lock.yaml`、`uv.lock`、`auto-imports.d.ts` 等锁文件与生成产物，过滤大批量格式化提交，只给大模型输出精简结构化 JSON。
- **跨语言隐式耦合挖掘**：静态 AST 看不到“改 Java 业务代码同时要改集成测试和 Antora 文档”，历史共现分析可以。

## 3 个真实高频使用场景

1. **提交 / PR 前防漏改与 Reviewer 推荐（`tool_analyze_change_impact` + `pre_commit_risk_check`）**
   - 自动读取工作区未提交/已暂存改动（或指定文件），基于历史共现条件概率预警“改了 A 但可能漏改 B”，并按历史提交占比推荐最熟悉这些文件的 Reviewer。
2. **陌生仓库 / 技术债快速体检（`repo_health_audit`）**
   - 几秒钟定位全库高危热点文件、隐式架构耦合、Conventional Commits 规范率，以及单人维护（Bus Factor）高风险模块。
3. **研发周报 / 发版 Changelog 聚合（`tool_analyze_recent_changes` + `weekly_dev_report`）**
   - 按时间窗口、作者或基准 Tag（`<since_ref>..HEAD`）聚合非 Merge 提交，按提交类型与模块结构化输出。

## 开源仓库实测与性能数据

在三大官方开源仓库（近 300 深度提交，365 天窗口）及万级文件企业仓库上的实测表现：

| 仓库 | 规模（提交 / 追踪文件） | CLI 实测耗时 | 实际挖出的高价值信号示例 |
| :--- | :--- | :--- | :--- |
| **`spring-projects/spring-ai`** | 529 / 3,712 | **3.76s** | `OpenAiChatModel.java` ↔ `OpenAiChatModelTests.java`（15 次，Jaccard `0.6`）；`--impact` 精准预测需同步修改测试与 `openai-chat.adoc` 文档 |
| **`modelcontextprotocol/python-sdk`** | 300 / 1,747 | 31.66s* | `src/mcp/server/runner.py` ↔ `tests/server/test_runner.py`（10 次，Jaccard `0.714`）；`oauth2.py` ↔ `test_auth.py` |
| **`fastapi/fastapi`** | 300 / 3,302 | 52.21s* | `release-notes.md` ↔ `fastapi/__init__.py`（28 次）；准确识别核心维护者集中度 |
| **大型业务仓库压测** | 3,593 / 12,974 | **5.85s** | 通过“按需统计变动文件行数 + 单次 `git log` 内存复用”，解决万级文件全盘 I/O 与重复拉取瓶颈（分别从 >80s 降至 `5.85s`，`spring-ai` 从 `71.38s` 降至 `3.76s`） |

<sub>* 注：`python-sdk` 与 `fastapi` 耗时测于单次 `git log` 复用优化前（v0.2.1）。</sub>

## 核心能力（7 Tools + 3 Prompts）

| 类型 | 名称 | 核心能力 |
| :--- | :--- | :--- |
| Tool | `tool_get_repo_overview` | 当前分支、总提交数、活跃窗口提交数与作者数、顶层目录文件分布 |
| Tool | `tool_analyze_hotspots` | 结合修改次数、`churn` 与当前文件行数计算归一化 `risk_score`，默认过滤锁文件与生成产物 |
| Tool | `tool_analyze_logical_coupling` | 统计同提交共现与 Jaccard 耦合度，过滤噪声文件与超大规模批量提交 |
| Tool | `tool_analyze_commit_hygiene` | Conventional Commits 合规率、类型分布与低信噪比模糊提交样本提取 |
| Tool | `tool_analyze_bus_factor` | 按顶层模块统计贡献集中度，自动标记 `high` / `medium` / `low` 单点风险 |
| Tool | `tool_analyze_change_impact` | **PR/提交前预检**：自动检测工作区改动，预测遗漏的关联文件并推荐 Reviewer |
| Tool | `tool_analyze_recent_changes` | **周报/发版聚合**：支持时间窗口、作者筛选与 `since_ref` 区间汇总 |
| Prompt | `repo_health_audit` | 串联 5 个健康度工具生成全面仓库诊断报告 |
| Prompt | `pre_commit_risk_check` | 针对当前工作区待提交改动输出漏改预警与 Reviewer 建议 |
| Prompt | `weekly_dev_report` | 将近期提交结构化整理为周报或 Release Changelog |

## 架构设计

```mermaid
flowchart LR
    Client["MCP Client (Cursor / Claude / Antigravity)"] -->|stdio JSON-RPC| Server["server.py (MCPServer + ToolAnnotations)"]
    CLI["cli.py (Single-Pass CLI)"] --> Analyzer
    Server --> Analyzer["analyzer.py (7 Pure Analyzers + Noise Filter)"]
    Analyzer --> Runner["git_runner.py (Safe Subprocess + Working Tree & Log Parser)"]
    Runner -->|git log / diff / ls-files| Repo["Local Git Repository"]
```

## 快速开始

### 1. 安装依赖

需要 Python >= 3.11 和 [uv](https://docs.astral.sh/uv/)：

```bash
git clone <your-repo-url>
cd git-pulse-mcp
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

### 3. 接入 MCP 客户端

在 Cursor / Claude Desktop / Antigravity 的 MCP 配置文件中添加：

```json
{
  "mcpServers": {
    "git-pulse": {
      "command": "uv",
      "args": [
        "--directory",
        "/absolute/path/to/git-pulse-mcp",
        "run",
        "git-pulse-mcp"
      ]
    }
  }
}
```

### 4. 测试、调试与构建

```bash
# 运行单元测试与真实 stdio 子进程 JSON-RPC 端到端测试
uv run pytest -v

# 使用官方 MCP Inspector 在浏览器中调试 Schema 与工具调用
npx @modelcontextprotocol/inspector uv --directory /absolute/path/to/git-pulse-mcp run git-pulse-mcp

# 构建 wheel 与源码包
uv build
```

## License

[MIT](LICENSE)

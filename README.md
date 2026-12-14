# git-pulse-mcp

一个纯本地只读的 Git 历史分析 MCP Server（带 CLI）。通过解析本地 `.git` 提交记录，帮 AI 助手在改代码前或接手老项目时快速了解热点文件、隐式共现耦合、可能漏改的关联文件、适合的 Reviewer 以及模块维护集中度。

全程调用本地 `git` 命令计算后返回精简 JSON，不联网、不需要任何 API Key。

## 输出示例

在准备修改或提交代码前跑一次变更影响面检查：

```text
$ uv run git-pulse-cli ./my-project --impact src/service/order.py
=== Git Pulse Change Impact Check ===
Source:        explicit (1 target files)
Risk Level:    HIGH

--- Target Files ---
  src/service/order.py (history_commits=18, churn=940, lines=420)

--- Potentially Missing Coupled Files (3) ---
  [conf= 66.7%] tests/test_order.py (co_changes=12/18)
  [conf= 44.4%] src/api/order.py (co_changes=8/18)
  [conf= 22.2%] docs/order-api.md (co_changes=4/18)

--- Recommended Reviewers ---
  alice (commits=14, share=58%)
  bob (commits=7, share=29%)
```

## 安装与使用

需要 Python >= 3.11 和 [uv](https://docs.astral.sh/uv/)：

```bash
git clone https://github.com/izbw/git-pulse-mcp.git
cd git-pulse-mcp
uv sync
```

### CLI

```bash
# 仓库健康度总览（默认过滤 lockfile 和常见生成文件）
uv run git-pulse-cli /path/to/repo --days 180

# 变更影响面检查（不传文件参数时自动读取工作区未提交修改）
uv run git-pulse-cli /path/to/repo --impact
uv run git-pulse-cli /path/to/repo --impact src/api.py

# 按周或按 Tag 汇总最近改动
uv run git-pulse-cli /path/to/repo --weekly --days 7
uv run git-pulse-cli /path/to/repo --weekly --since-ref v1.0.0

# 保留 lockfile 或导出 JSON
uv run git-pulse-cli /path/to/repo --no-exclude
uv run git-pulse-cli /path/to/repo --json
```

### MCP 客户端配置

在 Cursor / Claude Desktop / Antigravity 的 MCP 配置中添加：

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

## 提供的 Tools 与 Prompts

| 名称 | 类型 | 说明 |
| :--- | :--- | :--- |
| `tool_get_repo_overview` | Tool | 当前分支、总提交数、窗口内活跃作者数及顶层目录文件分布 |
| `tool_analyze_hotspots` | Tool | 按修改次数、代码翻动量（churn）和文件行数计算风险分，排序热点文件 |
| `tool_analyze_logical_coupling` | Tool | 统计同提交共现次数与 Jaccard 耦合度，过滤单次大批量提交 |
| `tool_analyze_commit_hygiene` | Tool | 统计 Conventional Commits 合规率、Merge 比例与模糊提交样本 |
| `tool_analyze_bus_factor` | Tool | 按顶层模块统计作者贡献占比，标出单人主导的高风险模块 |
| `tool_analyze_change_impact` | Tool | 基于未提交改动或指定文件预测可能漏改的关联文件，并推荐 Reviewer |
| `tool_analyze_recent_changes` | Tool | 过滤 Merge 后按类型和模块汇总近期提交，支持作者和 `since_ref` 筛选 |
| `repo_health_audit` | Prompt | 串联前 5 个工具输出仓库诊断摘要 |
| `pre_commit_risk_check` | Prompt | 针对工作区待提交改动做漏改预警和 Reviewer 推荐 |
| `weekly_dev_report` | Prompt | 整理近期提交为周报或 Changelog |

## 实现细节

- 默认过滤常见锁文件与生成产物（如 `pnpm-lock.yaml`、`package-lock.json`、`uv.lock`、`auto-imports.d.ts`、`*.min.js` 等），可通过 `exclude_generated=False` 关闭或通过 `exclude_patterns` 追加规则。
- 全部 7 个 Tool 均标注 `ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)`。
- 行数统计仅针对改动过的文件按需读取；CLI 报告模式复用单次 `git ls-files` 与 `git log` 结果，避免大型仓库下重复扫描磁盘。

## 测试与构建

```bash
uv run pytest -v
npx @modelcontextprotocol/inspector uv --directory /path/to/git-pulse-mcp run git-pulse-mcp
uv build
```

## License

[MIT](LICENSE)

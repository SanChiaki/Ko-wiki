# adapters：可选的薄包装

这里的东西全部可以删掉，核心（`AGENTS.md` + `protocols/` + `python3 -m kowiki`）照样工作。它们只是让某些 harness 用起来更顺手，不包含任何额外规则或逻辑。

## MCP server

`mcp/server.py` 把命令行工具包装成 MCP 工具（stdio 传输，无额外依赖）。在支持 MCP 的客户端里这样配置：

```json
{
  "mcpServers": {
    "kowiki": {
      "command": "python3",
      "args": ["adapters/mcp/server.py", "--root", "."]
    }
  }
}
```

提供的工具：`kb_validate`、`kb_infer`、`kb_index`、`kb_lint`、`kb_search`、`kb_graph`，参数和输出与命令行一致。

## Skill

`skills/kowiki/SKILL.md` 是给支持 skills 的 harness（例如 Claude Code）用的入口，内容只是指向 `AGENTS.md`。使用时把 `skills/kowiki` 目录复制或软链接到 harness 的 skills 目录，例如 `.claude/skills/kowiki`。

## 其他 harness

不支持 MCP 和 skills 的 harness（例如自建的 DeepSeek harness），把 `AGENTS.md` 的内容放进系统提示词，并允许它执行 shell 命令即可。

# adapters：可选的薄包装

这里的东西全部可以删掉，核心（`kowiki/wiki/AGENTS.md` + `kowiki/wiki/protocols/` + `python3 -m kowiki`）照样工作。它们只是让某些 harness 用起来更顺手，不包含任何额外规则或逻辑。

## MCP server

`mcp/server.py` 把命令行工具包装成 MCP 工具（stdio 传输，无额外依赖）。在支持 MCP 的客户端里这样配置：

```json
{
  "mcpServers": {
    "kowiki": {
      "command": "python3",
      "args": ["kowiki/wiki/adapters/mcp/server.py"]
    }
  }
}
```

不加参数时，它和命令行一样去找全局的那一份知识库（环境变量 `KOWIKI_HOME`、记住的位置、当前目录）。要指定别的知识库就在 `args` 里加 `"--root", "路径"`。

提供的工具：`kb_validate`、`kb_infer`、`kb_index`、`kb_lint`、`kb_search`、`kb_graph`，参数和输出与命令行一致。

## Skill

skill 在 `kowiki/wiki/skills/` 下，不在这里。

## 其他 harness

不支持 MCP 和 skills 的 harness（例如自建的 DeepSeek harness），把 `kowiki/wiki/AGENTS.md` 的内容放进系统提示词，并允许它执行 shell 命令即可。

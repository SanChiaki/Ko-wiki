---
name: kowiki-apply
description: 用已有 Agent 目录、试做定义、候选或锁定版本结合本期输入出稿、核验、改稿。保留事实依据、未决事项和本次作业记录。
---

优先用仓库的 `.venv/bin/python` 运行文档示例，或用已装齐依赖的项目 Python。在源码仓根目录阅读 `kowiki/AGENTS.md` 和 `docs/skill-handoff.md`。先确认版本、当前范围、输入、要求和新输出目录。历史答案、独立验收资料和整个学习目录都不交给出稿模型。只有 Wiki 知识页时说明缺少交付定义。

- 有 Agent 目录或 `agent.json` 时，按交接文档执行 `python3 -m kowiki.agent inspect`、`run`、`verify`。用用户或可信宿主提供的摘要作 `--pin`。试做须明确获准，且 run、verify 均带 `--trial`。只在获准发送本次定义和输入后用 `--allow-dsh`，每份当期输入用一个 `--input`。改稿按 `docs/portable-agent.md` 用 `--from-run` 与 `--ask`，另存结果。保留运行记录、实例取值、血缘和原生成品。核对实际产物、未完成标志和待核项，技术检查不可代替验收。
- 旧项目带 `case.yaml` 和候选或版本锁时，按 `docs/workflow.md` 的交付部分，用 `learn context` 取获准定义和问题，核对当前输入与版本。区分直接事实、统计、判断和待核。用 `python3 -m kowiki apply` 组装评审稿，同一项可在多处引用。
- 只使用经授权且在当前范围内的依据。正式操作由可信宿主重新核验。

---
name: kowiki-evaluate
description: 独立验收已保存的 Agent 交付、回放候选或锁定版本，核对作业目录的来源、结果、缺口和版本差异。
---

优先用仓库的 `.venv/bin/python` 运行文档示例，或用已装齐依赖的项目 Python。在源码仓根目录阅读 `kowiki/AGENTS.md` 与 `docs/skill-handoff.md`。使用独立会话保管对照。先辨认已有的记录和版本，不重生成被评成品，不把参考答案发给出稿模型。

- 有 `agent.json`、冻结的 `run.json` 和 PPT 成品时，核对用户或可信宿主保存的摘要 `--pin`。按交接文档用 `python3 -m kowiki quality run`，指定运行结果目录、独立 `--gold` 参考 PPT 或 `--rubric` 要素表，输出到新报告路径。试做版加 `--trial`。没有独立对照时只能做技术核验。检查完成状态、技术结果、交付分项与未测项。需要图像判读时按 `docs/portable-agent.md` 核对授权，模型只用 dsh。
- 只有外部作业目录时，按 `docs/directory-trace.md` 用 `python3 -m kowiki quality trace-directory` 回查 PPT、`observations.jsonl` 和原表。缺少记录要如实说明，追溯不足以证明业务正确。
- 旧项目用 `docs/workflow.md` 的 `python3 -m kowiki evaluate` 对 `case.yaml` 重算。对照问题覆盖、条件、数值、适用范围和未决状态，记录模型和输入版本。核实变化项的来源。反例与改判依据带回下一份候选，不代替正式审核。

---
name: kowiki-evaluate
description: 独立验收已保存的 Agent 交付、回放候选或锁定版本，核对作业目录的来源、结果、缺口和版本差异。
---

优先用仓库的 `.venv/bin/python` 运行文档示例，或用已装齐依赖的项目 Python。在源码仓根目录阅读 `kowiki/AGENTS.md` 与 `docs/skill-handoff.md`。使用独立会话保管对照。先辨认已有的记录和版本，不重生成被评成品，不把参考答案发给出稿模型。

- 有 `agent.json`、冻结的 `run.json` 和 PPT 成品时，核对用户或可信宿主保存的摘要 `--pin`。按交接文档用 `python3 -m kowiki quality run`，指定运行结果目录和独立 `--rubric` 要素表，输出到新报告路径。试做版加 `--trial`。按事先约定选择 `--delivery-mode autonomous`（默认）或 `--delivery-mode template`。前者的 `--gold` 仅作诊断，后者用独立原稿核查缺页和版式。`--alignment index` 只作排查。分别报告业务要素与数值、决策合理性、依据可信度、视觉质量和原稿还原度。缺少独立对照不能判定业务通过。
- 只有成品 PPT 时可用 `python3 -m kowiki quality visual` 做单稿检查。实际页图用 `--actual-images` 登记，未取得实图时只报告原生检查。按 `docs/portable-agent.md` 核对授权，模型只用 dsh。单稿视觉质量用 `--visual-quality`，双图对照用 `quality run --multimodal`，均须明确允许发送相应图片。保留未测、待核和未通过的区别，模型意见不替代人工签认。
- 只有外部作业目录时，按 `docs/directory-trace.md` 用 `python3 -m kowiki quality trace-directory` 回查 PPT、`observations.jsonl` 和原表。缺少记录要如实说明，追溯不足以证明业务正确。
- 旧项目用 `docs/workflow.md` 的 `python3 -m kowiki evaluate` 对 `case.yaml` 重算。对照问题覆盖、条件、数值、适用范围和未决状态，记录模型和输入版本。核实变化项的来源。反例与改判依据带回下一份候选，不代替正式审核。

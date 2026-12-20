---
name: kowiki-interview
description: 使用 DORA 访谈专家，从既有资料和交付件发现决策点，取得专家逐条确认，生成业务本体提案与自然语言 Method。适用于访谈专家、整理决策卡和提取专家经验。
---

# DORA 专家访谈

1. 完整阅读 `kowiki/AGENTS.md` 和 `kowiki/protocols/interview.md`。
2. 从实际交付件反查一个决策点。在项目的 `dora/cards/` 下用 `kowiki/dora/card-template.yaml` 起草，标明资料、案例与猜测。可参考合成示例 `kowiki/dora/power-cable/`。
3. 一次只谈一个决策点，控制在 30 分钟内。每次结合实际案例问一个问题。保留原说法、修正、理由、例外和未决项。
4. 完成专家逐条确认后才能设为 `confirmed`。模拟访谈标记 `simulation_only: true`，不得用于正式发布。
5. 运行 `python3 -m kowiki dora check`。新项目用 `dora merge` 生成本体与 Method 评审材料。旧项目先用 `dora migrate` 只读预览。决策是普通对象，真实结论留在项目记录，任何发布都要单独审批。
6. 获准后把可复用的访谈经验脱敏，按 `kowiki/protocols/ingest.md` 录入。修改知识库后运行 `validate`、`infer` 和 `index`。

在包含 `kowiki/` 的目录运行命令，项目路径用 `--dir` 指定。
